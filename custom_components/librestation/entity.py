"""All entities of one station share its identity and transport."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class StationEntity(CoordinatorEntity):
    _attr_has_entity_name = True
    key: str

    def __init__(self, entry):
        super().__init__(entry.runtime_data)
        self._attr_unique_id = f"{entry.unique_id}_{self.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name=entry.title,
            manufacturer="Librestation",
            model="Station 3 (Orion)",
        )

    @property
    def available(self):
        return super().available and self.coordinator.data.get(self.key) is not None

    @property
    def snapshot(self):
        return self.coordinator.data.get(self.key)
