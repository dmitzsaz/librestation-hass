"""Station master volume and the active mediad transport."""

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerState,
    MediaType,
)
from homeassistant.components.media_player import MediaPlayerEntityFeature as Feature
from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .entity import StationEntity

STATES = {
    "playing": MediaPlayerState.PLAYING,
    "paused": MediaPlayerState.PAUSED,
    "buffering": MediaPlayerState.BUFFERING,
}
TRANSPORT = {
    "play": Feature.PLAY,
    "pause": Feature.PAUSE,
    "next": Feature.NEXT_TRACK,
    "previous": Feature.PREVIOUS_TRACK,
    "stop": Feature.STOP,
}


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Player(entry)])


class Player(StationEntity, MediaPlayerEntity):
    key = "media"
    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_media_content_type = MediaType.MUSIC
    _attr_volume_step = 0.05

    def __init__(self, entry):
        super().__init__(entry)
        self._update_player()

    @callback
    def _handle_coordinator_update(self):
        self._update_player()
        super()._handle_coordinator_update()

    def _update_player(self):
        data = self.snapshot or {}
        volume = self.coordinator.data.get("volume") or {}
        meta = data.get("metadata") or {}
        features = Feature(0)
        if "level" in volume:
            features |= Feature.VOLUME_SET | Feature.VOLUME_MUTE
        for cmd in data.get("caps") or []:
            features |= TRANSPORT.get(cmd, Feature(0))
        self._attr_supported_features = features
        self._attr_volume_level = volume["level"] / 100 if "level" in volume else None
        self._attr_is_volume_muted = volume.get("muted")
        self._attr_app_name = data.get("app")
        self._attr_media_artist = meta.get("artist")
        self._attr_media_album_name = meta.get("album")
        self._attr_media_title = meta.get("title")
        self._attr_media_image_url = meta.get("art_url")
        duration = meta.get("duration_ms")
        self._attr_media_duration = duration / 1000 if duration is not None else None
        pos = data.get("position_ms")
        if pos is None:
            self._attr_media_position = self._attr_media_position_updated_at = None
        elif self._attr_media_position != pos / 1000 or self._attr_state != STATES.get(
            data.get("state")
        ):
            self._attr_media_position = pos / 1000
            self._attr_media_position_updated_at = dt_util.utcnow()
        self._attr_state = STATES.get(data.get("state"), MediaPlayerState.IDLE)

    async def async_set_volume_level(self, volume):
        await self.coordinator.command("volume.set", level=round(volume * 100))

    async def async_mute_volume(self, mute):
        await self.coordinator.command("volume.mute", muted=mute)

    async def async_media_play(self):
        await self.coordinator.command("media.command", cmd="play")

    async def async_media_pause(self):
        await self.coordinator.command("media.command", cmd="pause")

    async def async_media_stop(self):
        await self.coordinator.command("media.command", cmd="stop")

    async def async_media_next_track(self):
        await self.coordinator.command("media.command", cmd="next")

    async def async_media_previous_track(self):
        await self.coordinator.command("media.command", cmd="previous")
