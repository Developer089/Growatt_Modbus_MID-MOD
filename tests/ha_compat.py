"""One import path for the two Home Assistant pytest plugins.

`pytest-homeassistant` (Home Assistant 2026.11 and newer) replaced
`pytest-homeassistant-custom-component` (older versions); the contents are the same.
"""
import importlib
import importlib.util

PLUGIN = next(
    name for name in ("pytest_homeassistant", "pytest_homeassistant_custom_component")
    if importlib.util.find_spec(name)
)
common = importlib.import_module(f"{PLUGIN}.common")
MockConfigEntry = common.MockConfigEntry
async_fire_time_changed = common.async_fire_time_changed
recorder_common = importlib.import_module(f"{PLUGIN}.components.recorder.common")
