"""Private, admin-only preview store for the custom card."""
import asyncio

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.helpers.service import async_set_service_schema
from homeassistant.helpers.storage import Store

from . import DOMAIN
from .actions import APPLY, action_description
from .engine import example, load_document, snapshot, update


class Simulation:
    def __init__(self, hass):
        self.hass = hass
        self.lock = asyncio.Lock()
        self.store = Store(hass, 1, f"{DOMAIN}.preview")

    async def load(self):
        self.document = load_document(await self.store.async_load() or example())
        self.refresh_choices()

    def refresh_choices(self):
        async_set_service_schema(self.hass, DOMAIN, APPLY, action_description(self.document["config"]))

    async def apply_window(self, fields):
        """Resolve names and get the current revision under the same lock as edits."""
        async with self.lock:
            await self._commit({**fields, "type": APPLY, "revision": self.document["revision"]})
            self.hass.bus.async_fire("climate_schedule_window_applied")

    async def _commit(self, action):
        changed = update(self.document, action)
        await self.store.async_save(changed)
        self.document = changed
        if action["type"] == "save":
            self.refresh_choices()

    async def request(self, action):
        async with self.lock:
            if action is not None:
                await self._commit(action)
            return snapshot(self.document)


@websocket_api.websocket_command({
    vol.Required("type"): "climate_schedule/preview",
    vol.Optional("action"): dict,
})
@websocket_api.async_response
async def preview(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Preview is limited to administrators.")
        return
    session = hass.data.get(DOMAIN)
    if session is None:
        connection.send_error(msg["id"], "not_loaded", "Climate Schedule Preview is not loaded.")
        return
    try:
        result = await session.request(msg.get("action"))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        connection.send_error(msg["id"], "invalid_input", str(exc))
    else:
        connection.send_result(msg["id"], result)
