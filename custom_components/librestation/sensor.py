"""Live session state and current music ring effect."""

from homeassistant.components.sensor import SensorEntity

from .entity import StationEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Assistant(entry), RingEffect(entry)])


class Assistant(StationEntity, SensorEntity):
    key = "assistant"
    _attr_translation_key = "assistant"
    _attr_icon = "mdi:account-voice"

    @property
    def native_value(self):
        return self.snapshot


class RingEffect(StationEntity, SensorEntity):
    """Show the selected preset even while playback is paused."""

    key = "ring_music"
    _attr_translation_key = "ring_effect"
    _attr_icon = "mdi:music-circle-outline"

    @property
    def native_value(self):
        return (self.snapshot or {}).get("effect")

    @property
    def extra_state_attributes(self):
        return {"playing": (self.snapshot or {}).get("playing")}
