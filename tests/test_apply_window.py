"""Exercise saved window calls without a running Home Assistant instance."""
import asyncio
import json
import sys
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from custom_components.climate_schedule import DOMAIN, actions
from custom_components.climate_schedule.engine import example, load_document, snapshot, update


class ApplyWindowTest(unittest.TestCase):
    def setUp(self):
        self.doc = example()

    def act(self, kind, **fields):
        self.doc = update(self.doc, dict(type=kind, revision=self.doc["revision"], **fields))
        return snapshot(self.doc)["result"]

    def apply(self, thermostat="downstairs", preset="Summer", window="Morning"):
        return self.act("apply_window", thermostat=thermostat, preset=preset, window=window)

    def advance(self, **fields):
        inputs = {k: self.doc["sim"][k] for k in ("time", "people", "outdoor")}
        return self.act("simulate", **(inputs | fields))

    def test_only_one_floor_with_case_insensitive_names(self):
        before = deepcopy(self.doc)
        result = self.apply(preset=" summer ", window="morning")
        self.assertEqual(result["down"]["mode"], "cool")
        self.assertEqual((result["down"]["heat"], result["down"]["cool"]), (None,75))
        self.assertEqual(result["up"], snapshot(before)["result"]["up"])
        self.assertEqual(self.doc["config"], before["config"])
        self.assertEqual(self.advance(time=1019)["down"]["source"], "Summer → Morning")
        self.assertEqual(self.advance(time=1020)["down"]["source"], "Evening")

    def test_overlapping_calls_and_overnight(self):
        self.advance(time=1390)
        self.apply("upstairs")
        both = self.apply("downstairs", "Winter")
        self.assertEqual((both["down"]["heat"], both["up"]["cool"]), (67,74))
        self.doc = load_document(json.loads(json.dumps(self.doc)))
        both = self.advance(time=360)
        self.assertEqual(both["down"]["source"], "Morning")
        self.assertEqual(both["up"]["source"], "Summer → Morning")
        self.assertEqual(self.advance(time=390)["up"]["source"], "Morning")

    def test_expires_even_if_active_temperatures_repeat(self):
        rows = self.doc["config"]["presets"][0]["down"]
        rows.insert(2, dict(rows[1], start=630, name="Same targets"))
        self.apply()
        self.assertEqual(self.advance(time=630)["down"]["source"], "Same targets")

    def test_away_keep_current_weather_for_other_floor(self):
        self.advance(people=["work","not_home"], outdoor=25)
        away = self.apply()
        self.assertEqual(away["down"]["cool"],75)
        self.assertEqual(away["up"]["heat"],63)
        changed = self.advance(outdoor=73)
        self.assertEqual(changed["down"]["cool"],75)
        self.assertEqual(changed["up"]["cool"],82)
        self.assertEqual(self.advance(time=1020)["down"]["cool"],82)

    def test_override_survives_arrival_and_uses_latest_schedule_afterwards(self):
        self.advance(people=["work","not_home"])
        self.apply(preset="Winter")
        arrived = self.advance(people=["home","not_home"])
        self.assertEqual(arrived["down"]["source"],"Winter → Morning")
        self.assertEqual(arrived["up"]["source"],"Day")
        self.assertEqual(self.advance(time=1020)["down"]["source"],"Evening")

    def test_manual_resume_and_replacement(self):
        self.apply()
        both = self.apply(preset="Spring",window="Sleep")
        self.assertEqual((both["down"]["heat"], both["down"]["cool"]),(64,72))
        self.assertEqual(self.act("resume",floor="down")["down"]["source"],"Day")

    def test_missing_or_ambiguous_never_falls_back(self):
        rows=self.doc["config"]["presets"][2]["down"]
        rows[-1]["name"]=" MORNING "
        before=deepcopy(self.doc)
        for inputs in [("upstairs","Summer","Evening"), ("any","Summer","Day"),
                       ("downstairs","Summer","Morning"), ("upstairs","Missing","Day")]:
            with self.assertRaises(ValueError):
                self.apply(*inputs)
            self.assertEqual(self.doc,before)

    def test_dropdown_metadata_uses_user_schedules(self):
        cfg=self.doc["config"]
        cfg["presets"][0]["up"][0]["name"]="Early shift"
        fields=actions.action_description(cfg)["fields"]
        self.assertEqual(fields["preset"]["selector"]["select"]["options"],["Spring","Winter","Summer"])
        choices=fields["window"]["selector"]["select"]["options"]
        self.assertIn("Early shift",choices)
        self.assertEqual(choices.count("Morning"),1)


class RegistrationTest(unittest.IsolatedAsyncioTestCase):
    async def test_mock_ha_action_serialization(self):
        # Stub only the HA boundary. Use the actual registration, session, validation,
        # persistence path and engine. No climate services exist in this test.
        registry=Mock()
        identity=lambda fn:fn
        api=SimpleNamespace(websocket_command=lambda schema:identity,async_response=identity)
        store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
        vol=SimpleNamespace(Required=identity, Optional=identity, Schema=identity, In=identity)
        class Invalid(Exception):
            pass
        modules={
            "homeassistant.components":SimpleNamespace(websocket_api=api),
            "homeassistant.exceptions":SimpleNamespace(ServiceValidationError=Invalid),
            "homeassistant.helpers.service":registry,
            "homeassistant.helpers.storage":SimpleNamespace(Store=lambda *args:store),
            "voluptuous":vol,
        }
        hass=SimpleNamespace(data={},bus=Mock())
        with patch.dict(sys.modules,modules):
            sys.modules.pop("custom_components.climate_schedule.websocket", None)
            from custom_components.climate_schedule.websocket import Simulation
            actions.register(hass)
            _,domain,service,handle=registry.async_register_admin_service.call_args.args
            self.assertEqual((domain,service),("climate_schedule","apply_window"))
            session=hass.data[DOMAIN]=Simulation(hass)
            await session.load()
            def call(floor):
                return SimpleNamespace(data=dict(thermostat=floor,preset="Summer",window="Morning"))
            with self.assertRaises(Invalid):
                await handle(call("downstairs"))
            async def simulate(fields):
                await session._commit({**fields, "type": "apply_window", "revision": session.document["revision"]})
            session.scheduler=SimpleNamespace(apply=simulate, status=lambda: {"configured":True})
            await asyncio.gather(handle(call("downstairs")),handle(call("upstairs")))
            result=await session.request(None)
            self.assertEqual(result["revision"],2)
            self.assertEqual(set(result["sim"]["holds"]),{"up","down"})
            self.assertEqual(store.async_save.await_count,2)
            self.assertEqual(hass.bus.async_fire.call_count,2)
            with self.assertRaises(Invalid):
                await handle(call("invalid"))
            self.assertEqual(store.async_save.await_count,2)
