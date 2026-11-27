"""Websocket commands for the panel."""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
import probatio

from .const import (
    CONF_PROFILE,
    CONF_RECORDING,
    DOMAIN,
)
from .filters import profile_for
from .recorder import Recorder


def _recorder(hass: HomeAssistant) -> Recorder | None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the websocket commands."""
    websocket_api.async_register_command(hass, ws_list)
    websocket_api.async_register_command(hass, ws_delete)
    websocket_api.async_register_command(hass, ws_clear)
    websocket_api.async_register_command(hass, ws_set_recording)


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/list"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_list(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return all records and the current settings."""
    if (recorder := _recorder(hass)) is None:
        connection.send_error(msg["id"], "not_loaded", "Integration not loaded")
        return
    await recorder.storage.async_prune()
    options = recorder.options
    connection.send_result(
        msg["id"],
        {
            "records": recorder.storage.records,
            "recording": options.get(CONF_RECORDING, True),
            "profile": options.get(CONF_PROFILE) or profile_for(options),
            "anonymization": recorder.anonymization_mode,
            "entry_id": recorder.entry.entry_id,
        },
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/delete",
        probatio.Required("ids"): [str],
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete records."""
    if (recorder := _recorder(hass)) is None:
        connection.send_error(msg["id"], "not_loaded", "Integration not loaded")
        return
    removed = await recorder.storage.async_delete(msg["ids"])
    connection.send_result(msg["id"], {"removed": removed})


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/clear"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_clear(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete all records."""
    if (recorder := _recorder(hass)) is None:
        connection.send_error(msg["id"], "not_loaded", "Integration not loaded")
        return
    await recorder.storage.async_clear()
    connection.send_result(msg["id"], {})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_recording",
        probatio.Required("enabled"): bool,
    }
)
@websocket_api.require_admin
@callback
def ws_set_recording(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Pause or resume recording."""
    if (recorder := _recorder(hass)) is None:
        connection.send_error(msg["id"], "not_loaded", "Integration not loaded")
        return
    hass.config_entries.async_update_entry(
        recorder.entry,
        options={**recorder.entry.options, CONF_RECORDING: msg["enabled"]},
    )
    connection.send_result(msg["id"], {"recording": msg["enabled"]})
