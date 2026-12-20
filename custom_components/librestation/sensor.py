"""Live session state, music ring effect and speaker alarms."""

from datetime import UTC, datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity

from .entity import StationEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Assistant(entry), RingEffect(entry), NextAlarm(entry)])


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


class NextAlarm(StationEntity, SensorEntity):
    key = "alarms"
    _attr_translation_key = "next_alarm"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:alarm"

    @property
    def native_value(self):
        at = (self.snapshot or {}).get("next_alarm_ms")
        return datetime.fromtimestamp(at / 1000, UTC) if at is not None else None

    @property
    def extra_state_attributes(self):
        snapshot = self.snapshot or {}
        return {
            "alarms": snapshot.get("alarms", []),
            "ringing": snapshot.get("ringing", []),
        }
