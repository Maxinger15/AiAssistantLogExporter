"""Tests for the pseudonymization."""

from __future__ import annotations

import pytest

from custom_components.ai_assistant_log_exporter.anonymizer import (
    Anonymizer,
    NameSource,
    load_vocabulary,
)

NAMES = [
    NameSource("Lenas Zimmer", "area"),
    NameSource("Küche", "area"),
    NameSource("Wohnzimmer Deckenlicht", "entity"),
    NameSource("Sonos Küche", "entity"),
    NameSource("Lena Müller", "person"),
    NameSource("Max", "user"),
    NameSource("Oben", "floor"),
    NameSource("Musterweg 5", "home"),
]


@pytest.fixture
def anonymizer() -> Anonymizer:
    """Return a standard anonymizer."""
    return Anonymizer(load_vocabulary("de"), NAMES)


def test_generic_names_stay(anonymizer: Anonymizer) -> None:
    """Generic room and device names are kept and marked as generic spans."""
    text, spans = anonymizer.anonymize_text("Schalte das Wohnzimmer Deckenlicht aus")
    assert text == "Schalte das Wohnzimmer Deckenlicht aus"
    assert spans == [
        {
            "start": 12,
            "end": 34,
            "type": "entity",
            "value": "Wohnzimmer Deckenlicht",
            "generic": True,
        }
    ]


def test_possessive_person_name(anonymizer: Anonymizer) -> None:
    """A person name inside an area name is replaced by a first name."""
    text, spans = anonymizer.anonymize_text("Mach in Lenas Zimmer das Licht auf 30 Prozent")
    first = anonymizer.mapping["tokens"]["lena"]
    assert text == f"Mach in {first}s Zimmer das Licht auf 30 Prozent"
    assert spans[0]["type"] == "area"
    assert spans[0]["value"] == f"{first}s Zimmer"
    assert "lena" not in text.lower()


def test_names_are_stable_and_case_preserving(anonymizer: Anonymizer) -> None:
    """The same name always gets the same surrogate, in matching case."""
    first, _ = anonymizer.anonymize_text("wo ist lena")
    second, _ = anonymizer.anonymize_text("Wo ist Lena?")
    surrogate = anonymizer.mapping["tokens"]["lena"]
    assert first == f"wo ist {surrogate.lower()}"
    assert second == f"Wo ist {surrogate}?"


def test_surname_and_brand(anonymizer: Anonymizer) -> None:
    """Surnames come from the surname pool, other names from the neutral pool."""
    text, _ = anonymizer.anonymize_text("Ist Frau Müller da? Spiel Musik auf Sonos Küche")
    tokens = anonymizer.mapping["tokens"]
    assert "Müller" not in text and "Sonos" not in text
    assert tokens["müller"] in load_vocabulary("de").last_names
    assert tokens["sonos"] in load_vocabulary("de").neutral


def test_real_names_are_never_used_as_surrogates(anonymizer: Anonymizer) -> None:
    """A surrogate never equals a real name of the household (Max is a user)."""
    anonymizer.anonymize_text("Lena und Max")
    assert "Max" not in anonymizer.mapping["tokens"].values()


def test_common_words_are_not_replaced(anonymizer: Anonymizer) -> None:
    """A floor named "Oben" does not change the word in other sentences."""
    text, _ = anonymizer.anonymize_text("mach oben alles aus")
    assert text == "mach oben alles aus"


def test_personal_data_patterns(anonymizer: Anonymizer) -> None:
    """Phone numbers, e-mails and URLs are replaced by fake values."""
    text, spans = anonymizer.anonymize_text(
        "Schick an max.mustermann@web.de und ruf 0171 9876543 an, siehe https://foo.bar/x"
    )
    assert "web.de" not in text and "9876543" not in text and "foo.bar" not in text
    assert {s["type"] for s in spans} >= {"email", "phone", "url"}


def test_list_items(anonymizer: Anonymizer) -> None:
    """List items are removed from the text."""
    text, spans = anonymizer.anonymize_text(
        "Setz Kondome auf die Einkaufsliste", list_items=["Kondome"]
    )
    assert text == "Setz <item> auf die Einkaufsliste"
    assert spans[0]["type"] == "list_item"


def test_tool_args(anonymizer: Anonymizer) -> None:
    """Tool arguments and entity ids use the same mapping as the text."""
    args = anonymizer.anonymize_value(
        {"area": "Lenas Zimmer", "name": "light.lenas_zimmer_decke", "brightness": 30}
    )
    first = anonymizer.mapping["tokens"]["lena"]
    assert args == {
        "area": f"{first}s Zimmer",
        "name": f"light.{first.lower()}s_zimmer_decke",
        "brightness": 30,
    }


def test_mapping_survives_new_instance(anonymizer: Anonymizer) -> None:
    """A persisted mapping gives the same surrogates after a restart."""
    text, _ = anonymizer.anonymize_text("wo ist Lena")
    again = Anonymizer(load_vocabulary("de"), NAMES, anonymizer.mapping)
    assert again.anonymize_text("wo ist Lena")[0] == text


def test_strict_mode() -> None:
    """Strict mode replaces whole names, generic ones included."""
    strict = Anonymizer(load_vocabulary("de"), NAMES, strict=True)
    assert strict.mode == "strict"
    text, spans = strict.anonymize_text("Wie warm ist es in der Küche")
    assert text == "Wie warm ist es in der Raum 1"
    assert spans[0]["type"] == "area"
    assert spans[0]["generic"] is False
    text, _ = strict.anonymize_text("schalte das wohnzimmer deckenlicht aus")
    assert text == "schalte das Gerät 1 aus"


def test_english_vocabulary() -> None:
    """English names keep generic words as well."""
    anonymizer = Anonymizer(
        load_vocabulary("en"), [NameSource("Emma's Bedroom", "area"), NameSource("Emma", "person")]
    )
    text, _ = anonymizer.anonymize_text("turn off the light in emma's bedroom")
    assert "emma" not in text
    assert text.endswith("'s bedroom")


def test_compound_words_are_generic() -> None:
    """German compounds of generic parts are not treated as names."""
    anonymizer = Anonymizer(
        load_vocabulary("de"),
        [NameSource("Bettlicht", "entity"), NameSource("Kinderzimmerlampe", "entity")],
    )
    assert anonymizer.anonymize_text("Mach das Bettlicht und die Kinderzimmerlampe an")[0] == (
        "Mach das Bettlicht und die Kinderzimmerlampe an"
    )


def test_generic_adjectives_survive_system_names() -> None:
    """Words like "nächste" stay even if an entity name contains them."""
    anonymizer = Anonymizer(load_vocabulary("de"), [NameSource("Nächster Termin Arbeit", "entity")])
    assert (
        anonymizer.anonymize_text("Wann ist der nächste Termin")[0] == "Wann ist der nächste Termin"
    )


def test_person_names_that_are_words() -> None:
    """A person called "Rosa Klein" is replaced, the colour "rosa" is not."""
    anonymizer = Anonymizer(load_vocabulary("de"), [NameSource("Rosa Klein", "person")])
    text, spans = anonymizer.anonymize_text("Wo ist Rosa? Mach das Licht rosa")
    assert "Rosa" not in text
    assert text.endswith("Mach das Licht rosa")
    assert spans[0]["type"] == "person"


def test_argument_names_are_pseudonymized() -> None:
    """User-defined script fields can contain names; known slot names stay."""
    anonymizer = Anonymizer(load_vocabulary("de"), [NameSource("Lena", "person")])
    args = anonymizer.anonymize_value({"lena_nachricht": "hi", "area": "Küche"})
    first = anonymizer.mapping["tokens"]["lena"].lower()
    assert args == {f"{first}_nachricht": "hi", "area": "Küche"}


def test_unknown_object_id_parts_are_replaced() -> None:
    """Entity ids may hold old names that are no longer in the registries."""
    anonymizer = Anonymizer(load_vocabulary("de"), [], domains=frozenset({"script"}))
    value = anonymizer.anonymize_value("script.mustermann_anrufen")
    assert "mustermann" not in value
    assert value.startswith("script.")
    # Not a domain of the installation: treated as text.
    assert anonymizer.anonymize_value("anna.becker") == "anna.becker"


def test_list_items_respect_word_boundaries(anonymizer: Anonymizer) -> None:
    """Removing the item "Ei" does not touch "Einkaufsliste"."""
    text, _ = anonymizer.anonymize_text("Setz Ei auf die Einkaufsliste", list_items=["Ei"])
    assert text == "Setz <item> auf die Einkaufsliste"


def test_codes_and_cards(anonymizer: Anonymizer) -> None:
    """Door codes and card numbers are replaced."""
    text, _ = anonymizer.anonymize_text(
        "Der Code ist 4711, Karte 4111 1111 1111 1111, iban de12 3456 7890 1234 5678 90"
    )
    assert "4711" not in text and "4111" not in text and "3456" not in text
