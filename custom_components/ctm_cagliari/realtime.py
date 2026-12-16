"""Shared BusOne GTFS-RT client and static/real-time arrival merger."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import aiohttp

from .const import (
    BUSONE_CLIENT_HEADER,
    BUSONE_RT_TRIP_UPDATES_URL,
    BUSONE_USE_HEADER,
    RT_HTTP_TIMEOUT_SECONDS,
    RT_MATCH_TOLERANCE_SECONDS,
    STATUS_CANCELED,
    STATUS_SCHEDULED,
    STATUS_SKIPPED,
    USER_AGENT,
)
from .models import Arrival, RealtimeStopUpdate, ScheduledArrival

_LOGGER = logging.getLogger(__name__)


class RealtimeError(Exception):
    """Raised when BusOne GTFS-RT cannot be fetched or parsed."""


def _get_field(obj: dict[str, Any], snake: str, camel: str) -> Any:
    if snake in obj:
        return obj[snake]
    return obj.get(camel)


def _parse_epoch(val: Any) -> datetime | None:
    if val is None:
        return None
    try:
        return datetime.fromtimestamp(int(val), tz=UTC)
    except (TypeError, ValueError, OSError):
        return None


def _parse_int(val: Any) -> int | None:
    if val is None:
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def parse_trip_updates_json(
    payload: dict[str, Any],
) -> tuple[datetime | None, dict[str, list[RealtimeStopUpdate]]]:
    """Parse BusOne GTFS-RT trip-updates.json into a stop_id-indexed dictionary."""
    if not isinstance(payload, dict):
        raise RealtimeError("GTFS-RT payload is not a JSON object")

    header = payload.get("header") or {}
    feed_ts = _parse_epoch(header.get("timestamp"))
    entities = payload.get("entity")
    if not isinstance(entities, list):
        raise RealtimeError("GTFS-RT payload missing 'entity' list")

    by_stop: dict[str, list[RealtimeStopUpdate]] = {}

    for ent in entities:
        if not isinstance(ent, dict):
            continue
        tu = _get_field(ent, "trip_update", "tripUpdate")
        if not isinstance(tu, dict):
            continue

        trip = tu.get("trip") or {}
        if not isinstance(trip, dict):
            continue

        trip_id = str(_get_field(trip, "trip_id", "tripId") or "").strip()
        route_id = str(_get_field(trip, "route_id", "routeId") or "").strip()
        if not route_id:
            continue

        direction_id = _parse_int(_get_field(trip, "direction_id", "directionId"))
        trip_rel = str(
            _get_field(trip, "schedule_relationship", "scheduleRelationship") or "SCHEDULED"
        ).upper()
        trip_delay = _parse_int(tu.get("delay"))

        stop_updates = _get_field(tu, "stop_time_update", "stopTimeUpdate") or []
        if not isinstance(stop_updates, list):
            continue

        for stu in stop_updates:
            if not isinstance(stu, dict):
                continue
            stop_id = str(_get_field(stu, "stop_id", "stopId") or "").strip()
            if not stop_id:
                continue

            stu_rel = str(
                _get_field(stu, "schedule_relationship", "scheduleRelationship") or "SCHEDULED"
            ).upper()

            if trip_rel == "CANCELED":
                status = STATUS_CANCELED
            elif stu_rel == "SKIPPED":
                status = STATUS_SKIPPED
            else:
                status = STATUS_SCHEDULED

            arrival_obj = stu.get("arrival") if isinstance(stu.get("arrival"), dict) else {}
            departure_obj = stu.get("departure") if isinstance(stu.get("departure"), dict) else {}

            arr_time = _parse_epoch(arrival_obj.get("time")) or _parse_epoch(
                departure_obj.get("time")
            )
            delay = _parse_int(arrival_obj.get("delay"))
            if delay is None:
                delay = _parse_int(departure_obj.get("delay"))

            has_stop_data = stu_rel != "NO_DATA" and (
                arr_time is not None or delay is not None or status != STATUS_SCHEDULED
            )

            update = RealtimeStopUpdate(
                stop_id=stop_id,
                route_id=route_id,
                direction_id=direction_id,
                trip_id=trip_id,
                arrival_time=arr_time,
                delay_seconds=delay,
                status=status,
                trip_delay_seconds=trip_delay,
                has_stop_data=has_stop_data,
            )
            by_stop.setdefault(stop_id, []).append(update)

    return feed_ts, by_stop


def merge_schedule_with_realtime(
    scheduled: list[ScheduledArrival],
    rt_updates: list[RealtimeStopUpdate] | None,
    now_utc: datetime,
    *,
    tolerance_seconds: int = RT_MATCH_TOLERANCE_SECONDS,
) -> dict[str, list[Arrival]]:
    """Overlay GTFS-RT stop updates onto static scheduled arrivals.

    Matches updates to static trips by (route_id, direction_id, scheduled_time = rt_time - delay)
    within `tolerance_seconds`, handles CANCELED/SKIPPED trips, and filters out past arrivals.
    """
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=UTC)

    # Track which scheduled index got matched to an RT update
    matched_rt_for_sched: dict[int, RealtimeStopUpdate] = {}
    used_sched_indices: set[int] = set()

    if rt_updates:
        # Prepare candidate RT updates with an estimated scheduled timestamp
        actionable_rt: list[tuple[RealtimeStopUpdate, datetime | None]] = []
        for rt in rt_updates:
            if not rt.has_stop_data:
                continue
            if rt.arrival_time is not None and rt.delay_seconds is not None:
                est_sched = rt.arrival_time - timedelta(seconds=rt.delay_seconds)
            elif rt.arrival_time is not None:
                est_sched = rt.arrival_time
            else:
                est_sched = None
            actionable_rt.append((rt, est_sched))

        # Match each RT update to the best unmatched ScheduledArrival
        for rt, est_sched in actionable_rt:
            best_idx: int | None = None
            best_diff: float = float("inf")

            for idx, sched in enumerate(scheduled):
                if idx in used_sched_indices:
                    continue
                if sched.route_id != rt.route_id:
                    continue
                if (
                    rt.direction_id is not None
                    and sched.direction_id is not None
                    and rt.direction_id != sched.direction_id
                ):
                    continue

                if est_sched is not None:
                    diff = abs((sched.scheduled_time - est_sched).total_seconds())
                    if diff <= tolerance_seconds and diff < best_diff:
                        best_diff = diff
                        best_idx = idx
                elif rt.status in (STATUS_CANCELED, STATUS_SKIPPED):
                    # Fallback for canceled/skipped without timestamp: match nearest upcoming
                    diff = abs((sched.scheduled_time - now_utc).total_seconds())
                    if diff <= 3600 and diff < best_diff:
                        best_diff = diff
                        best_idx = idx

            if best_idx is not None:
                used_sched_indices.add(best_idx)
                matched_rt_for_sched[best_idx] = rt

    arrivals_by_route: dict[str, list[Arrival]] = {}

    for idx, sched in enumerate(scheduled):
        rt = matched_rt_for_sched.get(idx)
        if rt is not None:
            if rt.arrival_time is not None:
                expected = rt.arrival_time
            elif rt.delay_seconds is not None:
                expected = sched.scheduled_time + timedelta(seconds=rt.delay_seconds)
            else:
                expected = sched.scheduled_time

            arrival = Arrival(
                stop_id=sched.stop_id,
                route_id=sched.route_id,
                route_short_name=sched.route_short_name,
                route_long_name=sched.route_long_name,
                route_color=sched.route_color,
                route_text_color=sched.route_text_color,
                headsign=sched.headsign,
                scheduled_time=sched.scheduled_time,
                expected_time=expected,
                is_realtime=True,
                delay_seconds=rt.delay_seconds,
                status=rt.status,
            )
        else:
            arrival = Arrival(
                stop_id=sched.stop_id,
                route_id=sched.route_id,
                route_short_name=sched.route_short_name,
                route_long_name=sched.route_long_name,
                route_color=sched.route_color,
                route_text_color=sched.route_text_color,
                headsign=sched.headsign,
                scheduled_time=sched.scheduled_time,
                expected_time=sched.scheduled_time,
                is_realtime=False,
                delay_seconds=None,
                status=STATUS_SCHEDULED,
            )

        # Keep valid arrivals whose expected time is still in the future,
        # and canceled/skipped arrivals whose scheduled time hasn't passed yet.
        if arrival.is_valid_service:
            if arrival.expected_time < now_utc:
                continue
        elif arrival.scheduled_time < now_utc:
            continue

        arrivals_by_route.setdefault(arrival.route_id, []).append(arrival)

    for route_arrivals in arrivals_by_route.values():
        route_arrivals.sort(key=lambda a: (a.expected_time, a.scheduled_time))

    return arrivals_by_route


class RealtimeManager:
    """Shared BusOne GTFS-RT fetcher with in-memory caching across all stops."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str = BUSONE_RT_TRIP_UPDATES_URL,
    ) -> None:
        self._session = session
        self._url = url
        self._lock = asyncio.Lock()
        self._last_fetch: datetime | None = None
        self._feed_timestamp: datetime | None = None
        self._by_stop: dict[str, list[RealtimeStopUpdate]] = {}

    @property
    def feed_timestamp(self) -> datetime | None:
        return self._feed_timestamp

    @property
    def last_fetch(self) -> datetime | None:
        return self._last_fetch

    @property
    def has_active_feed(self) -> bool:
        """Return True if the latest GTFS-RT snapshot contains at least one stop update."""
        return bool(self._by_stop)

    async def async_get_stop_updates(
        self,
        stop_id: str,
        *,
        max_age_seconds: int = 60,
    ) -> tuple[list[RealtimeStopUpdate], datetime | None]:
        """Return cached or freshly fetched GTFS-RT updates for `stop_id`."""
        now_utc = datetime.now(UTC)
        if (
            self._last_fetch is not None
            and (now_utc - self._last_fetch).total_seconds() < max_age_seconds
        ):
            return self._by_stop.get(stop_id, []), self._feed_timestamp

        async with self._lock:
            now_utc = datetime.now(UTC)
            if (
                self._last_fetch is not None
                and (now_utc - self._last_fetch).total_seconds() < max_age_seconds
            ):
                return self._by_stop.get(stop_id, []), self._feed_timestamp

            headers = {
                "User-Agent": USER_AGENT,
                "X-BusOne-Client": BUSONE_CLIENT_HEADER,
                "X-BusOne-Use": BUSONE_USE_HEADER,
                "Accept": "application/json",
            }
            timeout = aiohttp.ClientTimeout(total=RT_HTTP_TIMEOUT_SECONDS)
            try:
                async with self._session.get(
                    self._url, headers=headers, timeout=timeout
                ) as resp:
                    if resp.status != 200:
                        raise RealtimeError(f"HTTP {resp.status} from BusOne GTFS-RT")
                    payload = await resp.json(content_type=None)
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                raise RealtimeError(f"BusOne GTFS-RT request failed: {err}") from err

            feed_ts, by_stop = parse_trip_updates_json(payload)
            self._feed_timestamp = feed_ts
            self._by_stop = by_stop
            self._last_fetch = now_utc
            _LOGGER.debug(
                "Refreshed BusOne GTFS-RT: %d stops with updates (feed_ts=%s)",
                len(by_stop),
                feed_ts,
            )
            return self._by_stop.get(stop_id, []), self._feed_timestamp
