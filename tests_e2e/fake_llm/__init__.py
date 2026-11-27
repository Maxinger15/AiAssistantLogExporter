"""A fake LLM conversation agent for end-to-end tests.

It behaves like the conversation agents of AI integrations: it hands the Assist API
to the chat log, streams a tool call, lets Home Assistant run it and then streams
a final answer. Requests containing "witz" get an answer without any tool call.
"""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the agent."""
    await hass.config_entries.async_forward_entry_setups(entry, [Platform.CONVERSATION])
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the agent."""
    return await hass.config_entries.async_unload_platforms(entry, [Platform.CONVERSATION])
