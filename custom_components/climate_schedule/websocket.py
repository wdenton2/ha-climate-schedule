"""Serialize UI edits, automatic decisions and one-shot actions."""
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
        self.scheduler = None
        self.closed = False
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
            if self.closed or not self.scheduler:
                raise ValueError("Configure thermostat entities before calling Apply window.")
            await self.scheduler.apply(fields)
            self.hass.bus.async_fire("climate_schedule_window_applied")

    async def _commit(self, action):
        previous = self.document["config"]
        changed = update(self.document, action)
        saving = action["type"] == "save"
        if saving and self.scheduler:
            if action.get("client") != 2:
                raise ValueError("Refresh the Climate Schedule card before saving.")
            cfg = changed["config"]
            if cfg["on"] and not previous["on"] and action.get("enable_live") is not True:
                raise ValueError("Confirm live scheduling before enabling.")
            reset = cfg["active"] != previous["active"] or cfg["on"] != previous["on"]
            if reset or not cfg["on"]:
                changed["live"] = dict(self.scheduler.identity)
            elif [r["start"] for r in cfg["ranges"]] != [r["start"] for r in previous["ranges"]]:
                changed["live"].pop("band", None)
        await self.store.async_save(changed)
        self.document = changed
        if saving:
            self.refresh_choices()
            if self.scheduler:
                await self.scheduler.reconcile(reset)
            self.hass.bus.async_fire("climate_schedule_window_applied")

    async def request(self, action):
        async with self.lock:
            if self.closed:
                raise ValueError("Reload Climate Schedule.")
            if action is not None:
                await self._commit(action)
            response = snapshot(self.document)
            response.pop("live", None)
            response["status"] = self.scheduler.status() if self.scheduler else {"configured": False}
            response["version"] = "0.2.0"
            return response


@websocket_api.websocket_command({
    vol.Required("type"): "climate_schedule/preview",
    vol.Optional("action"): dict,
})
@websocket_api.async_response
async def preview(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Climate Schedule is limited to administrators.")
        return
    session = hass.data.get(DOMAIN)
    if session is None:
        connection.send_error(msg["id"], "not_loaded", "Climate Schedule is not loaded.")
        return
    try:
        result = await session.request(msg.get("action"))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        connection.send_error(msg["id"], "invalid_input", str(exc))
    else:
        connection.send_result(msg["id"], result)
