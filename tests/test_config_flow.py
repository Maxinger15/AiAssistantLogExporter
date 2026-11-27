"""Tests for the config and options flow."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ai_assistant_log_exporter.const import (
    CONF_BLOCKED_WORDS,
    CONF_CATEGORIES,
    CONF_PROFILE,
    CONF_RECORDING,
    CONF_STRICT_MODE,
    DEFAULT_OPTIONS,
    DOMAIN,
    PROFILE_PRESETS,
)


async def test_user_flow_requires_consent(hass: HomeAssistant, tmp_path) -> None:
    """The entry is only created after consent."""
    hass.config.config_dir = str(tmp_path)
    assert await async_setup_component(hass, "homeassistant", {})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"consent": False})
    assert result["errors"] == {"base": "consent_required"}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"consent": True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == DEFAULT_OPTIONS


async def test_simple_options(hass: HomeAssistant, setup_integration: MockConfigEntry) -> None:
    """Choosing a profile in the simple view applies its preset."""
    result = await hass.config_entries.options.async_init(setup_integration.entry_id)
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_RECORDING: True, CONF_PROFILE: "smart_home", "show_advanced": False},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    options = setup_integration.options
    assert options[CONF_PROFILE] == "smart_home"
    assert options[CONF_CATEGORIES] == PROFILE_PRESETS["smart_home"][CONF_CATEGORIES]
    assert "show_advanced" not in options


async def test_advanced_options_become_custom(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Changing details makes the profile custom; matching details keep it."""
    result = await hass.config_entries.options.async_init(setup_integration.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_RECORDING: True, CONF_PROFILE: "balanced", "show_advanced": True}
    )
    assert result["step_id"] == "advanced"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_CATEGORIES: ["device_control"],
            "agent_filter": "all",
            "strip_list_items": True,
            CONF_BLOCKED_WORDS: [" Tresor ", ""],
            CONF_STRICT_MODE: True,
            "max_entries": 1000,
            "retention_days": 30,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    options = setup_integration.options
    assert options[CONF_PROFILE] == "custom"
    assert options[CONF_BLOCKED_WORDS] == ["Tresor"]
    assert options["excluded_areas"] == []
    assert options[CONF_STRICT_MODE] is True
    assert setup_integration.runtime_data.storage.max_entries == 1000

    # The simple view now offers "custom"; choosing a standard profile resets details.
    result = await hass.config_entries.options.async_init(setup_integration.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_RECORDING: True, CONF_PROFILE: "balanced", "show_advanced": False}
    )
    options = setup_integration.options
    assert options[CONF_PROFILE] == "balanced"
    assert options[CONF_CATEGORIES] == PROFILE_PRESETS["balanced"][CONF_CATEGORIES]
    # Not part of a profile, so kept.
    assert options[CONF_BLOCKED_WORDS] == ["Tresor"]
    assert options[CONF_STRICT_MODE] is True
