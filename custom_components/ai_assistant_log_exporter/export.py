"""Build the export file."""

from __future__ import annotations

from collections import Counter
import json
from typing import Any

from homeassistant.const import __version__ as HA_VERSION
from homeassistant.helpers import area_registry as ar

from .const import CONF_EXCLUDED_AREAS, CONF_PROFILE, NOTICE_TEXT, SCHEMA_VERSION, VERSION
from .filters import profile_for
from .recorder import Recorder
from .storage import public_record


async def async_build_export(recorder: Recorder) -> str:
    """Return the export as JSON Lines: a meta line followed by all records."""
    hass = recorder.hass
    context, anonymizer = await recorder.async_get_anonymizer()
    await recorder.storage.async_prune()
    records = [public_record(r) for r in recorder.storage.records]
    excluded_areas = set(recorder.options.get(CONF_EXCLUDED_AREAS, []))

    exposed = set(context.exposed)
    exposed_domains = Counter(eid.split(".", 1)[0] for eid in exposed)
    areas = ar.async_get(hass)
    structure: list[dict[str, Any]] = []
    for area in areas.async_list_areas():
        if area.id in excluded_areas:
            continue
        counts = Counter(
            eid.split(".", 1)[0]
            for eid, area_id in context.entity_area.items()
            if area_id == area.id and eid in exposed
        )
        structure.append(
            {"area": anonymizer.anonymize_name(area.name), "exposed_entities": dict(counts)}
        )

    options = recorder.options
    meta = {
        "type": "meta",
        "schema": SCHEMA_VERSION,
        "integration_version": VERSION,
        "ha_version": HA_VERSION,
        "ha_language": hass.config.language,
        "profile": options.get(CONF_PROFILE) or profile_for(options),
        "anonymization": recorder.anonymization_mode,
        "record_count": len(records),
        "exposed_entities_by_domain": dict(exposed_domains),
        "house_structure": structure,
        "agent_types": sorted({r["agent_type"] for r in records if r.get("agent_type")}),
        "notice": NOTICE_TEXT,
    }
    recorder.async_after_export()
    lines = [json.dumps(meta, ensure_ascii=False)]
    lines.extend(json.dumps(r, ensure_ascii=False) for r in records)
    return "\n".join(lines) + "\n"
