"""Sensor platform for CTM Cagliari Bus."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DATA_SOURCE_REALTIME,
    DATA_SOURCE_STATIC_FALLBACK,
    DATA_SOURCE_STATIC_ONLY,
    DEFAULT_BOARD_MAX_DEPARTURES,
)
from .coordinator import CtmStopCoordinator
from .entity import CtmStopEntity
from .models import Arrival, RouteInfo

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up CTM Cagliari Bus sensors for a configured stop."""
    coordinator: CtmStopCoordinator = entry.runtime_data

    entities: list[SensorEntity] = [
        CtmStopBoardSensor(coordinator),
    ]

    if coordinator.data:
        for route in coordinator.data.routes.values():
            entities.extend(
                [
                    # Enabled by default: next (#1) & following (#2) arrival timestamps
                    CtmRouteSensor(coordinator, route),
                    CtmRouteFollowingSensor(coordinator, route),
                    # Disabled by default: detailed states for automations / custom tiles
                    CtmRouteScheduledSensor(coordinator, route, occurrence=0),
                    CtmRouteHeadsignSensor(coordinator, route, occurrence=0),
                    CtmRouteDelaySensor(coordinator, route),
                    CtmRouteScheduledSensor(coordinator, route, occurrence=1),
                    CtmRouteHeadsignSensor(coordinator, route, occurrence=1),
                ]
            )

    entities.append(CtmDataSourceSensor(coordinator))
    entities.append(CtmGtfsUpdatedSensor(coordinator))
    async_add_entities(entities)


class _CtmRouteBaseSensor(CtmStopEntity, SensorEntity):
    """Shared helper mixin for per-route sensors at a stop."""

    def __init__(self, coordinator: CtmStopCoordinator, route: RouteInfo) -> None:
        super().__init__(coordinator)
        self._route = route
        self._attr_translation_placeholders = {"route": route.short_name}

    def _route_arrivals(self) -> list[Arrival]:
        if not self.coordinator.data:
            return []
        return self.coordinator.data.arrivals_by_route.get(self._route.route_id, [])

    def _valid_arrivals(self) -> list[Arrival]:
        return [a for a in self._route_arrivals() if a.is_valid_service]

    def _nth_valid_arrival(self, index: int) -> Arrival | None:
        valid = self._valid_arrivals()
        return valid[index] if index < len(valid) else None

    def _reference_time(self) -> datetime:
        data = self.coordinator.data
        return data.fetched_at if data and data.fetched_at else datetime.now(UTC)


class CtmStopBoardSensor(CtmStopEntity, SensorEntity):
    """Aggregated chronological next-departure sensor for the entire bus stop."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:bus-multiple"
    _attr_translation_key = "stop_next_departure"
    _unrecorded_attributes = frozenset({"departures", "minutes_to_arrival"})

    def __init__(self, coordinator: CtmStopCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.stop_id}_next_departure"

    def _board(self) -> list[Arrival]:
        if not self.coordinator.data:
            return []
        return self.coordinator.data.departures_board

    def _next_valid(self) -> Arrival | None:
        for arrival in self._board():
            if arrival.is_valid_service:
                return arrival
        return None

    @property
    def native_value(self) -> datetime | None:
        nxt = self._next_valid()
        return nxt.expected_time if nxt else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        reference = data.fetched_at if data and data.fetched_at else datetime.now(UTC)
        stop = data.stop if data else None
        nxt = self._next_valid()
        max_rows = max(DEFAULT_BOARD_MAX_DEPARTURES, self.coordinator.max_upcoming * 3)
        board = self._board()[:max_rows]

        return {
            "route_id": nxt.route_id if nxt else None,
            "route_short_name": nxt.route_short_name if nxt else None,
            "route_color": nxt.route_color if nxt else None,
            "route_text_color": nxt.route_text_color if nxt else None,
            "headsign": nxt.headsign if nxt else None,
            "scheduled_time": nxt.scheduled_time.isoformat() if nxt else None,
            "minutes_to_arrival": nxt.minutes_from(reference) if nxt else None,
            "is_realtime": nxt.is_realtime if nxt else False,
            "delay_seconds": nxt.delay_seconds if nxt else None,
            "delay_minutes": nxt.delay_minutes if nxt else None,
            "stop_id": stop.stop_id if stop else self.coordinator.stop_id,
            "stop_code": stop.stop_code if stop else "",
            "stop_name": stop.stop_name if stop else "",
            "data_source": data.data_source if data else DATA_SOURCE_STATIC_ONLY,
            "departures": [a.to_board_dict(reference) for a in board],
        }


class CtmRouteSensor(_CtmRouteBaseSensor):
    """Next arrival (#1) timestamp sensor for a specific bus route at a stop."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:bus"
    _attr_translation_key = "route_next_arrival"
    _unrecorded_attributes = frozenset({"upcoming", "minutes_to_arrival"})

    def __init__(self, coordinator: CtmStopCoordinator, route: RouteInfo) -> None:
        super().__init__(coordinator, route)
        self._attr_unique_id = f"{coordinator.stop_id}_route_{route.route_id}"

    @property
    def native_value(self) -> datetime | None:
        next_arr = self._nth_valid_arrival(0)
        return next_arr.expected_time if next_arr else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        reference = self._reference_time()
        stop = data.stop if data else None
        arrivals = self._route_arrivals()
        first = self._nth_valid_arrival(0)
        second = self._nth_valid_arrival(1)
        max_upcoming = self.coordinator.max_upcoming

        return {
            "scheduled_time": first.scheduled_time.isoformat() if first else None,
            "minutes_to_arrival": first.minutes_from(reference) if first else None,
            "is_realtime": first.is_realtime if first else False,
            "delay_seconds": first.delay_seconds if first else None,
            "delay_minutes": first.delay_minutes if first else None,
            "headsign": first.headsign if first else None,
            "next_time": second.expected_time.isoformat() if second else None,
            "next_scheduled_time": second.scheduled_time.isoformat() if second else None,
            "next_headsign": second.headsign if second else None,
            "next_is_realtime": second.is_realtime if second else False,
            "next_delay_minutes": second.delay_minutes if second else None,
            "route_id": self._route.route_id,
            "route_short_name": self._route.short_name,
            "route_long_name": self._route.long_name,
            "route_color": self._route.color,
            "route_text_color": self._route.text_color,
            "stop_id": stop.stop_id if stop else self.coordinator.stop_id,
            "stop_code": stop.stop_code if stop else "",
            "stop_name": stop.stop_name if stop else "",
            "upcoming": [a.to_attribute_dict(reference) for a in arrivals[:max_upcoming]],
        }


class CtmRouteFollowingSensor(_CtmRouteBaseSensor):
    """Following arrival (#2) timestamp sensor for a specific bus route at a stop."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:bus-clock"
    _attr_translation_key = "route_following_arrival"
    _unrecorded_attributes = frozenset({"minutes_to_arrival"})

    def __init__(self, coordinator: CtmStopCoordinator, route: RouteInfo) -> None:
        super().__init__(coordinator, route)
        self._attr_unique_id = f"{coordinator.stop_id}_route_{route.route_id}_following"

    @property
    def native_value(self) -> datetime | None:
        second = self._nth_valid_arrival(1)
        return second.expected_time if second else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        reference = self._reference_time()
        second = self._nth_valid_arrival(1)
        return {
            "scheduled_time": second.scheduled_time.isoformat() if second else None,
            "minutes_to_arrival": second.minutes_from(reference) if second else None,
            "is_realtime": second.is_realtime if second else False,
            "delay_seconds": second.delay_seconds if second else None,
            "delay_minutes": second.delay_minutes if second else None,
            "headsign": second.headsign if second else None,
            "route_id": self._route.route_id,
            "route_short_name": self._route.short_name,
        }


class CtmRouteScheduledSensor(_CtmRouteBaseSensor):
    """Scheduled GTFS timestamp sensor for arrival #1 or #2 (disabled by default)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:calendar-clock"
    _attr_entity_registry_enabled_default = False

    def __init__(
        self,
        coordinator: CtmStopCoordinator,
        route: RouteInfo,
        *,
        occurrence: int = 0,
    ) -> None:
        super().__init__(coordinator, route)
        self._occurrence = occurrence
        if occurrence == 0:
            self._attr_unique_id = f"{coordinator.stop_id}_route_{route.route_id}_scheduled"
            self._attr_translation_key = "route_scheduled_arrival"
        else:
            self._attr_unique_id = (
                f"{coordinator.stop_id}_route_{route.route_id}_following_scheduled"
            )
            self._attr_translation_key = "route_following_scheduled"

    @property
    def native_value(self) -> datetime | None:
        arr = self._nth_valid_arrival(self._occurrence)
        return arr.scheduled_time if arr else None


class CtmRouteHeadsignSensor(_CtmRouteBaseSensor):
    """Destination / headsign text sensor for arrival #1 or #2 (disabled by default)."""

    _attr_icon = "mdi:sign-direction"
    _attr_entity_registry_enabled_default = False

    def __init__(
        self,
        coordinator: CtmStopCoordinator,
        route: RouteInfo,
        *,
        occurrence: int = 0,
    ) -> None:
        super().__init__(coordinator, route)
        self._occurrence = occurrence
        if occurrence == 0:
            self._attr_unique_id = f"{coordinator.stop_id}_route_{route.route_id}_headsign"
            self._attr_translation_key = "route_headsign"
        else:
            self._attr_unique_id = (
                f"{coordinator.stop_id}_route_{route.route_id}_following_headsign"
            )
            self._attr_translation_key = "route_following_headsign"

    @property
    def native_value(self) -> str | None:
        arr = self._nth_valid_arrival(self._occurrence)
        return arr.headsign if arr and arr.headsign else None


class CtmRouteDelaySensor(_CtmRouteBaseSensor):
    """Real-time delay/earliness in minutes for arrival #1 (disabled by default)."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_icon = "mdi:clock-alert-outline"
    _attr_translation_key = "route_delay"
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: CtmStopCoordinator, route: RouteInfo) -> None:
        super().__init__(coordinator, route)
        self._attr_unique_id = f"{coordinator.stop_id}_route_{route.route_id}_delay"

    @property
    def native_value(self) -> int | None:
        first = self._nth_valid_arrival(0)
        if not first or not first.is_realtime:
            return None
        return first.delay_minutes

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        first = self._nth_valid_arrival(0)
        return {
            "delay_seconds": first.delay_seconds if first and first.is_realtime else None,
            "is_realtime": first.is_realtime if first else False,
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
