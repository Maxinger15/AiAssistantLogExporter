"""Tests for the record filters and profiles."""

from __future__ import annotations

from custom_components.ai_assistant_log_exporter.const import (
    CAT_CALENDAR,
    CAT_DEVICE_CONTROL,
    CAT_FREE_CHAT,
    CONF_AGENT_FILTER,
    CONF_BLOCKED_WORDS,
    CONF_CATEGORIES,
    CONF_PROFILE,
    DEFAULT_OPTIONS,
    PROFILE_CUSTOM,
    PROFILE_SHARE_ALL,
    PROFILE_SMART_HOME,
)
from custom_components.ai_assistant_log_exporter.filters import (
    ExcludedAreas,
    profile_for,
    rejection_reason,
)


def _reason(
    options=None,
    categories=None,
    handled_by="local_intent",
    utterance="licht an",
    args=None,
    excluded=None,
):
    return rejection_reason(
        options={**DEFAULT_OPTIONS, **(options or {})},
        categories=categories or [CAT_DEVICE_CONTROL],
        handled_by=handled_by,
        utterance=utterance,
        tool_args=args or [],
        excluded=excluded or ExcludedAreas(),
    )


def test_default_records_device_control() -> None:
    """Device control is recorded by default."""
    assert _reason() is None


def test_disabled_categories() -> None:
    """Free chat and calendar are off by default; mixed turns need all categories."""
    assert _reason(categories=[CAT_FREE_CHAT], handled_by="llm") == "category"
    assert _reason(categories=[CAT_DEVICE_CONTROL, CAT_CALENDAR]) == "category"


def test_agent_filter() -> None:
    """The agent filter keeps only local or only LLM turns."""
    assert _reason(options={CONF_AGENT_FILTER: "llm"}) == "agent"
    assert _reason(options={CONF_AGENT_FILTER: "local"}, handled_by="llm") == "agent"


def test_blocked_words() -> None:
    """A blocked word drops the turn, but only as a whole word."""
    assert (
        _reason(options={CONF_BLOCKED_WORDS: ["Tresor"]}, utterance="öffne den tresor")
        == "blocked_word"
    )
    assert _reason(options={CONF_BLOCKED_WORDS: ["Tresor"]}, utterance="tresorraum licht") is None


def test_excluded_area() -> None:
    """Turns about an excluded area are dropped, by name or entity id."""
    excluded = ExcludedAreas(names=["Schlafzimmer"], entity_ids={"light.bett"})
    assert _reason(utterance="licht im schlafzimmer an", excluded=excluded) == "excluded_area"
    assert _reason(args=[{"name": "light.bett"}], excluded=excluded) == "excluded_area"
    assert _reason(utterance="licht in der küche an", excluded=excluded) is None


def test_profiles() -> None:
    """Options map to the matching profile, otherwise custom."""
    assert profile_for(DEFAULT_OPTIONS) == "balanced"
    smart = {
        **DEFAULT_OPTIONS,
        CONF_CATEGORIES: ["device_control", "state_query", "not_understood"],
    }
    assert profile_for(smart) == PROFILE_SMART_HOME
    custom = {**DEFAULT_OPTIONS, CONF_CATEGORIES: ["device_control"]}
    assert profile_for(custom) == PROFILE_CUSTOM
    share = {**DEFAULT_OPTIONS, CONF_PROFILE: PROFILE_SHARE_ALL}
    assert profile_for(share) == "balanced"


def test_namespaced_tool_names() -> None:
    """LLM tools are namespaced since HA 2026.11."""
    from custom_components.ai_assistant_log_exporter.categories import (
        category_for_tool,
        is_known_tool,
    )

    assert category_for_tool("intent__HassTurnOn") == "device_control"
    assert category_for_tool("todo__HassListAddItem") == "lists_todos"
    assert category_for_tool("homeassistant__GetLiveContext") == "state_query"
    assert category_for_tool("script__lena_gute_nacht") == "scripts_automations"
    assert is_known_tool("intent__HassTurnOn")
    assert not is_known_tool("script__lena_gute_nacht")
