"""Unit tests for CTM Cagliari Bus Config Flow and Options Flow."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.ha_stubs import install_ha_stubs

install_ha_stubs()

from homeassistant.config_entries import AbortFlow, ConfigEntry  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.ctm_cagliari.config_flow import (  # noqa: E402
    CONF_SEARCH_QUERY,
    CtmCagliariConfigFlow,
    CtmCagliariOptionsFlow,
)
from custom_components.ctm_cagliari.const import (  # noqa: E402
    CONF_ENABLE_REALTIME,
    CONF_MAX_UPCOMING,
    CONF_REALTIME_INTERVAL,
    CONF_SELECTED_ROUTES,
    CONF_STOP_CODE,
    CONF_STOP_ID,
    CONF_STOP_NAME,
    DATA_COORDINATORS,
    DATA_GTFS_MANAGER,
    DATA_RT_MANAGER,
    DOMAIN,
)
from custom_components.ctm_cagliari.gtfs import GtfsError, GtfsManager, build_sqlite_from_gtfs_zip  # noqa: E402
from custom_components.ctm_cagliari.realtime import RealtimeManager  # noqa: E402
from tests.test_gtfs import SAMPLE_GTFS_FILES, make_gtfs_zip  # noqa: E402


class _ReadyGtfsManager(GtfsManager):
    def __init__(self, tmp_path: Path, *, fail: bool = False) -> None:
        super().__init__(storage_dir=tmp_path, session=None)  # type: ignore[arg-type]
        self._fail = fail
        if not fail:
            build_sqlite_from_gtfs_zip(make_gtfs_zip(SAMPLE_GTFS_FILES), self.db_path)

    async def async_ensure_fresh(self, *, force: bool = False) -> bool:
        if self._fail:
            raise GtfsError("offline")
        return False


def _make_hass(tmp_path: Path, *, fail_gtfs: bool = False) -> HomeAssistant:
    hass = HomeAssistant(tmp_path)
    hass.data[DOMAIN] = {
        DATA_GTFS_MANAGER: _ReadyGtfsManager(tmp_path / "gtfs", fail=fail_gtfs),
        DATA_RT_MANAGER: RealtimeManager(session=None),  # type: ignore[arg-type]
        DATA_COORDINATORS: {},
    }
    return hass


@pytest.mark.asyncio
async def test_config_flow_happy_path(tmp_path: Path) -> None:
    flow = CtmCagliariConfigFlow()
    flow.hass = _make_hass(tmp_path)
    flow._existing_unique_ids = set()

    # Step 1: initial form
    res0 = await flow.async_step_user()
    assert res0["type"] == "form"
    assert res0["step_id"] == "user"

    # Step 1 submit -> moves to select_stop
    res1 = await flow.async_step_user({CONF_SEARCH_QUERY: "2168"})
    assert res1["type"] == "form"
    assert res1["step_id"] == "select_stop"
    assert "AD2168" in flow._found_stops

    # Step 2 submit -> moves to select_routes
    res2 = await flow.async_step_select_stop({CONF_STOP_ID: "AD2168"})
    assert res2["type"] == "form"
    assert res2["step_id"] == "select_routes"
    assert [r.short_name for r in flow._stop_routes] == ["1", "1N", "10", "PQ"]

    # Step 3 submit -> creates entry
    res3 = await flow.async_step_select_routes(
        {CONF_SELECTED_ROUTES: ["1", "10"], CONF_ENABLE_REALTIME: True}
    )
    assert res3["type"] == "create_entry"
    assert res3["title"] == "2168 — Diaz (Cronta)"
    assert res3["data"][CONF_STOP_ID] == "AD2168"
    assert res3["data"][CONF_STOP_CODE] == "2168"
    assert res3["data"][CONF_SELECTED_ROUTES] == ["1", "10"]
    assert res3["data"][CONF_ENABLE_REALTIME] is True


@pytest.mark.asyncio
async def test_config_flow_errors_and_duplicate_abort(tmp_path: Path) -> None:
    # 1. Empty query & no stops found
    flow = CtmCagliariConfigFlow()
    flow.hass = _make_hass(tmp_path)
    flow._existing_unique_ids = {"AD2168"}

    res_empty = await flow.async_step_user({CONF_SEARCH_QUERY: "   "})
    assert res_empty["errors"][CONF_SEARCH_QUERY] == "empty_query"

    res_none = await flow.async_step_user({CONF_SEARCH_QUERY: "zzzz_nonexistent"})
    assert res_none["errors"]["base"] == "no_stops_found"

    # 2. Duplicate stop aborts
    await flow.async_step_user({CONF_SEARCH_QUERY: "2168"})
    with pytest.raises(AbortFlow) as exc_info:
        await flow.async_step_select_stop({CONF_STOP_ID: "AD2168"})
    assert exc_info.value.reason == "already_configured"

    # 3. GTFS download failure -> cannot_connect
    flow_err = CtmCagliariConfigFlow()
    flow_err.hass = _make_hass(tmp_path / "err", fail_gtfs=True)
    res_err = await flow_err.async_step_user({CONF_SEARCH_QUERY: "Matteotti"})
    assert res_err["errors"]["base"] == "cannot_connect"


@pytest.mark.asyncio
async def test_options_flow_updates_options(tmp_path: Path) -> None:
    hass = _make_hass(tmp_path)
    entry = ConfigEntry(
        entry_id="opt_1",
        data={
            CONF_STOP_ID: "AD2168",
            CONF_STOP_CODE: "2168",
            CONF_STOP_NAME: "Diaz (Cronta)",
            CONF_SELECTED_ROUTES: ["1"],
            CONF_ENABLE_REALTIME: True,
        },
    )
    opt_flow = CtmCagliariOptionsFlow()
    opt_flow.hass = hass
    opt_flow.config_entry = entry

    form = await opt_flow.async_step_init()
    assert form["type"] == "form"
    assert form["step_id"] == "init"

    saved = await opt_flow.async_step_init(
        {
            CONF_SELECTED_ROUTES: ["1", "10"],
            CONF_ENABLE_REALTIME: False,
            CONF_REALTIME_INTERVAL: 120,
            CONF_MAX_UPCOMING: 8,
        }
    )
    assert saved["type"] == "create_entry"
    assert saved["data"][CONF_ENABLE_REALTIME] is False
    assert saved["data"][CONF_MAX_UPCOMING] == 8
    assert saved["data"][CONF_REALTIME_INTERVAL] == 120
