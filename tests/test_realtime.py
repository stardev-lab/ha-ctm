"""Unit tests for BusOne GTFS-RT parsing, merging and shared caching."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import aiohttp
import pytest

from tests.ha_stubs import install_ha_stubs

install_ha_stubs()

from custom_components.ctm_cagliari.const import (  # noqa: E402
    BUSONE_CLIENT_HEADER,
    BUSONE_USE_HEADER,
    STATUS_CANCELED,
    STATUS_SCHEDULED,
    STATUS_SKIPPED,
)
from custom_components.ctm_cagliari.models import ScheduledArrival  # noqa: E402
from custom_components.ctm_cagliari.realtime import (  # noqa: E402
    RealtimeError,
    RealtimeManager,
    merge_schedule_with_realtime,
    parse_trip_updates_json,
)


def _sched(
    route_id: str,
    sched_utc: datetime,
    *,
    stop_id: str = "AD2168",
    direction_id: int | None = 0,
    headsign: str = "Brotzu",
    trip_id: str = "T1",
) -> ScheduledArrival:
    return ScheduledArrival(
        stop_id=stop_id,
        route_id=route_id,
        route_short_name=route_id,
        route_long_name=f"Linea {route_id}",
        route_color="C20E1A",
        trip_id=trip_id,
        direction_id=direction_id,
        headsign=headsign,
        scheduled_time=sched_utc,
    )


def test_parse_trip_updates_snake_and_camel_case() -> None:
    ts = int(datetime(2026, 12, 1, 8, 10, tzinfo=UTC).timestamp())
    payload = {
        "header": {"gtfs_realtime_version": "2.0", "timestamp": ts},
        "entity": [
            {
                "id": "e1",
                "trip_update": {
                    "trip": {
                        "trip_id": "33502605821",
                        "route_id": "1",
                        "direction_id": 0,
                        "schedule_relationship": "SCHEDULED",
                    },
                    "stop_time_update": [
                        {
                            "stop_id": "AD2168",
                            "schedule_relationship": "NO_DATA",
                        },
                        {
                            "stop_id": "FE0224",
                            "arrival": {"delay": 180, "time": ts + 180},
                            "schedule_relationship": "SCHEDULED",
                        },
                    ],
                },
            },
            {
                "id": "e2",
                "tripUpdate": {
                    "trip": {
                        "tripId": "999",
                        "routeId": "10",
                        "directionId": 1,
                        "scheduleRelationship": "CANCELED",
                    },
                    "stopTimeUpdate": [
                        {
                            "stopId": "AD2168",
                            "departure": {"delay": 0, "time": ts + 300},
                            "scheduleRelationship": "SCHEDULED",
                        }
                    ],
                },
            },
        ],
    }

    feed_ts, by_stop = parse_trip_updates_json(payload)
    assert feed_ts == datetime.fromtimestamp(ts, tz=UTC)
    assert "AD2168" in by_stop
    assert "FE0224" in by_stop

    # AD2168 has 1 NO_DATA update and 1 CANCELED update
    ad_updates = by_stop["AD2168"]
    assert len(ad_updates) == 2
    assert ad_updates[0].has_stop_data is False
    assert ad_updates[1].status == STATUS_CANCELED
    assert ad_updates[1].route_id == "10"

    # FE0224 has 1 scheduled RT update with +180s delay
    fe_upd = by_stop["FE0224"][0]
    assert fe_upd.has_stop_data is True
    assert fe_upd.delay_seconds == 180
    assert fe_upd.arrival_time == datetime.fromtimestamp(ts + 180, tz=UTC)


def test_parse_trip_updates_invalid_payload() -> None:
    with pytest.raises(RealtimeError):
        parse_trip_updates_json({"header": {}})


def test_merge_delayed_late_bus_early_bus_and_canceled() -> None:
    now = datetime(2026, 12, 1, 8, 5, tzinfo=UTC)

    # 1. Late bus: scheduled at 08:00 (5 min ago), delayed by +600s -> expected at 08:10 (in future!)
    s_late = _sched("1", datetime(2026, 12, 1, 8, 0, tzinfo=UTC), trip_id="T_LATE")
    # 2. Early bus: scheduled at 08:06 (1 min in future), early by -180s -> expected at 08:03 (already passed!)
    s_early = _sched("1", datetime(2026, 12, 1, 8, 6, tzinfo=UTC), trip_id="T_EARLY")
    # 3. Canceled bus: scheduled at 08:15
    s_canc = _sched("1", datetime(2026, 12, 1, 8, 15, tzinfo=UTC), trip_id="T_CANC")
    # 4. Skipped stop on route 10: scheduled at 08:12
    s_skip = _sched(
        "10", datetime(2026, 12, 1, 8, 12, tzinfo=UTC), direction_id=1, trip_id="T_SKIP"
    )
    # 5. Normal static bus with no RT match: scheduled at 08:25
    s_static = _sched("1", datetime(2026, 12, 1, 8, 25, tzinfo=UTC), trip_id="T_STAT")

    payload = {
        "header": {"timestamp": int(now.timestamp())},
        "entity": [
            {
                "trip_update": {
                    "trip": {"trip_id": "RT1", "route_id": "1", "direction_id": 0},
                    "stop_time_update": [
                        {
                            "stop_id": "AD2168",
                            "arrival": {
                                "delay": 600,
                                "time": int((s_late.scheduled_time + timedelta(seconds=600)).timestamp()),
                            },
                            "schedule_relationship": "SCHEDULED",
                        }
                    ],
                }
            },
            {
                "trip_update": {
                    "trip": {"trip_id": "RT2", "route_id": "1", "direction_id": 0},
                    "stop_time_update": [
                        {
                            "stop_id": "AD2168",
                            "arrival": {
                                "delay": -180,
                                "time": int((s_early.scheduled_time - timedelta(seconds=180)).timestamp()),
                            },
                            "schedule_relationship": "SCHEDULED",
                        }
                    ],
                }
            },
            {
                "trip_update": {
                    "trip": {
                        "trip_id": "RT3",
                        "route_id": "1",
                        "direction_id": 0,
                        "schedule_relationship": "CANCELED",
                    },
                    "stop_time_update": [
                        {
                            "stop_id": "AD2168",
                            "arrival": {
                                "delay": 0,
                                "time": int(s_canc.scheduled_time.timestamp()),
                            },
                        }
                    ],
                }
            },
            {
                "trip_update": {
                    "trip": {"trip_id": "RT4", "route_id": "10", "direction_id": 1},
                    "stop_time_update": [
                        {
                            "stop_id": "AD2168",
                            "arrival": {
                                "delay": 0,
                                "time": int(s_skip.scheduled_time.timestamp()),
                            },
                            "schedule_relationship": "SKIPPED",
                        }
                    ],
                }
            },
        ],
    }

    _, by_stop = parse_trip_updates_json(payload)
    merged = merge_schedule_with_realtime(
        [s_late, s_early, s_canc, s_skip, s_static],
        by_stop["AD2168"],
        now,
    )

    r1 = merged["1"]
    # s_early was filtered out because expected_time (08:03) < now (08:05)!
    assert len(r1) == 3
    assert r1[0].expected_time == datetime(2026, 12, 1, 8, 10, tzinfo=UTC)
    assert r1[0].is_realtime is True
    assert r1[0].delay_seconds == 600
    assert r1[0].status == STATUS_SCHEDULED

    assert r1[1].status == STATUS_CANCELED
    assert r1[1].is_realtime is True

    assert r1[2].expected_time == datetime(2026, 12, 1, 8, 25, tzinfo=UTC)
    assert r1[2].is_realtime is False

    r10 = merged["10"]
    assert len(r10) == 1
    assert r10[0].status == STATUS_SKIPPED


class _FakeJsonResponse:
    def __init__(self, status: int, payload: dict | None = None):
        self.status = status
        self._payload = payload or {}

    async def json(self, content_type: object = None) -> dict:
        return self._payload

    async def __aenter__(self) -> _FakeJsonResponse:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


class _FakeRtSession:
    def __init__(self, items: list[_FakeJsonResponse | Exception]):
        self._items = list(items)
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get(self, url: str, headers: dict[str, str] | None = None, timeout: object = None):
        self.calls.append((url, dict(headers or {})))
        item = self._items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.mark.asyncio
async def test_realtime_manager_headers_caching_and_error() -> None:
    ts = int(datetime(2026, 12, 1, 8, 0, tzinfo=UTC).timestamp())
    payload = {
        "header": {"timestamp": ts},
        "entity": [
            {
                "trip_update": {
                    "trip": {"trip_id": "T1", "route_id": "1", "direction_id": 0},
                    "stop_time_update": [
                        {"stop_id": "AD2168", "arrival": {"delay": 60, "time": ts + 120}},
                        {"stop_id": "FE0224", "arrival": {"delay": 60, "time": ts + 300}},
                    ],
                }
            }
        ],
    }

    session = _FakeRtSession(
        [
            _FakeJsonResponse(200, payload),
            aiohttp.ClientError("timeout"),
        ]
    )
    mgr = RealtimeManager(session=session)  # type: ignore[arg-type]

    # First stop fetches from network and sends required BusOne headers
    upd1, feed_ts1 = await mgr.async_get_stop_updates("AD2168", max_age_seconds=60)
    assert len(upd1) == 1
    assert feed_ts1 == datetime.fromtimestamp(ts, tz=UTC)
    assert len(session.calls) == 1
    assert session.calls[0][1]["X-BusOne-Client"] == BUSONE_CLIENT_HEADER
    assert session.calls[0][1]["X-BusOne-Use"] == BUSONE_USE_HEADER

    # Second stop within max_age_seconds uses shared cache (no 2nd HTTP call!)
    upd2, _ = await mgr.async_get_stop_updates("FE0224", max_age_seconds=60)
    assert len(upd2) == 1
    assert len(session.calls) == 1

    # Force expiry -> next call hits network and raises RealtimeError
    mgr._last_fetch = datetime.now(UTC) - timedelta(seconds=120)
    with pytest.raises(RealtimeError):
        await mgr.async_get_stop_updates("AD2168", max_age_seconds=60)
