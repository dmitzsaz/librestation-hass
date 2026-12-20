"""Speaker do-not-disturb override."""

from homeassistant.components.switch import SwitchEntity

from .entity import StationEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([DoNotDisturb(entry)])


class DoNotDisturb(StationEntity, SwitchEntity):
    key = "dnd"
    _attr_translation_key = "dnd"
    _attr_icon = "mdi:minus-circle"

    @property
    def is_on(self):
        return (self.snapshot or {}).get("on")

    async def async_turn_on(self, **kwargs):
        await self.coordinator.command("dnd.set", on=True)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.command("dnd.set", on=False)
