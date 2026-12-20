"""GPT Live session state. No transcripts or microphone data."""

from homeassistant.components.sensor import SensorEntity

from .entity import StationEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Assistant(entry)])


class Assistant(StationEntity, SensorEntity):
    key = "assistant"
    _attr_translation_key = "assistant"
    _attr_icon = "mdi:account-voice"

    @property
    def native_value(self):
        return self.snapshot
