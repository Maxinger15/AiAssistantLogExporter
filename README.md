# AI Assistant Log Exporter

Home Assistant integration (HACS) that records how you use Assist – voice and text, with the built-in agent or an AI model – pseudonymizes it locally and lets you download it as a file. The goal: you can donate your usage data to help train better smart home assistants (intent recognition, finding out what is missing, understanding how people talk to their homes).

**Nothing is sent automatically.** You look at your entries, delete what you don't want to share, download the file and send it yourself.

*[Deutsche Version weiter unten](#deutsch)*

## What is recorded

One entry per request:

| Field | Example | Purpose |
|---|---|---|
| `utterance` | `mach in annas zimmer das licht auf 30 prozent` | the request, pseudonymized |
| `spans` | `[{"type": "area", "value": "annas zimmer", ...}]` | which parts are names (slot labels) |
| `category` | `device_control` | kind of request |
| `handled_by` / `agent_type` | `local_intent` / `homeassistant` | built-in matcher or AI model |
| `tool_calls` | `HassLightSet {"area": "Annas Zimmer", "brightness": 30}` | the recognized intent and slots |
| `result` / `error_code` | `error` / `no_valid_targets` | did it work? (`unrecognized` = the built-in agent ran no intent) |
| `retry_within_30s` | `true` | the user had to try again |
| `time_bucket`, `weekday` | `evening`, `sat` | usage patterns |
| `anonymization` | `standard` or `strict` | which mode was active |

**Not recorded:** audio, the assistant's answers, exact times, device, user or conversation IDs (conversations are only grouped by a salted hash).

The export file starts with a line containing the integration and HA version, the chosen profile, the number of exposed entities per domain and the pseudonymized structure of the house (areas and how many devices of which kind they have).

## Pseudonymization

Sentences stay natural so that they are useful for training:

- Generic words stay: *Küche*, *Wohnzimmer Deckenlicht*, *Rollladen*, *Kitchen*, *Ceiling light* …
- Names of people (persons, users) are replaced by other first names and surnames: *Lenas Zimmer* → *Annas Zimmer*.
- Other custom names (brands, places, nicknames) become neutral words: *Sonos Küche* → *Beta Küche*.
- E-mail addresses, phone numbers, URLs, IPs, IBANs, coordinates and long numbers are replaced by fake values.
- List contents (shopping list items) are removed by default.
- The mapping is stable (the same name always gets the same replacement) and never leaves your system.

**Strict mode** (advanced settings) also replaces generic names (*Küche* → *Raum 1*). Each entry records which mode was active.

Automatic pseudonymization can never be perfect for free text. Please look through your entries before sharing.

## Choosing what is recorded

Settings → Devices & services → AI Assistant Log Exporter → Configure.

The simple view only asks for a profile:

- **Balanced (recommended):** device control, status questions, timers, media, weather, scripts and misunderstood requests
- **Smart home only:** device control, status questions, misunderstood requests
- **Everything:** also lists, calendar and free conversations (list contents are still removed)

Tick *Show advanced settings* to choose categories one by one, limit to the built-in agent or AI models, exclude areas (e.g. the bedroom), block words, enable strict mode and set storage limits.

## Installation

1. HACS → Integrations → ⋮ → Custom repositories → add `https://github.com/Maxinger15/AiAssistantLogExporter` as *Integration*.
2. Install *AI Assistant Log Exporter* and restart Home Assistant.
3. Settings → Devices & services → Add integration → *AI Assistant Log Exporter*, read the notice and confirm.
4. Your recordings appear in the sidebar under **AI Logs** (admins only).

Requires Home Assistant 2026.11 or newer.

## Sharing your data

1. Open **AI Logs** in the sidebar, check the entries and delete what you don't want to share.
2. Click **Download** and confirm the notice.
3. Send the `.jsonl` file to the maintainer (e.g. via Discord).

By sending the file you agree that it is used to train and evaluate AI models for smart home assistants and that it may be published as part of a dataset. Please make sure the other people in your household are fine with that.

## How it works

The integration listens to the conversation chat log of Home Assistant, so it sees every agent and every entry point (voice satellites, the Assist dialog, the `conversation.process` action) without changing your pipelines and without being able to break Assist.

It uses a single interface that is not yet part of the documented public API: `async_subscribe_chat_logs` from the conversation integration. Home Assistant itself offers the same subscription to clients through its websocket API (`conversation/chat_log/subscribe`). To notice changes before they reach users, the end-to-end test below runs daily in GitHub Actions against the `stable`, `beta` and `dev` images of Home Assistant.

Data is stored in `.storage/ai_assistant_log_exporter/records.jsonl` inside your config folder.

## Development

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -r requirements_test.txt
.venv/bin/pytest
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

End-to-end test against a real Home Assistant in Docker (with a fake AI agent from `tests_e2e/fake_llm`):

```bash
.venv/bin/python tests_e2e/run_e2e.py --tag stable   # or beta, dev, 2026.11.3
```

---

## Deutsch

Diese Integration zeichnet deine Assist-Nutzung auf (Sprache und Text, eingebauter Agent oder KI-Modell), pseudonymisiert sie lokal und stellt sie als Datei zum Herunterladen bereit. So kannst du deine Nutzungsdaten spenden, um bessere Smart-Home-Assistenten zu trainieren.

**Es wird nichts automatisch verschickt.** Du siehst dir die Einträge an, löschst, was du nicht teilen willst, lädst die Datei herunter und schickst sie selbst.

- **Aufgezeichnet:** die Anfrage (pseudonymisiert), erkannter Intent mit Slots, Kategorie, ob Home Assistant selbst oder ein KI-Modell geantwortet hat, Ergebnis/Fehler, ob die Anfrage wiederholt wurde, Tageszeit und Wochentag, Pseudonymisierungsmodus.
- **Nicht aufgezeichnet:** Audio, Antworten des Assistenten, genaue Uhrzeiten, Geräte-, Benutzer- oder Gesprächs-IDs.
- **Pseudonymisierung:** Allgemeine Wörter (Küche, Deckenlicht) bleiben, Personennamen werden durch andere Namen ersetzt (*Lenas Zimmer* → *Annas Zimmer*), andere Eigennamen durch neutrale Wörter, Telefonnummern, E-Mails usw. durch Fantasiewerte. Listeninhalte werden standardmäßig entfernt. Im **strikten Modus** werden auch allgemeine Namen ersetzt (*Küche* → *Raum 1*).
- **Einstellungen:** In der einfachen Ansicht wählst du nur ein Profil (*Ausgewogen*, *Nur Smart Home*, *Alles*). Unter *Erweiterte Einstellungen anzeigen* findest du Kategorien, Assistent-Filter, ausgeschlossene Bereiche, Sperrwörter, strikten Modus und Speichergrenzen.
- **Teilen:** Seitenleiste → **AI Logs** → Einträge prüfen → **Herunterladen** → Datei schicken. Mit dem Senden stimmst du zu, dass die Daten zum Training und Testen von KI-Modellen verwendet und ggf. als Datensatz veröffentlicht werden. Bitte informiere die anderen Personen in deinem Haushalt.
