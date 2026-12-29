
from __future__ import annotations
import logging
from homeassistant.const import CONF_HOST
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from .const import DOMAIN, CONF_DEVICE_NAME, DEFAULT_DEVICE_NAME

_LOGGER = logging.getLogger(__name__)

def build_device_info(entry, sw_version: str | None = None):
    host = entry.data.get(CONF_HOST)
    # Entries created before the device name existed have no CONF_DEVICE_NAME.
    device_name = entry.data.get(CONF_DEVICE_NAME, DEFAULT_DEVICE_NAME)
    info = DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=device_name,
        manufacturer="Growatt",
        model="MOD/MID",
        configuration_url=(f"http://{host}" if host else None),
    )
    if sw_version:
        info["sw_version"] = sw_version
    return info

def parse_entity_category(value, entity_name: str | None = None) -> EntityCategory | None:
    """Turn the map's `entity_category` string into an EntityCategory.

    An unknown value is reported instead of silently ignored, so a typo in the
    map is visible in the log.
    """
    if not value:
        return None
    try:
        return EntityCategory(str(value).strip().lower())
    except ValueError:
        _LOGGER.warning(
            "Unknown entity_category %r for %s (expected 'config' or 'diagnostic')",
            value, entity_name or "entity",
        )
        return None
