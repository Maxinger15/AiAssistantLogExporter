"""Config flow for the fake LLM agent."""

from homeassistant.config_entries import ConfigFlow


class FakeLLMConfigFlow(ConfigFlow, domain="fake_llm"):
    """Create the entry without questions."""

    async def async_step_user(self, user_input=None):
        """Create the entry."""
        return self.async_create_entry(title="Fake LLM", data={})
