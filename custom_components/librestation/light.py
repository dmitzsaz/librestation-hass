"""Orion rear light. Preserve the requested state while DND suppresses output."""

from typing import ClassVar

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    ATTR_TRANSITION,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.exceptions import HomeAssistantError

from .entity import StationEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([RearLight(entry)])


def transition(kwargs):
    if ATTR_TRANSITION not in kwargs:
        return {}
    ms = round(1000 * kwargs[ATTR_TRANSITION])
    if not 0 <= ms <= 60_000:
        raise HomeAssistantError("Transition must be between 0 and 60 seconds")
    return {"transition_ms": ms}


class RearLight(StationEntity, LightEntity):
    key = "ambient"
    _attr_translation_key = "ambient"
    _attr_icon = "mdi:led-strip-variant"
    _attr_supported_color_modes: ClassVar[set[ColorMode]] = {ColorMode.RGB}
    _attr_color_mode = ColorMode.RGB
    _attr_supported_features = LightEntityFeature.EFFECT | LightEntityFeature.TRANSITION
    _attr_effect_list: ClassVar[list[str]] = ["static", "breathe", "rainbow", "candle"]

    @property
    def available(self):
        return super().available and self.snapshot.get("output") != "error"

    @property
    def is_on(self):
        data = self.snapshot or {}
        return bool(data.get("on") and not data.get("dnd"))

    @property
    def extra_state_attributes(self):
        data = self.snapshot or {}
        return {
            "requested_on": data.get("on"),
            "dnd": data.get("dnd"),
            "output": data.get("output"),
        }

    @property
    def effect(self):
        return (self.snapshot or {}).get("effect")

    @property
    def brightness(self):
        return round((self.snapshot or {}).get("brightness", 0) * 255)

    @property
    def rgb_color(self):
        # The Orion framebuffer adds white into RGB before applying gamma.
        r, g, b, w = (self.snapshot or {}).get("color", [0, 0, 0, 0])
        return tuple(min(255, v + w) for v in (r, g, b))

    async def async_turn_on(self, **kwargs):
        params = transition(kwargs)
        if ATTR_RGB_COLOR in kwargs:
            params["color"] = [*kwargs[ATTR_RGB_COLOR], 0]
        if ATTR_BRIGHTNESS in kwargs:
            params["brightness"] = kwargs[ATTR_BRIGHTNESS] / 255
        if ATTR_EFFECT in kwargs:
            params["effect"] = kwargs[ATTR_EFFECT]
        await self.coordinator.command("ambient.set", on=True, **params)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.command("ambient.set", on=False, **transition(kwargs))
