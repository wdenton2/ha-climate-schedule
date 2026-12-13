"""Optional Home Assistant host for the simulator. No device I/O."""
from pathlib import Path

DOMAIN = "climate_schedule"


async def async_setup(hass, config):
    # Keep HA dependencies out of the standalone preview.
    from homeassistant.components import websocket_api
    from homeassistant.components.http import StaticPathConfig

    from .actions import register
    from .websocket import preview

    await hass.http.async_register_static_paths([
        StaticPathConfig("/climate_schedule_preview", str(Path(__file__).parent / "frontend"), False)
    ])
    websocket_api.async_register_command(hass, preview)
    register(hass)
    return True


async def async_setup_entry(hass, entry):
    from .websocket import Simulation

    session = Simulation(hass)
    await session.load()
    hass.data[DOMAIN] = session
    return True


async def async_unload_entry(hass, entry):
    hass.data.pop(DOMAIN, None)
    return True
