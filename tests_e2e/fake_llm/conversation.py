"""Fake LLM conversation entity."""

from collections.abc import AsyncGenerator
import logging
from typing import Any

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the agent."""
    async_add_entities([FakeLLMAgent(entry)])


class FakeLLMAgent(conversation.ConversationEntity):
    """Answers like an AI model with tool calls."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_supports_streaming = True
    _attr_supported_features = conversation.ConversationEntityFeature.CONTROL

    def __init__(self, entry: ConfigEntry) -> None:
        """Initialize."""
        self._attr_unique_id = entry.entry_id

    @property
    def supported_languages(self) -> str:
        """All languages."""
        return "*"

    async def _async_handle_message(
        self, user_input: conversation.ConversationInput, chat_log: conversation.ChatLog
    ) -> conversation.ConversationResult:
        await chat_log.async_provide_llm_data(
            user_input.as_llm_context("fake_llm"),
            llm.LLM_API_ASSIST,
            "You are a test agent.",
            user_input.extra_system_prompt,
        )

        async def stream(with_tool: bool) -> AsyncGenerator[dict[str, Any]]:
            yield {"role": "assistant"}
            if with_tool:
                # Use the name the Assist API gives the tool (namespaced since 2026.11).
                names = [t.name for t in chat_log.llm_api.tools] if chat_log.llm_api else []
                tool_name = next((n for n in names if n.endswith("HassTurnOn")), "HassTurnOn")
                yield {
                    "tool_calls": [
                        llm.ToolInput(tool_name=tool_name, tool_args={"name": "Lenas Lampe"})
                    ]
                }
            else:
                yield {"content": "Warum "}
                yield {"content": "nicht?"}

        with_tool = "witz" not in user_input.text.lower()
        async for content in chat_log.async_add_delta_content_stream(
            self.entity_id, stream(with_tool)
        ):
            if isinstance(content, conversation.ToolResultContent) and content.result.error:
                # Shown by run_e2e.py when a check fails.
                _LOGGER.error(
                    "Tool %s failed: %s (available: %s)",
                    content.tool_name,
                    content.result.data,
                    [tool.name for tool in chat_log.llm_api.tools] if chat_log.llm_api else None,
                )
        if with_tool:

            async def final() -> AsyncGenerator[dict[str, Any]]:
                yield {"role": "assistant"}
                yield {"content": "Ist an."}

            async for _ in chat_log.async_add_delta_content_stream(self.entity_id, final()):
                pass
        return conversation.async_get_result_from_chat_log(user_input, chat_log)
