"""Minimal Home Assistant (and voluptuous) stubs for offline unit testing."""

from __future__ import annotations

import sys
import tempfile
import types
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Generic, TypeVar

T = TypeVar("T")


def install_ha_stubs() -> None:
    """Register minimal `homeassistant.*` (and `voluptuous` if absent) stub modules."""
    if "voluptuous" not in sys.modules:
        try:
            import voluptuous  # noqa: F401
        except ImportError:
            vol = types.ModuleType("voluptuous")

            class _Marker:
                def __init__(self, schema: Any, default: Any = None) -> None:
                    self.schema = schema
                    self.default = default

                def __hash__(self) -> int:
                    return hash((type(self).__name__, self.schema))

                def __eq__(self, other: object) -> bool:
                    return isinstance(other, _Marker) and self.schema == other.schema

            class Required(_Marker):
                pass

            class Optional(_Marker):
                pass

            class Schema:
                def __init__(self, schema: Any) -> None:
                    self.schema = schema

                def __call__(self, data: Any) -> Any:
                    return data

            vol.Required = Required
            vol.Optional = Optional
            vol.Schema = Schema
            sys.modules["voluptuous"] = vol

    if "homeassistant" in sys.modules:
        return

    def _mod(name: str) -> types.ModuleType:
        m = types.ModuleType(name)
        sys.modules[name] = m
        return m

    ha = _mod("homeassistant")
    core = _mod("homeassistant.core")
    const = _mod("homeassistant.const")
    cfg_entries = _mod("homeassistant.config_entries")
    helpers = _mod("homeassistant.helpers")
    aiohttp_mod = _mod("homeassistant.helpers.aiohttp_client")
    dev_reg = _mod("homeassistant.helpers.device_registry")
    ent_plat = _mod("homeassistant.helpers.entity_platform")
    selector_mod = _mod("homeassistant.helpers.selector")
    coord_mod = _mod("homeassistant.helpers.update_coordinator")
    components = _mod("homeassistant.components")
    diag_mod = _mod("homeassistant.components.diagnostics")
    sensor_mod = _mod("homeassistant.components.sensor")

    def _async_redact_data(data: Any, to_redact: set[str]) -> Any:
        if isinstance(data, dict):
            return {
                k: ("**REDACTED**" if k in to_redact else _async_redact_data(v, to_redact))
                for k, v in data.items()
            }
        if isinstance(data, list):
            return [_async_redact_data(item, to_redact) for item in data]
        return data

    diag_mod.async_redact_data = _async_redact_data

    class _Config:
        def __init__(self, config_dir: Path | None = None) -> None:
            self._dir = config_dir or Path(tempfile.mkdtemp(prefix="ha_ctm_test_"))
            self.latitude = 39.2238
            self.longitude = 9.1217
            self.language = "it"
            self.location_name = "Cagliari"

        def path(self, *parts: str) -> str:
            return str(self._dir.joinpath(*parts))

        def cache_path(self, *parts: str) -> str:
            return str(self._dir.joinpath(".cache", *parts))

    class _ConfigEntriesManager:
        def __init__(self) -> None:
            self.forwarded: list[tuple[Any, list[Any]]] = []
            self.unloaded: list[tuple[Any, list[Any]]] = []
            self.reloaded: list[str] = []

        async def async_forward_entry_setups(self, entry: Any, platforms: list[Any]) -> None:
            self.forwarded.append((entry, list(platforms)))

        async def async_unload_platforms(self, entry: Any, platforms: list[Any]) -> bool:
            self.unloaded.append((entry, list(platforms)))
            return True

        async def async_reload(self, entry_id: str) -> None:
            self.reloaded.append(entry_id)

    class HomeAssistant:
        def __init__(self, config_dir: Path | None = None) -> None:
            self.data: dict[str, Any] = {}
            self.config = _Config(config_dir)
            self.config_entries = _ConfigEntriesManager()

    core.HomeAssistant = HomeAssistant
    core.Event = Any
    core.callback = lambda fn: fn

    class Platform(StrEnum):
        SENSOR = "sensor"

    class EntityCategory(StrEnum):
        CONFIG = "config"
        DIAGNOSTIC = "diagnostic"

    const.Platform = Platform
    const.EntityCategory = EntityCategory
    const.EVENT_HOMEASSISTANT_STARTED = "homeassistant_started"
    const.UnitOfTime = types.SimpleNamespace(SECONDS="s", MINUTES="min", HOURS="h")

    class AbortFlow(Exception):
        def __init__(self, reason: str) -> None:
            super().__init__(reason)
            self.reason = reason

    class ConfigEntry(Generic[T]):
        def __init__(
            self,
            entry_id: str = "test_entry",
            title: str = "2168 — Diaz (Cronta)",
            data: dict[str, Any] | None = None,
            options: dict[str, Any] | None = None,
            unique_id: str | None = None,
        ) -> None:
            self.entry_id = entry_id
            self.title = title
            self.data = data or {}
            self.options = options or {}
            self.unique_id = unique_id
            self.runtime_data: Any = None
            self._unload_callbacks: list[Any] = []
            self._update_listeners: list[Any] = []

        def async_on_unload(self, func: Any) -> None:
            self._unload_callbacks.append(func)

        def add_update_listener(self, listener: Any) -> Any:
            self._update_listeners.append(listener)
            return lambda: self._update_listeners.remove(listener)

    class ConfigFlow:
        def __init_subclass__(cls, domain: str | None = None, **kwargs: Any) -> None:
            super().__init_subclass__(**kwargs)
            cls.DOMAIN = domain

        hass: Any = None
        _unique_id: str | None = None
        _existing_unique_ids: set[str] = set()

        async def async_set_unique_id(self, unique_id: str | None) -> None:
            self._unique_id = unique_id

        def _abort_if_unique_id_configured(self) -> None:
            if self._unique_id and self._unique_id in self._existing_unique_ids:
                raise AbortFlow("already_configured")

        def async_show_form(
            self,
            *,
            step_id: str,
            data_schema: Any = None,
            errors: dict[str, str] | None = None,
            description_placeholders: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
                "description_placeholders": description_placeholders or {},
            }

        def async_create_entry(
            self,
            *,
            title: str,
            data: dict[str, Any],
        ) -> dict[str, Any]:
            return {
                "type": "create_entry",
                "title": title,
                "data": data,
            }

    class OptionsFlow:
        hass: Any = None
        config_entry: ConfigEntry

        def async_show_form(
            self,
            *,
            step_id: str,
            data_schema: Any = None,
            errors: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }

        def async_create_entry(
            self,
            *,
            title: str,
            data: dict[str, Any],
        ) -> dict[str, Any]:
            return {
                "type": "create_entry",
                "title": title,
                "data": data,
            }

    cfg_entries.AbortFlow = AbortFlow
    cfg_entries.ConfigEntry = ConfigEntry
    cfg_entries.ConfigFlow = ConfigFlow
    cfg_entries.ConfigFlowResult = dict[str, Any]
    cfg_entries.OptionsFlow = OptionsFlow

    aiohttp_mod.async_get_clientsession = lambda hass: None

    class DeviceEntryType(StrEnum):
        SERVICE = "service"

    class DeviceInfo(dict):
        pass

    dev_reg.DeviceEntryType = DeviceEntryType
    dev_reg.DeviceInfo = DeviceInfo
    ent_plat.AddEntitiesCallback = Any

    # Selector stubs
    class _StubSelector:
        def __init__(self, config: Any = None) -> None:
            self.config = config

    class SelectOptionDict(dict):
        def __init__(self, *, value: str, label: str) -> None:
            super().__init__(value=value, label=label)

    selector_mod.SelectOptionDict = SelectOptionDict
    selector_mod.TextSelector = _StubSelector
    selector_mod.TextSelectorConfig = lambda **kw: kw
    selector_mod.TextSelectorType = types.SimpleNamespace(TEXT="text")
    selector_mod.SelectSelector = _StubSelector
    selector_mod.SelectSelectorConfig = lambda **kw: kw
    selector_mod.SelectSelectorMode = types.SimpleNamespace(DROPDOWN="dropdown")
    selector_mod.BooleanSelector = _StubSelector
    selector_mod.NumberSelector = _StubSelector
    selector_mod.NumberSelectorConfig = lambda **kw: kw
    selector_mod.NumberSelectorMode = types.SimpleNamespace(BOX="box")

    class UpdateFailed(Exception):
        pass

    class DataUpdateCoordinator(Generic[T]):
        def __init__(
            self,
            hass: Any,
            logger: Any,
            *,
            name: str,
            config_entry: Any = None,
            update_interval: Any = None,
        ) -> None:
            self.hass = hass
            self.logger = logger
            self.name = name
            self.config_entry = config_entry
            self.update_interval = update_interval
            self.data: Any = None

        async def async_refresh(self) -> None:
            self.data = await self._async_update_data()

        async def async_config_entry_first_refresh(self) -> None:
            self.data = await self._async_update_data()

    class CoordinatorEntity(Generic[T]):
        def __init__(self, coordinator: T) -> None:
            self.coordinator = coordinator
            self.hass = getattr(coordinator, "hass", None)

    coord_mod.DataUpdateCoordinator = DataUpdateCoordinator
    coord_mod.CoordinatorEntity = CoordinatorEntity
    coord_mod.UpdateFailed = UpdateFailed

    class SensorDeviceClass(StrEnum):
        TIMESTAMP = "timestamp"
        ENUM = "enum"
        DURATION = "duration"

    class SensorStateClass(StrEnum):
        MEASUREMENT = "measurement"

    @dataclass(frozen=True, kw_only=True)
    class SensorEntityDescription:
        key: str
        translation_key: str | None = None
        device_class: Any = None
        state_class: Any = None
        native_unit_of_measurement: str | None = None
        icon: str | None = None

    class SensorEntity:
        pass

    sensor_mod.SensorDeviceClass = SensorDeviceClass
    sensor_mod.SensorStateClass = SensorStateClass
    sensor_mod.SensorEntityDescription = SensorEntityDescription
    sensor_mod.SensorEntity = SensorEntity

    _ = (ha, helpers, components)
