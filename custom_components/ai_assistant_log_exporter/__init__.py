"""AI Assistant Log Exporter: record pseudonymized Assist usage for training data."""

from __future__ import annotations

import logging
from pathlib import Path

from awesomeversion import AwesomeVersion
from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import websocket_api
from .const import (
    CONF_MAX_ENTRIES,
    CONF_RETENTION_DAYS,
    DEFAULT_MAX_ENTRIES,
    DEFAULT_RETENTION_DAYS,
    DOMAIN,
    MIN_HA_VERSION,
    PANEL_URL,
    STATIC_URL,
    VERSION,
)
from .http import ExportView
from .recorder import Recorder
from .storage import RecordStorage

_LOGGER = logging.getLogger(__name__)

type LogExporterConfigEntry = ConfigEntry[Recorder]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the parts that live as long as Home Assistant runs."""
    websocket_api.async_register(hass)
    hass.http.register_view(ExportView())
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                STATIC_URL,
                str(Path(__file__).parent / "frontend"),
                cache_headers=False,
            )
        ]
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: LogExporterConfigEntry) -> bool:
    """Set up the recorder and the panel."""
    if AwesomeVersion(HA_VERSION) < AwesomeVersion(MIN_HA_VERSION):
        # Older versions do not announce messages of AI agents in the chat log,
        # so only requests handled by Home Assistant itself would be recorded.
        _LOGGER.warning(
            "AI Assistant Log Exporter needs Home Assistant %s or newer; "
            "requests answered by AI models are not recorded on %s",
            MIN_HA_VERSION,
            HA_VERSION,
        )
    storage = RecordStorage(
        hass,
        int(entry.options.get(CONF_MAX_ENTRIES, DEFAULT_MAX_ENTRIES)),
        int(entry.options.get(CONF_RETENTION_DAYS, DEFAULT_RETENTION_DAYS)),
    )
    await storage.async_load()
    recorder = Recorder(hass, entry, storage)
    await recorder.async_start()
    entry.runtime_data = recorder

    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name="ai-assistant-log-panel",
        sidebar_title="AI Logs",
        sidebar_icon="mdi:text-box-search-outline",
        module_url=f"{STATIC_URL}/panel.js?v={VERSION}",
        require_admin=True,
        config={"entry_id": entry.entry_id},
    )
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: LogExporterConfigEntry) -> None:
    """Apply changed options without a reload; the recorder reads them live."""
    recorder = entry.runtime_data
    await recorder.storage.async_set_limits(
        int(entry.options.get(CONF_MAX_ENTRIES, DEFAULT_MAX_ENTRIES)),
        int(entry.options.get(CONF_RETENTION_DAYS, DEFAULT_RETENTION_DAYS)),
    )
    recorder.invalidate_context()


async def async_unload_entry(hass: HomeAssistant, entry: LogExporterConfigEntry) -> bool:
    """Stop recording and remove the panel."""
    await entry.runtime_data.async_stop()
    frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
    return True
