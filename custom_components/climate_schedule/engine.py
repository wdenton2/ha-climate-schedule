"""Pure scheduling rules. All times are local minutes after midnight, temperatures °F."""
from copy import deepcopy
from math import isfinite

FLOORS = ("down", "up")
THERMOSTATS = {"downstairs": "down", "upstairs": "up"}
MODES = ("heat_cool", "heat", "cool")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value, low, high):
    return type(value) in (float, int) and low <= value <= high and isfinite(value)


def minute(value):
    return type(value) is int and 0 <= value < 1440


def targets(row):
    # The live adapter also checks the selected thermostat limits.
    require(row.get("mode") in MODES, "Choose Heat/Cool, Heat, or Cool.")
    require(number(row["heat"], 40, 95) and number(row["cool"], 40, 95),
            "Choose targets between 40°F and 95°F.")
    if row["mode"] == "heat_cool":
        require(row["heat"] < row["cool"], "Heat must be lower than cool.")


def label(name):
    require(isinstance(name, str) and 0 < len(name.strip()) <= 36, "Enter a name up to 36 characters.")


def validate(config):
    presets = config["presets"]
    require(isinstance(presets, list) and type(config["active"]) is int
            and 0 <= config["active"] < len(presets), "Choose an active preset.")
    require(all(type(config[k]) is bool for k in ("on", "away")), "Invalid switch.")
    names = set()
    for preset in presets:
        label(preset["name"])
        name = preset["name"].strip().casefold()
        require(name not in names, "That preset name is already taken.")
        names.add(name)
        require("mode" not in preset, "Modes now belong to windows. Reload before editing.")
        for floor in FLOORS:
            rows = preset[floor]
            require(isinstance(rows, list) and rows, "Keep at least one window per floor.")
            last = -1
            for row in rows:
                label(row["name"])
                require(minute(row["start"]) and row["start"] > last,
                        "Give each window a unique start time.")
                last = row["start"]
                targets(row)
    ranges = config["ranges"]
    require(isinstance(ranges, list) and ranges and ranges[0]["start"] is None,
            "The first range must cover all lower temperatures.")
    for i, row in enumerate(ranges):
        targets(row)
        if i:
            require(number(row["start"], -100, 150) and
                    (i == 1 or row["start"] > ranges[i-1]["start"]),
                    "Outdoor boundaries must be in ascending order, without duplicates.")


def load_document(saved):
    """Upgrade a stored preset-wide schedule without changing the saved original."""
    doc = deepcopy(saved)
    config = doc["config"]
    presets = config["presets"]
    # Shared Away rules used to inherit whichever preset was active.
    active = presets[config["active"]]
    if "mode" in active:
        for rule in config["ranges"]:
            rule.setdefault("mode", active["mode"])
    for preset in presets:
        if "mode" in preset:
            old_mode = preset.pop("mode")
            for floor in FLOORS:
                for row in preset[floor]:
                    row.setdefault("mode", old_mode)
    validate(config)
    return doc


def window(rows, time):
    return next((r for r in reversed(rows) if r["start"] <= time), rows[-1])


def named(items, name, kind):
    """Avoid silently targeting the wrong window in older, ambiguous schedules."""
    label(name)
    matches = [item for item in items if item["name"].strip().casefold() == name.strip().casefold()]
    require(matches, f"No matching {kind} named {name!r}.")
    require(len(matches) == 1, f"Multiple {kind}s named {name!r}. Rename one before applying it.")
    return matches[0]


def apply_window(cfg, sim, action):
    floor = THERMOSTATS.get(action.get("thermostat"))
    require(floor, "Choose downstairs or upstairs.")
    preset = named(cfg["presets"], action.get("preset"), "preset")
    row = named(preset[floor], action.get("window"), "window")
    # Copy the settings at call time. Expiration follows the active schedule,
    # never the start or end of the borrowed window.
    sim["holds"][floor] = {
        "applied": True, "preset": preset["name"], "window": row["name"],
        "mode": row["mode"], "heat": row["heat"], "cool": row["cool"],
    }


def occupied(people):
    # Unknown location cannot prove absence. Empty registries are not evidence either.
    return not people or any(p in ("home", "unknown", "unavailable", "", None) for p in people)


def band(ranges, temp, previous=None):
    if previous is None:
        return sum(temp >= r["start"] for r in ranges[1:])
    i = previous
    while i + 1 < len(ranges) and temp >= ranges[i+1]["start"] + 1:
        i += 1
    while i > 0 and temp <= ranges[i]["start"] - 1:
        i -= 1
    return i


def pair(row):
    mode = row["mode"]
    return {"heat": row["heat"] if mode != "cool" else None,
            "cool": row["cool"] if mode != "heat" else None}


def evaluate(config, sim):
    preset = config["presets"][config["active"]]
    empty = not occupied(sim["people"])
    away = config["on"] and empty and config["away"] and sim["outdoor"] is not None
    index = band(config["ranges"], sim["outdoor"], sim["band"]) if away else None
    result = {"empty": empty, "band": index}
    for floor in FLOORS:
        current = window(preset[floor], sim["time"])
        source = current["name"]
        row = current
        if index is not None:
            row, source = config["ranges"][index], "Away"
        mode = row["mode"]
        hold = sim["holds"].get(floor)
        if hold and hold.get("applied"):
            source = f'{hold["preset"]} → {hold["window"]}'
            if hold.get("adjusted"):
                source += " (adjusted)"
            row, mode = hold, hold["mode"]
        elif hold:
            source = "Off" if hold.get("off") else "Manual"
            row = {**hold, "mode": mode}
        disabled = not config["on"] and not (hold and hold.get("applied"))
        if disabled:
            source = "Schedule off"
        idle = disabled or (hold and hold.get("off"))
        values = {"heat": None, "cool": None} if idle else pair(row)
        result[floor] = dict(values, mode=mode, source=source, start=current["start"])
    return result


def crossed(rows, before, after, any_start):
    """A clock advance through midnight can cross several changes."""
    for i, row in enumerate(rows):
        distance = (row["start"] - before) % 1440 or 1440
        if distance <= (after - before) % 1440 and (any_start or pair(rows[i-1]) != pair(row)):
            return True
    return False


def update(document, action):
    """Transactional adapter shared by local preview and the HA simulation endpoint."""
    doc = deepcopy(document)
    cfg, sim = doc["config"], doc["sim"]
    previous = evaluate(cfg, sim)
    require(action["revision"] == doc["revision"], "Schedule changed elsewhere. Reload before editing.")
    kind = action["type"]
    if kind == "save":
        new = deepcopy(action["config"])
        validate(new)
        if [r["start"] for r in new["ranges"]] != [r["start"] for r in cfg["ranges"]]:
            sim["band"] = None
        if new["active"] != cfg["active"] or new["on"] != cfg["on"]:
            sim["holds"].clear()
        doc["config"] = cfg = new
    elif kind == "apply_window":
        apply_window(cfg, sim, action)
    elif kind == "simulate":
        people, temp, time = action["people"], action["outdoor"], action["time"]
        require(isinstance(people, list) and len(people) == len(sim["people"]) and all(
            p in ("home", "not_home", "work", "unavailable", "unknown") for p in people),
            "Choose a location for each simulated person.")
        require(temp is None or number(temp, -150, 180), "Check the outdoor temperature.")
        require(minute(time), "Choose a time.")
        occupancy_changed = occupied(sim["people"]) != occupied(people)
        preset = cfg["presets"][cfg["active"]]
        for floor, hold in list(sim["holds"].items()):
            if (occupancy_changed and not hold.get("applied")) or crossed(
                    preset[floor], sim["time"], time, hold.get("off") or hold.get("applied")):
                del sim["holds"][floor]
        if "show_summary" in action:
            require(type(action["show_summary"]) is bool, "Invalid visibility setting.")
            sim["show_summary"] = action["show_summary"]
        sim.update(people=people, outdoor=temp, time=time)
    elif kind in ("hold", "off", "resume"):
        floor = action["floor"]
        require(floor in FLOORS and cfg["on"], "Enable scheduling first.")
        if kind == "resume":
            sim["holds"].pop(floor, None)
        elif kind == "off":
            sim["holds"][floor] = {"off": True}
        else:
            mode = previous[floor]["mode"]
            targets({**action, "mode": mode})
            if sim["holds"].get(floor, {}).get("applied"):
                # A manual adjustment during a borrowed mode must not expose
                # the dormant target from the underlying schedule.
                sim["holds"][floor].update(heat=action["heat"], cool=action["cool"])
                sim["holds"][floor]["adjusted"] = True
            else:
                sim["holds"][floor] = {k: action[k] for k in ("heat", "cool")}
    else:
        raise ValueError("Unknown operation.")
    result = evaluate(cfg, sim)
    # An override in one mode must not supply a dormant target in a new mode.
    for floor, hold in list(sim["holds"].items()):
        if not hold.get("off") and not hold.get("applied") and previous[floor]["mode"] != result[floor]["mode"]:
            del sim["holds"][floor]
    sim["band"] = result["band"]
    doc["revision"] += 1
    return doc


def snapshot(doc):
    return {**doc, "result": evaluate(doc["config"], doc["sim"])}


def example():
    def preset(name, mode, offset):
        def rows(data):
            return [dict(name=n, start=t, mode=mode, heat=h+offset, cool=c+offset) for n, t, h, c in data]
        return dict(name=name, down=rows([
            ("Morning", 360, 68, 74), ("Day", 540, 66, 76),
            ("Evening", 1020, 69, 74), ("Sleep", 1320, 64, 72)]),
            up=rows([("Morning", 390, 67, 73), ("Day", 510, 64, 77),
                     ("Sleep", 1260, 65, 71)]))
    return dict(revision=0, config=dict(on=True, away=True, active=0,
        presets=[preset("Spring", "heat_cool", 0), preset("Winter", "heat", -1),
                 preset("Summer", "cool", 1)],
        ranges=[dict(start=None, mode="heat", heat=63, cool=78),
                dict(start=40, mode="heat_cool", heat=60, cool=80),
                dict(start=70, mode="cool", heat=58, cool=82)]),
        sim=dict(time=615, people=["home", "work"], outdoor=52, band=None, holds={}))
