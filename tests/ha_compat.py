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
MockConfigEntry = importlib.import_module(f"{PLUGIN}.common").MockConfigEntry
recorder_common = importlib.import_module(f"{PLUGIN}.components.recorder.common")
