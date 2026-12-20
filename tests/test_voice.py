"""Home Assistant policy, filters, and command validation."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.core import State

from custom_components.librestation import voice
from custom_components.librestation.connection import InvalidPairing, credentials


@pytest.fixture
def home(monkeypatch):
    states = {
        "light.lamp": State(
            "light.lamp", "off", {"friendly_name": "Table", "token": "private"}
        ),
        "light.hidden": State("light.hidden", "on"),
        "light.speaker": State("light.speaker", "on"),
        "sensor.button": State("sensor.button", "75", {"unit_of_measurement": "%"}),
        "light.missing": State("light.missing", "unavailable"),
        "light.other": State("light.other", "off"),
    }
    entries = {
        k: SimpleNamespace(
            platform="matter",
            hidden_by=None,
            disabled_by=None,
            area_id=None,
            device_id="id",
            entity_category=None,
        )
        for k in states
    }
    entries["light.hidden"].hidden_by = "user"
    entries["light.speaker"].platform = "librestation"
    entries["light.other"].platform = "hue"
    entries["light.lamp"].area_id = "kitchen"
    monkeypatch.setattr(
        voice.er, "async_get", lambda h: SimpleNamespace(async_get=entries.get)
    )
    monkeypatch.setattr(voice.er, "async_get_entity_aliases", lambda h, e: ["Стол"])
    device = SimpleNamespace(
        id="id", model="Model", name_by_user="Desk", name="Generic", area_id="living"
    )
    monkeypatch.setattr(
        voice.dr, "async_get", lambda h: SimpleNamespace(async_get=lambda i: device)
    )
    areas = {
        "living": SimpleNamespace(
            name="Living Room", id="living", aliases={"Гостиная"}
        ),
        "kitchen": SimpleNamespace(name="Kitchen", id="kitchen", aliases={"Кухня"}),
    }
    monkeypatch.setattr(
        voice.ar, "async_get", lambda h: SimpleNamespace(async_get_area=areas.get)
    )
    monkeypatch.setattr(
        voice, "async_should_expose", lambda h, a, i: i == "light.other"
    )
    return SimpleNamespace(
        states=SimpleNamespace(async_all=states.values, get=states.get),
        services=SimpleNamespace(async_call=AsyncMock()),
    )


def test_discovery_policy_and_rooms(home):
    assert voice.inventory(home, {}, False)["total"] == 1
    assert voice.inventory(home, {"platform": "matter"}, True)["total"] == 3
    result = voice.inventory(home, {"area": "КУХНЯ", "query": "стол"}, True)
    assert result["total"] == 1
    assert result["entities"][0]["entity_id"] == "light.lamp"
    assert "private" not in str(result)
    battery = voice.inventory(home, {"domain": "sensor", "area": "Гостиная"}, True)
    assert battery["entities"][0]["unit_of_measurement"] == "%"


@pytest.mark.asyncio
async def test_exact_target_and_no_partial_batch(home):
    p = {
        "entity_ids": ["light.lamp"],
        "action": "turn_on",
        "data": {"brightness_pct": 20},
    }
    for other in [
        "light.hidden",
        "light.speaker",
        "light.missing",
        "light.unknown",
        "sensor.button",
        "all",
    ]:
        with pytest.raises(ValueError):
            await voice.control(home, dict(p, entity_ids=["light.lamp", other]), True)
    with pytest.raises(ValueError):
        await voice.control(home, p, False)
    home.services.async_call.assert_not_called()
    await voice.control(home, p, True)
    home.services.async_call.assert_awaited_once_with(
        "light",
        "turn_on",
        {"brightness_pct": 20},
        target={"entity_id": ["light.lamp"]},
        blocking=True,
    )


@pytest.mark.parametrize(
    "domain,action,data",
    [
        ("homeassistant", "restart", {}),
        ("lock", "unlock", {}),
        ("light", "turn_off", {"entity_id": "all"}),
        ("light", "turn_on", {"rgb_color": [1, 2, 300]}),
        ("light", "turn_on", {"brightness_pct": 101}),
        ("light", "turn_on", {"area_id": "all"}),
        ("light", "turn_on", {"rgb_color": [1, 2, 3], "color_temp_kelvin": 3000}),
        ("switch", "turn_on", {"device_id": "anything"}),
        ("media_player", "volume_set", {"volume_level": True}),
    ],
)
def test_reject_unsafe_services(domain, action, data):
    with pytest.raises(ValueError):
        voice.validate(domain, action, data)


def test_invalid_pairing_code():
    with pytest.raises((ValueError, InvalidPairing)):
        credentials({"pairing_code": "eA==.eQ=="})
