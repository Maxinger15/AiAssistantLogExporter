"""Config and options flow: simple view first, details on request."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    AreaSelector,
    AreaSelectorConfig,
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)
import probatio

from .const import (
    AGENT_FILTERS,
    ALL_CATEGORIES,
    CONF_AGENT_FILTER,
    CONF_BLOCKED_WORDS,
    CONF_CATEGORIES,
    CONF_CONSENT,
    CONF_EXCLUDED_AREAS,
    CONF_MAX_ENTRIES,
    CONF_PROFILE,
    CONF_RECORDING,
    CONF_RETENTION_DAYS,
    CONF_SHOW_ADVANCED,
    CONF_STRICT_MODE,
    CONF_STRIP_LIST_ITEMS,
    DEFAULT_OPTIONS,
    DOMAIN,
    PROFILE_CUSTOM,
    PROFILE_PRESETS,
    STANDARD_PROFILES,
)
from .filters import profile_for


class LogExporterConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the integration after an explicit opt-in."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show what is recorded and ask for consent."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_CONSENT):
                return self.async_create_entry(
                    title="AI Assistant Log Exporter", data={}, options=dict(DEFAULT_OPTIONS)
                )
            errors["base"] = "consent_required"
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {probatio.Required(CONF_CONSENT, default=False): BooleanSelector()}
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return LogExporterOptionsFlow()


class LogExporterOptionsFlow(OptionsFlow):
    """Simple settings first; detailed filters only when asked for."""

    def __init__(self) -> None:
        """Initialize the flow."""
        self._options: dict[str, Any] = {}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Simple view: recording, profile, and whether to show the details."""
        current = {**DEFAULT_OPTIONS, **self.config_entry.options}
        current_profile = profile_for(current)

        if user_input is not None:
            options = {**current, CONF_RECORDING: user_input[CONF_RECORDING]}
            profile = user_input[CONF_PROFILE]
            if profile in STANDARD_PROFILES:
                options.update(PROFILE_PRESETS[profile])
            options[CONF_PROFILE] = profile
            self._options = options
            if user_input.get(CONF_SHOW_ADVANCED):
                return await self.async_step_advanced()
            return self.async_create_entry(data=options)

        profiles = list(STANDARD_PROFILES)
        if current_profile == PROFILE_CUSTOM:
            profiles.append(PROFILE_CUSTOM)
        schema = probatio.Schema(
            {
                probatio.Required(
                    CONF_RECORDING, default=current[CONF_RECORDING]
                ): BooleanSelector(),
                probatio.Required(CONF_PROFILE, default=current_profile): SelectSelector(
                    SelectSelectorConfig(
                        options=profiles,
                        mode=SelectSelectorMode.LIST,
                        translation_key=CONF_PROFILE,
                    )
                ),
                probatio.Required(CONF_SHOW_ADVANCED, default=False): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

    async def async_step_advanced(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Detailed filters, prefilled with the values of the chosen profile."""
        options = self._options
        if user_input is not None:
            options = {
                **options,
                CONF_EXCLUDED_AREAS: [],
                CONF_BLOCKED_WORDS: [],
                **user_input,
            }
            options[CONF_BLOCKED_WORDS] = [
                w.strip() for w in options.get(CONF_BLOCKED_WORDS, []) if w and w.strip()
            ]
            options[CONF_MAX_ENTRIES] = int(options[CONF_MAX_ENTRIES])
            options[CONF_RETENTION_DAYS] = int(options[CONF_RETENTION_DAYS])
            options[CONF_PROFILE] = profile_for(options)
            return self.async_create_entry(data=options)

        schema = probatio.Schema(
            {
                probatio.Required(
                    CONF_CATEGORIES, default=options[CONF_CATEGORIES]
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=list(ALL_CATEGORIES),
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                        translation_key=CONF_CATEGORIES,
                    )
                ),
                probatio.Required(
                    CONF_AGENT_FILTER, default=options[CONF_AGENT_FILTER]
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=list(AGENT_FILTERS),
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key=CONF_AGENT_FILTER,
                    )
                ),
                probatio.Required(
                    CONF_STRIP_LIST_ITEMS, default=options[CONF_STRIP_LIST_ITEMS]
                ): BooleanSelector(),
                # suggested_value instead of default: a cleared field must stay empty.
                probatio.Optional(
                    CONF_EXCLUDED_AREAS,
                    description={"suggested_value": options[CONF_EXCLUDED_AREAS]},
                ): AreaSelector(AreaSelectorConfig(multiple=True)),
                probatio.Optional(
                    CONF_BLOCKED_WORDS,
                    description={"suggested_value": options[CONF_BLOCKED_WORDS]},
                ): TextSelector(TextSelectorConfig(multiple=True)),
                probatio.Required(
                    CONF_STRICT_MODE, default=options[CONF_STRICT_MODE]
                ): BooleanSelector(),
                probatio.Required(
                    CONF_MAX_ENTRIES, default=options[CONF_MAX_ENTRIES]
                ): NumberSelector(
                    NumberSelectorConfig(min=100, max=100000, step=100, mode=NumberSelectorMode.BOX)
                ),
                probatio.Required(
                    CONF_RETENTION_DAYS, default=options[CONF_RETENTION_DAYS]
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0,
                        max=3650,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="d",
                    )
                ),
            }
        )
        return self.async_show_form(step_id="advanced", data_schema=schema)
