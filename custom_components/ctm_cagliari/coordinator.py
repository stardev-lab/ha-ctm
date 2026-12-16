"""DataUpdateCoordinator for a single configured CTM Cagliari bus stop."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_ENABLE_REALTIME,
    CONF_MAX_UPCOMING,
    CONF_REALTIME_INTERVAL,
    CONF_SELECTED_ROUTES,
    CONF_STOP_CODE,
    CONF_STOP_ID,
    CONF_STOP_NAME,
    DATA_SOURCE_REALTIME,
    DATA_SOURCE_STATIC_FALLBACK,
    DATA_SOURCE_STATIC_ONLY,
    DEFAULT_MAX_UPCOMING,
    DEFAULT_UPDATE_INTERVAL_SECONDS,
    DOMAIN,
)
from .gtfs import GtfsError, GtfsManager
from .models import RouteInfo, StopInfo, StopScheduleData
from .realtime import RealtimeError, RealtimeManager, merge_schedule_with_realtime

_LOGGER = logging.getLogger(__name__)


class CtmStopCoordinator(DataUpdateCoordinator[StopScheduleData]):
    """Coordinates schedule and optional GTFS-RT updates for one CTM bus stop."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        gtfs_manager: GtfsManager,
        rt_manager: RealtimeManager,
    ) -> None:
        self.entry = entry
        self.gtfs_manager = gtfs_manager
        self.rt_manager = rt_manager
        self.stop_id: str = entry.data[CONF_STOP_ID]
        self._rt_unavailable_logged = False

        interval_secs = int(
            entry.options.get(
                CONF_REALTIME_INTERVAL,
                entry.data.get(CONF_REALTIME_INTERVAL, DEFAULT_UPDATE_INTERVAL_SECONDS),
            )
        )
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{self.stop_id}",
            config_entry=entry,
            update_interval=timedelta(seconds=interval_secs),
        )

    @property
    def enable_realtime(self) -> bool:
        return bool(
            self.entry.options.get(
                CONF_ENABLE_REALTIME,
                self.entry.data.get(CONF_ENABLE_REALTIME, True),
            )
        )

    @property
    def max_upcoming(self) -> int:
        return int(
            self.entry.options.get(
                CONF_MAX_UPCOMING,
                self.entry.data.get(CONF_MAX_UPCOMING, DEFAULT_MAX_UPCOMING),
            )
        )

    @property
    def selected_routes(self) -> list[str]:
        routes = self.entry.options.get(
            CONF_SELECTED_ROUTES,
            self.entry.data.get(CONF_SELECTED_ROUTES, []),
        )
        return list(routes) if routes else []

    @property
    def realtime_interval(self) -> int:
        return int(
            self.entry.options.get(
                CONF_REALTIME_INTERVAL,
                self.entry.data.get(CONF_REALTIME_INTERVAL, DEFAULT_UPDATE_INTERVAL_SECONDS),
            )
        )

    async def _async_update_data(self) -> StopScheduleData:
        now_utc = datetime.now(UTC)

        try:
            await self.gtfs_manager.async_ensure_fresh()
            stop = await self.gtfs_manager.async_get_stop(self.stop_id)
            if stop is None:
                stop = StopInfo(
                    stop_id=self.stop_id,
                    stop_code=self.entry.data.get(CONF_STOP_CODE, ""),
                    stop_name=self.entry.data.get(CONF_STOP_NAME, self.stop_id),
                )

            all_routes = await self.gtfs_manager.async_get_stop_routes(self.stop_id)
            selected = set(self.selected_routes)
            if selected:
                routes_list = [r for r in all_routes if r.route_id in selected]
            else:
                routes_list = all_routes

            routes_map: dict[str, RouteInfo] = {r.route_id: r for r in routes_list}
            route_filter = set(routes_map.keys()) if routes_map else None

            scheduled = await self.gtfs_manager.async_get_scheduled_arrivals(
                self.stop_id,
                now_utc,
                route_ids=route_filter,
            )
        except GtfsError as err:
            raise UpdateFailed(f"Error loading CTM GTFS data: {err}") from err

        rt_updates = None
        rt_ts: datetime | None = None
        if self.enable_realtime:
            try:
                rt_updates, rt_ts = await self.rt_manager.async_get_stop_updates(
                    self.stop_id,
                    max_age_seconds=max(15, self.realtime_interval - 5),
                )
                if not self.rt_manager.has_active_feed:
                    if not self._rt_unavailable_logged:
                        _LOGGER.warning(
                            "BusOne GTFS-RT feed is empty (0 active trips) for stop %s; "
                            "falling back to static GTFS",
                            self.stop_id,
                        )
                        self._rt_unavailable_logged = True
                    data_source = DATA_SOURCE_STATIC_FALLBACK
                else:
                    data_source = DATA_SOURCE_REALTIME
                    if self._rt_unavailable_logged:
                        _LOGGER.info(
                            "BusOne GTFS-RT connection restored for stop %s", self.stop_id
                        )
                        self._rt_unavailable_logged = False
            except RealtimeError as err:
                if not self._rt_unavailable_logged:
                    _LOGGER.warning(
                        "BusOne GTFS-RT unavailable for stop %s (%s); falling back to static GTFS",
                        self.stop_id,
                        err,
                    )
                    self._rt_unavailable_logged = True
                data_source = DATA_SOURCE_STATIC_FALLBACK
        else:
            self._rt_unavailable_logged = False
            data_source = DATA_SOURCE_STATIC_ONLY

        arrivals_by_route = merge_schedule_with_realtime(
            scheduled,
            rt_updates,
            now_utc,
        )

        # Ensure every configured route exists in the dict (even if empty today)
        for route_id in routes_map:
            arrivals_by_route.setdefault(route_id, [])

        # Build unified chronological departure board across all monitored routes
        departures_board = [
            arrival
            for route_arrivals in arrivals_by_route.values()
            for arrival in route_arrivals
        ]
        departures_board.sort(key=lambda a: (a.expected_time, a.scheduled_time))

        return StopScheduleData(
            stop=stop,
            routes=routes_map,
            arrivals_by_route=arrivals_by_route,
            departures_board=departures_board,
            data_source=data_source,
            gtfs_last_updated=self.gtfs_manager.last_updated,
            rt_last_updated=rt_ts,
            fetched_at=now_utc,
        )
