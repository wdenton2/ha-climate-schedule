"""Entity selection for new installations and existing preview entries."""
import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, OptionsFlowWithReload
from homeassistant.core import callback
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from . import DOMAIN


def entity(domain, **kwargs):
    return EntitySelector(EntitySelectorConfig(domain=domain, **kwargs))


def schema():
    return vol.Schema({
        vol.Required("down"): entity("climate"),
        vol.Required("up"): entity("climate"),
        vol.Required("station"): entity("sensor", device_class="temperature"),
        vol.Required("people"): entity("person", multiple=True),
    })


def errors(data):
    if data is None:
        return {}
    if data["down"] == data["up"]:
        return {"up": "duplicate"}
    if not data["people"]:
        return {"people": "empty"}
    return {}


class ClimateScheduleFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None and not errors(user_input):
            return self.async_create_entry(title="Climate Schedule", data={}, options=user_input)
        return self.async_show_form(step_id="user", errors=errors(user_input),
                                    data_schema=self.add_suggested_values_to_schema(schema(), user_input))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ScheduleOptions()


class ScheduleOptions(OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        if user_input is not None and not errors(user_input):
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init", errors=errors(user_input),
            data_schema=self.add_suggested_values_to_schema(schema(), user_input or self.config_entry.options),
        )
