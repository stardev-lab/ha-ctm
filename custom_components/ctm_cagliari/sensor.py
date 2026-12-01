"""Sensor platform for CTM Cagliari Bus."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DATA_COORDINATORS,
    DATA_SOURCE_REALTIME,
    DATA_SOURCE_STATIC_FALLBACK,
    DATA_SOURCE_STATIC_ONLY,
    DOMAIN,
)
from .coordinator import CtmStopCoordinator
from .entity import CtmStopEntity
from .models import Arrival, RouteInfo


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up CTM Cagliari Bus sensors for a configured stop."""
    coordinator: CtmStopCoordinator = hass.data[DOMAIN][DATA_COORDINATORS][entry.entry_id]

    entities: list[SensorEntity] = []
    if coordinator.data:
        for route in coordinator.data.routes.values():
            entities.append(CtmRouteSensor(coordinator, route))

    entities.append(CtmDataSourceSensor(coordinator))
    entities.append(CtmGtfsUpdatedSensor(coordinator))
    async_add_entities(entities)


class CtmRouteSensor(CtmStopEntity, SensorEntity):
    """Next arrival timestamp sensor for a specific bus route at a stop."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:bus"
    _attr_translation_key = "route_next_arrival"

    def __init__(self, coordinator: CtmStopCoordinator, route: RouteInfo) -> None:
        super().__init__(coordinator)
        self._route = route
        self._attr_unique_id = f"{coordinator.stop_id}_route_{route.route_id}"
        self._attr_translation_placeholders = {"route": route.short_name}

    def _route_arrivals(self) -> list[Arrival]:
        if not self.coordinator.data:
            return []
        return self.coordinator.data.arrivals_by_route.get(self._route.route_id, [])

    def _next_valid_arrival(self) -> Arrival | None:
        for arrival in self._route_arrivals():
            if arrival.is_valid_service:
                return arrival
        return None

    @property
    def native_value(self) -> datetime | None:
        next_arr = self._next_valid_arrival()
        return next_arr.expected_time if next_arr else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        reference = (data.fetched_at if data and data.fetched_at else datetime.now(UTC))
        stop = data.stop if data else None
        arrivals = self._route_arrivals()
        next_arr = self._next_valid_arrival()
        max_upcoming = self.coordinator.max_upcoming

        return {
            "minutes_to_arrival": next_arr.minutes_from(reference) if next_arr else None,
            "is_realtime": next_arr.is_realtime if next_arr else False,
            "delay_seconds": next_arr.delay_seconds if next_arr else None,
            "headsign": next_arr.headsign if next_arr else None,
            "route_id": self._route.route_id,
            "route_short_name": self._route.short_name,
            "route_long_name": self._route.long_name,
            "route_color": self._route.color,
            "stop_id": stop.stop_id if stop else self.coordinator.stop_id,
            "stop_code": stop.stop_code if stop else "",
            "stop_name": stop.stop_name if stop else "",
            "upcoming": [a.to_attribute_dict(reference) for a in arrivals[:max_upcoming]],
        }


class CtmDataSourceSensor(CtmStopEntity, SensorEntity):
    """Diagnostic sensor reporting whether arrivals come from realtime or static GTFS."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:bus-clock"
    _attr_translation_key = "data_source"
    _attr_options = [
        DATA_SOURCE_REALTIME,
        DATA_SOURCE_STATIC_FALLBACK,
        DATA_SOURCE_STATIC_ONLY,
    ]

    def __init__(self, coordinator: CtmStopCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.stop_id}_data_source"

    @property
    def native_value(self) -> str | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.data_source

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        return {
            "realtime_enabled": self.coordinator.enable_realtime,
            "rt_last_updated": (
                data.rt_last_updated.isoformat() if data and data.rt_last_updated else None
            ),
        }


class CtmGtfsUpdatedSensor(CtmStopEntity, SensorEntity):
    """Diagnostic sensor reporting the last static GTFS synchronization timestamp."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:database-clock"
    _attr_translation_key = "gtfs_last_updated"

    def __init__(self, coordinator: CtmStopCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.stop_id}_gtfs_last_updated"

    @property
    def native_value(self) -> datetime | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.gtfs_last_updated
