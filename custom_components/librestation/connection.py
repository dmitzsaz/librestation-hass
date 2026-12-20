"""A single pinned WebSocket for station events, player commands and home tools."""

import asyncio
import logging
from base64 import b64decode

import aiohttp
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from yarl import URL

from .const import DOMAIN, INCLUDE_MATTER, PAIRING_CODE
from .voice import handle

_LOGGER = logging.getLogger(__name__)


class InvalidPairing(Exception):
    """Station identity or token mismatch."""


def credentials(data):
    fingerprint, token = data[PAIRING_CODE].strip().split(".")
    raw = b64decode(fingerprint, validate=True)
    if len(raw) != 32 or len(b64decode(token, validate=True)) != 32:
        raise InvalidPairing
    return raw, token


async def connect(hass, data, *, probe=False):
    """Authenticate only after aiohttp has verified the pinned TLS certificate."""
    fingerprint, token = credentials(data)
    url = URL.build(scheme="wss", host=data[CONF_HOST].strip(), port=data[CONF_PORT])
    ws = await async_get_clientsession(hass).ws_connect(
        url, ssl=aiohttp.Fingerprint(fingerprint), heartbeat=20, max_msg_size=262144
    )
    try:
        await ws.send_json({"type": "auth", "token": token, "probe": probe})
        hello = await ws.receive_json()
        if hello.get("type") == "invalid_auth":
            raise InvalidPairing
        if hello != {"type": "hello", "version": 1}:
            raise ConnectionError("Unexpected Librestation protocol")
        return ws
    except BaseException:
        await ws.close()
        raise


class Station(DataUpdateCoordinator[dict]):
    """Push-only data coordinator. Never replay a command after reconnection."""

    def __init__(self, hass, entry):
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN)
        self.entry = entry
        self.ws = None
        self.pending = {}
        self.sequence = 0

    async def open(self):
        async with asyncio.timeout(8):
            ws = await connect(self.hass, self.entry.data)
            try:
                msg = await ws.receive_json()
                if msg.get("type") != "state" or not isinstance(msg.get("data"), dict):
                    raise ConnectionError("Missing station snapshot")
            except BaseException:
                await ws.close()
                raise
            self.ws = ws
            self.async_set_updated_data(msg["data"])

    async def command(self, method, **params):
        if not (ws := self.ws) or ws.closed:
            raise HomeAssistantError("Librestation is offline")
        self.sequence += 1
        seq = self.sequence
        future = self.pending[seq] = self.hass.loop.create_future()
        try:
            async with asyncio.timeout(7):
                await ws.send_json(
                    {"type": "request", "id": seq, "method": method, "params": params}
                )
                await future
        except (TimeoutError, aiohttp.ClientError, OSError) as exc:
            raise HomeAssistantError("Station did not confirm the command") from exc
        finally:
            self.pending.pop(seq, None)

    async def _voice(self, ws, msg):
        # Don't block the WebSocket reader. An HA service may itself need the station.
        response = {"type": "result", "id": msg["id"]}
        try:
            async with asyncio.timeout(8):
                response["result"] = await handle(
                    self.hass,
                    msg["method"],
                    msg.get("params"),
                    self.entry.data[INCLUDE_MATTER],
                )
        except (ValueError, HomeAssistantError) as exc:
            response["error"] = str(exc)[:300]
        except TimeoutError:
            response["error"] = "Service timeout, outcome unknown"
        except Exception:
            _LOGGER.exception("Home Assistant request failed")
            response["error"] = "Home Assistant request failed"
        if not ws.closed and ws is self.ws:
            await ws.send_json(response)

    async def _read(self):
        ws = self.ws
        async for message in ws:
            if message.type != aiohttp.WSMsgType.TEXT:
                break
            msg = message.json()
            if msg["type"] == "state":
                self.async_set_updated_data(msg["data"])
            elif msg["type"] == "result":
                if (f := self.pending.get(msg["id"])) and not f.done():
                    if msg.get("error"):
                        f.set_exception(HomeAssistantError(msg["error"]))
                    else:
                        f.set_result(None)
            elif msg["type"] == "request":
                self.entry.async_create_background_task(
                    self.hass, self._voice(ws, msg), "librestation voice request"
                )

    async def run(self):
        delay = 1
        while True:
            try:
                if self.ws is None:
                    await self.open()
                delay = 1
                await self._read()
            except (
                OSError,
                aiohttp.ClientError,
                TimeoutError,
                ValueError,
                KeyError,
                TypeError,
                InvalidPairing,
            ) as exc:
                _LOGGER.debug("Station connection interrupted: %s", exc)
            finally:
                if self.ws is not None:
                    ws, self.ws = self.ws, None
                    for future in self.pending.values():
                        if not future.done():
                            future.set_exception(
                                HomeAssistantError("Librestation disconnected")
                            )
                    self.async_set_updated_data({})
                    await ws.close()
            await asyncio.sleep(delay)
            delay = min(30, delay * 2)
