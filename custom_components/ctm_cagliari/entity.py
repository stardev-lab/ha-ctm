"""Base entity for CTM Cagliari Bus stops."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL_BUS_STOP
from .coordinator import CtmStopCoordinator


class CtmStopEntity(CoordinatorEntity[CtmStopCoordinator]):
    """Base entity linked to a single CTM bus stop device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CtmStopCoordinator) -> None:
        super().__init__(coordinator)
        stop = coordinator.data.stop if coordinator.data else None
        device_name = (
            stop.display_label if stop else coordinator.entry.title or coordinator.stop_id
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.stop_id)},
            name=device_name,
            manufacturer=MANUFACTURER,
            model=MODEL_BUS_STOP,
            entry_type=DeviceEntryType.SERVICE,
        )
