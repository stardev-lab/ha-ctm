"""Live integration tests against real CTM Cagliari GTFS and BusOne GTFS-RT endpoints.

Skipped by default in CI (`pytest -m "not live"`). Run manually with `pytest -m live`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import aiohttp
import pytest

from tests.ha_stubs import install_ha_stubs

install_ha_stubs()

from custom_components.ctm_cagliari.gtfs import GtfsManager  # noqa: E402
from custom_components.ctm_cagliari.realtime import (  # noqa: E402
    RealtimeManager,
    merge_schedule_with_realtime,
)


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_ctm_gtfs_and_busone_realtime_end_to_end(tmp_path: Path) -> None:
    """Download real CTM GTFS + BusOne trip-updates.json and verify end-to-end merge."""
    async with aiohttp.ClientSession() as session:
        gtfs_mgr = GtfsManager(storage_dir=tmp_path / "gtfs", session=session)
        rebuilt = await gtfs_mgr.async_ensure_fresh()
        assert rebuilt is True
        assert gtfs_mgr.metadata["counts"]["stops"] > 500
        assert gtfs_mgr.metadata["counts"]["routes"] > 20

        # Search for Matteotti stops
        stops = await gtfs_mgr.async_search_stops("Matteotti", limit=20)
        assert len(stops) > 0

        # Query scheduled arrivals for first stop
        stop = stops[0]
        routes = await gtfs_mgr.async_get_stop_routes(stop.stop_id)
        assert len(routes) > 0

        now_utc = datetime.now(UTC)
        scheduled = await gtfs_mgr.async_get_scheduled_arrivals(stop.stop_id, now_utc)
        assert isinstance(scheduled, list)
        # Ensure zero duplicate (route_id, direction_id, scheduled_time) entries
        dedup_keys = [(a.route_id, a.direction_id, a.scheduled_time) for a in scheduled]
        assert len(dedup_keys) == len(set(dedup_keys))

        # Fetch live BusOne GTFS-RT
        rt_mgr = RealtimeManager(session=session)
        rt_updates, feed_ts = await rt_mgr.async_get_stop_updates(stop.stop_id)
        assert feed_ts is not None
        assert isinstance(rt_updates, list)

        # End-to-end merge must succeed cleanly without errors
        merged = merge_schedule_with_realtime(scheduled, rt_updates, now_utc)
        assert isinstance(merged, dict)
