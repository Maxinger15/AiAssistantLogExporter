"""Pseudonymization of assistant requests.

The anonymizer keeps sentences natural so that they stay useful for training:
generic room and device words stay as they are, while names that could identify a
household (people, brand or custom names, places) are replaced by stable,
realistic surrogates. Every replaced or recognized name is reported as a span, so
the values can be swapped again later and used as slot labels.

This module has no Home Assistant dependency so that it can be tested in isolation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any

from .const import ANON_STANDARD, ANON_STRICT

_VOCAB_DIR = Path(__file__).parent / "vocab"
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_ENTITY_ID_RE = re.compile(r"^([a-z_]+)\.([a-z0-9_]+)$")

PERSON_KINDS = frozenset({"person", "user"})

# Personal data patterns, most specific first. Each match is replaced by a fixed,
# obviously fake value of the same shape.
_PII_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("email", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "user@example.com"),
    ("url", re.compile(r"https?://\S+|www\.\S+"), "https://example.com"),
    (
        "iban",
        re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?\b", re.IGNORECASE),
        "DE00 0000 0000 0000 0000 00",
    ),
    (
        "coordinates",
        re.compile(r"-?\d{1,3}\.\d{4,},\s*-?\d{1,3}\.\d{4,}"),
        "52.5200, 13.4050",
    ),
    ("card", re.compile(r"\b\d{4}(?:[\s-]?\d{4}){2,3}(?:[\s-]?\d{1,3})?\b"), "0000 0000 0000 0000"),
    ("ip", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "192.0.2.1"),
    (
        "phone",
        re.compile(
            r"(?<![\w.])(?:\+|00)\d{1,3}[\s/-]?\d[\d\s/-]{5,}\d"
            r"|(?<![\w.])0\d{2,5}[\s/-]?\d[\d\s-]{3,}\d"
        ),
        "+49 30 1234567",
    ),
    ("number", re.compile(r"\b\d{7,}\b"), "1234567"),
]

# Short codes after words like "Code", "PIN", "Passwort" (door and alarm codes).
_CODE_RE = re.compile(
    r"((?<![^\W_])(?:code|pin|passwort|password|kennwort|passcode)(?![^\W_])[^\d\n]{0,15}?)"
    r"\d{3,8}\b",
    re.IGNORECASE,
)
_CODE_FAKE = "0000"


# Words used in Home Assistant intent slots and tool arguments.
_IDENTIFIER_WORDS = frozenset(
    [
        "name",
        "area",
        "floor",
        "domain",
        "device",
        "class",
        "state",
        "brightness",
        "color",
        "temperature",
        "position",
        "percentage",
        "volume",
        "level",
        "item",
        "items",
        "search",
        "query",
        "media",
        "artist",
        "album",
        "track",
        "duration",
        "hours",
        "minutes",
        "seconds",
        "start",
        "end",
        "date",
        "time",
        "entity",
        "id",
        "ids",
        "timer",
        "message",
        "response",
        "preferred",
        "conversation",
        "command",
        "source",
        "target",
        "targets",
        "success",
        "failed",
        "type",
        "data",
        "code",
        "speech",
        "plain",
        "value",
        "values",
        "key",
        "mode",
        "option",
        "options",
        "days",
        "weeks",
        "months",
        "count",
        "limit",
        "offset",
        "hvac",
        "preset",
        "fan",
        "speed",
        "tool",
        "args",
        "status",
        "description",
        "title",
        "summary",
        "location",
        "calendar",
        "list",
        "todo",
        "due",
        "rgb",
        "kelvin",
        "unit",
        "weather",
        "forecast",
    ]
)


@dataclass(frozen=True, slots=True)
class NameSource:
    """A name from the Home Assistant registries or states."""

    text: str
    kind: str  # area, floor, device, entity, person, user, zone, home


@dataclass(slots=True)
class Vocabulary:
    """Words that are safe to keep and pools for surrogates."""

    keep: frozenset[str]
    generic: frozenset[str]
    first_names: list[str]
    last_names: list[str]
    neutral: list[str]
    strict_labels: dict[str, str]
    _cache: dict[str, bool] = field(default_factory=dict, repr=False)


@lru_cache(maxsize=4)
def load_vocabulary(language: str | None) -> Vocabulary:
    """Load the vocabulary; generic words of all languages are merged."""
    generic: set[str] = set()
    common: set[str] = set()
    per_lang: dict[str, dict[str, Any]] = {}
    for path in sorted(_VOCAB_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        per_lang[path.stem] = data
        generic.update(w.lower() for w in data["generic"])
        common.update(w.lower() for w in data["common"])
    lang = (language or "en").split("-")[0].lower()
    pool = per_lang.get(lang) or per_lang["en"]
    return Vocabulary(
        keep=frozenset(generic | common),
        generic=frozenset(generic),
        first_names=list(pool["first_names"]),
        last_names=list(pool["last_names"]),
        neutral=list(pool["neutral"]),
        strict_labels=dict(pool["strict_labels"]),
    )


def is_generic_word(vocab: Vocabulary, word: str) -> bool:
    """Return whether a word is generic, including compounds like "Bettlicht".

    A compound counts as generic when it splits into known parts of at least three
    letters, optionally joined by a linking "s" ("Kinderzimmerlicht", "Arbeitszimmer").
    """
    low = word.lower()
    if low in vocab.keep:
        return True
    if (cached := vocab._cache.get(low)) is not None:
        return cached
    result = False
    for i in range(3, len(low) - 2):
        left, right = low[:i], low[i:]
        known_left = left in vocab.keep or (left.endswith("s") and left[:-1] in vocab.keep)
        if known_left and len(right) >= 3 and is_generic_word(vocab, right):
            result = True
            break
    vocab._cache[low] = result
    return result


def _match_case(original: str, replacement: str) -> str:
    if original.islower():
        return replacement.lower()
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    return replacement


def _slugify(text: str) -> str:
    return "_".join(t.lower() for t in _TOKEN_RE.findall(text)) or "unknown"


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def empty_mapping() -> dict[str, Any]:
    """Return an empty persistent mapping."""
    return {"tokens": {}, "phrases": {}, "counters": {}}


class Anonymizer:
    """Replace identifying names by stable surrogates."""

    def __init__(
        self,
        vocab: Vocabulary,
        names: list[NameSource],
        mapping: dict[str, Any] | None = None,
        *,
        strict: bool = False,
        domains: frozenset[str] | None = None,
    ) -> None:
        """Initialize from registry names and a persisted mapping.

        domains are the entity domains of the installation; only strings with one of
        them are treated as entity ids in tool arguments.
        """
        self.vocab = vocab
        self.domains = domains
        self.strict = strict
        self.mode = ANON_STRICT if strict else ANON_STANDARD
        self.mapping = mapping if mapping is not None else empty_mapping()
        for key in ("tokens", "phrases", "counters"):
            self.mapping.setdefault(key, {})
        self.dirty = False

        # Deduplicate names, longest first so that longer names win.
        seen: set[tuple[str, str]] = set()
        self._names: list[NameSource] = []
        for name in sorted(names, key=lambda n: len(n.text), reverse=True):
            text = name.text.strip()
            if not text or (key := (text.lower(), name.kind)) in seen:
                continue
            seen.add(key)
            self._names.append(NameSource(text, name.kind))

        def sensitive_tokens(text: str) -> list[str]:
            return [
                low
                for low in (t.lower() for t in _tokens(text))
                if len(low) >= 2 and not low.isdigit() and not is_generic_word(vocab, low)
            ]

        # People first, so that "Lenas Zimmer" is recognized as a possessive name.
        # Person names that are also ordinary words ("Rosa", "Klein") are only
        # matched when written capitalized, so that the word itself survives.
        self._person_tokens: set[str] = set()
        self._person_generic: set[str] = set()
        self._first_name_tokens: set[str] = set()
        for name in self._names:
            if name.kind not in PERSON_KINDS:
                continue
            raw = [t.lower() for t in _tokens(name.text) if len(t) >= 2 and not t.isdigit()]
            if not raw:
                continue
            self._first_name_tokens.add(raw[0])
            for low in raw:
                if is_generic_word(vocab, low):
                    self._person_generic.add(low)
                else:
                    self._person_tokens.add(low)
        self._all_person = self._person_tokens | self._person_generic
        self._other_tokens: set[str] = set()
        for name in self._names:
            if name.kind in PERSON_KINDS:
                continue
            for low in sensitive_tokens(name.text):
                if low in self._all_person or (low.endswith("s") and low[:-1] in self._all_person):
                    continue
                self._other_tokens.add(low)
        self._real_tokens = self._person_tokens | self._other_tokens | self._person_generic

        sensitive = sorted(self._person_tokens | self._other_tokens, key=len, reverse=True)
        # Possessive forms of person names ("Lenas Zimmer") are matched as well.
        alternatives = [
            re.escape(t) + "s?" if t in self._person_tokens else re.escape(t) for t in sensitive
        ]
        self._token_re = (
            re.compile(r"(?<![^\W_])(" + "|".join(alternatives) + r")(?![^\W_])", re.IGNORECASE)
            if alternatives
            else None
        )
        generic_people = sorted(self._person_generic, key=len, reverse=True)
        self._person_generic_re = (
            re.compile(
                r"(?<![^\W_])("
                + "|".join(re.escape(t.capitalize()) + "s?" for t in generic_people)
                + r")(?![^\W_])",
                re.IGNORECASE if strict else 0,
            )
            if generic_people
            else None
        )
        self._phrase_re: re.Pattern[str] | None = None
        if strict and self._names:
            self._phrase_re = re.compile(
                r"(?<![^\W_])(" + "|".join(re.escape(n.text) for n in self._names) + r")(?![^\W_])",
                re.IGNORECASE,
            )
        self._phrase_kind = {n.text.lower(): n.kind for n in self._names}
        self._list_item_values: list[str] = []

    # Surrogate allocation -------------------------------------------------

    def _next(self, counter: str) -> int:
        value = self.mapping["counters"].get(counter, 0) + 1
        self.mapping["counters"][counter] = value
        self.dirty = True
        return value

    def _pick(self, pool: list[str], counter: str) -> str:
        used = set(self.mapping["tokens"].values())
        while True:
            index = self._next(counter) - 1
            if index < len(pool):
                candidate = pool[index]
            else:
                candidate = f"{pool[index % len(pool)]}{index // len(pool) + 1}"
            if candidate.lower() in self._real_tokens or candidate in used:
                continue
            return candidate

    def token_surrogate(self, token_lower: str) -> str:
        """Return the stable surrogate for a sensitive token."""
        tokens = self.mapping["tokens"]
        if token_lower not in tokens:
            if token_lower in self._first_name_tokens:
                tokens[token_lower] = self._pick(self.vocab.first_names, "person")
            elif token_lower in self._all_person:
                tokens[token_lower] = self._pick(self.vocab.last_names, "last_name")
            else:
                tokens[token_lower] = self._pick(self.vocab.neutral, "neutral")
            self.dirty = True
        return tokens[token_lower]

    def _phrase_surrogate(self, phrase: str) -> str:
        key = f"{self._phrase_kind.get(phrase.lower(), 'entity')}:{phrase.lower()}"
        phrases = self.mapping["phrases"]
        if key not in phrases:
            kind = key.split(":", 1)[0]
            label = self.vocab.strict_labels.get(kind, kind.title())
            phrases[key] = f"{label} {self._next('strict_' + kind)}"
            self.dirty = True
        return phrases[key]

    # Text ----------------------------------------------------------------

    def _replace_tokens(self, text: str) -> str:
        def repl(match: re.Match[str]) -> str:
            word = match.group(0)
            low = word.lower()
            if low not in self._real_tokens and low[:-1] in self._all_person:
                return _match_case(word, self.token_surrogate(low[:-1]) + "s")
            return _match_case(word, self.token_surrogate(low))

        if self._token_re is not None:
            text = self._token_re.sub(repl, text)
        if self._person_generic_re is not None:
            text = self._person_generic_re.sub(repl, text)
        return text

    def _anonymized_name(self, name: NameSource) -> str:
        if self.strict:
            return self._phrase_surrogate(name.text)
        return self._replace_tokens(name.text)

    def anonymize_text(
        self, text: str, *, list_items: list[str] | None = None
    ) -> tuple[str, list[dict[str, Any]]]:
        """Return the pseudonymized text and the spans of recognized values."""
        inserted: list[tuple[str, str]] = []

        for item in list_items or []:
            if item and isinstance(item, str):
                pattern = re.compile(
                    r"(?<![^\W_])" + re.escape(item.strip()) + r"(?![^\W_])", re.IGNORECASE
                )
                if pattern.search(text):
                    text = pattern.sub("<item>", text)
                    inserted.append(("list_item", "<item>"))

        # Matches are first replaced by private-use markers, so that one fake value
        # is not matched again by a later pattern (a fake IBAN as a phone number).
        fakes: list[str] = []

        def marker(fake: str) -> str:
            fakes.append(fake)
            return chr(0xE000 + len(fakes) - 1)

        if _CODE_RE.search(text):
            text = _CODE_RE.sub(lambda m: m.group(1) + marker(_CODE_FAKE), text)
            inserted.append(("code", _CODE_FAKE))
        for kind, pattern, fake in _PII_PATTERNS:
            if pattern.search(text):
                text = pattern.sub(lambda _m, fake=fake: marker(fake), text)
                inserted.append((kind, fake))

        if self._phrase_re is not None:
            text = self._phrase_re.sub(lambda m: self._phrase_surrogate(m.group(0)), text)
        text = self._replace_tokens(text)
        for index, fake in enumerate(fakes):
            text = text.replace(chr(0xE000 + index), fake)
        return text, self._find_spans(text, inserted)

    def _find_spans(self, text: str, inserted: list[tuple[str, str]]) -> list[dict[str, Any]]:
        lowered = text.lower()
        candidates: list[tuple[str, str, bool]] = [(fake, kind, False) for kind, fake in inserted]
        for name in self._names:
            if name.kind == "user":
                continue
            surrogate = self._anonymized_name(name)
            is_generic = not self.strict and all(
                is_generic_word(self.vocab, t) for t in _tokens(name.text)
            )
            candidates.append((surrogate, name.kind, is_generic))
        # Single parts of person names ("wo ist Anna") are spans as well.
        for token in self._all_person:
            if surrogate := self.mapping["tokens"].get(token):
                candidates.append((surrogate, "person", False))

        spans: list[dict[str, Any]] = []
        taken: list[tuple[int, int]] = []
        for value, kind, is_generic in sorted(candidates, key=lambda c: len(c[0]), reverse=True):
            needle = value.lower()
            if not needle:
                continue
            start = lowered.find(needle)
            while start != -1:
                end = start + len(needle)
                bounded = (start == 0 or not lowered[start - 1].isalnum()) and (
                    end == len(lowered) or not lowered[end].isalnum()
                )
                if bounded and not any(s < end and start < e for s, e in taken):
                    taken.append((start, end))
                    spans.append(
                        {
                            "start": start,
                            "end": end,
                            "type": kind,
                            "value": text[start:end],
                            "generic": is_generic,
                        }
                    )
                start = lowered.find(needle, end)
        spans.sort(key=lambda s: s["start"])
        return spans

    # Structured values ------------------------------------------------------

    def anonymize_value(self, value: Any) -> Any:
        """Pseudonymize a tool argument value recursively."""
        if isinstance(value, str):
            if (match := _ENTITY_ID_RE.match(value)) and (
                self.domains is None or match.group(1) in self.domains
            ):
                domain, object_id = match.groups()
                return f"{domain}.{_slugify(self.anonymize_identifier(object_id))}"
            return self.anonymize_text(value)[0]
        if isinstance(value, list):
            return [self.anonymize_value(v) for v in value]
        if isinstance(value, dict):
            # Keys can be user-defined script fields ("anna_name"), so they are
            # pseudonymized like identifiers.
            return {
                (self.anonymize_identifier(k) if isinstance(k, str) else str(k)): (
                    self.anonymize_value(v)
                )
                for k, v in value.items()
            }
        return value

    def anonymize_identifier(self, identifier: str) -> str:
        """Pseudonymize an object id, tool name or argument name (snake_case).

        Unlike free text, every part that is not a generic word is replaced, because
        an identifier may still hold an old name that is no longer in the registries.
        """
        if self.strict:
            for name in self._names:
                if _slugify(name.text) == identifier:
                    return _slugify(self._phrase_surrogate(name.text))
        parts: list[str] = []
        for part in identifier.split("_"):
            low = part.lower()
            if (
                not low
                or low.isdigit()
                or len(low) < 3
                or low in _IDENTIFIER_WORDS
                or is_generic_word(self.vocab, low)
            ):
                parts.append(low)
            elif low not in self._real_tokens and low[:-1] in self._all_person:
                parts.append(self.token_surrogate(low[:-1]).lower() + "s")
            else:
                parts.append(self.token_surrogate(low).lower())
        return "_".join(parts)

    def anonymize_name(self, name: str) -> str:
        """Pseudonymize a single registry name (for the house structure)."""
        if self.strict and name.lower() in self._phrase_kind:
            return self._phrase_surrogate(name)
        return self.anonymize_text(name)[0]
