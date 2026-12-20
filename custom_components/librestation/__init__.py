"""Librestation local smart speaker."""

import aiohttp
from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryNotReady

from .connection import InvalidPairing, Station

PLATFORMS = [
    Platform.LIGHT,
    Platform.MEDIA_PLAYER,
    Platform.SWITCH,
    Platform.SELECT,
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
]


async def async_setup_entry(hass, entry):
    station = Station(hass, entry)
    try:
        await station.open()
    except (InvalidPairing, aiohttp.ServerFingerprintMismatch, ValueError) as exc:
        raise ConfigEntryNotReady("Check the station pairing code") from exc
    except (TimeoutError, OSError, aiohttp.ClientError, TypeError) as exc:
        raise ConfigEntryNotReady("Station unavailable") from exc
    entry.runtime_data = station
    entry.async_create_background_task(hass, station.run(), "librestation websocket")
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
