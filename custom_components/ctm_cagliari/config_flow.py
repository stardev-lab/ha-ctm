"""Config flow and options flow for CTM Cagliari Bus."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from . import async_get_managers
from .const import (
    CONF_ENABLE_REALTIME,
    CONF_MAX_UPCOMING,
    CONF_REALTIME_INTERVAL,
    CONF_SELECTED_ROUTES,
    CONF_STOP_CODE,
    CONF_STOP_ID,
    CONF_STOP_NAME,
    DEFAULT_MAX_UPCOMING,
    DEFAULT_UPDATE_INTERVAL_SECONDS,
    DOMAIN,
    MAX_MAX_UPCOMING,
    MAX_UPDATE_INTERVAL_SECONDS,
    MIN_MAX_UPCOMING,
    MIN_UPDATE_INTERVAL_SECONDS,
)
from .gtfs import GtfsError
from .models import RouteInfo, StopInfo

CONF_SEARCH_QUERY = "search_query"


class CtmCagliariConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for CTM Cagliari Bus."""

    VERSION = 1

    def __init__(self) -> None:
        self._found_stops: dict[str, StopInfo] = {}
        self._selected_stop: StopInfo | None = None
        self._stop_routes: list[RouteInfo] = []

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return CtmCagliariOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 1: Search for a CTM bus stop by name or code."""
        errors: dict[str, str] = {}

        if user_input is not None:
            query = str(user_input.get(CONF_SEARCH_QUERY, "")).strip()
            if not query:
                errors[CONF_SEARCH_QUERY] = "empty_query"
            else:
                gtfs_manager, _ = async_get_managers(self.hass)
                try:
                    await gtfs_manager.async_ensure_fresh()
                    stops = await gtfs_manager.async_search_stops(query, limit=50)
                except GtfsError:
                    errors["base"] = "cannot_connect"
                else:
                    if not stops:
                        errors["base"] = "no_stops_found"
                    else:
                        self._found_stops = {s.stop_id: s for s in stops}
                        return await self.async_step_select_stop()

        schema = vol.Schema(
            {
                vol.Required(CONF_SEARCH_QUERY): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
                ),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_select_stop(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2: Pick the exact bus stop from search results."""
        errors: dict[str, str] = {}

        if user_input is not None:
            stop_id = str(user_input.get(CONF_STOP_ID, "")).strip()
            stop = self._found_stops.get(stop_id)
            if stop is None:
                errors["base"] = "invalid_stop"
            else:
                await self.async_set_unique_id(stop.stop_id)
                self._abort_if_unique_id_configured()

                gtfs_manager, _ = async_get_managers(self.hass)
                try:
                    self._stop_routes = await gtfs_manager.async_get_stop_routes(stop.stop_id)
                except GtfsError:
                    errors["base"] = "cannot_connect"
                else:
                    self._selected_stop = stop
                    return await self.async_step_select_routes()

        options = [
            selector.SelectOptionDict(
                value=stop.stop_id,
                label=f"{stop.display_label} [{stop.stop_id}]",
            )
            for stop in self._found_stops.values()
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_STOP_ID): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="select_stop",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_select_routes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 3: Choose routes to monitor and enable/disable BusOne real-time."""
        assert self._selected_stop is not None
        stop = self._selected_stop

        if user_input is not None:
            selected_routes = list(user_input.get(CONF_SELECTED_ROUTES) or [])
            enable_rt = bool(user_input.get(CONF_ENABLE_REALTIME, True))
            return self.async_create_entry(
                title=stop.display_label,
                data={
                    CONF_STOP_ID: stop.stop_id,
                    CONF_STOP_CODE: stop.stop_code,
                    CONF_STOP_NAME: stop.stop_name,
                    CONF_SELECTED_ROUTES: selected_routes,
                    CONF_ENABLE_REALTIME: enable_rt,
                    CONF_MAX_UPCOMING: DEFAULT_MAX_UPCOMING,
                    CONF_REALTIME_INTERVAL: DEFAULT_UPDATE_INTERVAL_SECONDS,
                },
            )

        route_options = [
            selector.SelectOptionDict(value=r.route_id, label=r.display_label)
            for r in self._stop_routes
        ]
        default_routes = [r.route_id for r in self._stop_routes]

        fields: dict[Any, Any] = {}
        if route_options:
            fields[vol.Optional(CONF_SELECTED_ROUTES, default=default_routes)] = (
                selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=route_options,
                        multiple=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            )
        fields[vol.Optional(CONF_ENABLE_REALTIME, default=True)] = selector.BooleanSelector()

        return self.async_show_form(
            step_id="select_routes",
            data_schema=vol.Schema(fields),
            description_placeholders={"stop_name": stop.display_label},
        )


class CtmCagliariOptionsFlow(OptionsFlow):
    """Handle options for an existing CTM Cagliari Bus stop entry."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage stop options (routes filter, real-time toggle, interval, max upcoming)."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        entry = self.config_entry
        stop_id = entry.data[CONF_STOP_ID]
        gtfs_manager, _ = async_get_managers(self.hass)

        stop_routes: list[RouteInfo] = []
        try:
            await gtfs_manager.async_ensure_fresh()
            stop_routes = await gtfs_manager.async_get_stop_routes(stop_id)
        except GtfsError:
            stop_routes = []

        current_routes = list(
            entry.options.get(
                CONF_SELECTED_ROUTES,
                entry.data.get(CONF_SELECTED_ROUTES, [r.route_id for r in stop_routes]),
            )
        )
        current_rt = bool(
            entry.options.get(
                CONF_ENABLE_REALTIME,
                entry.data.get(CONF_ENABLE_REALTIME, True),
            )
        )
        current_interval = int(
            entry.options.get(
                CONF_REALTIME_INTERVAL,
                entry.data.get(CONF_REALTIME_INTERVAL, DEFAULT_UPDATE_INTERVAL_SECONDS),
            )
        )
        current_max = int(
            entry.options.get(
                CONF_MAX_UPCOMING,
                entry.data.get(CONF_MAX_UPCOMING, DEFAULT_MAX_UPCOMING),
            )
        )

        fields: dict[Any, Any] = {}
        if stop_routes:
            valid_ids = {r.route_id for r in stop_routes}
            filtered_current = [rid for rid in current_routes if rid in valid_ids]
            route_options = [
                selector.SelectOptionDict(value=r.route_id, label=r.display_label)
                for r in stop_routes
            ]
            fields[vol.Optional(CONF_SELECTED_ROUTES, default=filtered_current)] = (
                selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=route_options,
                        multiple=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            )

        fields[vol.Optional(CONF_ENABLE_REALTIME, default=current_rt)] = (
            selector.BooleanSelector()
        )
        fields[vol.Optional(CONF_REALTIME_INTERVAL, default=current_interval)] = (
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_UPDATE_INTERVAL_SECONDS,
                    max=MAX_UPDATE_INTERVAL_SECONDS,
                    step=10,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            )
        )
        fields[vol.Optional(CONF_MAX_UPCOMING, default=current_max)] = (
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_MAX_UPCOMING,
                    max=MAX_MAX_UPCOMING,
                    step=1,
                    mode=selector.NumberSelectorMode.BOX,
                )
            )
        )

        return self.async_show_form(step_id="init", data_schema=vol.Schema(fields))
