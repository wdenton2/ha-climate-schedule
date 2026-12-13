"""Run with the supported Home Assistant package. No devices or network access."""
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

try:
    from homeassistant.core import HomeAssistant
except ModuleNotFoundError:
    HomeAssistant = None
else:
    from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
    from custom_components.climate_schedule import config_flow, live
    from custom_components.climate_schedule.websocket import Simulation

OPTIONS = dict(down="climate.lower", up="climate.upper", station="sensor.outside",
               people=["person.one", "person.two", "person.three"])
CALL = dict(thermostat="downstairs", preset="Summer", window="Morning")


@unittest.skipUnless(HomeAssistant, "install Home Assistant to exercise live scheduling")
class LiveTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.hass = HomeAssistant(directory.name)
        self.hass.config.units = US_CUSTOMARY_SYSTEM
        await self.hass.async_start()
        self.sent = []

        async def capture(call):
            self.sent.append(dict(call.data))

        self.hass.services.async_register("climate", "set_temperature", capture)
        self.state = self.hass.states.async_set
        for person in OPTIONS["people"]:
            self.state(person, "Work")
        self.state("person.three", "home")
        self.station(39)
        self.attrs = dict(hvac_modes=["heat", "cool", "heat_cool"], min_temp=45, max_temp=90)
        for key in ("down", "up"):
            self.state(OPTIONS[key], "heat", self.attrs)
        self.clock = patch.object(live.dt_util, "now", return_value=datetime(2026, 1, 3, 10, 0)).start()
        self.addCleanup(patch.stopall)
        self.cleanup = []
        await self.load()

    def station(self, value):
        self.state(OPTIONS["station"], str(value), {"unit_of_measurement":"°F"})

    async def load(self, options=OPTIONS):
        self.entry = SimpleNamespace(entry_id="test", options=options, async_on_unload=self.cleanup.append)
        self.session = Simulation(self.hass)
        await self.session.load()
        self.live = self.session.scheduler = live.Scheduler(self.session, self.entry)
        await self.live.start()

    async def stop(self):
        self.live.closed = True
        while self.cleanup:
            self.cleanup.pop()()
        await self.hass.async_block_till_done()

    async def asyncTearDown(self):
        await self.stop()
        await self.hass.async_stop()

    async def action(self, **kwargs):
        return await self.session.request(dict(revision=self.session.document["revision"], **kwargs))

    async def switch(self, on=True):
        return await self.action(type="save", client=2, enable_live=on,
                                 config=dict(self.session.document["config"], on=on))

    async def test_forms_and_limits(self):
        flow = config_flow.ClimateScheduleFlow()
        flow.hass = self.hass
        with patch.object(flow, "_async_current_entries", return_value=[]):
            form = await flow.async_step_user()
            self.assertEqual(form["data_schema"](OPTIONS), OPTIONS)
            self.assertEqual((await flow.async_step_user(OPTIONS))["options"], OPTIONS)
        settings = config_flow.ScheduleOptions()
        settings.hass = self.hass
        with patch.object(config_flow.ScheduleOptions, "config_entry", self.entry):
            form = await settings.async_step_init()
            self.assertEqual(form["data_schema"](OPTIONS), OPTIONS)
            self.assertEqual((await settings.async_step_init(OPTIONS))["data"], OPTIONS)
        self.state("climate.lower", "heat", {**self.attrs, "max_temp": 70})
        with self.assertRaises(ValueError):
            await self.session.apply_window(CALL)
        self.assertFalse(self.sent)

    async def test_setup_and_change(self):
        self.assertFalse(config_flow.errors(config_flow.schema()(OPTIONS)))
        self.assertTrue(config_flow.errors(dict(OPTIONS, up=OPTIONS["down"])))
        self.assertTrue(config_flow.errors(dict(OPTIONS, people=[])))
        self.assertFalse(self.live.doc["config"]["on"])
        self.assertEqual(len(self.live.doc["sim"]["people"]), 3)
        self.assertFalse(self.sent)
        for client in (1, 2):
            with self.assertRaises(ValueError):
                await self.action(type="save", client=client, config=dict(self.live.doc["config"],on=True))
        await self.switch()
        self.assertEqual(len(self.sent), 2)
        await self.stop()
        await self.load(dict(OPTIONS, people=["person.one"]))
        self.assertFalse(self.live.doc["config"]["on"])
        self.assertEqual(len(self.sent), 2)

    async def test_off_restart_and_explicit_call(self):
        await self.switch()
        await self.switch(False)
        self.sent.clear()
        await self.stop()
        await self.load()
        self.state("person.three", "not_home")
        self.station(90)
        self.clock.return_value = datetime(2026,1,4,7)
        await self.live.tick(None)
        self.assertFalse(self.sent)
        await self.session.apply_window(CALL)
        self.assertEqual(self.sent, [dict(entity_id="climate.lower", hvac_mode="cool", temperature=75)])
        await self.live.tick(None)
        self.assertFalse(self.live.doc["config"]["on"])
        self.assertEqual(len(self.sent), 1)

    async def test_events_hysteresis_and_periodic_read(self):
        await self.switch()
        self.assertEqual(self.sent[0]["target_temp_low"], 66)
        self.state("person.three", "Gym")
        await self.hass.async_block_till_done()
        self.assertEqual([c["temperature"] for c in self.sent[-2:]], [63,63])
        self.station(40.9)
        await self.hass.async_block_till_done()
        self.assertEqual(len(self.sent), 4)
        # Remove the state listener to prove the minute callback works alone.
        self.cleanup.pop(0)()
        self.station(41)
        await self.live.tick(None)
        self.assertEqual(self.sent[-1]["target_temp_high"], 80)
        await self.live.tick(None)
        self.assertEqual(len(self.sent), 6)
        self.station("unavailable")
        await self.live.tick(None)
        self.assertEqual(self.sent[-1]["target_temp_high"], 77)
        self.station(71)
        await self.live.tick(None)
        self.assertEqual(self.sent[-1]["temperature"], 82)
        self.state("person.one", "unknown")
        await self.live.tick(None)
        self.assertEqual(self.sent[-1]["target_temp_high"], 77)

    async def test_real_and_simulated_inputs_are_separate(self):
        await self.switch()
        self.sent.clear()
        await self.action(type="simulate", time=300, outdoor=90, people=["work"]*3, show_summary=False)
        await self.action(type="apply_window", **CALL)
        await self.live.tick(None)
        self.assertFalse(self.sent)
        self.assertNotIn("live", await self.session.request(None))
        self.assertFalse(self.live.doc["sim"]["show_summary"])

    async def test_expiry_even_for_equal_targets_and_away(self):
        cfg = deepcopy(self.live.doc["config"])
        rows = cfg["presets"][0]["down"]
        rows.insert(2, dict(rows[1], name="Lunch", start=630))
        await self.action(type="save", config=cfg, client=2)
        await self.switch()
        self.sent.clear()
        await self.session.apply_window(CALL)
        self.state("person.three", "Work")
        await self.hass.async_block_till_done()
        self.assertEqual([c["entity_id"] for c in self.sent], ["climate.lower","climate.upper"])
        await self.stop()
        await self.load()
        self.assertEqual(len(self.sent), 2)
        self.clock.return_value = datetime(2026,1,3,10,30)
        await self.live.tick(None)
        self.assertEqual(self.sent[-1], dict(entity_id="climate.lower", hvac_mode="heat", temperature=63))

    async def test_manual_hold_and_off_thermostat(self):
        await self.switch()
        self.sent.clear()
        self.state("climate.lower", "heat", {**self.attrs, "temperature": 70})
        self.state("climate.upper", "off", self.attrs)
        await self.live.tick(None)
        self.assertFalse(self.sent)
        self.clock.return_value = datetime(2026,1,3,17)
        await self.live.tick(None)
        self.assertEqual([c["entity_id"] for c in self.sent], ["climate.lower"])
        self.clock.return_value = datetime(2026,1,3,21)
        await self.live.tick(None)
        self.assertEqual(self.sent[-1]["entity_id"], "climate.upper")
