"""Pair a station by its certificate fingerprint and device-specific token."""

import asyncio

import aiohttp
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import selector

from .connection import InvalidPairing, connect, credentials
from .const import DEFAULT_PORT, DOMAIN, INCLUDE_MATTER, PAIRING_CODE


class LibrestationFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Connect to a station on the LAN."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                fingerprint, _ = credentials(user_input)
                await self.async_set_unique_id(fingerprint.hex())
                async with asyncio.timeout(8):
                    ws = await connect(self.hass, user_input, probe=True)
                    await ws.close()
            except (InvalidPairing, aiohttp.ServerFingerprintMismatch, ValueError):
                errors["base"] = "invalid_auth"
            except (TimeoutError, aiohttp.ClientError, OSError):
                errors["base"] = "cannot_connect"
            else:
                self._abort_if_unique_id_configured(updates=user_input)
                return self.async_create_entry(title="Librestation", data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST): str,
                    vol.Required(CONF_PORT, default=DEFAULT_PORT): cv.port,
                    vol.Required(PAIRING_CODE): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD
                        )
                    ),
                    vol.Required(INCLUDE_MATTER, default=True): bool,
                }
            ),
            errors=errors,
        )
