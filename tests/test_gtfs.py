"""Unit tests for static GTFS parsing, SQLite indexing and schedule queries."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import aiohttp
import pytest

from tests.ha_stubs import install_ha_stubs

install_ha_stubs()

from custom_components.ctm_cagliari.gtfs import (  # noqa: E402
    GtfsError,
    GtfsManager,
    build_sqlite_from_gtfs_zip,
    gtfs_service_time_to_utc,
    parse_gtfs_time_seconds,
    route_sort_key,
)


def make_gtfs_zip(files: dict[str, str]) -> bytes:
    """Build an in-memory GTFS ZIP archive from filename -> CSV content."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


SAMPLE_GTFS_FILES = {
    "stops.txt": (
        "stop_id,stop_code,stop_name,stop_lat,stop_lon\n"
        "AD2168,2168,Diaz (Cronta),39.2113,9.1176\n"
        "MA0001,0001,Matteotti (Stazione FS),39.2149,9.1095\n"
        "MA0021,0021,Matteotti (Fronte Municipio),39.2151,9.1102\n"
        "FE0224,0224,Fermi (Ospedale),39.2300,9.1300\n"
    ),
    "routes.txt": (
        "route_id,agency_id,route_short_name,route_long_name,route_color,route_text_color\n"
        "1,500,1,Linea 1,C20E1A,FFFFFF\n"
        "10,500,10,Linea 10,7B4889,FFFFFF\n"
        "1N,500,1N,1 - Servizio Notturno,002649,FFFFFF\n"
        "PQ,500,PQ,Poetto - Quartu,0099CC,FFFFFF\n"
        "30S,500,30S,Linea 30S supplementi,772E2C,FFFFFF\n"
    ),
    "calendar.txt": (
        "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
        "WEEKDAY,1,1,1,1,1,0,0,20261201,20261231\n"
        "SUNDAY,0,0,0,0,0,0,1,20261201,20261231\n"
        "SUMMER_ONLY,1,1,1,1,1,1,1,20260701,20260831\n"
    ),
    "calendar_dates.txt": (
        "service_id,date,exception_type\n"
        # Dec 8 (Tuesday, Immaculate Conception): remove WEEKDAY, add SUNDAY
        "WEEKDAY,20261208,2\n"
        "SUNDAY,20261208,1\n"
    ),
    "trips.txt": (
        "route_id,service_id,trip_id,trip_headsign,direction_id\n"
        "1,WEEKDAY,T_1_0800,Brotzu,0\n"
        "1,WEEKDAY,T_1_0815,Brotzu,0\n"
        "1,SUNDAY,T_1_SUN_0900,Brotzu Festivo,0\n"
        "10,WEEKDAY,T_10_0810,Sant'Avendrace,1\n"
        "1N,WEEKDAY,T_1N_NIGHT,Flavio Gioia Notturno,0\n"
        "PQ,SUMMER_ONLY,T_PQ_SUMMER,Poetto Mare,0\n"
    ),
    "stop_times.txt": (
        "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "T_1_0800,08:00:00,08:00:00,AD2168,1\n"
        "T_1_0815,08:15:00,08:15:00,AD2168,1\n"
        "T_1_SUN_0900,09:00:00,09:00:00,AD2168,1\n"
        "T_10_0810,08:10:00,08:10:00,AD2168,3\n"
        # Overnight trip started on Tuesday 2026-12-01, passing after midnight at 00:35 on Dec 2
        "T_1N_NIGHT,24:35:00,24:35:00,AD2168,5\n"
        # Summer-only route still serves AD2168 in stop_routes
        "T_PQ_SUMMER,10:00:00,10:00:00,AD2168,2\n"
    ),
}


class _FakeResponse:
    def __init__(self, status: int, body: bytes = b"", headers: dict[str, str] | None = None):
        self.status = status
        self._body = body
        self.headers = headers or {}

    async def read(self) -> bytes:
        return self._body

    async def __aenter__(self) -> _FakeResponse:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


class _FakeSession:
    def __init__(self, responses: list[_FakeResponse | Exception]):
        self._responses = list(responses)
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get(self, url: str, headers: dict[str, str] | None = None, timeout: object = None):
        self.calls.append((url, dict(headers or {})))
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_parse_gtfs_time_seconds() -> None:
    assert parse_gtfs_time_seconds("00:00:00") == 0
    assert parse_gtfs_time_seconds("08:15:30") == 8 * 3600 + 15 * 60 + 30
    assert parse_gtfs_time_seconds("24:35:00") == 24 * 3600 + 35 * 60
    assert parse_gtfs_time_seconds("25:05:10") == 25 * 3600 + 5 * 60 + 10
    assert parse_gtfs_time_seconds("") is None
    assert parse_gtfs_time_seconds("bad") is None
    assert parse_gtfs_time_seconds("12:60:00") is None
    assert parse_gtfs_time_seconds("-1:00:00") is None


def test_gtfs_service_time_to_utc_winter_summer_and_dst() -> None:
    # Winter CET (UTC+1): 08:00 local = 07:00 UTC
    dt_winter = gtfs_service_time_to_utc(date(2026, 12, 1), 8 * 3600)
    assert dt_winter == datetime(2026, 12, 1, 7, 0, tzinfo=UTC)

    # Summer CEST (UTC+2): 08:00 local = 06:00 UTC
    dt_summer = gtfs_service_time_to_utc(date(2026, 7, 15), 8 * 3600)
    assert dt_summer == datetime(2026, 7, 15, 6, 0, tzinfo=UTC)

    # Spring-forward DST day (2026-03-29 in Europe/Rome):
    # Noon is 12:00 CEST (10:00 UTC), noon - 12h = 22:00 UTC previous day,
    # so 08:00 GTFS time = 06:00 UTC (= 08:00 CEST).
    dt_spring = gtfs_service_time_to_utc(date(2026, 3, 29), 8 * 3600)
    assert dt_spring == datetime(2026, 3, 29, 6, 0, tzinfo=UTC)

    # Fall-back DST day (2026-10-25 in Europe/Rome):
    # Noon is 12:00 CET (11:00 UTC), noon - 12h = 23:00 UTC previous day,
    # so 08:00 GTFS time = 07:00 UTC (= 08:00 CET).
    dt_fall = gtfs_service_time_to_utc(date(2026, 10, 25), 8 * 3600)
    assert dt_fall == datetime(2026, 10, 25, 7, 0, tzinfo=UTC)


def test_route_sort_key_natural_order() -> None:
    routes = ["PQ", "30S", "10", "1", "8A", "1N", "8", "PF"]
    assert sorted(routes, key=route_sort_key) == ["1", "1N", "8", "8A", "10", "30S", "PF", "PQ"]


def test_build_sqlite_errors(tmp_path: Path) -> None:
    db_path = tmp_path / "gtfs.db"
    with pytest.raises(GtfsError, match="not a valid ZIP"):
        build_sqlite_from_gtfs_zip(b"not a zip", db_path)
    assert not db_path.exists()
    assert not db_path.with_suffix(".db.tmp").exists()

    incomplete_zip = make_gtfs_zip({"stops.txt": "stop_id,stop_code,stop_name\n"})
    with pytest.raises(GtfsError, match="missing required files"):
        build_sqlite_from_gtfs_zip(incomplete_zip, db_path)
    assert not db_path.exists()


@pytest.mark.asyncio
async def test_gtfs_manager_download_etag_304_and_fallback(tmp_path: Path) -> None:
    zip_bytes = make_gtfs_zip(SAMPLE_GTFS_FILES)
    session = _FakeSession(
        [
            _FakeResponse(
                200,
                zip_bytes,
                headers={"ETag": '"v1"', "Last-Modified": "Mon, 30 Nov 2026 23:00:00 GMT"},
            ),
            _FakeResponse(304),
            aiohttp.ClientError("network down"),
        ]
    )
    mgr = GtfsManager(
        storage_dir=tmp_path / "cache",
        session=session,  # type: ignore[arg-type]
        refresh_interval=timedelta(hours=24),
    )

    # 1. Initial download builds DB
    rebuilt = await mgr.async_ensure_fresh()
    assert rebuilt is True
    assert mgr.db_path.exists()
    assert mgr.last_updated is not None
    assert mgr.metadata["counts"]["stops"] == 4
    assert mgr.metadata["counts"]["routes"] == 5

    # 2. Second call within 24h does NOT hit network
    rebuilt2 = await mgr.async_ensure_fresh()
    assert rebuilt2 is False
    assert len(session.calls) == 1

    # 3. Expire cache manually -> sends ETag/Last-Modified, receives 304
    mgr._meta["last_checked_utc"] = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
    rebuilt3 = await mgr.async_ensure_fresh()
    assert rebuilt3 is False
    assert len(session.calls) == 2
    assert session.calls[1][1]["If-None-Match"] == '"v1"'
    assert session.calls[1][1]["If-Modified-Since"] == "Mon, 30 Nov 2026 23:00:00 GMT"

    # 4. Expire again and fail network -> keeps cached DB gracefully
    mgr._meta["last_checked_utc"] = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
    rebuilt4 = await mgr.async_ensure_fresh()
    assert rebuilt4 is False
    assert mgr.db_path.exists()


@pytest.mark.asyncio
async def test_gtfs_manager_initial_download_failure_raises(tmp_path: Path) -> None:
    session = _FakeSession([_FakeResponse(503)])
    mgr = GtfsManager(storage_dir=tmp_path / "empty", session=session)  # type: ignore[arg-type]
    with pytest.raises(GtfsError, match="HTTP 503"):
        await mgr.async_ensure_fresh()


def test_search_stops_and_routes(tmp_path: Path) -> None:
    db_path = tmp_path / "gtfs.db"
    build_sqlite_from_gtfs_zip(make_gtfs_zip(SAMPLE_GTFS_FILES), db_path)
    mgr = GtfsManager(storage_dir=tmp_path, session=None)  # type: ignore[arg-type]

    # Exact stop code prioritized first
    res = mgr.search_stops_sync("2168")
    assert len(res) == 1
    assert res[0].stop_id == "AD2168"
    assert res[0].display_label == "2168 — Diaz (Cronta)"

    # Name search case-insensitive
    res_mat = mgr.search_stops_sync("matteotti")
    assert [s.stop_id for s in res_mat] == ["MA0021", "MA0001"]

    # Empty query
    assert mgr.search_stops_sync("   ") == []

    # Routes serving AD2168 include seasonal PQ, naturally sorted
    routes = mgr.get_stop_routes_sync("AD2168")
    assert [r.short_name for r in routes] == ["1", "1N", "10", "PQ"]


def test_scheduled_arrivals_weekday_holiday_overnight_and_grace(tmp_path: Path) -> None:
    db_path = tmp_path / "gtfs.db"
    build_sqlite_from_gtfs_zip(make_gtfs_zip(SAMPLE_GTFS_FILES), db_path)
    mgr = GtfsManager(storage_dir=tmp_path, session=None)  # type: ignore[arg-type]

    # 1. Normal Tuesday 2026-12-01 at 07:55 CET (06:55 UTC)
    now_tue = datetime(2026, 12, 1, 6, 55, tzinfo=UTC)
    arrs = mgr.get_scheduled_arrivals_sync("AD2168", now_tue, lookahead_hours=2)
    assert [(a.route_id, a.scheduled_time.strftime("%H:%M")) for a in arrs] == [
        ("1", "07:00"),
        ("10", "07:10"),
        ("1", "07:15"),
    ]

    # 2. Past grace window: at 08:05 CET (07:05 UTC), 08:00 CET (07:00 UTC) is still returned
    #    so a late RT bus can match it!
    now_grace = datetime(2026, 12, 1, 7, 5, tzinfo=UTC)
    arrs_grace = mgr.get_scheduled_arrivals_sync(
        "AD2168", now_grace, route_ids={"1"}, lookahead_hours=1, past_grace_minutes=10
    )
    assert [a.scheduled_time.strftime("%H:%M") for a in arrs_grace] == ["07:00", "07:15"]

    # 3. Overnight trip (24:35:00 on service date 2026-12-01 = 00:35 CET on 2026-12-02 = 23:35 UTC Dec 1)
    now_midnight = datetime(2026, 12, 1, 23, 20, tzinfo=UTC)  # 00:20 CET Dec 2
    arrs_night = mgr.get_scheduled_arrivals_sync(
        "AD2168", now_midnight, route_ids={"1N"}, lookahead_hours=2
    )
    assert len(arrs_night) == 1
    assert arrs_night[0].trip_id == "T_1N_NIGHT"
    assert arrs_night[0].scheduled_time == datetime(2026, 12, 1, 23, 35, tzinfo=UTC)

    # 4. Holiday exception on Tuesday 2026-12-08 (calendar_dates removes WEEKDAY, adds SUNDAY)
    now_holiday = datetime(2026, 12, 8, 6, 50, tzinfo=UTC)  # 07:50 CET
    arrs_hol = mgr.get_scheduled_arrivals_sync("AD2168", now_holiday, lookahead_hours=3)
    assert len(arrs_hol) == 1
    assert arrs_hol[0].trip_id == "T_1_SUN_0900"
    assert arrs_hol[0].headsign == "Brotzu Festivo"


def test_overlapping_service_ids_are_deduplicated_and_rt_does_not_double(tmp_path: Path) -> None:
    """Regression test: overlapping active service_ids must not produce LIVE + PROGR duplicates."""
    from custom_components.ctm_cagliari.realtime import (
        merge_schedule_with_realtime,
        parse_trip_updates_json,
    )

    overlapping_gtfs = {
        "stops.txt": "stop_id,stop_code,stop_name,stop_lat,stop_lon\nAQ0313,0313,Aquilone,39.20,9.14\n",
        "routes.txt": "route_id,agency_id,route_short_name,route_long_name,route_color,route_text_color\n3,500,3,Linea 3,808000,FFFFFF\n",
        "calendar.txt": (
            "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
            "SVC_OLD,1,1,1,1,1,1,0,20261201,20261231\n"
            "SVC_NEW,1,1,1,1,1,1,0,20261201,20261231\n"
        ),
        "trips.txt": (
            "route_id,service_id,trip_id,trip_headsign,direction_id\n"
            "3,SVC_OLD,T_OLD_1,Abruzzi,0\n"
            "3,SVC_NEW,T_NEW_1,Abruzzi,0\n"
            "3,SVC_OLD,T_OLD_2,Abruzzi,0\n"
            "3,SVC_NEW,T_NEW_2,Abruzzi,0\n"
        ),
        "stop_times.txt": (
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
            "T_OLD_1,18:56:00,18:56:00,AQ0313,1\n"
            "T_NEW_1,18:56:00,18:56:00,AQ0313,1\n"
            "T_OLD_2,19:06:00,19:06:00,AQ0313,1\n"
            "T_NEW_2,19:06:00,19:06:00,AQ0313,1\n"
        ),
    }

    build_sqlite_from_gtfs_zip(make_gtfs_zip(overlapping_gtfs), tmp_path / "gtfs.db")
    mgr = GtfsManager(storage_dir=tmp_path, session=None)  # type: ignore[arg-type]

    # 18:55 CET = 17:55 UTC
    now = datetime(2026, 12, 3, 17, 55, tzinfo=UTC)
    sched = mgr.get_scheduled_arrivals_sync("AQ0313", now, lookahead_hours=2)
    assert len(sched) == 2
    assert [a.scheduled_time.strftime("%H:%M") for a in sched] == ["17:56", "18:06"]

    # Apply BusOne RT: 18:56 delayed by +6 min (-> 19:02), 19:06 on time
    t1 = int(datetime(2026, 12, 3, 18, 2, tzinfo=UTC).timestamp())
    t2 = int(datetime(2026, 12, 3, 18, 6, tzinfo=UTC).timestamp())
    _, by_stop = parse_trip_updates_json(
        {
            "header": {"timestamp": int(now.timestamp())},
            "entity": [
                {
                    "trip_update": {
                        "trip": {"trip_id": "RT1", "route_id": "3", "direction_id": 0},
                        "stop_time_update": [
                            {"stop_id": "AQ0313", "arrival": {"delay": 360, "time": t1}}
                        ],
                    }
                },
                {
                    "trip_update": {
                        "trip": {"trip_id": "RT2", "route_id": "3", "direction_id": 0},
                        "stop_time_update": [
                            {"stop_id": "AQ0313", "arrival": {"delay": 0, "time": t2}}
                        ],
                    }
                },
            ],
        }
    )

    merged = merge_schedule_with_realtime(sched, by_stop["AQ0313"], now)
    r3 = merged["3"]
    assert len(r3) == 2
    assert r3[0].is_realtime is True
    assert r3[0].expected_time == datetime(2026, 12, 3, 18, 2, tzinfo=UTC)
    assert r3[1].is_realtime is True
    assert r3[1].expected_time == datetime(2026, 12, 3, 18, 6, tzinfo=UTC)
    assert r3[0].expected_time != r3[1].expected_time

