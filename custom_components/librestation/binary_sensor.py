"""Read-only microphone and alarm state."""

from homeassistant.components.binary_sensor import BinarySensorEntity

from .entity import StationEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([MicrophoneMuted(entry), AlarmRinging(entry)])


class MicrophoneMuted(StationEntity, BinarySensorEntity):
    key = "mic"
    _attr_translation_key = "mic"
    _attr_icon = "mdi:microphone-off"

    @property
    def is_on(self):
        return (self.snapshot or {}).get("muted")


class AlarmRinging(StationEntity, BinarySensorEntity):
    key = "alarms"
    _attr_translation_key = "alarm_ringing"
    _attr_icon = "mdi:alarm-bell"

    @property
    def is_on(self):
        return bool((self.snapshot or {}).get("ringing"))
