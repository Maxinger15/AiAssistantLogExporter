"""Local storage of recorded turns as JSON Lines."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
import json
import logging
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import RECORDS_FILE, STORAGE_DIR

_LOGGER = logging.getLogger(__name__)

# Fields starting with this prefix are internal and never exported.
INTERNAL_PREFIX = "_"


def public_record(record: dict[str, Any]) -> dict[str, Any]:
    """Return the record without internal fields."""
    return {k: v for k, v in record.items() if not k.startswith(INTERNAL_PREFIX)}


def _read(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                _LOGGER.warning("Skipping a damaged line in %s", path)
    return records


def _write(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
    tmp.replace(path)


def _append(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    prefix = ""
    if path.exists() and path.stat().st_size:
        with path.open("rb") as file:
            file.seek(-1, 2)
            # A crash during an earlier append may have left a line unfinished.
            if file.read(1) != b"\n":
                prefix = "\n"
    with path.open("a", encoding="utf-8") as file:
        file.write(prefix + json.dumps(record, ensure_ascii=False) + "\n")


class RecordStorage:
    """Keep records in memory and in a JSON Lines file under .storage."""

    def __init__(self, hass: HomeAssistant, max_entries: int, retention_days: int) -> None:
        """Initialize the storage."""
        self.hass = hass
        self.path = Path(hass.config.path(".storage", STORAGE_DIR, RECORDS_FILE))
        self.max_entries = max_entries
        self.retention_days = retention_days
        self._records: list[dict[str, Any]] = []
        self._lock = asyncio.Lock()

    @property
    def records(self) -> list[dict[str, Any]]:
        """Return all records, oldest first."""
        return self._records

    async def async_load(self) -> None:
        """Load records from disk and apply the limits."""
        async with self._lock:
            self._records = await self.hass.async_add_executor_job(_read, self.path)
            if self._prune():
                await self._async_rewrite()

    def _prune(self, *, slack: bool = False) -> bool:
        """Drop records that are too old or exceed the maximum. Return if changed.

        With slack, the maximum may be exceeded by 10 % so that the file is not
        rewritten on every new record once it is full.
        """
        before = len(self._records)
        if self.retention_days > 0:
            cutoff = (dt_util.now().date() - timedelta(days=self.retention_days)).isoformat()
            if self._records and self._records[0].get("_day", cutoff) < cutoff:
                self._records = [r for r in self._records if r.get("_day", cutoff) >= cutoff]
        limit = self.max_entries + (self.max_entries // 10 if slack else 0)
        if self.max_entries > 0 and len(self._records) > limit:
            self._records = self._records[-self.max_entries :]
        return len(self._records) != before

    async def async_prune(self) -> None:
        """Apply the limits now (before showing or exporting records)."""
        async with self._lock:
            if self._prune():
                await self._async_rewrite()

    async def _async_rewrite(self) -> None:
        await self.hass.async_add_executor_job(_write, self.path, list(self._records))

    async def async_add(self, record: dict[str, Any]) -> None:
        """Add a record."""
        record.setdefault("_day", date.isoformat(dt_util.now().date()))
        async with self._lock:
            self._records.append(record)
            if self._prune(slack=True):
                await self._async_rewrite()
            else:
                await self.hass.async_add_executor_job(_append, self.path, record)

    async def async_update(self, record_id: str, changes: dict[str, Any]) -> None:
        """Update fields of a record."""
        async with self._lock:
            for record in self._records:
                if record.get("id") == record_id:
                    record.update(changes)
                    await self._async_rewrite()
                    return

    async def async_delete(self, ids: list[str]) -> int:
        """Delete records by id and return how many were removed."""
        wanted = set(ids)
        async with self._lock:
            before = len(self._records)
            self._records = [r for r in self._records if r.get("id") not in wanted]
            removed = before - len(self._records)
            if removed:
                await self._async_rewrite()
            return removed

    async def async_clear(self) -> None:
        """Delete all records."""
        async with self._lock:
            self._records = []
            await self._async_rewrite()

    async def async_set_limits(self, max_entries: int, retention_days: int) -> None:
        """Change the limits and apply them."""
        self.max_entries = max_entries
        self.retention_days = retention_days
        async with self._lock:
            if self._prune():
                await self._async_rewrite()
