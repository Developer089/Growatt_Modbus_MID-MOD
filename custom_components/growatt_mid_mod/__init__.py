
from __future__ import annotations
import logging
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform, CONF_HOST, CONF_PORT
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from .const import (
    DOMAIN, CONF_UNIT_ID, CONF_SCAN_INTERVAL, DEFAULT_SCAN_SECONDS,
    DEFAULT_PORT, DEFAULT_UNIT_ID, CONF_MAPPING_PATH,
    CONF_TRANSPORT, DEFAULT_TRANSPORT, CONF_BAUDRATE, DEFAULT_BAUDRATE, CONF_BYTESIZE, DEFAULT_BYTESIZE,
    CONF_PARITY, DEFAULT_PARITY, CONF_STOPBITS, DEFAULT_STOPBITS,
    CONF_ADDR_OFFSET, DEFAULT_ADDR_OFFSET, MIN_SCAN_SECONDS, MAX_SCAN_SECONDS,
    CONF_SCAN_INTERVAL_MS, DEFAULT_SCAN_MS, MIN_SCAN_MS, MAX_SCAN_MS,
)
from .coordinator import GrowattModbusCoordinator, RegisterDef
from .mapping import load_register_mapping
from .planner import registers_to_read
from .takeover import actions_issue_id, async_take_over
_LOGGER = logging.getLogger(__name__)
PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.SWITCH, Platform.SELECT, Platform.NUMBER]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

async def async_setup(hass, config):
    """Allow discovery/config-flow only setup."""
    return True

def _ensure_uid(base: str | None, prefix: str, address: int) -> str:
    base = (base or "").strip()
    return base if base else f"{prefix}_{address}"

def _auto_inject_readbacks(sensors: list[dict], controls: list[dict]) -> tuple[list[dict], list[dict]]:
    for s in sensors:
        s["unique_id"] = _ensure_uid(s.get("unique_id"), "s", int(s.get("address", 0)))
    sensor_uids = {s["unique_id"] for s in sensors}
    for c in controls:
        addr = c.get("address", c.get("base_address", 0))
        c["unique_id"] = _ensure_uid(c.get("unique_id"), c.get("type","c"), int(addr))
        rtype = c.get("register_type", "holding")
        if c.get("type") == "select32":
            rb_uid = c.get("read_unique_id") or f"rb_{c['unique_id']}"
            if rb_uid not in sensor_uids:
                sensors.append({
                    "name": f"RB {c.get('name', c['unique_id'])}",
                    "unique_id": rb_uid,
                    "register_type": "holding",
                    "address": int(c["base_address"]),
                    "count": 2,
                    "scale": 1.0
                })
                sensor_uids.add(rb_uid)
            c["read_unique_id"] = rb_uid
            continue
        if rtype != "holding" or not addr:
            continue
        if not c.get("read_unique_id"):
            rb_uid = f"rb_{c['unique_id']}"
            if rb_uid not in sensor_uids:
                sensors.append({
                    "name": f"RB {c.get('name', c['unique_id'])}",
                    "unique_id": rb_uid,
                    "register_type": "holding",
                    "address": int(addr),
                    "count": 1,
                    "scale": 1.0
                })
                sensor_uids.add(rb_uid)
            c["read_unique_id"] = rb_uid
            c.setdefault("read_factor", 1.0)
    return sensors, controls

def _enabled_entities(hass: HomeAssistant, entry: ConfigEntry) -> dict[tuple[str, str], bool]:
    """(domain, unique id from the map) -> enabled, for this entry's entities in the registry."""
    prefix = f"{entry.entry_id}_"
    return {
        (e.domain, e.unique_id[len(prefix):]): e.disabled_by is None
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id.startswith(prefix)
    }

def _update_read_plan(hass: HomeAssistant, entry: ConfigEntry, coordinator: GrowattModbusCoordinator,
                      registers: list[RegisterDef], controls: list[dict]) -> None:
    """Poll only the registers of enabled entities."""
    coordinator.set_read_registers(registers_to_read(registers, controls, _enabled_entities(hass, entry)))
    info = coordinator.read_plan
    _LOGGER.debug("Read plan: %s requests, %s registers per cycle (%s values; %s requests with all entities enabled): %s",
                  info["requests_per_cycle"], info["registers_per_cycle"], info["values"],
                  info["requests_if_all_enabled"], ", ".join(info["blocks"]))

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    # Before anything connects to the inverter: the 1.x entry must have stopped by then.
    await async_take_over(hass, entry)
    host = entry.data[CONF_HOST]
    port = entry.data.get(CONF_PORT, DEFAULT_PORT)
    unit_id = entry.data.get(CONF_UNIT_ID, DEFAULT_UNIT_ID)
    scan_interval_ms = entry.options.get(
        CONF_SCAN_INTERVAL_MS,
        entry.data.get(CONF_SCAN_INTERVAL_MS, None)
    )
    if scan_interval_ms is None:
        # Entries created before 1.0 only have `scan_interval` in seconds.
        old_sec = entry.options.get(CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_SECONDS))
        scan_interval_ms = int(old_sec) * 1000
    scan_interval_ms = max(MIN_SCAN_MS, min(MAX_SCAN_MS, int(scan_interval_ms)))
    transport = entry.options.get(CONF_TRANSPORT, entry.data.get(CONF_TRANSPORT, DEFAULT_TRANSPORT))
    mapping_path = entry.options.get(CONF_MAPPING_PATH, entry.data.get(CONF_MAPPING_PATH, "EMBEDDED"))
    addr_offset = entry.options.get(CONF_ADDR_OFFSET, DEFAULT_ADDR_OFFSET)
    serial_params = {
        "baudrate": entry.options.get(CONF_BAUDRATE, DEFAULT_BAUDRATE),
        "bytesize": entry.options.get(CONF_BYTESIZE, DEFAULT_BYTESIZE),
        "parity": entry.options.get(CONF_PARITY, DEFAULT_PARITY),
        "stopbits": entry.options.get(CONF_STOPBITS, DEFAULT_STOPBITS),
    }
    mapping = await hass.async_add_executor_job(load_register_mapping, mapping_path)
    sensors_cfg = list(mapping.get("sensors", []))
    controls_cfg = list(mapping.get("controls", []))
    sensors_cfg, controls_cfg = _auto_inject_readbacks(sensors_cfg, controls_cfg)
    _LOGGER.info("Growatt mapping path: %s", mapping.get("path"))
    _LOGGER.info("Growatt sensors: %s, controls: %s (after auto-readback)", len(sensors_cfg), len(controls_cfg))
    registers = [RegisterDef(**r) for r in sensors_cfg]
    coordinator = GrowattModbusCoordinator(
        hass, host, port, unit_id, registers, scan_interval_ms,
        transport=transport, serial_params=serial_params, address_offset=addr_offset
    )
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {"coordinator": coordinator, "registers": registers, "controls": controls_cfg}
    # Read only what enabled entities need. Entities not in the registry yet (first setup)
    # count with their default, so disabled-by-default sensors are not read.
    _update_read_plan(hass, entry, coordinator, registers, controls_cfg)

    @callback
    def _registry_updated(event: Event) -> None:
        # Enabling an entity reloads the entry (Home Assistant does that); disabling or
        # removing one does not, so the plan is rebuilt here.
        data = event.data
        if data.get("action") == "update":
            if "disabled_by" not in data.get("changes", {}):
                return
            ent = er.async_get(hass).async_get(data.get("entity_id", ""))
            if ent is None or ent.config_entry_id != entry.entry_id:
                return
        elif data.get("action") != "remove":
            return
        _update_read_plan(hass, entry, coordinator, registers, controls_cfg)
    entry.async_on_unload(hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, _registry_updated))

    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Options (scan interval, transport, offset...) are read at setup, so apply them by reloading.
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    async def _svc_write_register(call: ServiceCall):
        ok = await coordinator.write_single_register(int(call.data["address"]), int(call.data["value"]))
        _LOGGER.info("write_register %s", ok)
    async def _svc_write_registers(call: ServiceCall):
        addr = int(call.data["address"])
        values = [int(v) for v in call.data["values"]]
        ok = await coordinator.write_multiple_registers(addr, values)
        _LOGGER.info("write_registers %s", ok)
    async def _svc_write_u32(call: ServiceCall):
        addr = int(call.data["address"])
        value = int(call.data["value"])
        word_order = call.data.get("word_order", "high_low")
        ok = await coordinator.write_u32(addr, value, word_order)
        _LOGGER.info("write_u32 %s", ok)
    async def _svc_log_mapping(call: ServiceCall):
        _LOGGER.info("Mapping path: %s", mapping.get("path"))
        _LOGGER.info("Sensors cfg: %s", sensors_cfg)
        _LOGGER.info("Controls cfg: %s", controls_cfg)
    hass.services.async_register(DOMAIN, "write_register", _svc_write_register)
    hass.services.async_register(DOMAIN, "write_registers", _svc_write_registers)
    hass.services.async_register(DOMAIN, "write_u32", _svc_write_u32)
    hass.services.async_register(DOMAIN, "log_mapping", _svc_log_mapping)
    return True

async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)

async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    ir.async_delete_issue(hass, DOMAIN, actions_issue_id(entry.entry_id))

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator: GrowattModbusCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    await coordinator.async_close()
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
