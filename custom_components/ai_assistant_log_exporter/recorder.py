"""Record assistant turns from the conversation chat logs."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import partial
import hashlib
import logging
import re
import secrets
import time
from typing import Any
import uuid

from homeassistant.components.homeassistant.exposed_entities import (
    async_should_expose,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_FRIENDLY_NAME
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
)
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .anonymizer import Anonymizer, NameSource, empty_mapping, load_vocabulary
from .categories import LIST_ITEM_ARGS, category_for_tool, is_known_tool, split_tool_name
from .const import (
    CAT_FREE_CHAT,
    CAT_LISTS,
    CAT_NOT_UNDERSTOOD,
    CONF_EXCLUDED_AREAS,
    CONF_RECORDING,
    CONF_STRICT_MODE,
    CONF_STRIP_LIST_ITEMS,
    HOME_ASSISTANT_AGENT,
    MAPPING_STORE_KEY,
    MAPPING_STORE_VERSION,
    RETRY_SIMILARITY,
    RETRY_WINDOW_SECONDS,
    SCHEMA_VERSION,
    TURN_TIMEOUT_SECONDS,
)
from .filters import ExcludedAreas, rejection_reason
from .storage import RecordStorage

_LOGGER = logging.getLogger(__name__)

# Context is rebuilt at least this often so that renamed people or zones are picked up.
_CONTEXT_MAX_AGE = 600

# Entities of these domains have names that come from Home Assistant itself.
_SYSTEM_DOMAINS = frozenset(
    {"update", "sun", "tts", "stt", "wake_word", "conversation", "ai_task", "event", "image"}
)

_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

# The pipeline reports sentence triggers with this agent id.
_LOCAL_AGENTS = frozenset({HOME_ASSISTANT_AGENT, "sentence_trigger"})

# Values that may appear in result / error_code; anything else becomes "other",
# because tools can put arbitrary text there.
_RESULTS = frozenset(
    {
        "action_done",
        "partial_action_done",
        "query_answer",
        "error",
        "tool_done",
        "answer",
        "unknown",
    }
)
_ERROR_CODES = frozenset(
    {
        "no_intent_match",
        "no_valid_targets",
        "failed_to_handle",
        "unknown",
        "unrecognized",
        "agent_error",
        "tool_error",
    }
)

_NOT_UNDERSTOOD_CODES = frozenset(
    {"no_intent_match", "no_valid_targets", "unrecognized", "agent_error"}
)


@dataclass(slots=True)
class Turn:
    """One user request and everything the assistant did for it."""

    conversation_id: str
    utterance: str
    contents: list[Mapping[str, Any]] = field(default_factory=list)
    started: float = field(default_factory=time.monotonic)
    index: int = 0
    agent_ids: list[str] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_results: dict[str, tuple[Any, bool]] = field(default_factory=dict)
    final_text: str | None = None
    check: CALLBACK_TYPE | None = None


@dataclass(slots=True)
class _LastTurn:
    record_id: str | None
    utterance: str
    ended: float
    failed: bool


def _tool_call_dict(call: Any) -> dict[str, Any]:
    """Return a tool call as dict; chat logs hand out ToolInput objects."""
    if isinstance(call, Mapping):
        return {
            "id": call.get("id"),
            "name": call.get("tool_name"),
            "args": dict(call.get("tool_args") or {}),
            "external": bool(call.get("external")),
        }
    return {
        "id": getattr(call, "id", None),
        "name": getattr(call, "tool_name", None),
        "args": dict(getattr(call, "tool_args", None) or {}),
        "external": bool(getattr(call, "external", False)),
    }


def _result_data(content: Mapping[str, Any]) -> tuple[Any, bool]:
    """Return (data, error) of a tool result content dict."""
    result = content.get("result")
    if isinstance(result, Mapping) and "data" in result:
        return result.get("data"), bool(result.get("error"))
    return content.get("tool_result"), False


def collect_contents(turn: Turn, contents: list[Mapping[str, Any]]) -> None:
    """Fill a turn from the content dicts that followed its user message."""
    for content in contents:
        role = content.get("role")
        if role == "assistant":
            if agent_id := content.get("agent_id"):
                turn.agent_ids.append(agent_id)
            turn.tool_calls.extend(_tool_call_dict(c) for c in content.get("tool_calls") or [])
            if (text := content.get("content")) is not None:
                turn.final_text = text
        elif role == "tool_result":
            turn.tool_results[content.get("tool_call_id") or ""] = _result_data(content)


def _ends_turn(content: Mapping[str, Any]) -> bool:
    """Return whether an assistant message is the final answer of a turn.

    Agents end a turn with text and no further tool calls; errors and the
    "(no response)" placeholder look the same.
    """
    return (
        content.get("role") == "assistant"
        and content.get("content") is not None
        and not content.get("tool_calls")
    )


def is_repeat(first: str, second: str) -> bool:
    """Return whether the second utterance repeats the first one.

    Words are compared one by one, so "Mach das Lich an" / "Mach das Licht an" is a
    repeat, while "Mach das Licht an" / "Mach das Licht aus" is not.
    """
    words_a = re.findall(r"[^\W_]+", first.lower())
    words_b = re.findall(r"[^\W_]+", second.lower())
    return (
        bool(words_a)
        and len(words_a) == len(words_b)
        and all(
            a == b or SequenceMatcher(None, a, b).ratio() >= RETRY_SIMILARITY
            for a, b in zip(words_a, words_b, strict=True)
        )
    )


def time_bucket(hour: int) -> str:
    """Return a coarse part of the day."""
    if hour < 6:
        return "night"
    if hour < 12:
        return "morning"
    if hour < 18:
        return "afternoon"
    return "evening"


def classify(turn: Turn) -> dict[str, Any]:
    """Derive handler, result, error code and categories of a finished turn."""
    agent_id = turn.agent_ids[-1] if turn.agent_ids else None
    if agent_id is None:
        handled_by = "unknown"
    elif agent_id in _LOCAL_AGENTS:
        handled_by = "local_intent"
    else:
        handled_by = "llm"

    result: str | None = None
    error_code: str | None = None
    for call in turn.tool_calls:
        data, is_error = turn.tool_results.get(call["id"] or "", (None, False))
        response_type = data.get("response_type") if isinstance(data, Mapping) else None
        if response_type == "error":
            result = "error"
            inner = data.get("data") if isinstance(data, Mapping) else None
            error_code = inner.get("code") if isinstance(inner, Mapping) else "unknown"
        elif is_error:
            result = "error"
            error_code = error_code or "tool_error"
        elif result != "error":
            result = response_type or "tool_done"

    final = turn.final_text or ""
    if final.startswith("Error:"):
        result, error_code = "error", "agent_error"
    elif not turn.tool_calls:
        if handled_by == "local_intent":
            # The chat log does not carry the agent's own error code here; it only
            # shows that no intent was executed.
            result, error_code = "error", "unrecognized"
        elif handled_by == "llm":
            result = "answer"
        else:
            result = result or "unknown"

    if result == "error" and (not turn.tool_calls or error_code in _NOT_UNDERSTOOD_CODES):
        categories = [CAT_NOT_UNDERSTOOD]
    elif turn.tool_calls:
        categories = []
        for call in turn.tool_calls:
            category = category_for_tool(call["name"] or "")
            if category not in categories:
                categories.append(category)
    else:
        categories = [CAT_FREE_CHAT]

    if result is not None and result not in _RESULTS:
        result = "other"
    if error_code is not None and error_code not in _ERROR_CODES:
        error_code = "other"
    return {
        "agent_id": agent_id,
        "handled_by": handled_by,
        "result": result,
        "error_code": error_code,
        "categories": categories,
    }


class HouseContext:
    """Names and structure of the installation, used for pseudonymization."""

    def __init__(self, hass: HomeAssistant, options: Mapping[str, Any]) -> None:
        """Collect names from registries and states."""
        self.hass = hass
        self.built = time.monotonic()
        areas = ar.async_get(hass)
        floors = fr.async_get(hass)
        devices = dr.async_get(hass)
        entities = er.async_get(hass)

        self.exposed: list[str] = [
            state.entity_id
            for state in hass.states.async_all()
            if async_should_expose(hass, "conversation", state.entity_id)
        ]
        self.entity_area: dict[str, str | None] = {}
        names: list[NameSource] = []

        for area in areas.async_list_areas():
            names.append(NameSource(area.name, "area"))
            names.extend(NameSource(a, "area") for a in area.aliases if isinstance(a, str))
        for floor in floors.async_list_floors():
            names.append(NameSource(floor.name, "floor"))
            names.extend(NameSource(a, "floor") for a in floor.aliases if isinstance(a, str))

        # Names of all entities count, not only exposed ones: people also say names
        # of devices that Assist cannot reach. Only system domains are skipped.
        device_ids: set[str] = set()
        for state in hass.states.async_all():
            entity_id = state.entity_id
            if state.domain in _SYSTEM_DOMAINS or state.domain in ("person", "zone"):
                continue
            entry = entities.async_get(entity_id)
            area_id = None
            if entry is not None:
                names.extend(
                    NameSource(alias, "entity") for alias in entry.aliases if isinstance(alias, str)
                )
                if isinstance(entry.name, str) and entry.name:
                    names.append(NameSource(entry.name, "entity"))
                area_id = entry.area_id
                if entry.device_id:
                    device_ids.add(entry.device_id)
                    if area_id is None and (device := devices.async_get(entry.device_id)):
                        area_id = device.area_id
            self.entity_area[entity_id] = area_id
            # Names that an integration translated itself ("Sun Next dawn") only
            # contain generic words; their device name is collected below.
            generated = (
                entry is not None
                and entry.has_entity_name
                and not isinstance(entry.name, str)
                and (entry.original_name is None or entry.translation_key is not None)
            )
            if not generated and (friendly := state.attributes.get(ATTR_FRIENDLY_NAME)):
                names.append(NameSource(str(friendly), "entity"))

        for device_id in device_ids:
            if device := devices.async_get(device_id):
                names.extend(
                    NameSource(name, "device")
                    for name in (device.name_by_user, device.name)
                    if isinstance(name, str) and name
                )

        # Assist aliases of people and zones are what people actually say.
        for domain, kind in (("person", "person"), ("zone", "zone")):
            for state in hass.states.async_all(domain):
                if entry := entities.async_get(state.entity_id):
                    names.extend(
                        NameSource(alias, kind) for alias in entry.aliases if isinstance(alias, str)
                    )
                    if isinstance(entry.name, str) and entry.name:
                        names.append(NameSource(entry.name, kind))
        for state in hass.states.async_all("person"):
            names.append(
                NameSource(
                    str(state.attributes.get(ATTR_FRIENDLY_NAME) or state.object_id), "person"
                )
            )
        for state in hass.states.async_all("zone"):
            names.append(
                NameSource(str(state.attributes.get(ATTR_FRIENDLY_NAME) or state.object_id), "zone")
            )
        if hass.config.location_name:
            names.append(NameSource(hass.config.location_name, "home"))
        self.names = names

        excluded_ids = set(options.get(CONF_EXCLUDED_AREAS, []))
        self.excluded = ExcludedAreas()
        for area_id in excluded_ids:
            if area := areas.async_get_area(area_id):
                self.excluded.names.extend(
                    [area.name, *(a for a in area.aliases if isinstance(a, str))]
                )
        for entity_id, area_id in self.entity_area.items():
            if area_id in excluded_ids:
                self.excluded.entity_ids.add(entity_id)
                if (state := hass.states.get(entity_id)) and (
                    friendly := state.attributes.get(ATTR_FRIENDLY_NAME)
                ):
                    self.excluded.names.append(str(friendly))

    def add_user_names(self, user_names: list[str]) -> None:
        """Add names of Home Assistant users."""
        self.names.extend(NameSource(n, "user") for n in user_names if n)

    def agent_type(self, agent_id: str | None) -> str | None:
        """Return the integration that provides a conversation agent."""
        if agent_id is None:
            return None
        if agent_id in _LOCAL_AGENTS:
            return "homeassistant"
        if entry := er.async_get(self.hass).async_get(agent_id):
            return entry.platform
        return "unknown"


class Recorder:
    """Listen to chat logs and store pseudonymized turns."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, storage: RecordStorage) -> None:
        """Initialize the recorder."""
        self.hass = hass
        self.entry = entry
        self.storage = storage
        self._mapping_store: Store[dict[str, Any]] = Store(
            hass, MAPPING_STORE_VERSION, MAPPING_STORE_KEY
        )
        self._mapping: dict[str, Any] = empty_mapping()
        self._context: HouseContext | None = None
        self._anonymizer: Anonymizer | None = None
        self._turns: dict[str, Turn] = {}
        self._turn_counter: dict[str, int] = {}
        self._last: _LastTurn | None = None
        self._unsubs: list[Callable[[], None]] = []
        self.processing: set[Any] = set()

    @property
    def options(self) -> Mapping[str, Any]:
        """Return the current options."""
        return self.entry.options

    @property
    def anonymization_mode(self) -> str:
        """Return the anonymization mode in effect."""
        return "strict" if self.options.get(CONF_STRICT_MODE) else "standard"

    async def async_start(self) -> None:
        """Load state and subscribe to the chat logs."""
        # Imported here: the function is not part of the public conversation API.
        from homeassistant.components.conversation.chat_log import (
            async_subscribe_chat_logs,
        )

        if stored := await self._mapping_store.async_load():
            self._mapping = stored
        if "salt" not in self._mapping:
            self._mapping["salt"] = secrets.token_hex(16)
            await self._mapping_store.async_save(self._mapping)

        self._unsubs.append(async_subscribe_chat_logs(self.hass, self._async_on_event))

        @callback
        def _invalidate(_event: Event) -> None:
            self.invalidate_context()

        for event_type in (
            ar.EVENT_AREA_REGISTRY_UPDATED,
            fr.EVENT_FLOOR_REGISTRY_UPDATED,
            dr.EVENT_DEVICE_REGISTRY_UPDATED,
            er.EVENT_ENTITY_REGISTRY_UPDATED,
        ):
            self._unsubs.append(self.hass.bus.async_listen(event_type, _invalidate))

    @callback
    def invalidate_context(self) -> None:
        """Rebuild names and filters on the next turn (options or registries changed)."""
        self._context = None

    async def async_stop(self) -> None:
        """Unsubscribe and persist the mapping."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for turn in list(self._turns.values()):
            self._finish(turn)
        if self.processing:
            await asyncio.gather(*self.processing, return_exceptions=True)
        await self._mapping_store.async_save(self._mapping)

    # Chat log events -------------------------------------------------------

    @callback
    def _async_on_event(self, conversation_id: str, event_type: str, data: dict[str, Any]) -> None:
        """Handle a chat log event. Never raises, so Assist is not disturbed."""
        try:
            self._handle_event(conversation_id, str(event_type), data)
        except Exception:
            _LOGGER.exception("Failed to process chat log event %s", event_type)

    def _handle_event(self, conversation_id: str, event_type: str, data: dict[str, Any]) -> None:
        if event_type == "created":
            for content in (data.get("chat_log") or {}).get("content", []):
                self._on_content(conversation_id, content)
        elif event_type == "content_added":
            self._on_content(conversation_id, data.get("content") or {})
        elif event_type == "updated":
            # Sent when a turn of an existing conversation ends, with the whole log.
            # LLM agents also cause one while the turn is still running; then the
            # last message is the user's.
            contents = (data.get("chat_log") or {}).get("content") or []
            if contents and contents[-1].get("role") != "user":
                self._finish_from_log(conversation_id, contents)
        elif event_type == "deleted":
            if (turn := self._turns.get(conversation_id)) is not None:
                self._finish(turn)
            self._turn_counter.pop(conversation_id, None)

    def _on_content(self, conversation_id: str, content: Mapping[str, Any]) -> None:
        turn = self._turns.get(conversation_id)
        if content.get("role") == "user":
            text = content.get("content") or ""
            # A nested agent repeats the user text before anything was answered.
            if turn is not None and turn.utterance == text and not turn.contents:
                return
            if turn is not None:
                self._finish(turn)
            turn = Turn(conversation_id, text)
            self._turns[conversation_id] = turn
            self._schedule_timeout(turn)
            return
        if turn is None or content.get("role") not in ("assistant", "tool_result"):
            return
        turn.contents.append(content)
        if _ends_turn(content):
            self._finish(turn)

    def _finish_from_log(self, conversation_id: str, contents: list[Mapping[str, Any]]) -> None:
        """Finish the open turn from the full log (authoritative over single events)."""
        if (turn := self._turns.get(conversation_id)) is None:
            return
        users = [i for i, c in enumerate(contents) if c.get("role") == "user"]
        if users and contents[users[-1]].get("content") == turn.utterance:
            turn.contents = [
                c
                for c in contents[users[-1] + 1 :]
                if c.get("role") in ("assistant", "tool_result")
            ]
        self._finish(turn)

    def _schedule_timeout(self, turn: Turn) -> None:
        @callback
        def _timeout(_now: Any) -> None:
            turn.check = None
            try:
                if self._turns.get(turn.conversation_id) is turn:
                    self._finish(turn)
            except Exception:
                _LOGGER.exception("Failed to finish an assistant turn")

        turn.check = async_call_later(self.hass, TURN_TIMEOUT_SECONDS, _timeout)

    @callback
    def _finish(self, turn: Turn) -> None:
        if self._turns.get(turn.conversation_id) is turn:
            self._turns.pop(turn.conversation_id)
        if turn.check:
            turn.check()
            turn.check = None
        if not any(c.get("role") == "assistant" for c in turn.contents):
            _LOGGER.debug("Assistant turn without an answer skipped")
            return
        collect_contents(turn, turn.contents)
        turn.index = self._turn_counter.get(turn.conversation_id, 0) + 1
        self._turn_counter[turn.conversation_id] = turn.index
        task = self.hass.async_create_background_task(
            self._async_process(turn), f"ai_assistant_log_exporter_turn_{turn.conversation_id}"
        )
        self.processing.add(task)
        task.add_done_callback(self.processing.discard)

    # Processing ------------------------------------------------------------

    async def _async_get_anonymizer(self) -> tuple[HouseContext, Anonymizer]:
        strict = bool(self.options.get(CONF_STRICT_MODE))
        if (
            self._context is None
            or self._anonymizer is None
            or self._anonymizer.strict != strict
            or time.monotonic() - self._context.built > _CONTEXT_MAX_AGE
        ):
            context = HouseContext(self.hass, self.options)
            users = await self.hass.auth.async_get_users()
            context.add_user_names([u.name for u in users if not u.system_generated and u.name])
            vocab = await self.hass.async_add_executor_job(
                load_vocabulary, self.hass.config.language
            )
            # Compiling the name patterns can take a while in large installations.
            self._anonymizer = await self.hass.async_add_executor_job(
                partial(
                    Anonymizer,
                    vocab,
                    context.names,
                    self._mapping,
                    strict=strict,
                    domains=frozenset(
                        {s.domain for s in self.hass.states.async_all()}
                        | {c.split(".")[-1] for c in self.hass.config.components}
                    ),
                )
            )
            self._context = context
        return self._context, self._anonymizer

    def _save_mapping_if_dirty(self) -> None:
        if self._anonymizer is not None and self._anonymizer.dirty:
            self._anonymizer.dirty = False
            self._mapping_store.async_delay_save(lambda: self._mapping, 10)

    async def async_get_anonymizer(self) -> tuple[HouseContext, Anonymizer]:
        """Return the current context and anonymizer (used for the export header)."""
        return await self._async_get_anonymizer()

    @callback
    def async_after_export(self) -> None:
        """Persist surrogates that were created while building an export."""
        self._save_mapping_if_dirty()

    def _anonymize_tool_name(self, anonymizer: Anonymizer, tool_name: str) -> str:
        if is_known_tool(tool_name):
            return tool_name
        # Scripts exposed as tools carry their (possibly personal) object id.
        namespace, name = split_tool_name(tool_name)
        anonymized = anonymizer.anonymize_identifier(name)
        return f"{namespace}__{anonymized}" if namespace else anonymized

    async def _async_process(self, turn: Turn) -> None:
        try:
            await self._async_process_turn(turn)
        except Exception:
            _LOGGER.exception("Failed to record an assistant turn")

    async def _async_process_turn(self, turn: Turn) -> None:
        if not self.options.get(CONF_RECORDING, True) or not turn.utterance.strip():
            return
        info = classify(turn)
        failed = info["result"] == "error"

        last = self._last
        current = _LastTurn(None, turn.utterance, time.monotonic(), failed)
        self._last = current
        if (
            last is not None
            and last.record_id is not None
            and turn.started - last.ended <= RETRY_WINDOW_SECONDS
            and (
                last.failed
                # A near-identical repeat of a "successful" turn means it did not work
                # either; "licht an" followed by "licht aus" is not a retry.
                or is_repeat(last.utterance, turn.utterance)
            )
        ):
            await self.storage.async_update(last.record_id, {"retry_within_30s": True})

        context, anonymizer = await self._async_get_anonymizer()
        reason = rejection_reason(
            options=self.options,
            categories=info["categories"],
            handled_by=info["handled_by"],
            utterance=turn.utterance,
            tool_args=[c["args"] for c in turn.tool_calls],
            excluded=context.excluded,
        )
        if reason is not None:
            _LOGGER.debug("Turn not recorded (%s)", reason)
            return

        strip_items = CAT_LISTS in info["categories"] and self.options.get(
            CONF_STRIP_LIST_ITEMS, True
        )
        list_items: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for call in turn.tool_calls:
            args = dict(call["args"])
            if strip_items and category_for_tool(call["name"] or "") == CAT_LISTS:
                for key in LIST_ITEM_ARGS & args.keys():
                    value = args[key]
                    values = value if isinstance(value, list) else [value]
                    list_items.extend(str(v) for v in values if v)
                    args[key] = "<item>"
            tool_calls.append(
                {
                    "name": self._anonymize_tool_name(anonymizer, call["name"] or ""),
                    "args": anonymizer.anonymize_value(args),
                    "external": call["external"],
                }
            )
        utterance, spans = anonymizer.anonymize_text(turn.utterance, list_items=list_items)

        salt = self._mapping["salt"]
        conversation = hashlib.sha256((salt + turn.conversation_id).encode()).hexdigest()[:12]
        local = dt_util.now()

        record = {
            "schema": SCHEMA_VERSION,
            "id": uuid.uuid4().hex,
            "conversation": conversation,
            "turn": turn.index,
            "time_bucket": time_bucket(local.hour),
            "weekday": _WEEKDAYS[local.weekday()],
            "utterance": utterance,
            "category": info["categories"][0],
            "categories": info["categories"],
            "anonymization": anonymizer.mode,
            "spans": spans,
            "handled_by": info["handled_by"],
            "agent_type": context.agent_type(info["agent_id"]),
            "tool_calls": tool_calls,
            "result": info["result"],
            "error_code": info["error_code"],
            "retry_within_30s": False,
            "response_chars": len(turn.final_text or ""),
        }
        await self.storage.async_add(record)
        current.record_id = record["id"]
        self._save_mapping_if_dirty()
