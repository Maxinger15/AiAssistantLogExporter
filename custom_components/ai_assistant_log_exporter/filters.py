"""Decide which turns are recorded."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
import re
from typing import Any

from .const import (
    AGENT_ALL,
    AGENT_LLM,
    AGENT_LOCAL,
    CONF_AGENT_FILTER,
    CONF_BLOCKED_WORDS,
    CONF_CATEGORIES,
    CONF_PROFILE,
    CONF_STRIP_LIST_ITEMS,
    PROFILE_CUSTOM,
    PROFILE_PRESETS,
    STANDARD_PROFILES,
)


@dataclass(slots=True)
class ExcludedAreas:
    """Names and entities of areas whose requests must not be recorded."""

    names: list[str] = field(default_factory=list)
    entity_ids: set[str] = field(default_factory=set)


def _contains_word(text: str, word: str) -> bool:
    return (
        re.search(r"(?<![^\W_])" + re.escape(word) + r"(?![^\W_])", text, re.IGNORECASE) is not None
    )


def _iter_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _iter_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _iter_strings(item)


def rejection_reason(
    *,
    options: Mapping[str, Any],
    categories: list[str],
    handled_by: str,
    utterance: str,
    tool_args: list[Mapping[str, Any]],
    excluded: ExcludedAreas,
) -> str | None:
    """Return why a turn is not recorded, or None if it is recorded.

    A turn with several categories is only recorded if all of them are enabled.
    """
    enabled = set(options.get(CONF_CATEGORIES, []))
    if any(cat not in enabled for cat in categories):
        return "category"

    agent_filter = options.get(CONF_AGENT_FILTER, AGENT_ALL)
    if agent_filter == AGENT_LOCAL and handled_by != "local_intent":
        return "agent"
    if agent_filter == AGENT_LLM and handled_by != "llm":
        return "agent"

    strings = [utterance, *(s for args in tool_args for s in _iter_strings(args))]
    for word in options.get(CONF_BLOCKED_WORDS, []):
        if word and word.strip() and any(_contains_word(s, word.strip()) for s in strings):
            return "blocked_word"

    for name in excluded.names:
        if any(_contains_word(s, name) for s in strings):
            return "excluded_area"
    if excluded.entity_ids and any(s in excluded.entity_ids for s in strings):
        return "excluded_area"
    return None


def profile_matches(options: Mapping[str, Any], profile: str) -> bool:
    """Return whether the options equal the preset of a standard profile."""
    preset = PROFILE_PRESETS[profile]
    return (
        sorted(options.get(CONF_CATEGORIES, [])) == sorted(preset[CONF_CATEGORIES])
        and options.get(CONF_AGENT_FILTER, AGENT_ALL) == preset[CONF_AGENT_FILTER]
        and bool(options.get(CONF_STRIP_LIST_ITEMS)) == preset[CONF_STRIP_LIST_ITEMS]
    )


def profile_for(options: Mapping[str, Any]) -> str:
    """Return the profile matching the options: the chosen one first, else custom."""
    current = options.get(CONF_PROFILE)
    if current in STANDARD_PROFILES and profile_matches(options, current):
        return current
    for profile in STANDARD_PROFILES:
        if profile_matches(options, profile):
            return profile
    return PROFILE_CUSTOM
