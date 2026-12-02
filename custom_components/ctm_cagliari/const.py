"""Constants for the CTM Cagliari Bus integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "ctm_cagliari"
MANUFACTURER = "CTM Cagliari"
MODEL_BUS_STOP = "Bus Stop"

# Built-in Lovelace Split-Flap Timetable Card
CARD_FILENAME = "ctm-timetable-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILENAME}"
DEFAULT_BOARD_MAX_DEPARTURES = 20

# Official CTM Cagliari static GTFS feed (CC-BY 3.0 IT)
CTM_GTFS_URL = "https://www.ctmcagliari.it/open_data/GTFS.zip"

# BusOne Proxy GTFS-RT Trip Updates (JSON, personal/non-profit use)
BUSONE_RT_TRIP_UPDATES_URL = "https://proxy.busone.app/ctm/gtfs-rt/trip-updates.json"
BUSONE_CLIENT_HEADER = "stardev-lab/ha-ctm; https://github.com/stardev-lab/ha-ctm"
BUSONE_USE_HEADER = "personal"
USER_AGENT = "ha-ctm/0.1.0 (+https://github.com/stardev-lab/ha-ctm)"

# Timezone of CTM Cagliari service
CTM_TIMEZONE = "Europe/Rome"

# Cache & refresh intervals
GTFS_REFRESH_INTERVAL = timedelta(hours=24)
DEFAULT_UPDATE_INTERVAL_SECONDS = 60
MIN_UPDATE_INTERVAL_SECONDS = 30
MAX_UPDATE_INTERVAL_SECONDS = 300
HTTP_TIMEOUT_SECONDS = 30
RT_HTTP_TIMEOUT_SECONDS = 15

# Query / matching windows
DEFAULT_MAX_UPCOMING = 5
MIN_MAX_UPCOMING = 1
MAX_MAX_UPCOMING = 20
LOOKAHEAD_HOURS = 24
RT_PAST_GRACE_MINUTES = 20
RT_MATCH_TOLERANCE_SECONDS = 120

# Config entry data keys
CONF_STOP_ID = "stop_id"
CONF_STOP_CODE = "stop_code"
CONF_STOP_NAME = "stop_name"
CONF_SELECTED_ROUTES = "selected_routes"
CONF_ENABLE_REALTIME = "enable_realtime"
CONF_MAX_UPCOMING = "max_upcoming"
CONF_REALTIME_INTERVAL = "realtime_interval"

# Data source diagnostic states
DATA_SOURCE_REALTIME = "realtime"
DATA_SOURCE_STATIC_FALLBACK = "static_fallback"
DATA_SOURCE_STATIC_ONLY = "static_only"

# Arrival status values
STATUS_SCHEDULED = "scheduled"
STATUS_CANCELED = "canceled"
STATUS_SKIPPED = "skipped"

# Shared hass.data keys
DATA_GTFS_MANAGER = "gtfs_manager"
DATA_RT_MANAGER = "rt_manager"
DATA_COORDINATORS = "coordinators"
