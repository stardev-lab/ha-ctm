"""The CTM Cagliari Bus integration."""

from __future__ import annotations

from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DATA_COORDINATORS, DATA_GTFS_MANAGER, DATA_RT_MANAGER, DOMAIN
from .coordinator import CtmStopCoordinator
from .frontend import async_register_frontend
from .gtfs import GtfsManager
from .realtime import RealtimeManager

PLATFORMS: list[Platform] = [Platform.SENSOR]


def async_get_managers(hass: HomeAssistant) -> tuple[GtfsManager, RealtimeManager]:
    """Get or create the shared GtfsManager and RealtimeManager instances."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    gtfs_manager: GtfsManager | None = domain_data.get(DATA_GTFS_MANAGER)
    rt_manager: RealtimeManager | None = domain_data.get(DATA_RT_MANAGER)

    if gtfs_manager is None or rt_manager is None:
        session = async_get_clientsession(hass)
        if gtfs_manager is None:
            storage_dir = Path(hass.config.path(".storage", DOMAIN))
            gtfs_manager = GtfsManager(storage_dir=storage_dir, session=session)
            domain_data[DATA_GTFS_MANAGER] = gtfs_manager
        if rt_manager is None:
            rt_manager = RealtimeManager(session=session)
            domain_data[DATA_RT_MANAGER] = rt_manager

    domain_data.setdefault(DATA_COORDINATORS, {})
    return gtfs_manager, rt_manager


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up CTM Cagliari Bus from a config entry."""
    await async_register_frontend(hass)
    gtfs_manager, rt_manager = async_get_managers(hass)
    coordinator = CtmStopCoordinator(hass, entry, gtfs_manager, rt_manager)
    await coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][DATA_COORDINATORS][entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        domain_data = hass.data.get(DOMAIN, {})
        coordinators = domain_data.get(DATA_COORDINATORS, {})
        coordinators.pop(entry.entry_id, None)
    return unload_ok
