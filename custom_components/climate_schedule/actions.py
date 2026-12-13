"""Home Assistant action descriptions and registration for Climate Schedule."""
from . import DOMAIN
from .engine import FLOORS, THERMOSTATS

APPLY = "apply_window"


def action_description(config):
    """HA labels are shared, so expose the union and validate the tuple at call time."""
    presets = config["presets"]
    names = dict.fromkeys(row["name"] for p in presets for f in FLOORS for row in p[f])

    def field(name, description, choices):
        return {
            "name": name, "description": description, "required": True,
            "selector": {"select": {"options": choices, "mode": "dropdown"}},
        }

    return {
        "name": "Apply window",
        "description": "Apply one saved window to one floor. While scheduling is off this sends a one-time command.",
        "fields": {
            "thermostat": field("Thermostat", "Only this floor changes.", [
                {"value": key, "label": key.title()} for key in THERMOSTATS
            ]),
            "preset": field("Preset", "Use settings without activating this preset.",
                            [p["name"] for p in presets]),
            "window": field("Window", "Choose a name saved for this floor in that preset.", list(names)),
        },
    }


def register(hass):
    import voluptuous as vol
    from homeassistant.exceptions import ServiceValidationError
    from homeassistant.helpers.service import async_register_admin_service

    async def handle(call):
        session = hass.data.get(DOMAIN)
        if session is None:
            raise ServiceValidationError("Climate Schedule is not loaded.")
        try:
            await session.apply_window(call.data)
        except ValueError as exc:
            raise ServiceValidationError(str(exc)) from exc

    async_register_admin_service(hass, DOMAIN, APPLY, handle, schema=vol.Schema({
        vol.Required("thermostat"): vol.In(tuple(THERMOSTATS)),
        vol.Required("preset"): str,
        vol.Required("window"): str,
    }))
