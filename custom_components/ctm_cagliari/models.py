"""Typed data models for the CTM Cagliari Bus integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .const import STATUS_SCHEDULED


@dataclass(frozen=True)
class StopInfo:
    """Metadata for a CTM bus stop."""

    stop_id: str
    stop_code: str
    stop_name: str
    lat: float | None = None
    lon: float | None = None

    @property
    def display_label(self) -> str:
        """Human-readable label for UI dropdowns and device names."""
        if self.stop_code:
            return f"{self.stop_code} — {self.stop_name}"
        return f"{self.stop_name} ({self.stop_id})"


@dataclass(frozen=True)
class RouteInfo:
    """Metadata for a CTM bus route."""

    route_id: str
    short_name: str
    long_name: str = ""
    color: str | None = None
    text_color: str | None = None

    @property
    def display_label(self) -> str:
        """Human-readable label for route selection."""
        if self.long_name and self.long_name.lower() != f"linea {self.short_name}".lower():
            return f"{self.short_name} — {self.long_name}"
        return f"Linea {self.short_name}"


@dataclass(frozen=True)
class ScheduledArrival:
    """A single scheduled stop_time occurrence from static GTFS."""

    stop_id: str
    route_id: str
    route_short_name: str
    route_long_name: str
    route_color: str | None
    trip_id: str
    direction_id: int | None
    headsign: str
    scheduled_time: datetime  # UTC
    route_text_color: str | None = None


@dataclass(frozen=True)
class Arrival:
    """A resolved arrival (static or enriched with GTFS-RT)."""

    stop_id: str
    route_id: str
    route_short_name: str
    route_long_name: str
    route_color: str | None
    headsign: str
    scheduled_time: datetime  # UTC
    expected_time: datetime  # UTC (== scheduled_time if static)
    is_realtime: bool = False
    delay_seconds: int | None = None
    status: str = STATUS_SCHEDULED
    route_text_color: str | None = None

    @property
    def is_valid_service(self) -> bool:
        """Return True if the arrival is not canceled or skipped."""
        return self.status == STATUS_SCHEDULED

    @property
    def delay_minutes(self) -> int | None:
        """Rounded delay in minutes (positive=late, negative=early, None=static)."""
        if self.delay_seconds is None:
            return None
        return round(self.delay_seconds / 60)

    def minutes_from(self, reference: datetime) -> int:
        """Whole minutes remaining from reference UTC datetime (clamped at 0)."""
        delta = (self.expected_time - reference).total_seconds()
        return max(0, int(delta // 60))

    def to_attribute_dict(self, reference: datetime) -> dict[str, Any]:
        """Serialize arrival for Home Assistant sensor attributes."""
        return {
            "time": self.expected_time.isoformat(),
            "scheduled_time": self.scheduled_time.isoformat(),
            "minutes": self.minutes_from(reference),
            "headsign": self.headsign,
            "is_realtime": self.is_realtime,
            "delay_seconds": self.delay_seconds,
            "delay_minutes": self.delay_minutes,
            "status": self.status,
        }

    def to_board_dict(self, reference: datetime) -> dict[str, Any]:
        """Serialize arrival for the stop-level chronological departure board."""
        return {
            "route_id": self.route_id,
            "route_short_name": self.route_short_name,
            "route_color": self.route_color,
            "route_text_color": self.route_text_color,
            "stop_id": self.stop_id,
            **self.to_attribute_dict(reference),
        }


@dataclass(frozen=True)
class RealtimeStopUpdate:
    """A single stop_time_update parsed from BusOne GTFS-RT JSON."""

    stop_id: str
    route_id: str
    direction_id: int | None
    trip_id: str
    arrival_time: datetime | None  # UTC
    delay_seconds: int | None
    status: str = STATUS_SCHEDULED
    trip_delay_seconds: int | None = None
    has_stop_data: bool = True


@dataclass
class StopScheduleData:
    """Coordinator payload for a configured bus stop."""

    stop: StopInfo
    routes: dict[str, RouteInfo]
    arrivals_by_route: dict[str, list[Arrival]] = field(default_factory=dict)
    departures_board: list[Arrival] = field(default_factory=list)
    data_source: str = "static_only"
    gtfs_last_updated: datetime | None = None
    rt_last_updated: datetime | None = None
    fetched_at: datetime | None = None
