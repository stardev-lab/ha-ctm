"""Diagnostics support for CTM Cagliari Bus."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DATA_COORDINATORS, DATA_GTFS_MANAGER, DOMAIN
from .coordinator import CtmStopCoordinator
from .gtfs import GtfsManager


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a CTM Cagliari Bus config entry."""
    domain_data = hass.data.get(DOMAIN, {})
    coordinator: CtmStopCoordinator | None = domain_data.get(DATA_COORDINATORS, {}).get(
        entry.entry_id
    )
    gtfs_manager: GtfsManager | None = domain_data.get(DATA_GTFS_MANAGER)

    data = coordinator.data if coordinator else None
    return {
        "entry": {
            "title": entry.title,
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "gtfs_cache": gtfs_manager.metadata if gtfs_manager else {},
        "schedule_summary": {
            "stop_id": data.stop.stop_id if data else None,
            "stop_code": data.stop.stop_code if data else None,
            "stop_name": data.stop.stop_name if data else None,
            "data_source": data.data_source if data else None,
            "routes_count": len(data.routes) if data else 0,
            "arrivals_per_route": (
                {rid: len(arrs) for rid, arrs in data.arrivals_by_route.items()}
                if data
                else {}
            ),
            "rt_last_updated": (
                data.rt_last_updated.isoformat() if data and data.rt_last_updated else None
            ),
            "fetched_at": data.fetched_at.isoformat() if data and data.fetched_at else None,
        },
    }
