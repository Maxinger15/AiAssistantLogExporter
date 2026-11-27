"""Tests for recording turns from the real conversation chat log."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from awesomeversion import AwesomeVersion
from homeassistant.components.conversation import ConversationInput
from homeassistant.components.conversation.chat_log import (
    AssistantContent,
    ToolResultContent,
    async_get_chat_log,
)
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    chat_session,
    entity_registry as er,
    intent,
    llm,
)
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.ai_assistant_log_exporter.const import (
    CONF_CATEGORIES,
    CONF_EXCLUDED_AREAS,
    CONF_PROFILE,
    CONF_RECORDING,
    CONF_STRICT_MODE,
    PROFILE_PRESETS,
    PROFILE_SHARE_ALL,
)

LOCAL = "conversation.home_assistant"
LLM = "conversation.openai"


@pytest.fixture
async def house(hass: HomeAssistant) -> dict[str, Any]:
    """Create an area named after a person, a light in it and the person."""
    hass.config.language = "de"
    areas = ar.async_get(hass)
    lena_room = areas.async_create("Lenas Zimmer")
    bedroom = areas.async_create("Schlafzimmer")
    entities = er.async_get(hass)
    light = entities.async_get_or_create(
        "light", "test", "lamp1", suggested_object_id="lenas_lampe"
    )
    entities.async_update_entity(light.entity_id, area_id=lena_room.id)
    hass.states.async_set(light.entity_id, "off", {"friendly_name": "Lenas Lampe"})
    hass.states.async_set("person.lena", "home", {"friendly_name": "Lena"})
    entities.async_get_or_create(
        "conversation", "openai_conversation", "agent1", suggested_object_id="openai"
    )
    return {"lena_room": lena_room, "bedroom": bedroom, "light": light.entity_id}


def intent_result(code: intent.IntentResponseErrorCode | None = None) -> llm.ToolResult:
    """Return a tool result like the default agent produces it."""
    response = intent.IntentResponse(language="de")
    if code:
        response.async_set_error(code, "Fehler")
    else:
        response.async_set_speech("Erledigt")
    return llm.ToolResult(data=llm.IntentResponseDict(response))


async def run_turn(
    hass: HomeAssistant,
    text: str,
    agent_id: str,
    tool: tuple[str, dict[str, Any], llm.ToolResult] | None = None,
    answer: str = "Erledigt",
    conversation_id: str | None = None,
) -> str:
    """Play one turn through the real chat log, as an agent would."""
    with (
        chat_session.async_get_chat_session(hass, conversation_id) as session,
        async_get_chat_log(
            hass,
            session,
            ConversationInput(
                text=text,
                context=Context(),
                conversation_id=session.conversation_id,
                device_id=None,
                satellite_id=None,
                language="de",
                agent_id=agent_id,
            ),
        ) as chat_log,
    ):
        if tool:
            tool_input = llm.ToolInput(tool_name=tool[0], tool_args=tool[1], external=True)
            chat_log.async_add_assistant_content_without_tools(
                AssistantContent(agent_id=agent_id, tool_calls=[tool_input])
            )
            chat_log.async_add_assistant_content_without_tools(
                ToolResultContent(
                    agent_id=agent_id,
                    tool_call_id=tool_input.id,
                    tool_name=tool[0],
                    result=tool[2],
                )
            )
        chat_log.async_add_assistant_content_without_tools(
            AssistantContent(agent_id=agent_id, content=answer)
        )
        conversation = session.conversation_id
    await finish_turns(hass)
    return conversation


async def finish_turns(hass: HomeAssistant) -> None:
    """Let the recorder notice that the turn has ended and store it."""
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)


def records(entry: MockConfigEntry) -> list[dict[str, Any]]:
    """Return the stored records."""
    return entry.runtime_data.storage.records


async def set_options(hass: HomeAssistant, entry: MockConfigEntry, **changes: Any) -> None:
    """Change options like the options flow does."""
    hass.config_entries.async_update_entry(entry, options={**entry.options, **changes})
    await hass.async_block_till_done()


async def test_local_intent_is_recorded(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """A matched local intent is recorded, pseudonymized, with intent and slots."""
    await run_turn(
        hass,
        "Mach in Lenas Zimmer das Licht auf 30 Prozent",
        LOCAL,
        ("HassLightSet", {"area": "Lenas Zimmer", "brightness": 30}, intent_result()),
    )
    [record] = records(setup_integration)
    first = setup_integration.runtime_data._mapping["tokens"]["lena"]
    assert record["utterance"] == f"Mach in {first}s Zimmer das Licht auf 30 Prozent"
    assert record["category"] == "device_control"
    assert record["handled_by"] == "local_intent"
    assert record["agent_type"] == "homeassistant"
    assert record["result"] == "action_done"
    assert record["error_code"] is None
    assert record["anonymization"] == "standard"
    assert record["tool_calls"] == [
        {
            "name": "HassLightSet",
            "args": {"area": f"{first}s Zimmer", "brightness": 30},
            "external": True,
        }
    ]
    assert record["spans"][0]["type"] == "area"
    assert record["turn"] == 1
    assert "lena" not in str({k: v for k, v in record.items() if k != "spans"}).lower()


async def test_not_understood(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """A local turn without an intent is recorded as not understood."""
    await run_turn(
        hass, "Mach den Flux-Kompensator an", LOCAL, answer="Das habe ich nicht verstanden"
    )
    [record] = records(setup_integration)
    assert record["category"] == "not_understood"
    assert record["result"] == "error"
    assert record["error_code"] == "unrecognized"


async def test_no_valid_targets(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """An intent without matching devices counts as not understood."""
    await run_turn(
        hass,
        "Schalte die Garage an",
        LOCAL,
        (
            "HassTurnOn",
            {"area": "Garage"},
            intent_result(intent.IntentResponseErrorCode.NO_VALID_TARGETS),
        ),
    )
    [record] = records(setup_integration)
    assert record["category"] == "not_understood"
    assert record["error_code"] == "no_valid_targets"


async def test_free_chat_filtered_by_default(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """Free LLM conversations are only recorded when enabled."""
    await run_turn(hass, "Erzähl mir einen Witz", LLM, answer="Ein Witz")
    assert records(setup_integration) == []

    await set_options(
        hass, setup_integration, **PROFILE_PRESETS[PROFILE_SHARE_ALL], profile=PROFILE_SHARE_ALL
    )
    await run_turn(hass, "Erzähl mir noch einen Witz", LLM, answer="Noch ein Witz")
    [record] = records(setup_integration)
    assert record["category"] == "free_chat"
    assert record["handled_by"] == "llm"
    assert record["agent_type"] == "openai_conversation"
    assert record["result"] == "answer"
    assert record["response_chars"] == len("Noch ein Witz")


async def test_list_items_are_removed(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """List contents are replaced even when lists are recorded."""
    await set_options(
        hass, setup_integration, **PROFILE_PRESETS[PROFILE_SHARE_ALL], profile=PROFILE_SHARE_ALL
    )
    await run_turn(
        hass,
        "Setz Kopfschmerztabletten auf die Einkaufsliste",
        LOCAL,
        (
            "HassListAddItem",
            {"item": "Kopfschmerztabletten", "name": "Einkaufsliste"},
            intent_result(),
        ),
    )
    [record] = records(setup_integration)
    assert record["utterance"] == "Setz <item> auf die Einkaufsliste"
    assert record["tool_calls"][0]["args"]["item"] == "<item>"
    assert record["category"] == "lists_todos"


async def test_retry_is_marked(
    hass: HomeAssistant,
    house: dict[str, Any],
    setup_integration: MockConfigEntry,
) -> None:
    """A failed turn followed quickly by another one is marked as retried."""
    await run_turn(hass, "Mach das Lich an", LOCAL, answer="Nicht verstanden")
    await run_turn(
        hass, "Mach das Licht an", LOCAL, ("HassTurnOn", {"name": "Licht"}, intent_result())
    )
    first, second = records(setup_integration)
    assert first["retry_within_30s"] is True
    assert second["retry_within_30s"] is False


async def test_recording_off(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """Nothing is stored while recording is paused."""
    await set_options(hass, setup_integration, **{CONF_RECORDING: False})
    await run_turn(hass, "Licht an", LOCAL, ("HassTurnOn", {"name": "Licht"}, intent_result()))
    assert records(setup_integration) == []


async def test_excluded_area(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """Requests about an excluded area are never stored."""
    await set_options(hass, setup_integration, **{CONF_EXCLUDED_AREAS: [house["bedroom"].id]})
    await run_turn(
        hass,
        "Licht im Schlafzimmer aus",
        LOCAL,
        ("HassTurnOff", {"area": "Schlafzimmer"}, intent_result()),
    )
    await run_turn(
        hass, "Licht in der Küche aus", LOCAL, ("HassTurnOff", {"area": "Küche"}, intent_result())
    )
    [record] = records(setup_integration)
    assert record["utterance"] == "Licht in der Küche aus"


async def test_category_filter_and_strict_mode(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """Disabled categories are skipped; strict mode is marked on the record."""
    await set_options(
        hass,
        setup_integration,
        **{CONF_CATEGORIES: ["state_query"], CONF_PROFILE: "custom", CONF_STRICT_MODE: True},
    )
    await run_turn(hass, "Licht an", LOCAL, ("HassTurnOn", {"name": "Licht"}, intent_result()))
    await run_turn(
        hass,
        "Ist das Licht in Lenas Zimmer an?",
        LOCAL,
        ("HassGetState", {"area": "Lenas Zimmer"}, intent_result()),
    )
    [record] = records(setup_integration)
    assert record["category"] == "state_query"
    assert record["anonymization"] == "strict"
    assert record["utterance"] == "Ist das Licht in Raum 1 an?"


async def test_turns_in_one_conversation(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """Follow-up turns share the conversation hash and count up."""
    conversation = await run_turn(
        hass, "Licht an", LOCAL, ("HassTurnOn", {"name": "Licht"}, intent_result())
    )
    await run_turn(
        hass,
        "Und wieder aus",
        LOCAL,
        ("HassTurnOff", {"name": "Licht"}, intent_result()),
        conversation_id=conversation,
    )
    first, second = records(setup_integration)
    assert first["conversation"] == second["conversation"]
    assert conversation not in first["conversation"]
    assert (first["turn"], second["turn"]) == (1, 2)


async def test_scripts_tool_name_is_pseudonymized(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """Script tools carry their object id, which may contain names."""
    await run_turn(
        hass,
        "Starte Lenas Gutenachtroutine",
        LLM,
        ("lena_gute_nacht", {}, llm.ToolResult(data={"success": True})),
    )
    [record] = records(setup_integration)
    assert record["category"] == "scripts_automations"
    assert "lena" not in record["tool_calls"][0]["name"]
    assert record["result"] == "tool_done"


async def test_integration_generated_names_are_ignored(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """Translated entity names from integrations do not become sensitive words."""
    entities = er.async_get(hass)
    entry = entities.async_get_or_create(
        "sensor",
        "sun",
        "dusk",
        suggested_object_id="sun_next_dusk",
        has_entity_name=True,
        translation_key="next_dusk",
        original_name="Untergang Sondermeldung",
    )
    hass.states.async_set(entry.entity_id, "x", {"friendly_name": "Sun Untergang Sondermeldung"})
    hass.states.async_set("input_boolean.sonos", "off", {"friendly_name": "Sonos Box"})
    setup_integration.runtime_data.invalidate_context()
    await run_turn(
        hass,
        "Gibt es eine Sondermeldung? Und mach die Sonos Box aus",
        LOCAL,
        ("HassTurnOff", {"name": "Sonos Box"}, intent_result()),
    )
    [record] = records(setup_integration)
    assert "Sondermeldung" in record["utterance"]
    assert "Sonos" not in record["utterance"]


class FakeLLMApi:
    """Runs tool calls of an LLM agent."""

    async def async_call_tool(self, tool_input: llm.ToolInput) -> llm.ToolResult:
        """Return a successful intent result."""
        return intent_result()


@pytest.mark.skipif(
    AwesomeVersion(HA_VERSION) < AwesomeVersion("2026.11.0"),
    reason="AI agent messages are announced as chat log events since HA 2026.11",
)
async def test_llm_turn_with_tool_call(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """LLM turns add content without events on some HA versions; they are read
    from the stored chat log, so filters and list stripping apply."""
    await set_options(
        hass, setup_integration, **PROFILE_PRESETS[PROFILE_SHARE_ALL], profile=PROFILE_SHARE_ALL
    )
    with (
        chat_session.async_get_chat_session(hass) as session,
        async_get_chat_log(
            hass,
            session,
            ConversationInput(
                text="Setz Kopfschmerztabletten auf die Einkaufsliste",
                context=Context(),
                conversation_id=session.conversation_id,
                device_id=None,
                satellite_id=None,
                language="de",
                agent_id=LLM,
            ),
        ) as chat_log,
    ):
        chat_log.llm_api = FakeLLMApi()
        tool = llm.ToolInput(
            tool_name="HassListAddItem",
            tool_args={"item": "Kopfschmerztabletten", "name": "Einkaufsliste"},
        )
        async for _ in chat_log.async_add_assistant_content(
            AssistantContent(agent_id=LLM, tool_calls=[tool])
        ):
            pass
        async for _ in chat_log.async_add_assistant_content(
            AssistantContent(agent_id=LLM, content="Steht drauf")
        ):
            pass
    await finish_turns(hass)
    [record] = records(setup_integration)
    assert record["handled_by"] == "llm"
    assert record["agent_type"] == "openai_conversation"
    assert record["category"] == "lists_todos"
    assert record["utterance"] == "Setz <item> auf die Einkaufsliste"
    assert record["tool_calls"][0]["args"]["item"] == "<item>"
    assert record["tool_calls"][0]["external"] is False
    assert record["result"] == "action_done"


async def test_on_off_is_not_a_retry(
    hass: HomeAssistant, house: dict[str, Any], setup_integration: MockConfigEntry
) -> None:
    """A successful "an" followed by "aus" is not a retry."""
    await run_turn(
        hass, "Mach das Licht an", LOCAL, ("HassTurnOn", {"name": "Licht"}, intent_result())
    )
    await run_turn(
        hass, "Mach das Licht aus", LOCAL, ("HassTurnOff", {"name": "Licht"}, intent_result())
    )
    first, _ = records(setup_integration)
    assert first["retry_within_30s"] is False
