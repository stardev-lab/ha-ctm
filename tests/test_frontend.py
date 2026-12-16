"""Unit tests for built-in Lovelace card frontend registration."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from tests.ha_stubs import install_ha_stubs

install_ha_stubs()

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.ctm_cagliari.const import CARD_FILENAME, CARD_URL  # noqa: E402
from custom_components.ctm_cagliari.frontend import (  # noqa: E402
    _CARD_FILE_PATH,
    _compute_card_digest,
    async_register_frontend,
)


def test_bundled_card_file_exists_and_digest() -> None:
    assert _CARD_FILE_PATH.exists()
    assert _CARD_FILE_PATH.name == CARD_FILENAME
    content = _CARD_FILE_PATH.read_text(encoding="utf-8")
    assert "ctm-timetable-card" in content
    assert "ctm-timetable-card-editor" in content
    assert "window.customCards" in content
    assert "function escapeHtml(" in content
    assert "escapeHtml(title)" in content
    assert "escapeHtml(meta.stopCode)" in content
    assert "escapeHtml(name)" in content
    assert "const I18N = {" in content
    assert 'sourceLabel = "STATIC"' in content
    digest = _compute_card_digest()
    assert len(digest) == 12
    assert all(c in "0123456789abcdef" for c in digest)


@pytest.mark.asyncio
async def test_frontend_registration_and_idempotency(tmp_path: Path) -> None:
    hass = HomeAssistant(tmp_path)
    hass.config.components = {"frontend"}

    registered_paths: list[object] = []
    registered_urls: list[str] = []

    class _FakeHttp:
        async def async_register_static_paths(self, configs: list[object]) -> None:
            registered_paths.extend(configs)

    async def _exec_job(fn, *args):
        return fn(*args)

    hass.http = _FakeHttp()
    hass.async_add_executor_job = _exec_job

    # Provide stub modules for homeassistant.components.frontend & .http
    fe_mod = types.ModuleType("homeassistant.components.frontend")
    fe_mod.add_extra_js_url = lambda _h, url: registered_urls.append(url)
    http_mod = types.ModuleType("homeassistant.components.http")

    class _StaticPathConfig:
        def __init__(self, *, url_path: str, path: str, cache_headers: bool) -> None:
            self.url_path = url_path
            self.path = path
            self.cache_headers = cache_headers

    http_mod.StaticPathConfig = _StaticPathConfig
    sys.modules["homeassistant.components.frontend"] = fe_mod
    sys.modules["homeassistant.components.http"] = http_mod

    try:
        assert await async_register_frontend(hass) is True
        assert len(registered_paths) == 1
        assert registered_paths[0].url_path == CARD_URL  # type: ignore[attr-defined]
        assert len(registered_urls) == 1
        assert registered_urls[0].startswith(f"{CARD_URL}?v=")

        # Second call is idempotent
        assert await async_register_frontend(hass) is False
        assert len(registered_paths) == 1
        assert len(registered_urls) == 1
    finally:
        sys.modules.pop("homeassistant.components.frontend", None)
        sys.modules.pop("homeassistant.components.http", None)
