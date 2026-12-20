"""Choose the top LED ring's music animation independently of the rear light."""

from typing import ClassVar

from homeassistant.components.select import SelectEntity

from .entity import StationEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([RingAnimation(entry)])


class RingAnimation(StationEntity, SelectEntity):
    key = "ring_music"
    _attr_translation_key = "ring_music"
    _attr_icon = "mdi:circle-double"
    _attr_options: ClassVar[list[str]] = [
        "auto",
        "ball",
        "blink",
        "disco",
        "polar",
        "off",
    ]

    @property
    def current_option(self):
        return (self.snapshot or {}).get("style")

    async def async_select_option(self, option):
        await self.coordinator.command("ring.music", style=option)
