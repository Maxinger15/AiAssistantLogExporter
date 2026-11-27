"""Map intent and tool names to logging categories."""

from __future__ import annotations

from .const import (
    CAT_CALENDAR,
    CAT_DEVICE_CONTROL,
    CAT_FREE_CHAT,
    CAT_LISTS,
    CAT_MEDIA,
    CAT_SCRIPTS,
    CAT_STATE_QUERY,
    CAT_TIMER_TIME,
    CAT_WEATHER,
)

_EXACT: dict[str, str] = {
    # Device control
    "HassTurnOn": CAT_DEVICE_CONTROL,
    "HassTurnOff": CAT_DEVICE_CONTROL,
    "HassToggle": CAT_DEVICE_CONTROL,
    "HassLightSet": CAT_DEVICE_CONTROL,
    "HassClimateSetTemperature": CAT_DEVICE_CONTROL,
    "HassSetPosition": CAT_DEVICE_CONTROL,
    "HassFanSetSpeed": CAT_DEVICE_CONTROL,
    "HassVacuumStart": CAT_DEVICE_CONTROL,
    "HassVacuumReturnToBase": CAT_DEVICE_CONTROL,
    "HassVacuumCleanArea": CAT_DEVICE_CONTROL,
    "HassLawnMowerStartMowing": CAT_DEVICE_CONTROL,
    "HassLawnMowerDock": CAT_DEVICE_CONTROL,
    "HassOpenCover": CAT_DEVICE_CONTROL,
    "HassCloseCover": CAT_DEVICE_CONTROL,
    "HassLockDoor": CAT_DEVICE_CONTROL,
    "HassUnlockDoor": CAT_DEVICE_CONTROL,
    # State queries
    "HassGetState": CAT_STATE_QUERY,
    "GetLiveContext": CAT_STATE_QUERY,
    "HassClimateGetTemperature": CAT_STATE_QUERY,
    # Timers and time
    "HassStartTimer": CAT_TIMER_TIME,
    "HassCancelTimer": CAT_TIMER_TIME,
    "HassCancelAllTimers": CAT_TIMER_TIME,
    "HassIncreaseTimer": CAT_TIMER_TIME,
    "HassDecreaseTimer": CAT_TIMER_TIME,
    "HassPauseTimer": CAT_TIMER_TIME,
    "HassUnpauseTimer": CAT_TIMER_TIME,
    "HassTimerStatus": CAT_TIMER_TIME,
    "HassGetCurrentTime": CAT_TIMER_TIME,
    "HassGetCurrentDate": CAT_TIMER_TIME,
    "GetDateTime": CAT_TIMER_TIME,
    # Media
    "HassMediaPause": CAT_MEDIA,
    "HassMediaUnpause": CAT_MEDIA,
    "HassMediaNext": CAT_MEDIA,
    "HassMediaPrevious": CAT_MEDIA,
    "HassSetVolume": CAT_MEDIA,
    "HassSetVolumeRelative": CAT_MEDIA,
    "HassMediaSearchAndPlay": CAT_MEDIA,
    "HassMediaPlayerMute": CAT_MEDIA,
    "HassMediaPlayerUnmute": CAT_MEDIA,
    # Weather
    "HassGetWeather": CAT_WEATHER,
    # Lists and to-dos
    "HassShoppingListAddItem": CAT_LISTS,
    "HassShoppingListCompleteItem": CAT_LISTS,
    "HassListAddItem": CAT_LISTS,
    "HassListCompleteItem": CAT_LISTS,
    "HassListRemoveItem": CAT_LISTS,
    "todo_get_items": CAT_LISTS,
    # Calendar
    "calendar_get_events": CAT_CALENDAR,
    # Broadcasts carry a free-text message, like a conversation
    "HassBroadcast": CAT_FREE_CHAT,
    # Sentence triggers
    "trigger_sentence": CAT_SCRIPTS,
}

LIST_ITEM_ARGS: frozenset[str] = frozenset({"item", "name_item", "items"})


def split_tool_name(tool_name: str) -> tuple[str | None, str]:
    """Split a tool name into its namespace and the plain name.

    Since Home Assistant 2026.11, LLM tools are named "<namespace>__<name>"
    ("intent__HassTurnOn", "todo__HassListAddItem"); the built-in agent and older
    versions use the plain name.
    """
    namespace, sep, name = tool_name.partition("__")
    if sep and namespace and name:
        return namespace, name
    return None, tool_name


def is_known_tool(tool_name: str) -> bool:
    """Return whether the plain tool name is a Home Assistant intent or tool."""
    name = split_tool_name(tool_name)[1]
    return name in _EXACT or name.startswith("Hass")


def category_for_tool(tool_name: str) -> str:
    """Return the category of a tool or intent name.

    Tools that are not known intents are mostly scripts exposed to the LLM, so they
    fall into the scripts category.
    """
    namespace, name = split_tool_name(tool_name)
    if name in _EXACT:
        return _EXACT[name]
    if namespace in ("todo", "shopping_list"):
        return CAT_LISTS
    if namespace == "calendar":
        return CAT_CALENDAR
    lowered = name.lower()
    if lowered.startswith("todo"):
        return CAT_LISTS
    if lowered.startswith("calendar"):
        return CAT_CALENDAR
    if lowered.startswith("hassmedia"):
        return CAT_MEDIA
    if "timer" in lowered:
        return CAT_TIMER_TIME
    return CAT_SCRIPTS
