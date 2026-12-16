"""Unit tests for coordinator, sensors, diagnostics and entry lifecycle."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.ha_stubs import install_ha_stubs

install_ha_stubs()

from homeassistant.config_entries import ConfigEntry  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.ctm_cagliari import (  # noqa: E402
    async_setup_entry,
    async_unload_entry,
)
from custom_components.ctm_cagliari.const import (  # noqa: E402
    CONF_ENABLE_REALTIME,
    CONF_MAX_UPCOMING,
    CONF_SELECTED_ROUTES,
    CONF_STOP_CODE,
    CONF_STOP_ID,
    CONF_STOP_NAME,
    DATA_COORDINATORS,
    DATA_GTFS_MANAGER,
    DATA_RT_MANAGER,
    DATA_SOURCE_REALTIME,
    DATA_SOURCE_STATIC_FALLBACK,
    DATA_SOURCE_STATIC_ONLY,
    DOMAIN,
    STATUS_CANCELED,
    STATUS_SCHEDULED,
)
from custom_components.ctm_cagliari.coordinator import CtmStopCoordinator  # noqa: E402
from custom_components.ctm_cagliari.diagnostics import (  # noqa: E402
    async_get_config_entry_diagnostics,
)
from custom_components.ctm_cagliari.gtfs import GtfsManager, build_sqlite_from_gtfs_zip  # noqa: E402
from custom_components.ctm_cagliari.models import (  # noqa: E402
    Arrival,
    RouteInfo,
    StopInfo,
    StopScheduleData,
)
from custom_components.ctm_cagliari.realtime import RealtimeError, RealtimeManager  # noqa: E402
from custom_components.ctm_cagliari.sensor import (  # noqa: E402
    PARALLEL_UPDATES,
    CtmDataSourceSensor,
    CtmGtfsUpdatedSensor,
    CtmRouteDelaySensor,
    CtmRouteFollowingSensor,
    CtmRouteHeadsignSensor,
    CtmRouteScheduledSensor,
    CtmRouteSensor,
    CtmStopBoardSensor,
)
from custom_components.ctm_cagliari.sensor import (  # noqa: E402
    async_setup_entry as sensor_async_setup_entry,
)
from tests.test_gtfs import SAMPLE_GTFS_FILES, make_gtfs_zip  # noqa: E402


class _StubGtfsManager(GtfsManager):
    """GtfsManager backed by prebuilt local SQLite with no network calls."""

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(storage_dir=tmp_path, session=None)  # type: ignore[arg-type]
        build_sqlite_from_gtfs_zip(make_gtfs_zip(SAMPLE_GTFS_FILES), self.db_path)
        self._save_meta(
            {
                "last_updated_utc": datetime(2026, 12, 1, 5, 0, tzinfo=UTC).isoformat(),
                "last_checked_utc": datetime.now(UTC).isoformat(),
                "counts": {"stops": 4, "routes": 5},
            }
        )

    async def async_ensure_fresh(self, *, force: bool = False) -> bool:
        return False


class _StubRtManager(RealtimeManager):
    def __init__(self, *, fail: bool = False, empty: bool = False) -> None:
        super().__init__(session=None)  # type: ignore[arg-type]
        self._fail = fail
        self._empty = empty
        self.calls = 0

    @property
    def has_active_feed(self) -> bool:
        return not self._empty

    async def async_get_stop_updates(self, stop_id: str, *, max_age_seconds: int = 60):
        self.calls += 1
        if self._fail:
            raise RealtimeError("BusOne offline")
        return [], datetime(2026, 12, 1, 7, 59, tzinfo=UTC)


@pytest.mark.asyncio
async def test_coordinator_modes_realtime_fallback_and_static_only(tmp_path: Path) -> None:
    hass = HomeAssistant(tmp_path)
    gtfs_mgr = _StubGtfsManager(tmp_path / "gtfs")

    # 1. Real-time enabled & succeeding
    entry_rt = ConfigEntry(
        entry_id="e_rt",
        title="2168 — Diaz (Cronta)",
        data={
            CONF_STOP_ID: "AD2168",
            CONF_STOP_CODE: "2168",
            CONF_STOP_NAME: "Diaz (Cronta)",
            CONF_SELECTED_ROUTES: ["1", "PQ"],
            CONF_ENABLE_REALTIME: True,
        },
    )
    rt_ok = _StubRtManager(fail=False)
    coord_rt = CtmStopCoordinator(hass, entry_rt, gtfs_mgr, rt_ok)
    await coord_rt.async_refresh()
    assert coord_rt.data.data_source == DATA_SOURCE_REALTIME
    assert set(coord_rt.data.routes.keys()) == {"1", "PQ"}
    assert "PQ" in coord_rt.data.arrivals_by_route  # seasonal route kept even when empty
    assert rt_ok.calls == 1

    # 2. Real-time enabled & failing -> falls back cleanly to static_fallback
    rt_fail = _StubRtManager(fail=True)
    coord_fb = CtmStopCoordinator(hass, entry_rt, gtfs_mgr, rt_fail)
    await coord_fb.async_refresh()
    assert coord_fb.data.data_source == DATA_SOURCE_STATIC_FALLBACK
    assert rt_fail.calls == 1

    # 3. Real-time disabled -> static_only, never calls RT
    entry_static = ConfigEntry(
        entry_id="e_static",
        title="2168 — Diaz (Cronta)",
        data={
            CONF_STOP_ID: "AD2168",
            CONF_STOP_CODE: "2168",
            CONF_STOP_NAME: "Diaz (Cronta)",
            CONF_ENABLE_REALTIME: False,
        },
    )
    rt_unused = _StubRtManager(fail=True)
    coord_static = CtmStopCoordinator(hass, entry_static, gtfs_mgr, rt_unused)
    await coord_static.async_refresh()
    assert coord_static.data.data_source == DATA_SOURCE_STATIC_ONLY
    assert rt_unused.calls == 0


def test_route_sensor_skips_canceled_and_handles_empty_route(tmp_path: Path) -> None:
    hass = HomeAssistant(tmp_path)
    gtfs_mgr = _StubGtfsManager(tmp_path / "gtfs")
    rt_mgr = _StubRtManager()
    entry = ConfigEntry(
        entry_id="e1",
        data={
            CONF_STOP_ID: "AD2168",
            CONF_STOP_CODE: "2168",
            CONF_STOP_NAME: "Diaz (Cronta)",
            CONF_MAX_UPCOMING: 2,
        },
    )
    coord = CtmStopCoordinator(hass, entry, gtfs_mgr, rt_mgr)
    now = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    r1 = RouteInfo(route_id="1", short_name="1", long_name="Linea 1", color="C20E1A")
    rpq = RouteInfo(route_id="PQ", short_name="PQ", long_name="Poetto - Quartu", color="0099CC")
    stop = StopInfo(stop_id="AD2168", stop_code="2168", stop_name="Diaz (Cronta)")

    arr_canceled = Arrival(
        stop_id="AD2168",
        route_id="1",
        route_short_name="1",
        route_long_name="Linea 1",
        route_color="C20E1A",
        headsign="Brotzu",
        scheduled_time=now + timedelta(minutes=3),
        expected_time=now + timedelta(minutes=3),
        is_realtime=True,
        delay_seconds=0,
        status=STATUS_CANCELED,
    )
    arr_valid = Arrival(
        stop_id="AD2168",
        route_id="1",
        route_short_name="1",
        route_long_name="Linea 1",
        route_color="C20E1A",
        headsign="Brotzu",
        scheduled_time=now + timedelta(minutes=10),
        expected_time=now + timedelta(minutes=12),
        is_realtime=True,
        delay_seconds=120,
        status=STATUS_SCHEDULED,
    )
    arr_third = Arrival(
        stop_id="AD2168",
        route_id="1",
        route_short_name="1",
        route_long_name="Linea 1",
        route_color="C20E1A",
        headsign="Brotzu",
        scheduled_time=now + timedelta(minutes=25),
        expected_time=now + timedelta(minutes=25),
        is_realtime=False,
        delay_seconds=None,
        status=STATUS_SCHEDULED,
    )

    coord.data = StopScheduleData(
        stop=stop,
        routes={"1": r1, "PQ": rpq},
        arrivals_by_route={"1": [arr_canceled, arr_valid, arr_third], "PQ": []},
        departures_board=[arr_canceled, arr_valid, arr_third],
        data_source=DATA_SOURCE_REALTIME,
        gtfs_last_updated=datetime(2026, 12, 1, 5, 0, tzinfo=UTC),
        rt_last_updated=now,
        fetched_at=now,
    )

    # Route 1 sensor skips canceled arrival for native_value, picks arr_valid (#1)
    s1 = CtmRouteSensor(coord, r1)
    assert s1.native_value == now + timedelta(minutes=12)
    attrs1 = s1.extra_state_attributes
    assert attrs1["scheduled_time"] == (now + timedelta(minutes=10)).isoformat()
    assert attrs1["minutes_to_arrival"] == 12
    assert attrs1["is_realtime"] is True
    assert attrs1["delay_seconds"] == 120
    assert attrs1["delay_minutes"] == 2
    assert attrs1["headsign"] == "Brotzu"
    assert attrs1["next_time"] == (now + timedelta(minutes=25)).isoformat()
    assert attrs1["next_scheduled_time"] == (now + timedelta(minutes=25)).isoformat()
    assert attrs1["next_headsign"] == "Brotzu"
    assert attrs1["stop_code"] == "2168"
    # Truncated to max_upcoming = 2, first entry shows canceled status
    assert len(attrs1["upcoming"]) == 2
    assert attrs1["upcoming"][0]["status"] == STATUS_CANCELED
    assert attrs1["upcoming"][1]["minutes"] == 12

    # Following (#2) arrival sensor (enabled by default)
    s1_next = CtmRouteFollowingSensor(coord, r1)
    assert getattr(s1_next, "_attr_entity_registry_enabled_default", True) is True
    assert s1_next.native_value == now + timedelta(minutes=25)
    assert s1_next.extra_state_attributes["headsign"] == "Brotzu"
    assert s1_next.extra_state_attributes["is_realtime"] is False

    # Disabled-by-default detail sensors for #1 and #2
    s1_sched = CtmRouteScheduledSensor(coord, r1, occurrence=0)
    assert s1_sched._attr_entity_registry_enabled_default is False
    assert s1_sched.native_value == now + timedelta(minutes=10)

    s1_head = CtmRouteHeadsignSensor(coord, r1, occurrence=0)
    assert s1_head._attr_entity_registry_enabled_default is False
    assert s1_head.native_value == "Brotzu"

    s1_delay = CtmRouteDelaySensor(coord, r1)
    assert s1_delay._attr_entity_registry_enabled_default is False
    assert s1_delay.native_value == 2
    assert s1_delay.extra_state_attributes["delay_seconds"] == 120

    s1_foll_sched = CtmRouteScheduledSensor(coord, r1, occurrence=1)
    assert s1_foll_sched._attr_entity_registry_enabled_default is False
    assert s1_foll_sched.native_value == now + timedelta(minutes=25)

    s1_foll_head = CtmRouteHeadsignSensor(coord, r1, occurrence=1)
    assert s1_foll_head._attr_entity_registry_enabled_default is False
    assert s1_foll_head.native_value == "Brotzu"

    # Stop-level aggregated board sensor
    s_board = CtmStopBoardSensor(coord)
    assert s_board.native_value == now + timedelta(minutes=12)
    b_attrs = s_board.extra_state_attributes
    assert b_attrs["route_short_name"] == "1"
    assert b_attrs["delay_minutes"] == 2
    assert b_attrs["data_source"] == DATA_SOURCE_REALTIME
    assert len(b_attrs["departures"]) == 3
    assert b_attrs["departures"][0]["status"] == STATUS_CANCELED
    assert b_attrs["departures"][1]["route_short_name"] == "1"

    # Seasonal route PQ with no arrivals -> native_value None (unknown)
    spq = CtmRouteSensor(coord, rpq)
    assert spq.native_value is None
    attrspq = spq.extra_state_attributes
    assert attrspq["minutes_to_arrival"] is None
    assert attrspq["upcoming"] == []
    assert CtmRouteFollowingSensor(coord, rpq).native_value is None
    assert CtmRouteDelaySensor(coord, rpq).native_value is None
    assert CtmRouteHeadsignSensor(coord, rpq, occurrence=0).native_value is None

    # Diagnostic sensors
    s_src = CtmDataSourceSensor(coord)
    assert s_src.native_value == DATA_SOURCE_REALTIME
    assert s_src.extra_state_attributes["realtime_enabled"] is True

    s_gtfs = CtmGtfsUpdatedSensor(coord)
    assert s_gtfs.native_value == datetime(2026, 12, 1, 5, 0, tzinfo=UTC)


@pytest.mark.asyncio
async def test_entry_setup_sensor_platform_diagnostics_and_unload(tmp_path: Path) -> None:
    hass = HomeAssistant(tmp_path)
    gtfs_mgr = _StubGtfsManager(tmp_path / "gtfs")
    rt_mgr = _StubRtManager(fail=False)
    hass.data[DOMAIN] = {
        DATA_GTFS_MANAGER: gtfs_mgr,
        DATA_RT_MANAGER: rt_mgr,
        DATA_COORDINATORS: {},
    }

    entry = ConfigEntry(
        entry_id="entry_1",
        title="2168 — Diaz (Cronta)",
        data={
            CONF_STOP_ID: "AD2168",
            CONF_STOP_CODE: "2168",
            CONF_STOP_NAME: "Diaz (Cronta)",
            CONF_SELECTED_ROUTES: ["1", "10"],
            CONF_ENABLE_REALTIME: True,
        },
    )

    assert await async_setup_entry(hass, entry) is True
    assert entry.runtime_data is not None
    assert entry.runtime_data.config_entry is entry
    assert len(hass.config_entries.forwarded) == 1
    assert PARALLEL_UPDATES == 0
    assert "departures" in CtmStopBoardSensor._unrecorded_attributes
    assert "upcoming" in CtmRouteSensor._unrecorded_attributes
    assert "minutes_to_arrival" in CtmRouteFollowingSensor._unrecorded_attributes

    added: list[object] = []
    await sensor_async_setup_entry(hass, entry, added.extend)
    # 1 stop board sensor + 2 routes * 7 route sensors + 2 diagnostic sensors = 17
    assert len(added) == 17

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"]["title"] == "**REDACTED**"
    assert diag["entry"]["data"][CONF_STOP_ID] == "**REDACTED**"
    assert diag["entry"]["data"][CONF_STOP_CODE] == "**REDACTED**"
    assert diag["entry"]["data"][CONF_STOP_NAME] == "**REDACTED**"
    assert diag["schedule_summary"]["stop_id"] == "**REDACTED**"
    assert diag["schedule_summary"]["stop_code"] == "**REDACTED**"
    assert diag["schedule_summary"]["stop_name"] == "**REDACTED**"
    assert diag["schedule_summary"]["routes_count"] == 2
    assert diag["schedule_summary"]["data_source"] == DATA_SOURCE_REALTIME

    assert await async_unload_entry(hass, entry) is True


@pytest.mark.asyncio
async def test_coordinator_logs_rt_unavailable_once_and_restored(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    hass = HomeAssistant(tmp_path)
    gtfs_mgr = _StubGtfsManager(tmp_path / "gtfs")
    rt_mgr = _StubRtManager(fail=True)
    entry = ConfigEntry(
        entry_id="e_log",
        data={
            CONF_STOP_ID: "AD2168",
            CONF_STOP_CODE: "2168",
            CONF_STOP_NAME: "Diaz (Cronta)",
            CONF_ENABLE_REALTIME: True,
        },
    )
    coord = CtmStopCoordinator(hass, entry, gtfs_mgr, rt_mgr)
    caplog.set_level("INFO")

    # Two consecutive failures -> only 1 WARNING
    await coord.async_refresh()
    await coord.async_refresh()
    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1

    # Recovery -> logs 1 INFO
    rt_mgr._fail = False
    await coord.async_refresh()
    restored = [r for r in caplog.records if "restored" in r.message]
    assert len(restored) == 1


@pytest.mark.asyncio
async def test_coordinator_empty_rt_feed_falls_back_to_static(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Empty BusOne feed (HTTP 200, entity: []) must switch data_source to static_fallback."""
    hass = HomeAssistant(tmp_path)
    gtfs_mgr = _StubGtfsManager(tmp_path / "gtfs")
    rt_mgr = _StubRtManager(empty=True)
    entry = ConfigEntry(
        entry_id="e_empty_rt",
        data={
            CONF_STOP_ID: "AD2168",
            CONF_STOP_CODE: "2168",
            CONF_STOP_NAME: "Diaz (Cronta)",
            CONF_ENABLE_REALTIME: True,
        },
    )
    coord = CtmStopCoordinator(hass, entry, gtfs_mgr, rt_mgr)
    caplog.set_level("INFO")

    # Empty feed -> static_fallback + 1 WARNING across repeated polls
    await coord.async_refresh()
    await coord.async_refresh()
    assert coord.data.data_source == DATA_SOURCE_STATIC_FALLBACK
    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1

    # Feed populated again -> realtime + 1 INFO restored
    rt_mgr._empty = False
    await coord.async_refresh()
    assert coord.data.data_source == DATA_SOURCE_REALTIME
    restored = [r for r in caplog.records if "restored" in r.message]
    assert len(restored) == 1
