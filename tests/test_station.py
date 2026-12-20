"""Optional end-to-end test against real Rust binaries in hardware simulation mode."""

import asyncio
import json
import os
import socket
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import bootstrap, core, loader
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

BIN = os.environ.get("LIBRESTATION_BIN")


async def eventually(predicate):
    async with asyncio.timeout(8):
        while not predicate():
            await asyncio.sleep(0.05)


@pytest.mark.skipif(
    not BIN, reason="Set LIBRESTATION_BIN to the compiled debug directory"
)
@pytest.mark.asyncio
async def test_station(monkeypatch):
    binaries = Path(BIN).resolve()
    # Keep paths short enough for sockaddr_un on macOS too.
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        root = Path(tmp)
        monkeypatch.setenv("LS_RUN_DIR", tmp)
        (root / "custom_components").symlink_to(
            Path(__file__).resolve().parents[1] / "custom_components"
        )
        monkeypatch.syspath_prepend(tmp)
        config = root / "hassd.json"
        pairing = (
            await asyncio.to_thread(
                subprocess.check_output,
                [binaries / "hassd", "pair", "--config", config],
                text=True,
            )
        ).strip()
        assert config.stat().st_mode & 0o077 == 0
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        cfg = json.loads(config.read_text())
        cfg["listen"] = f"127.0.0.1:{port}"
        config.write_text(json.dumps(cfg))
        processes = []

        def start(app, *args):
            process = subprocess.Popen([binaries / app, *args])
            processes.append(process)
            return process

        async def rpc(method, params=None, *, service="hassd"):
            p = await asyncio.create_subprocess_exec(
                binaries / "lsctl",
                service,
                method,
                json.dumps(params or {}),
                stdout=asyncio.subprocess.PIPE,
            )
            out, _ = await p.communicate()
            assert p.returncode == 0
            return json.loads(out)

        hass = core.HomeAssistant(tmp)
        player = "media_player.librestation"
        rear = "light.librestation_rear_light"
        dnd = "switch.librestation_do_not_disturb"
        ring = "select.librestation_led_ring_animation"
        effect = "sensor.librestation_led_ring_effect"
        alarm = "sensor.librestation_next_alarm"
        ringing = "binary_sensor.librestation_alarm_ringing"
        get = hass.states.get

        async def command(entity_id, service, **data):
            await hass.services.async_call(
                entity_id.split(".")[0],
                service,
                data,
                target={"entity_id": entity_id},
                blocking=True,
            )

        try:
            for app in ("ls-maind", "mediad", "ambilightd"):
                start(app)
            speaker = start("hassd", "--config", config)
            loader.async_setup(hass)
            hass.config.skip_pip = True
            hass.config.language = "en"
            # Load Core, registries and only the integrations this test uses.
            with patch.object(bootstrap, "_async_set_up_integrations", AsyncMock()):
                assert await bootstrap.async_from_config_dict(
                    {"homeassistant": {"time_zone": "UTC"}}, hass
                )
            await async_setup_component(hass, "network", {})
            await hass.async_start()
            await eventually(lambda: (root / "hassd.sock").exists())
            flow = await hass.config_entries.flow.async_init(
                "librestation", context={"source": "user"}
            )
            data = {
                "host": "127.0.0.1",
                "port": port,
                "pairing_code": pairing,
                "include_matter": True,
            }
            wrong = pairing.split(".")[0] + "." + "A" * 43 + "="
            bad = await hass.config_entries.flow.async_configure(
                flow["flow_id"], dict(data, pairing_code=wrong)
            )
            assert bad["errors"] == {"base": "invalid_auth"}
            result = await hass.config_entries.flow.async_configure(
                flow["flow_id"], data
            )
            assert result["type"] == "create_entry"
            await hass.async_block_till_done()
            assert (await rpc("hass.status"))["connected"]
            await eventually(
                lambda: get(player).state == "idle" and get(rear).state == "off"
            )
            await command(player, "volume_set", volume_level=0.31)
            await eventually(lambda: get(player).attributes.get("volume_level") == 0.31)
            await command(
                rear,
                "turn_on",
                rgb_color=[10, 120, 255],
                brightness=102,
                effect="breathe",
                transition=0.25,
            )
            await eventually(lambda: get(rear).state == "on")
            assert get(rear).attributes["brightness"] == 102
            assert get(rear).attributes["effect"] == "breathe"
            await command(dnd, "turn_on")
            await eventually(
                lambda: get(dnd).state == "on" and get(rear).state == "off"
            )
            assert get(rear).attributes["requested_on"]
            await command(dnd, "turn_off")
            await eventually(lambda: get(rear).state == "on")

            await eventually(lambda: get(alarm).state == "unknown")
            assert get(alarm).attributes["alarms"] == []
            wake = await rpc(
                "alarm.set",
                {"time": "07:30", "date": "tomorrow", "label": "Wake"},
                service="maind",
            )
            await eventually(lambda: get(alarm).attributes.get("alarms") == [wake])
            assert datetime.fromisoformat(get(alarm).state).timestamp() * 1000 == wake[
                "next_at_ms"
            ]
            assert get(alarm).attributes["ringing"] == []
            assert get(ringing).state == "off"
            await rpc("alarm.set", {"id": wake["id"], "enabled": False}, service="maind")
            await eventually(lambda: get(alarm).state == "unknown")
            assert get(alarm).attributes["alarms"][0]["enabled"] is False
            wake = await rpc(
                "alarm.set", {"id": wake["id"], "enabled": True}, service="maind"
            )

            await eventually(
                lambda: get(ring).state == "auto" and get(effect).state == "ball"
            )
            assert get(ring).attributes["options"] == [
                "auto",
                "ball",
                "blink",
                "disco",
                "polar",
                "off",
            ]
            for style in ["off", "polar", "ball", "disco", "blink", "auto"]:
                await command(ring, "select_option", option=style)
                await eventually(
                    lambda style=style: (
                        get(ring).state == style
                        and get(effect).state == ("ball" if style == "auto" else style)
                    )
                )
            # Simulate the track metadata and playback state reported by a phone.
            reader, writer = await asyncio.open_unix_connection(
                str(root / "mediad.sock")
            )

            async def report(method, **params):
                msg = {
                    "id": 1,
                    "method": method,
                    "params": {"player": "test", **params},
                }
                writer.write((json.dumps(msg) + "\n").encode())
                await writer.drain()
                async with asyncio.timeout(3):
                    while True:
                        reply = json.loads(await reader.readline())
                        if reply.get("id") == 1:
                            assert "error" not in reply
                            return

            try:
                await report(
                    "player.register", caps=["play", "pause", "next", "previous"]
                )
                for track, expected in [
                    (1, "ball"),
                    (2, "blink"),
                    (3, "disco"),
                    (4, "polar"),
                    (5, "ball"),
                    (4, "polar"),
                ]:
                    await report(
                        "player.update",
                        state="playing",
                        item={"ref": str(track)},
                        queue={"index": track},
                    )
                    await eventually(
                        lambda expected=expected: (
                            get(effect).state == expected
                            and get(effect).attributes.get("playing")
                        )
                    )
                    assert get(ring).state == "auto"
                for state in ("paused", "playing"):
                    await report(
                        "player.update",
                        state=state,
                        item={"ref": "4"},
                        queue={"index": 4},
                    )
                    await eventually(
                        lambda state=state: (
                            get(effect).attributes.get("playing")
                            == (state == "playing")
                        )
                    )
                    assert get(effect).state == "polar"
                await command(ring, "select_option", option="disco")
                await eventually(lambda: get(effect).state == "disco")
                await report(
                    "player.update",
                    state="playing",
                    item={"ref": "5"},
                    queue={"index": 5},
                )
                await report(
                    "player.update",
                    state="paused",
                    item={"ref": "5"},
                    queue={"index": 5},
                )
                await eventually(lambda: not get(effect).attributes.get("playing"))
                assert get(effect).state == "disco"
                await command(ring, "select_option", option="auto")
                await eventually(lambda: get(effect).state == "ball")
                await report("player.update", state="stopped")
            finally:
                writer.close()
                await writer.wait_closed()
            await eventually(lambda: get(player).state == "idle")
            # Add a new light after pairing, verify discovery and a targeted service call.
            area = ar.async_get(hass).async_get_or_create("Kitchen")
            registry = er.async_get(hass)
            entity = registry.async_get_or_create(
                "light", "matter", "demo", suggested_object_id="test"
            )
            registry.async_update_entity(entity.entity_id, area_id=area.id)
            hass.states.async_set(entity.entity_id, "off", {"friendly_name": "My Lamp"})
            lights = await rpc("hass.list", {"platform": "matter", "area": "Kitchen"})
            assert (
                lights["total"] == 1
                and lights["entities"][0]["entity_id"] == entity.entity_id
            )

            async def change(call):
                assert call.data["entity_id"] == [entity.entity_id]
                assert call.data["brightness_pct"] == 40
                hass.states.async_set(entity.entity_id, "on")

            hass.services.async_register("light", "turn_on", change)
            ack = await rpc(
                "hass.control",
                {
                    "entity_ids": [entity.entity_id],
                    "action": "turn_on",
                    "data": {"brightness_pct": 40},
                },
            )
            assert ack["entities"][0]["state"] == "on"

            speaker.terminate()
            speaker.wait(timeout=5)
            await eventually(lambda: get(player).state == "unavailable")
            assert get(alarm).state == "unavailable"
            start("hassd", "--config", config)
            await eventually(
                lambda: get(player).state == "idle" and get(rear).state == "on"
            )
            await eventually(lambda: get(alarm).attributes.get("alarms") == [wake])
            await rpc("alarm.delete", {"id": wake["id"]}, service="maind")
            await eventually(lambda: get(alarm).attributes.get("alarms") == [])
            assert await hass.config_entries.async_unload(result["result"].entry_id)
        finally:
            for process in processes:
                process.terminate()
            for process in processes:
                process.wait(timeout=5)
            await hass.async_stop(force=True)
