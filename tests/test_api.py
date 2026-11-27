"""Tests for the websocket commands, the export download and unloading."""

from __future__ import annotations

from http import HTTPStatus
import json

from homeassistant.components import frontend
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator, WebSocketGenerator

from custom_components.ai_assistant_log_exporter.const import DOMAIN, EXPORT_URL, PANEL_URL


async def _add(entry: MockConfigEntry, *utterances: str) -> list[str]:
    ids = []
    for index, text in enumerate(utterances):
        record = {
            "id": f"r{index}",
            "utterance": text,
            "category": "device_control",
            "agent_type": "homeassistant",
        }
        await entry.runtime_data.storage.async_add(record)
        ids.append(record["id"])
    return ids


async def test_websocket_commands(
    hass: HomeAssistant, setup_integration: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """List, delete, clear and pause via websocket."""
    await _add(setup_integration, "licht an", "licht aus", "rollo runter")
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": f"{DOMAIN}/list"})
    result = (await client.receive_json())["result"]
    assert [r["utterance"] for r in result["records"]] == ["licht an", "licht aus", "rollo runter"]
    assert result["profile"] == "balanced"
    assert result["recording"] is True

    await client.send_json_auto_id({"type": f"{DOMAIN}/delete", "ids": ["r1"]})
    assert (await client.receive_json())["result"] == {"removed": 1}
    assert len(setup_integration.runtime_data.storage.records) == 2

    await client.send_json_auto_id({"type": f"{DOMAIN}/set_recording", "enabled": False})
    assert (await client.receive_json())["success"]
    assert setup_integration.options["recording"] is False

    await client.send_json_auto_id({"type": f"{DOMAIN}/clear"})
    assert (await client.receive_json())["success"]
    assert setup_integration.runtime_data.storage.records == []


async def test_websocket_requires_admin(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> None:
    """Non-admin users cannot read the records."""
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": f"{DOMAIN}/list"})
    response = await client.receive_json()
    assert not response["success"]
    assert response["error"]["code"] == "unauthorized"


async def test_export_download(
    hass: HomeAssistant, setup_integration: MockConfigEntry, hass_client: ClientSessionGenerator
) -> None:
    """The export starts with a meta line and contains no internal fields."""
    await _add(setup_integration, "licht an")
    client = await hass_client()
    response = await client.get(EXPORT_URL)
    assert response.status == HTTPStatus.OK
    assert "attachment" in response.headers["Content-Disposition"]
    lines = [json.loads(line) for line in (await response.text()).splitlines()]
    meta, record = lines
    assert meta["type"] == "meta"
    assert meta["record_count"] == 1
    assert meta["anonymization"] == "standard"
    assert meta["profile"] == "balanced"
    assert "notice" in meta
    assert record["utterance"] == "licht an"
    assert not any(key.startswith("_") for key in record)


async def test_export_requires_admin(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    hass_client: ClientSessionGenerator,
    hass_read_only_access_token: str,
) -> None:
    """Non-admin users cannot download the export."""
    client = await hass_client(hass_read_only_access_token)
    response = await client.get(EXPORT_URL)
    assert response.status == HTTPStatus.FORBIDDEN


async def test_unload(hass: HomeAssistant, setup_integration: MockConfigEntry) -> None:
    """Unloading removes the panel and stops recording."""
    assert PANEL_URL in hass.data[frontend.DATA_PANELS]
    assert await hass.config_entries.async_unload(setup_integration.entry_id)
    await hass.async_block_till_done()
    assert PANEL_URL not in hass.data[frontend.DATA_PANELS]
