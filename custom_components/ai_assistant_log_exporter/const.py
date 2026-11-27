"""Constants for the AI Assistant Log Exporter integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "ai_assistant_log_exporter"
VERSION: Final = "0.1.0"
SCHEMA_VERSION: Final = 1
MIN_HA_VERSION: Final = "2026.11.0"

HOME_ASSISTANT_AGENT: Final = "conversation.home_assistant"

# Options keys
CONF_RECORDING: Final = "recording"
CONF_PROFILE: Final = "profile"
CONF_SHOW_ADVANCED: Final = "show_advanced"
CONF_CATEGORIES: Final = "categories"
CONF_AGENT_FILTER: Final = "agent_filter"
CONF_EXCLUDED_AREAS: Final = "excluded_areas"
CONF_BLOCKED_WORDS: Final = "blocked_words"
CONF_STRIP_LIST_ITEMS: Final = "strip_list_items"
CONF_STRICT_MODE: Final = "strict_mode"
CONF_MAX_ENTRIES: Final = "max_entries"
CONF_RETENTION_DAYS: Final = "retention_days"
CONF_CONSENT: Final = "consent"

# Categories
CAT_DEVICE_CONTROL: Final = "device_control"
CAT_STATE_QUERY: Final = "state_query"
CAT_TIMER_TIME: Final = "timer_time"
CAT_MEDIA: Final = "media"
CAT_WEATHER: Final = "weather"
CAT_SCRIPTS: Final = "scripts_automations"
CAT_LISTS: Final = "lists_todos"
CAT_CALENDAR: Final = "calendar"
CAT_FREE_CHAT: Final = "free_chat"
CAT_NOT_UNDERSTOOD: Final = "not_understood"

ALL_CATEGORIES: Final = [
    CAT_DEVICE_CONTROL,
    CAT_STATE_QUERY,
    CAT_TIMER_TIME,
    CAT_MEDIA,
    CAT_WEATHER,
    CAT_SCRIPTS,
    CAT_LISTS,
    CAT_CALENDAR,
    CAT_FREE_CHAT,
    CAT_NOT_UNDERSTOOD,
]

# Agent filter
AGENT_ALL: Final = "all"
AGENT_LOCAL: Final = "local"
AGENT_LLM: Final = "llm"
AGENT_FILTERS: Final = [AGENT_ALL, AGENT_LOCAL, AGENT_LLM]

# Profiles
PROFILE_BALANCED: Final = "balanced"
PROFILE_SMART_HOME: Final = "smart_home"
PROFILE_SHARE_ALL: Final = "share_all"
PROFILE_CUSTOM: Final = "custom"
STANDARD_PROFILES: Final = [PROFILE_BALANCED, PROFILE_SMART_HOME, PROFILE_SHARE_ALL]

# Settings that a profile defines. Excluded areas, blocked words, strict mode and
# the storage limits are not part of a profile and are never overwritten by one.
PROFILE_PRESETS: Final[dict[str, dict]] = {
    PROFILE_BALANCED: {
        CONF_CATEGORIES: [
            CAT_DEVICE_CONTROL,
            CAT_STATE_QUERY,
            CAT_TIMER_TIME,
            CAT_MEDIA,
            CAT_WEATHER,
            CAT_SCRIPTS,
            CAT_NOT_UNDERSTOOD,
        ],
        CONF_AGENT_FILTER: AGENT_ALL,
        CONF_STRIP_LIST_ITEMS: True,
    },
    PROFILE_SMART_HOME: {
        CONF_CATEGORIES: [CAT_DEVICE_CONTROL, CAT_STATE_QUERY, CAT_NOT_UNDERSTOOD],
        CONF_AGENT_FILTER: AGENT_ALL,
        CONF_STRIP_LIST_ITEMS: True,
    },
    PROFILE_SHARE_ALL: {
        CONF_CATEGORIES: list(ALL_CATEGORIES),
        CONF_AGENT_FILTER: AGENT_ALL,
        CONF_STRIP_LIST_ITEMS: True,
    },
}

DEFAULT_MAX_ENTRIES: Final = 5000
DEFAULT_RETENTION_DAYS: Final = 90

DEFAULT_OPTIONS: Final[dict] = {
    CONF_RECORDING: True,
    CONF_PROFILE: PROFILE_BALANCED,
    **PROFILE_PRESETS[PROFILE_BALANCED],
    CONF_EXCLUDED_AREAS: [],
    CONF_BLOCKED_WORDS: [],
    CONF_STRICT_MODE: False,
    CONF_MAX_ENTRIES: DEFAULT_MAX_ENTRIES,
    CONF_RETENTION_DAYS: DEFAULT_RETENTION_DAYS,
}

ANON_STANDARD: Final = "standard"
ANON_STRICT: Final = "strict"

# A turn whose next utterance follows within this many seconds may be a retry.
RETRY_WINDOW_SECONDS: Final = 30
RETRY_SIMILARITY: Final = 0.8
# A turn without a final answer is closed after this many seconds.
TURN_TIMEOUT_SECONDS: Final = 60

PANEL_URL: Final = "ai-assistant-logs"
STATIC_URL: Final = "/ai_assistant_log_exporter_static"
EXPORT_URL: Final = "/api/ai_assistant_log_exporter/export"

STORAGE_DIR: Final = "ai_assistant_log_exporter"
RECORDS_FILE: Final = "records.jsonl"
MAPPING_STORE_KEY: Final = f"{DOMAIN}.mapping"
MAPPING_STORE_VERSION: Final = 1

NOTICE_TEXT: Final = (
    "This file contains pseudonymized voice/text assistant usage data from a "
    "Home Assistant installation. By sending it, the sender agrees that it is "
    "used to train and evaluate AI models for smart home assistants and that "
    "it may be published as part of a dataset. Other people in the household "
    "whose requests are included should be informed."
)
