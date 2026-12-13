from copy import deepcopy
import json
import unittest

from custom_components.climate_schedule.engine import example, load_document, occupied, snapshot, update, validate


class ScheduleTest(unittest.TestCase):
    def setUp(self):
        self.doc = example()

    def act(self, kind, **kwargs):
        self.doc = update(self.doc, dict(type=kind, revision=self.doc["revision"], **kwargs))
        return snapshot(self.doc)["result"]

    def step(self, **changes):
        inputs = {k: self.doc["sim"][k] for k in ("time", "people", "outdoor")}
        return self.act("simulate", **(inputs | changes))

    def leave(self, temp=52):
        return self.step(people=["work", "not_home"], outdoor=temp)

    def test_midnight(self):
        for t in [1320, 1439, 0, 359]:
            self.assertEqual(self.step(time=t)["down"]["source"], "Sleep")
        both = self.step(time=360)
        self.assertEqual(both["down"]["source"], "Morning")
        self.assertEqual(both["up"]["source"], "Sleep")

    def test_hold_only_expires_on_own_floor(self):
        self.step(time=360)
        self.act("hold", floor="down", heat=67, cool=75)
        self.assertEqual(self.step(time=391)["down"]["source"], "Manual")
        self.assertEqual(self.step(time=540)["down"]["source"], "Day")

    def test_equal_target_window_keeps_hold(self):
        rows = self.doc["config"]["presets"][0]["down"]
        rows.insert(2, dict(rows[1], start=700, name="Lunch"))
        self.act("hold", floor="down", heat=62, cool=75)
        self.assertEqual(self.step(time=702)["down"]["heat"], 62)
        self.assertEqual(self.step(time=1020)["down"]["heat"], 69)

    def test_off_until_window_or_occupancy(self):
        self.act("off", floor="up")
        self.assertEqual(self.step(time=1020)["up"]["source"], "Off")
        self.assertEqual(self.step(time=1260)["up"]["source"], "Sleep")
        self.act("off", floor="up")
        self.assertEqual(self.leave()["up"]["source"], "Away")
        self.act("off", floor="down")
        self.assertEqual(self.step(people=["home","work"])["down"]["source"], "Evening")

    def test_absence_and_return(self):
        self.act("hold", floor="up", heat=70, cool=78)
        both = self.leave()
        for f in ("down", "up"):
            self.assertEqual(both[f]["source"], "Away")
            self.assertEqual(both[f]["heat"], 60)
        self.step(time=1290)
        both = self.step(people=["work","home"])
        self.assertEqual(both["down"]["source"], "Evening")
        self.assertEqual(both["up"]["source"], "Sleep")

    def test_no_missing_presence(self):
        self.assertTrue(occupied([]))
        self.assertFalse(occupied(["not_home","Gym","work"]))
        for state in ("unknown","unavailable","home"):
            self.leave()
            self.assertIsNone(self.step(people=["not_home",state])["band"])

    def test_buffer_both_directions(self):
        self.assertEqual(self.leave(39.9)["band"], 0)
        for temp, wanted in [(40,0),(40.9,0),(41,1),(40,1),(39.1,1),(39,0),(85,2),(1,0)]:
            self.assertEqual(self.step(outdoor=temp)["band"], wanted)

    def test_station_returns_without_old_band(self):
        self.leave(39)
        self.assertEqual(self.step(outdoor=None)["up"]["source"], "Day")
        self.assertEqual(self.step(outdoor=40)["band"], 1)

    def test_offline_departure_clears_hold(self):
        self.act("hold", floor="down", heat=68, cool=73)
        self.assertEqual(self.leave(None)["down"]["source"], "Day")

    def test_recover_after_restart(self):
        self.leave(72)
        self.step(outdoor=70)
        self.doc = json.loads(json.dumps(self.doc))
        self.assertEqual(snapshot(self.doc)["result"]["band"],2)
        self.assertEqual(self.step(outdoor=69)["band"],1)

    def test_preview_inactive_preset_and_modes(self):
        c=deepcopy(self.doc["config"])
        c["presets"][1]["down"][1]["heat"]=64
        self.assertEqual(self.act("save",config=c)["down"]["heat"],66)
        c["active"]=1
        heat=self.act("save",config=c)["down"]
        self.assertEqual((heat["heat"],heat["cool"]),(64,None))
        c["active"]=2
        self.assertIsNone(self.act("save",config=c)["up"]["heat"])
        away = self.leave()
        self.assertEqual(away["down"]["mode"], "heat_cool")
        self.assertEqual(away["down"]["heat"], 60)

    def test_mixed_floor_modes_and_shared_away(self):
        cfg = deepcopy(self.doc["config"])
        spring = cfg["presets"][0]
        spring["down"][1]["mode"] = "heat"
        spring["up"][1]["mode"] = "cool"
        both = self.act("save", config=cfg)
        self.assertEqual((both["down"]["heat"], both["down"]["cool"]), (66, None))
        self.assertEqual((both["up"]["heat"], both["up"]["cool"]), (None, 77))
        self.assertEqual(self.leave(38)["up"]["mode"], "heat")
        self.assertEqual(self.step(outdoor=40)["up"]["mode"], "heat")
        for temp, mode in [(41, "heat_cool"), (71, "cool")]:
            away = self.step(outdoor=temp)
            for f in ("down","up"):
                self.assertEqual(away[f]["mode"], mode)
        self.assertEqual(self.step(outdoor=None)["down"]["mode"], "heat")
        self.step(outdoor=71)
        self.assertEqual(self.step(people=["home","work"]),both)
        later = self.step(time=1020)
        self.assertEqual(later["down"]["mode"], "heat_cool")
        self.assertEqual(later["up"]["mode"], "cool")

    def test_old_modes_upgrade_without_overwriting_edits(self):
        old = example()
        old["config"]["active"] = 1
        for p in old["config"]["presets"]:
            p["mode"] = p["up"][0]["mode"]
            for row in p["up"] + p["down"]:
                del row["mode"]
        for rule in old["config"]["ranges"]:
            del rule["mode"]
        upgraded = load_document(old)
        for before, after in zip(old["config"]["presets"], upgraded["config"]["presets"]):
            for f in ("up","down"):
                self.assertEqual(after[f], [dict(r,mode=before["mode"]) for r in before[f]])
        self.assertTrue(all(r["mode"]=="heat" for r in upgraded["config"]["ranges"]))
        upgraded["config"]["ranges"][1]["mode"] = "cool"
        self.assertEqual(load_document(upgraded), upgraded)

    def test_hold_expires_on_mode_change_only_on_affected_floor(self):
        for f in ("up","down"):
            self.act("hold",floor=f,heat=68,cool=74)
        cfg = deepcopy(self.doc["config"])
        cfg["presets"][0]["down"][1]["mode"] = "heat"
        both = self.act("save",config=cfg)
        self.assertEqual(both["down"]["source"], "Day")
        self.assertEqual(both["up"]["source"], "Manual")
        self.act("hold",floor="down",heat=68,cool=74)
        self.assertEqual(self.step(time=1020)["down"]["source"], "Evening")

    def test_single_target_validation_and_hidden_values(self):
        cfg = deepcopy(self.doc["config"])
        row = cfg["presets"][0]["down"][1]
        row.update(mode="heat",heat=80,cool=74)
        self.assertIsNone(self.act("save",config=cfg)["down"]["cool"])
        row["mode"]="heat_cool"
        with self.assertRaises(ValueError):
            self.act("save",config=cfg)
        row["mode"]="off"
        with self.assertRaises(ValueError):
            self.act("save",config=cfg)
        row["mode"]="cool"
        cfg["ranges"][0]["mode"]="fan"
        with self.assertRaises(ValueError):
            self.act("save",config=cfg)

    def test_manual_change_and_weather_mode_transition(self):
        self.leave(30)
        self.act("hold",floor="up",heat=68,cool=74)
        self.assertEqual(self.step(outdoor=40)["up"]["source"],"Manual")
        self.assertEqual(self.step(outdoor=41)["up"]["source"],"Away")
        self.assertEqual(self.step(outdoor=71)["up"]["cool"],82)

    def test_schedule_off(self):
        c=deepcopy(self.doc["config"])
        c["on"]=False
        self.act("save",config=c)
        self.assertEqual(self.leave()["up"]["source"],"Schedule off")
        c["on"]=True
        self.assertEqual(self.act("save",config=c)["band"],1)

    def test_validate(self):
        c=self.doc["config"]
        validate(c)
        for bad in [dict(c,active=-1),dict(c,ranges=[]),dict(c,presets=c["presets"]*2)]:
            with self.assertRaises(ValueError):
                validate(bad)
        for patch in [dict(start=540),dict(start=-2),dict(heat=80),dict(name=" ")]:
            bad=deepcopy(c)
            bad["presets"][0]["down"][0].update(patch)
            with self.assertRaises(ValueError):
                self.act("save",config=bad)
            self.assertEqual(self.doc,example())

    def test_reject_stale_save(self):
        with self.assertRaises(ValueError):
            update(self.doc,dict(type="off",revision=9,floor="up"))


if __name__ == "__main__":
    unittest.main()
