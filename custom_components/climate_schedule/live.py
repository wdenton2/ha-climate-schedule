"""Local-time scheduling. No simulation inputs ever enter the device path."""
import logging
from datetime import timedelta
from math import isfinite

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_change
from homeassistant.util import dt as dt_util

from .engine import FLOORS, THERMOSTATS, apply_window, evaluate, pair, require

_LOGGER = logging.getLogger(__name__)


def outdoor(state):
    if state is None:
        return None
    try:
        value = float(state.state)
    except (ValueError, TypeError):
        return None
    unit = state.attributes.get("unit_of_measurement")
    if unit == "°C":
        value = value * 1.8 + 32
    elif unit != "°F":
        return None
    return value if isfinite(value) else None


def validate_bindings(options):
    for key, domain in (("down", "climate"), ("up", "climate"), ("station", "sensor")):
        require(options[key].startswith(domain + "."), "Check the selected entities.")
    require(options["up"] != options["down"], "Choose different thermostats.")
    require(options["people"] and all(p.startswith("person.") for p in options["people"]),
            "Choose at least one person.")


def window_key(now, start):
    # Distinguish the next occurrence even for a floor with only one daily start.
    day = now.date() - timedelta(days=int(start > now.hour * 60 + now.minute))
    return [day.isoformat(), start]


class Scheduler:
    def __init__(self, session, entry):
        self.session = session
        self.hass = session.hass
        self.entry = entry
        self.options = dict(entry.options)
        validate_bindings(self.options)
        self.identity = {"entities": self.options, "entry": entry.entry_id}
        self.errors = {}
        self.closed = False

    @property
    def doc(self):
        return self.session.document

    async def start(self):
        # Preview 'on' and a former installation's bindings are never live consent.
        stored = self.doc.get("live", {})
        if any(stored.get(k) != v for k, v in self.identity.items()):
            self.doc["config"]["on"] = False
            sim = self.doc["sim"]
            n = len(self.options["people"])
            sim.update(holds={}, band=None, people=(sim["people"] + ["home"] * n)[:n])
            self.doc["live"] = dict(self.identity)
            self.doc["revision"] += 1
            await self.session.store.async_save(self.doc)
        if self.hass.is_running:
            await self.listen(self.hass)
        else:
            from homeassistant.helpers.start import async_at_started
            self.entry.async_on_unload(async_at_started(self.hass, self.listen))

    async def listen(self, hass):
        if self.closed:
            return
        entities = [*self.options["people"], self.options["station"]]
        self.entry.async_on_unload(async_track_state_change_event(self.hass, entities, self.tick))
        self.entry.async_on_unload(async_track_time_change(self.hass, self.tick, second=0))
        await self.tick(None)

    async def tick(self, event):
        async with self.session.lock:
            if not self.closed:
                await self.reconcile()

    def conditions(self, now, previous):
        people = [self.hass.states.get(entity) for entity in self.options["people"]]
        return {
            "time": now.hour * 60 + now.minute,
            "people": [p.state if p else None for p in people],
            "outdoor": outdoor(self.hass.states.get(self.options["station"])),
            "band": previous.get("band"), "holds": {},
        }

    def status(self):
        return {"configured": True, "errors": self.errors.copy(),
                "away": self.doc["live"].get("band") is not None}

    async def reconcile(self, reset=False):
        """Only send changed decisions. A periodic read must not undo manual edits."""
        cfg, live = self.doc["config"], self.doc["live"]
        if self.closed or not cfg["on"]:
            self.errors.clear()
            return
        now = dt_util.now()
        before = {} if reset else live
        inputs = self.conditions(now, before)
        result = evaluate(cfg, inputs)
        updated = {**self.identity, "band": result["band"]}
        old_errors = self.errors.copy()
        for floor in FLOORS:
            last = before.get(floor, {})
            row = result[floor]
            key = window_key(now, row["start"])
            if last.get("override") and key == last["key"]:
                updated[floor] = last
                continue
            decision = dict(mode=row["mode"], **pair(row))
            current = {"key": key, "targets": decision, "empty": result["empty"]}
            state = self.hass.states.get(self.options[floor])
            occupancy_changed = last.get("empty") != result["empty"]
            boundary = last.get("key") != key
            changed = last.get("targets") != decision or occupancy_changed or last.get("override")
            # Turning a thermostat off by hand lasts until a start or occupancy
            # transition, even if a weather change occurs first.
            if state and state.state == "off" and not last.get("override"):
                changed = boundary or occupancy_changed
            if changed:
                try:
                    await self.send(floor, decision)
                except (HomeAssistantError, ValueError, TimeoutError) as exc:
                    if self.errors.get(floor) != str(exc):
                        _LOGGER.warning("Cannot apply %s schedule: %s", floor, exc)
                    self.errors[floor] = str(exc)
                    updated[floor] = last
                    continue
            self.errors.pop(floor, None)
            updated[floor] = current
        if updated != live:
            self.doc["live"] = updated
            await self.session.store.async_save(self.doc)
        if updated != live or old_errors != self.errors:
            self.hass.bus.async_fire("climate_schedule_window_applied")

    async def apply(self, fields):
        """The only allowed device write when automatic scheduling is off."""
        cfg = self.doc["config"]
        temp = {"holds": {}}
        apply_window(cfg, temp, fields)
        floor = THERMOSTATS[fields["thermostat"]]
        row = temp["holds"][floor]
        now = dt_util.now()
        start = evaluate(cfg, self.conditions(now, self.doc["live"]))[floor]["start"]
        await self.send(floor, row)
        self.errors.pop(floor, None)
        if cfg["on"]:
            self.doc["live"][floor] = {"override": True, "key": window_key(now, start)}
            await self.session.store.async_save(self.doc)

    async def send(self, floor, row):
        entity = self.options[floor]
        state = self.hass.states.get(entity)
        require(not self.closed and self.entry.options == self.options, "Reload the integration.")
        require(state and state.state not in ("unavailable", "unknown"), f"{entity} is unavailable.")
        attrs = state.attributes
        mode = row["mode"]
        require(mode in attrs.get("hvac_modes", ()), f"{entity} does not support {mode}.")
        unit = self.hass.config.units.temperature_unit
        require(unit in ("°F", "°C"), "Check the Home Assistant temperature unit.")

        def convert(value):
            target = value if unit == "°F" else (value - 32) / 1.8
            low, high = attrs.get("min_temp"), attrs.get("max_temp")
            require((low is None or target >= low) and (high is None or target <= high),
                    f"{value}°F is outside the limits of {entity}.")
            return target

        data = {"entity_id": entity, "hvac_mode": mode}
        if mode == "heat_cool":
            data.update(target_temp_low=convert(row["heat"]), target_temp_high=convert(row["cool"]))
        else:
            data["temperature"] = convert(row[mode])
        await self.hass.services.async_call("climate", "set_temperature", data, blocking=True)
