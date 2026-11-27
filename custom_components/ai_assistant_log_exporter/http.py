"""HTTP view for downloading the export."""

from __future__ import annotations

from aiohttp import web
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.util import dt as dt_util

from .const import DOMAIN, EXPORT_URL
from .export import async_build_export


class ExportView(HomeAssistantView):
    """Serve the pseudonymized records as a JSON Lines download (admins only)."""

    url = EXPORT_URL
    name = f"api:{DOMAIN}:export"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        """Return the export file."""
        hass = request.app[KEY_HASS]
        user = request.get("hass_user")
        if user is None or not user.is_admin:
            return web.Response(status=403)
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return web.Response(status=404)
        body = await async_build_export(entries[0].runtime_data)
        filename = f"ai_assistant_logs_{dt_util.now().strftime('%Y%m%d')}.jsonl"
        return web.Response(
            body=body.encode("utf-8"),
            content_type="application/x-ndjson",
            charset="utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
