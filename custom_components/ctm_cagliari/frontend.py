"""Frontend static resource registration for the built-in CTM Split-Flap Lovelace card.

Serves the bundled ES module from the integration package and registers it
with Home Assistant's frontend via `add_extra_js_url` using a content SHA-256
digest query parameter for automatic cache busting across updates.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Event, HomeAssistant

from .const import CARD_FILENAME, CARD_URL, DOMAIN

_LOGGER = logging.getLogger(__name__)
_FRONTEND_REGISTERED_KEY = "frontend_registered"
_FRONTEND_LISTENER_KEY = "frontend_listener_registered"
_CARD_FILE_PATH = Path(__file__).parent / "frontend" / CARD_FILENAME


def _compute_card_digest() -> str | None:
    """Return a short SHA-256 hex digest of the bundled card module, or None if missing."""
    if not _CARD_FILE_PATH.exists():
        return None
    return hashlib.sha256(_CARD_FILE_PATH.read_bytes()).hexdigest()[:12]


async def async_register_frontend(hass: HomeAssistant) -> bool:
    """Register the Lovelace card static path and frontend JS module once."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if domain_data.get(_FRONTEND_REGISTERED_KEY):
        return False

    http = getattr(hass, "http", None)
    components = getattr(hass.config, "components", set())
    if http is None:
        return False

    if "frontend" not in components:
        if not domain_data.get(_FRONTEND_LISTENER_KEY) and hasattr(hass, "bus"):
            domain_data[_FRONTEND_LISTENER_KEY] = True

            async def _on_started(_event: Event) -> None:
                await async_register_frontend(hass)

            hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _on_started)
        return False

    try:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig

        digest = await hass.async_add_executor_job(_compute_card_digest)
        if digest is None:
            return False
        await http.async_register_static_paths(
            [
                StaticPathConfig(
                    url_path=CARD_URL,
                    path=str(_CARD_FILE_PATH),
                    cache_headers=True,
                )
            ]
        )
        add_extra_js_url(hass, f"{CARD_URL}?v={digest}")
        domain_data[_FRONTEND_REGISTERED_KEY] = True
        _LOGGER.info("Registered CTM Cagliari Lovelace card at %s?v=%s", CARD_URL, digest)
        return True
    except Exception as err:  # pragma: no cover - depends on live HA frontend
        _LOGGER.warning("Failed to register CTM Cagliari Lovelace card: %s", err)
        return False
