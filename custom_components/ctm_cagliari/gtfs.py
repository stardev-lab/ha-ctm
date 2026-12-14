"""Static GTFS download, SQLite indexing and schedule querying for CTM Cagliari."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import os
import re
import sqlite3
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

from .const import (
    CTM_GTFS_URL,
    CTM_TIMEZONE,
    GTFS_REFRESH_INTERVAL,
    HTTP_TIMEOUT_SECONDS,
    LOOKAHEAD_HOURS,
    RT_PAST_GRACE_MINUTES,
    USER_AGENT,
)
from .models import RouteInfo, ScheduledArrival, StopInfo

_LOGGER = logging.getLogger(__name__)
_ROME_TZ = ZoneInfo(CTM_TIMEZONE)
_WEEKDAY_COLS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
_ROUTE_SORT_RE = re.compile(r"^(\d+)(.*)$")


class GtfsError(Exception):
    """Raised when the GTFS feed cannot be downloaded or parsed."""


def route_sort_key(short_name: str) -> tuple[int, int, str]:
    """Sort route short names naturally: 1, 3, 8, 8A, 10, 30S, PF, PQ."""
    match = _ROUTE_SORT_RE.match(short_name.strip())
    if match:
        return (0, int(match.group(1)), match.group(2).upper())
    return (1, 0, short_name.strip().upper())


def parse_gtfs_time_seconds(value: str) -> int | None:
    """Parse GTFS HH:MM:SS (including HH >= 24) into seconds from service midnight."""
    if not value:
        return None
    parts = value.strip().split(":")
    if len(parts) != 3:
        return None
    try:
        hours = int(parts[0])
        minutes = int(parts[1])
        seconds = int(parts[2])
    except ValueError:
        return None
    if hours < 0 or minutes < 0 or minutes >= 60 or seconds < 0 or seconds >= 60:
        return None
    return hours * 3600 + minutes * 60 + seconds


def gtfs_service_time_to_utc(service_date: date, seconds_since_midnight: int) -> datetime:
    """Convert a GTFS (service_date, seconds) pair to a UTC datetime per GTFS spec.

    Per GTFS specification, service midnight is defined as 12:00:00 local time minus 12 hours,
    which handles daylight saving time transitions accurately.
    """
    local_noon = datetime(
        service_date.year,
        service_date.month,
        service_date.day,
        12,
        0,
        0,
        tzinfo=_ROME_TZ,
    )
    service_midnight_utc = local_noon.astimezone(UTC) - timedelta(hours=12)
    return service_midnight_utc + timedelta(seconds=seconds_since_midnight)


def _safe_float(val: str | None) -> float | None:
    if not val:
        return None
    try:
        return float(val.strip())
    except ValueError:
        return None


def _safe_int(val: str | None) -> int | None:
    if not val:
        return None
    try:
        return int(val.strip())
    except ValueError:
        return None


def build_sqlite_from_gtfs_zip(zip_bytes: bytes, db_path: Path) -> dict[str, int]:
    """Parse a GTFS ZIP archive into a SQLite database atomically.

    Returns basic counts (`stops`, `routes`, `trips`, `stop_times`).
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = db_path.with_suffix(".db.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            required = {"stops.txt", "routes.txt", "trips.txt", "stop_times.txt"}
            present = set(zf.namelist())
            missing = required - present
            if missing:
                raise GtfsError(f"GTFS archive missing required files: {sorted(missing)}")

            conn = sqlite3.connect(str(tmp_path))
            try:
                conn.execute("PRAGMA journal_mode = OFF")
                conn.execute("PRAGMA synchronous = OFF")
                conn.execute("PRAGMA temp_store = MEMORY")
                conn.executescript(
                    """
                    CREATE TABLE stops (
                        stop_id TEXT PRIMARY KEY,
                        stop_code TEXT NOT NULL,
                        stop_name TEXT NOT NULL,
                        stop_lat REAL,
                        stop_lon REAL
                    );
                    CREATE TABLE routes (
                        route_id TEXT PRIMARY KEY,
                        route_short_name TEXT NOT NULL,
                        route_long_name TEXT NOT NULL,
                        route_color TEXT,
                        route_text_color TEXT
                    );
                    CREATE TABLE calendar (
                        service_id TEXT PRIMARY KEY,
                        monday INTEGER NOT NULL,
                        tuesday INTEGER NOT NULL,
                        wednesday INTEGER NOT NULL,
                        thursday INTEGER NOT NULL,
                        friday INTEGER NOT NULL,
                        saturday INTEGER NOT NULL,
                        sunday INTEGER NOT NULL,
                        start_date TEXT NOT NULL,
                        end_date TEXT NOT NULL
                    );
                    CREATE TABLE calendar_dates (
                        service_id TEXT NOT NULL,
                        date TEXT NOT NULL,
                        exception_type INTEGER NOT NULL
                    );
                    CREATE TABLE trips (
                        trip_id TEXT PRIMARY KEY,
                        route_id TEXT NOT NULL,
                        service_id TEXT NOT NULL,
                        trip_headsign TEXT NOT NULL,
                        direction_id INTEGER
                    );
                    CREATE TABLE stop_times (
                        stop_id TEXT NOT NULL,
                        trip_id TEXT NOT NULL,
                        arrival_secs INTEGER NOT NULL,
                        departure_secs INTEGER NOT NULL,
                        stop_sequence INTEGER NOT NULL
                    );
                    CREATE TABLE stop_routes (
                        stop_id TEXT NOT NULL,
                        route_id TEXT NOT NULL,
                        PRIMARY KEY (stop_id, route_id)
                    );
                    """
                )

                counts: dict[str, int] = {}

                # 1. stops.txt
                with zf.open("stops.txt") as raw:
                    reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))
                    rows = []
                    for row in reader:
                        stop_id = (row.get("stop_id") or "").strip()
                        if not stop_id:
                            continue
                        rows.append(
                            (
                                stop_id,
                                (row.get("stop_code") or "").strip(),
                                (row.get("stop_name") or stop_id).strip(),
                                _safe_float(row.get("stop_lat")),
                                _safe_float(row.get("stop_lon")),
                            )
                        )
                    conn.executemany(
                        "INSERT OR REPLACE INTO stops VALUES (?, ?, ?, ?, ?)", rows
                    )
                    counts["stops"] = len(rows)

                # 2. routes.txt
                with zf.open("routes.txt") as raw:
                    reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))
                    rows = []
                    for row in reader:
                        route_id = (row.get("route_id") or "").strip()
                        if not route_id:
                            continue
                        short_name = (row.get("route_short_name") or route_id).strip()
                        long_name = (row.get("route_long_name") or "").strip()
                        color = (row.get("route_color") or "").strip() or None
                        text_color = (row.get("route_text_color") or "").strip() or None
                        rows.append((route_id, short_name, long_name, color, text_color))
                    conn.executemany(
                        "INSERT OR REPLACE INTO routes VALUES (?, ?, ?, ?, ?)", rows
                    )
                    counts["routes"] = len(rows)

                # 3. calendar.txt (optional in GTFS spec)
                if "calendar.txt" in present:
                    with zf.open("calendar.txt") as raw:
                        reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))
                        rows = []
                        for row in reader:
                            service_id = (row.get("service_id") or "").strip()
                            if not service_id:
                                continue
                            rows.append(
                                (
                                    service_id,
                                    int(row.get("monday") or 0),
                                    int(row.get("tuesday") or 0),
                                    int(row.get("wednesday") or 0),
                                    int(row.get("thursday") or 0),
                                    int(row.get("friday") or 0),
                                    int(row.get("saturday") or 0),
                                    int(row.get("sunday") or 0),
                                    (row.get("start_date") or "").strip(),
                                    (row.get("end_date") or "").strip(),
                                )
                            )
                        conn.executemany(
                            "INSERT OR REPLACE INTO calendar VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            rows,
                        )

                # 4. calendar_dates.txt (optional in GTFS spec)
                if "calendar_dates.txt" in present:
                    with zf.open("calendar_dates.txt") as raw:
                        reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))
                        rows = []
                        for row in reader:
                            service_id = (row.get("service_id") or "").strip()
                            dt_str = (row.get("date") or "").strip()
                            exc = _safe_int(row.get("exception_type"))
                            if not service_id or not dt_str or exc is None:
                                continue
                            rows.append((service_id, dt_str, exc))
                        conn.executemany(
                            "INSERT INTO calendar_dates VALUES (?, ?, ?)", rows
                        )

                # 5. trips.txt
                with zf.open("trips.txt") as raw:
                    reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))
                    rows = []
                    for row in reader:
                        trip_id = (row.get("trip_id") or "").strip()
                        route_id = (row.get("route_id") or "").strip()
                        service_id = (row.get("service_id") or "").strip()
                        if not trip_id or not route_id or not service_id:
                            continue
                        headsign = (row.get("trip_headsign") or "").strip()
                        direction_id = _safe_int(row.get("direction_id"))
                        rows.append((trip_id, route_id, service_id, headsign, direction_id))
                    conn.executemany(
                        "INSERT OR REPLACE INTO trips VALUES (?, ?, ?, ?, ?)", rows
                    )
                    counts["trips"] = len(rows)

                # 6. stop_times.txt (streamed in chunks to keep memory low)
                with zf.open("stop_times.txt") as raw:
                    reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))
                    batch: list[tuple[str, str, int, int, int]] = []
                    total_st = 0
                    for row in reader:
                        stop_id = (row.get("stop_id") or "").strip()
                        trip_id = (row.get("trip_id") or "").strip()
                        arr = parse_gtfs_time_seconds(row.get("arrival_time") or "")
                        dep = parse_gtfs_time_seconds(row.get("departure_time") or "")
                        if arr is None and dep is None:
                            continue
                        if arr is None:
                            arr = dep
                        if dep is None:
                            dep = arr
                        seq = _safe_int(row.get("stop_sequence")) or 0
                        if not stop_id or not trip_id or arr is None or dep is None:
                            continue
                        batch.append((stop_id, trip_id, arr, dep, seq))
                        if len(batch) >= 10000:
                            conn.executemany(
                                "INSERT INTO stop_times VALUES (?, ?, ?, ?, ?)", batch
                            )
                            total_st += len(batch)
                            batch.clear()
                    if batch:
                        conn.executemany(
                            "INSERT INTO stop_times VALUES (?, ?, ?, ?, ?)", batch
                        )
                        total_st += len(batch)
                    counts["stop_times"] = total_st

                # 7. Precompute stop_routes and indexes
                conn.executescript(
                    """
                    INSERT OR IGNORE INTO stop_routes (stop_id, route_id)
                    SELECT DISTINCT st.stop_id, t.route_id
                    FROM stop_times st
                    JOIN trips t ON t.trip_id = st.trip_id;

                    CREATE INDEX idx_stops_code ON stops (stop_code);
                    CREATE INDEX idx_calendar_dates_date ON calendar_dates (date);
                    CREATE INDEX idx_trips_service ON trips (service_id);
                    CREATE INDEX idx_stop_times_stop_arr ON stop_times (stop_id, arrival_secs);
                    CREATE INDEX idx_stop_routes_stop ON stop_routes (stop_id);
                    """
                )
                conn.commit()
                return counts
            finally:
                conn.close()
    except zipfile.BadZipFile as err:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise GtfsError("Downloaded GTFS file is not a valid ZIP archive") from err
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    finally:
        if tmp_path.exists():
            os.replace(tmp_path, db_path)


class GtfsManager:
    """Manages downloading, caching and querying the CTM Cagliari static GTFS database."""

    def __init__(
        self,
        storage_dir: Path,
        session: aiohttp.ClientSession,
        gtfs_url: str = CTM_GTFS_URL,
        refresh_interval: timedelta = GTFS_REFRESH_INTERVAL,
    ) -> None:
        self._storage_dir = Path(storage_dir)
        self._db_path = self._storage_dir / "gtfs.db"
        self._meta_path = self._storage_dir / "meta.json"
        self._session = session
        self._gtfs_url = gtfs_url
        self._refresh_interval = refresh_interval
        self._lock = asyncio.Lock()
        self._meta: dict[str, Any] = {}
        self._meta_loaded = False

    @property
    def db_path(self) -> Path:
        return self._db_path

    @property
    def last_updated(self) -> datetime | None:
        raw = self._meta.get("last_updated_utc")
        if not raw:
            return None
        try:
            dt = datetime.fromisoformat(raw)
            return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
        except ValueError:
            return None

    @property
    def metadata(self) -> dict[str, Any]:
        return dict(self._meta)

    def _load_meta(self) -> dict[str, Any]:
        if not self._meta_path.exists():
            return {}
        try:
            return json.loads(self._meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_meta(self, meta: dict[str, Any]) -> None:
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        self._meta = meta
        self._meta_loaded = True
        self._meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def _check_cache_state_sync(self, now_utc: datetime) -> tuple[bool, bool]:
        """Load cached metadata lazily and return (db_exists, needs_refresh)."""
        if not self._meta_loaded:
            self._meta = self._load_meta()
            self._meta_loaded = True
        db_exists = self._db_path.exists()
        if not db_exists:
            return False, True
        last_checked_raw = self._meta.get("last_checked_utc") or self._meta.get(
            "last_updated_utc"
        )
        if not last_checked_raw:
            return True, True
        try:
            last_checked = datetime.fromisoformat(last_checked_raw)
            if last_checked.tzinfo is None:
                last_checked = last_checked.replace(tzinfo=UTC)
        except ValueError:
            return True, True
        return True, (now_utc - last_checked) >= self._refresh_interval

    async def async_ensure_fresh(self, *, force: bool = False) -> bool:
        """Ensure the local SQLite GTFS cache exists and is fresh.

        Returns True if the database was newly downloaded/rebuilt, False if reused.
        """
        now_utc = datetime.now(UTC)
        db_exists, needs_refresh = await asyncio.to_thread(
            self._check_cache_state_sync, now_utc
        )
        if not force and not needs_refresh:
            return False

        async with self._lock:
            now_utc = datetime.now(UTC)
            db_exists, needs_refresh = await asyncio.to_thread(
                self._check_cache_state_sync, now_utc
            )
            if not force and not needs_refresh:
                return False

            headers = {"User-Agent": USER_AGENT}
            if not force and db_exists:
                if etag := self._meta.get("etag"):
                    headers["If-None-Match"] = etag
                if last_mod := self._meta.get("last_modified"):
                    headers["If-Modified-Since"] = last_mod

            timeout = aiohttp.ClientTimeout(total=HTTP_TIMEOUT_SECONDS)
            try:
                async with self._session.get(
                    self._gtfs_url, headers=headers, timeout=timeout
                ) as resp:
                    if resp.status == 304 and db_exists:
                        _LOGGER.debug("CTM GTFS not modified (HTTP 304), keeping local cache")
                        meta = dict(self._meta)
                        meta["last_checked_utc"] = now_utc.isoformat()
                        await asyncio.to_thread(self._save_meta, meta)
                        return False

                    if resp.status != 200:
                        raise GtfsError(f"HTTP {resp.status} downloading CTM GTFS")

                    zip_bytes = await resp.read()
                    etag = resp.headers.get("ETag")
                    last_mod = resp.headers.get("Last-Modified")
            except (aiohttp.ClientError, TimeoutError, GtfsError) as err:
                if db_exists:
                    _LOGGER.warning(
                        "Failed to refresh CTM GTFS (%s); continuing with cached database",
                        err,
                    )
                    return False
                raise GtfsError(f"Unable to download initial CTM GTFS: {err}") from err

            counts = await asyncio.to_thread(
                build_sqlite_from_gtfs_zip, zip_bytes, self._db_path
            )
            meta = {
                "etag": etag,
                "last_modified": last_mod,
                "last_updated_utc": now_utc.isoformat(),
                "last_checked_utc": now_utc.isoformat(),
                "counts": counts,
            }
            await asyncio.to_thread(self._save_meta, meta)
            _LOGGER.info(
                "Updated CTM GTFS cache: %d stops, %d routes, %d trips, %d stop_times",
                counts.get("stops", 0),
                counts.get("routes", 0),
                counts.get("trips", 0),
                counts.get("stop_times", 0),
            )
            return True

    def _connect_readonly(self) -> sqlite3.Connection:
        if not self._db_path.exists():
            raise GtfsError("GTFS cache database is not initialized")
        return sqlite3.connect(f"file:{self._db_path}?mode=ro", uri=True)

    def search_stops_sync(self, query: str, limit: int = 50) -> list[StopInfo]:
        """Search stops by stop_code, stop_name, or stop_id."""
        cleaned = query.strip()
        if not cleaned:
            return []
        like_pat = f"%{cleaned}%"
        prefix_pat = f"{cleaned}%"
        conn = self._connect_readonly()
        try:
            cur = conn.execute(
                """
                SELECT stop_id, stop_code, stop_name, stop_lat, stop_lon
                FROM stops
                WHERE stop_code LIKE ? COLLATE NOCASE
                   OR stop_name LIKE ? COLLATE NOCASE
                   OR stop_id LIKE ? COLLATE NOCASE
                ORDER BY
                    CASE
                        WHEN stop_code = ? COLLATE NOCASE THEN 0
                        WHEN stop_code LIKE ? COLLATE NOCASE THEN 1
                        WHEN stop_name LIKE ? COLLATE NOCASE THEN 2
                        ELSE 3
                    END,
                    stop_name ASC,
                    stop_code ASC
                LIMIT ?
                """,
                (like_pat, like_pat, like_pat, cleaned, prefix_pat, prefix_pat, limit),
            )
            return [
                StopInfo(
                    stop_id=row[0],
                    stop_code=row[1],
                    stop_name=row[2],
                    lat=row[3],
                    lon=row[4],
                )
                for row in cur.fetchall()
            ]
        finally:
            conn.close()

    async def async_search_stops(self, query: str, limit: int = 50) -> list[StopInfo]:
        return await asyncio.to_thread(self.search_stops_sync, query, limit)

    def get_stop_sync(self, stop_id: str) -> StopInfo | None:
        conn = self._connect_readonly()
        try:
            row = conn.execute(
                "SELECT stop_id, stop_code, stop_name, stop_lat, stop_lon FROM stops WHERE stop_id = ?",
                (stop_id,),
            ).fetchone()
            if not row:
                return None
            return StopInfo(
                stop_id=row[0],
                stop_code=row[1],
                stop_name=row[2],
                lat=row[3],
                lon=row[4],
            )
        finally:
            conn.close()

    async def async_get_stop(self, stop_id: str) -> StopInfo | None:
        return await asyncio.to_thread(self.get_stop_sync, stop_id)

    def get_stop_routes_sync(self, stop_id: str) -> list[RouteInfo]:
        """Return all routes serving stop_id in the GTFS dataset, naturally sorted."""
        conn = self._connect_readonly()
        try:
            cur = conn.execute(
                """
                SELECT r.route_id, r.route_short_name, r.route_long_name,
                       r.route_color, r.route_text_color
                FROM stop_routes sr
                JOIN routes r ON r.route_id = sr.route_id
                WHERE sr.stop_id = ?
                """,
                (stop_id,),
            )
            routes = [
                RouteInfo(
                    route_id=row[0],
                    short_name=row[1],
                    long_name=row[2],
                    color=row[3],
                    text_color=row[4],
                )
                for row in cur.fetchall()
            ]
            routes.sort(key=lambda r: route_sort_key(r.short_name))
            return routes
        finally:
            conn.close()

    async def async_get_stop_routes(self, stop_id: str) -> list[RouteInfo]:
        return await asyncio.to_thread(self.get_stop_routes_sync, stop_id)

    def _active_service_ids(self, conn: sqlite3.Connection, service_date: date) -> set[str]:
        ymd = service_date.strftime("%Y%m%d")
        weekday_col = _WEEKDAY_COLS[service_date.weekday()]
        active: set[str] = set()

        cur = conn.execute(
            f"""
            SELECT service_id
            FROM calendar
            WHERE {weekday_col} = 1
              AND start_date <= ?
              AND end_date >= ?
            """,
            (ymd, ymd),
        )
        for (service_id,) in cur.fetchall():
            active.add(service_id)

        cur = conn.execute(
            "SELECT service_id, exception_type FROM calendar_dates WHERE date = ?",
            (ymd,),
        )
        for service_id, exc_type in cur.fetchall():
            if exc_type == 1:
                active.add(service_id)
            elif exc_type == 2:
                active.discard(service_id)

        return active

    def get_scheduled_arrivals_sync(
        self,
        stop_id: str,
        now_utc: datetime,
        *,
        route_ids: set[str] | None = None,
        lookahead_hours: int = LOOKAHEAD_HOURS,
        past_grace_minutes: int = RT_PAST_GRACE_MINUTES,
    ) -> list[ScheduledArrival]:
        """Query scheduled arrivals for a stop across [now - grace, now + lookahead]."""
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=UTC)
        local_now = now_utc.astimezone(_ROME_TZ)
        today = local_now.date()
        window_start = now_utc - timedelta(minutes=past_grace_minutes)
        window_end = now_utc + timedelta(hours=lookahead_hours)

        conn = self._connect_readonly()
        try:
            arrivals: list[ScheduledArrival] = []
            seen_keys: set[tuple[str, int | None, datetime]] = set()
            for day_offset in (-1, 0, 1):
                service_date = today + timedelta(days=day_offset)
                service_ids = self._active_service_ids(conn, service_date)
                if not service_ids:
                    continue

                placeholders = ",".join("?" for _ in service_ids)
                params: list[Any] = [stop_id, *service_ids]
                route_clause = ""
                if route_ids:
                    r_placeholders = ",".join("?" for _ in route_ids)
                    route_clause = f" AND t.route_id IN ({r_placeholders})"
                    params.extend(route_ids)

                cur = conn.execute(
                    f"""
                    SELECT st.arrival_secs, t.trip_id, t.route_id, t.direction_id,
                           t.trip_headsign, r.route_short_name, r.route_long_name,
                           r.route_color, r.route_text_color
                    FROM stop_times st
                    JOIN trips t ON t.trip_id = st.trip_id
                    JOIN routes r ON r.route_id = t.route_id
                    WHERE st.stop_id = ?
                      AND t.service_id IN ({placeholders})
                      {route_clause}
                    """,
                    params,
                )

                for (
                    arrival_secs,
                    trip_id,
                    route_id,
                    direction_id,
                    headsign,
                    short_name,
                    long_name,
                    color,
                    text_color,
                ) in cur.fetchall():
                    sched_utc = gtfs_service_time_to_utc(service_date, arrival_secs)
                    if window_start <= sched_utc <= window_end:
                        dedup_key = (route_id, direction_id, sched_utc)
                        if dedup_key in seen_keys:
                            continue
                        seen_keys.add(dedup_key)
                        arrivals.append(
                            ScheduledArrival(
                                stop_id=stop_id,
                                route_id=route_id,
                                route_short_name=short_name,
                                route_long_name=long_name,
                                route_color=color,
                                route_text_color=text_color,
                                trip_id=trip_id,
                                direction_id=direction_id,
                                headsign=headsign,
                                scheduled_time=sched_utc,
                            )
                        )

            arrivals.sort(key=lambda a: (a.scheduled_time, route_sort_key(a.route_short_name)))
            return arrivals
        finally:
            conn.close()

    async def async_get_scheduled_arrivals(
        self,
        stop_id: str,
        now_utc: datetime,
        *,
        route_ids: set[str] | None = None,
        lookahead_hours: int = LOOKAHEAD_HOURS,
        past_grace_minutes: int = RT_PAST_GRACE_MINUTES,
    ) -> list[ScheduledArrival]:
        return await asyncio.to_thread(
            self.get_scheduled_arrivals_sync,
            stop_id,
            now_utc,
            route_ids=route_ids,
            lookahead_hours=lookahead_hours,
            past_grace_minutes=past_grace_minutes,
        )
