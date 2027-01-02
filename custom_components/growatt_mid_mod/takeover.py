"""Takeover of a 1.x installation (domain `growatt_modbus`) by this integration.

Version 2.0.0 changed the integration's domain. History, long-term statistics and the Energy
dashboard are keyed by entity_id, so the old entity registry entries are moved to this
integration instead of creating new ones. The recorder database is never touched.

The config flow creates the new config entry with the settings of the old one and the id of
the old entry in CONF_TAKEN_OVER_FROM. Setting up that entry calls `async_take_over` before it
opens any connection:

1. stop the old entry and wait until it no longer talks to the inverter,
2. move its entities and its device (one step without an `await`, undone on any error),
3. only then remove the old entry.

The marker stays in the new entry. Every later setup looks for leftovers and finishes an
interrupted takeover, for example when the power failed after the config entries were saved
but before the entity registry was. Without leftovers it does nothing.

Safety net: when the old entry has been deleted already (the Marketplace of Home Assistant
2026.11 asks for that when a domain changes), the config flow offers to restore its entities.
Home Assistant remembers deleted entities for 30 days and gives them their entity_id and the
user's changes back when they return; `_restore_deleted` files them under the new domain.
"""
from __future__ import annotations
import asyncio
import inspect
import logging
from collections.abc import Collection
from typing import Any

import attr

from homeassistant.config_entries import (
    SOURCE_IGNORE, ConfigEntry, ConfigEntryDisabler, ConfigEntryState, OperationNotAllowed,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from .const import (
    CONF_ADDR_OFFSET, CONF_BAUDRATE, CONF_BYTESIZE, CONF_DEVICE_NAME, CONF_MAPPING_PATH,
    CONF_PARITY, CONF_RESTORED_FROM, CONF_SCAN_INTERVAL, CONF_SCAN_INTERVAL_MS, CONF_STOPBITS,
    CONF_TAKEN_OVER_FROM,
    CONF_TRANSPORT, CONF_UNIT_ID, DEFAULT_PORT, DEFAULT_UNIT_ID, DOMAIN, LEGACY_DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# Everything versions 1.x and older stored in the entry data. Other Growatt integrations use
# the domain `growatt_modbus` too; their entries have keys that are not in this set (slave_id,
# connection_type, ...) and must be left alone.
_LEGACY_DATA_KEYS = {
    CONF_HOST, CONF_PORT, CONF_UNIT_ID, CONF_DEVICE_NAME, CONF_MAPPING_PATH, CONF_TRANSPORT,
    CONF_SCAN_INTERVAL, CONF_SCAN_INTERVAL_MS, CONF_ADDR_OFFSET, CONF_BAUDRATE, CONF_BYTESIZE,
    CONF_PARITY, CONF_STOPBITS,
}

# Actions version 1.x registers and never unregisters.
_LEGACY_ACTIONS = ("write_register", "write_registers", "write_u32", "log_mapping")

# How long to wait for a request of the old version that is still running, per attempt.
_STOP_TIMEOUT_S = 120
# hass.data key: coordinators of stopped 1.x entries that may still be talking to the inverter.
_STOPPING = f"{DOMAIN}_stopping"


def legacy_entries(hass: HomeAssistant) -> list[ConfigEntry]:
    """Config entries created by version 1.x of this integration."""
    return [
        e for e in hass.config_entries.async_entries(LEGACY_DOMAIN)
        if e.source != SOURCE_IGNORE and CONF_HOST in e.data and set(e.data) <= _LEGACY_DATA_KEYS
    ]


def endpoint(entry: ConfigEntry) -> tuple[str, int, int]:
    """What identifies the inverter: host, port and unit id."""
    return (
        str(entry.data.get(CONF_HOST, "")).strip().lower(),
        int(entry.data.get(CONF_PORT, DEFAULT_PORT)),
        int(entry.data.get(CONF_UNIT_ID, DEFAULT_UNIT_ID)),
    )


def actions_issue_id(entry_id: str) -> str:
    return f"renamed_actions_{entry_id}"


async def async_take_over(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Take over the 1.x entry named in `entry`, if there is anything left to take over.

    Raises ConfigEntryNotReady (retried by Home Assistant) or ConfigEntryError; in both cases
    the old entry still has all its entities.
    """
    old_id = entry.data.get(CONF_TAKEN_OVER_FROM)
    if not old_id:
        _refuse_second_poller(hass, entry)
        if entry.data.get(CONF_RESTORED_FROM):
            _restore_deleted(hass, entry, entry.data[CONF_RESTORED_FROM])
        return
    old = hass.config_entries.async_get_entry(old_id)
    if old is None and not _legacy_entities(hass, old_id) and _legacy_device(hass, old_id) is None:
        return

    was_running = False
    if old is not None:
        was_running = await _async_stop_legacy(hass, old)
    try:
        moved = _move_registry_entries(hass, entry, old_id)
    except Exception as err:
        _LOGGER.exception("Takeover of the %s entry failed, nothing was changed", LEGACY_DOMAIN)
        if was_running:
            await _async_start_legacy(hass, old_id)
        raise ConfigEntryError(
            f"Takeover of the 1.x entry failed and was undone, the old entry is intact: {err}"
        ) from err

    if old is not None:
        hass.config_entries.async_update_entry(
            entry,
            pref_disable_new_entities=old.pref_disable_new_entities,
            pref_disable_polling=old.pref_disable_polling,
        )
        # Disabled first: during startup Home Assistant may already be waiting to set up the
        # old entry, and it would do so even after the removal. It skips a disabled entry.
        await hass.config_entries.async_set_disabled_by(old_id, ConfigEntryDisabler.USER)
        await hass.config_entries.async_remove(old_id)
    if not hass.config_entries.async_entries(LEGACY_DOMAIN):
        # "Integration growatt_modbus not found", raised by Home Assistant when the old folder
        # is gone. There is no entry left it could apply to.
        ir.async_delete_issue(hass, "homeassistant", f"integration_not_found.{LEGACY_DOMAIN}")
    _create_actions_issue(hass, entry)
    _LOGGER.info("Took over %s entities from the %s entry %s", moved, LEGACY_DOMAIN, old_id)


def _create_actions_issue(hass: HomeAssistant, entry: ConfigEntry) -> None:
    ir.async_create_issue(
        hass, DOMAIN, actions_issue_id(entry.entry_id),
        is_fixable=True, is_persistent=True, severity=ir.IssueSeverity.WARNING,
        translation_key="renamed_actions",
        translation_placeholders={"old": LEGACY_DOMAIN, "new": DOMAIN},
    )


def deleted_installations(
    hass: HomeAssistant, map_ids: Collection[str]
) -> dict[str, list[er.DeletedRegistryEntry]]:
    """Entities of deleted 1.x entries: old entry id -> entities, last deleted entry first.

    The unique id is "<entry id>_<id from the map>". Other integrations with the domain
    growatt_modbus use the same form, so at least half of the ids have to be in our map.
    Empty on Home Assistant versions that do not remember the user's changes.
    """
    if "name" not in attr.fields_dict(er.DeletedRegistryEntry):
        return {}
    found: dict[str, list[er.DeletedRegistryEntry]] = {}
    for e in er.async_get(hass).deleted_entities.values():
        if e.platform == LEGACY_DOMAIN and "_" in e.unique_id:
            found.setdefault(e.unique_id.split("_", 1)[0], []).append(e)
    ours = {
        old_id: entities for old_id, entities in found.items()
        if 2 * sum(e.unique_id.split("_", 1)[1] in map_ids for e in entities) >= len(entities)
        and hass.config_entries.async_get_entry(old_id) is None
    }
    return dict(sorted(ours.items(), key=lambda kv: max(e.modified_at for e in kv[1]), reverse=True))


@callback
def _restore_deleted(hass: HomeAssistant, entry: ConfigEntry, old_id: str) -> None:
    """File the deleted entities of `old_id` under `entry`, before the platforms add theirs."""
    ent_reg = er.async_get(hass)
    prefix = f"{old_id}_"
    moved = 0
    for key, e in list(ent_reg.deleted_entities.items()):
        if e.platform != LEGACY_DOMAIN or not e.unique_id.startswith(prefix):
            continue
        unique_id = f"{entry.entry_id}_{e.unique_id[len(prefix):]}"
        ent_reg.deleted_entities[e.domain, DOMAIN, unique_id] = attr.evolve(
            e, platform=DOMAIN, unique_id=unique_id, config_entry_id=entry.entry_id, orphaned_timestamp=None,
        )
        del ent_reg.deleted_entities[key]
        moved += 1
    if moved:
        ent_reg.async_schedule_save()
        _create_actions_issue(hass, entry)
        _LOGGER.info("Restoring %s entities of the deleted %s entry %s", moved, LEGACY_DOMAIN, old_id)


def _refuse_second_poller(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Do not poll an inverter that an active 1.x entry polls already."""
    for old in legacy_entries(hass):
        if not old.disabled_by and endpoint(old) == endpoint(entry):
            raise ConfigEntryError(
                f"The 1.x entry '{old.title}' ({LEGACY_DOMAIN}) uses the same inverter. To keep its "
                "history, delete this new entry, add the integration again and confirm the takeover."
            )


async def _async_stop_legacy(hass: HomeAssistant, old: ConfigEntry) -> bool:
    """Unload the 1.x entry and wait for its last request. True if it was running."""
    if old.state is ConfigEntryState.NOT_LOADED:
        await _async_silence_legacy(hass, old)
        return False
    was_running = old.state in (ConfigEntryState.LOADED, ConfigEntryState.SETUP_RETRY)
    _remember_coordinator(hass, old)
    try:
        unloaded = await hass.config_entries.async_unload(old.entry_id)
    except OperationNotAllowed as err:
        if old.state is not ConfigEntryState.FAILED_UNLOAD:
            raise ConfigEntryNotReady("The 1.x entry is still starting") from err
        unloaded = False
    if not unloaded:
        raise ConfigEntryError("The 1.x entry could not be stopped. Restart Home Assistant to try again.")
    await _async_silence_legacy(hass, old)
    return was_running


async def _async_start_legacy(hass: HomeAssistant, entry_id: str) -> None:
    """Set up a 1.x entry in a task of its own.

    Home Assistant keeps the entry being set up in a context variable. Here that is the new
    entry, and a nested setup in the same task would clear it.
    """
    await hass.async_create_task(hass.config_entries.async_setup(entry_id))


@callback
def _remember_coordinator(hass: HomeAssistant, old: ConfigEntry) -> None:
    """Keep the 1.x coordinator: unloading drops the reference, a later attempt needs it too."""
    coordinator = ((hass.data.get(LEGACY_DOMAIN) or {}).get(old.entry_id) or {}).get("coordinator")
    if coordinator is not None:
        hass.data.setdefault(_STOPPING, {})[old.entry_id] = coordinator


async def _async_silence_legacy(hass: HomeAssistant, old: ConfigEntry) -> None:
    """Make sure the code of the unloaded 1.x entry cannot reach the inverter any more."""
    # The actions stay registered after unloading and would connect again when called. They
    # act on the entry loaded last; a second 1.x inverter registers its own when set up again.
    if hass.services.has_service(LEGACY_DOMAIN, "log_mapping"):
        for action in _LEGACY_ACTIONS:
            hass.services.async_remove(LEGACY_DOMAIN, action)
        for other in legacy_entries(hass):
            if other is not old and other.state is ConfigEntryState.LOADED:
                _remember_coordinator(hass, other)
                if await hass.config_entries.async_unload(other.entry_id):
                    try:
                        await _async_drain(hass, other)
                    finally:
                        await _async_start_legacy(hass, other.entry_id)
    await _async_drain(hass, old)


async def _async_drain(hass: HomeAssistant, old: ConfigEntry) -> None:
    """Wait until the coordinator of the unloaded 1.x entry has finished, then disconnect it."""
    coordinator = hass.data.get(_STOPPING, {}).get(old.entry_id)
    if coordinator is None:
        return
    # Version 1.x closes the connection while a read cycle or a write may still be running,
    # and that one opens it again. Wait for the end, then close for good.
    await coordinator.async_shutdown()
    try:
        async with asyncio.timeout(_STOP_TIMEOUT_S):
            async with coordinator._write_lock, coordinator._lock:
                pass
    except TimeoutError as err:
        raise ConfigEntryNotReady("The 1.x entry is still talking to the inverter") from err
    await coordinator.async_close()
    hass.data[_STOPPING].pop(old.entry_id)


def _legacy_entities(hass: HomeAssistant, old_id: str) -> list[er.RegistryEntry]:
    return [
        e for e in er.async_entries_for_config_entry(er.async_get(hass), old_id)
        if e.platform == LEGACY_DOMAIN
    ]


def _legacy_device(hass: HomeAssistant, old_id: str) -> dr.DeviceEntry | None:
    return next(
        (d for d in dr.async_entries_for_config_entry(dr.async_get(hass), old_id)
         if (LEGACY_DOMAIN, old_id) in d.identifiers),
        None,
    )


@callback
def _move_registry_entries(hass: HomeAssistant, entry: ConfigEntry, old_id: str) -> int:
    """Move the entities and the device of the old entry to `entry`; all or nothing.

    Only platform, config entry, unique_id (it starts with the entry id) and the device
    identifier change. The entity_id, names, areas, labels, options and the disabled and
    hidden state stay as they are.
    """
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    entities = _legacy_entities(hass, old_id)
    device = _legacy_device(hass, old_id)

    def new_unique_id(unique_id: str) -> str:
        prefix = f"{old_id}_"
        return f"{entry.entry_id}_{unique_id[len(prefix):]}" if unique_id.startswith(prefix) else unique_id

    for e in entities:
        taken = ent_reg.async_get_entity_id(e.domain, DOMAIN, new_unique_id(e.unique_id))
        if taken:
            raise ValueError(f"{taken} already exists in the new entry, {e.entity_id} cannot be moved")

    # Home Assistant refuses to move an entity that has a state. The old entry is stopped, so
    # what is left is the "unavailable" placeholder; it is written again below.
    had_state = [e.entity_id for e in entities if hass.states.get(e.entity_id)]
    for entity_id in had_state:
        hass.states.async_remove(entity_id)

    # Up to 2026.x a device can belong to several config entries and an entity is deleted when
    # its config entry is not one of them: the device has to join the new entry first. In newer
    # versions a device has exactly one entry and takes the entities of its old entry down when
    # it moves: there it has to move last.
    single_entry_devices = "new_config_entry_id" in inspect.signature(dev_reg.async_update_device).parameters
    done: list[er.RegistryEntry] = []
    try:
        if device and not single_entry_devices:
            dev_reg.async_update_device(device.id, add_config_entry_id=entry.entry_id)
        for e in entities:
            ent_reg.async_update_entity_platform(
                e.entity_id, DOMAIN,
                new_config_entry_id=entry.entry_id, new_unique_id=new_unique_id(e.unique_id),
            )
            done.append(e)
        left = er.async_entries_for_config_entry(ent_reg, old_id)
        if left:
            raise ValueError(f"{left[0].entity_id} still belongs to the old entry")
        if device:
            changes: dict[str, Any] = {
                "new_identifiers": {
                    (DOMAIN, entry.entry_id) if i == (LEGACY_DOMAIN, old_id) else i
                    for i in device.identifiers
                },
            }
            if device.disabled_by is dr.DeviceEntryDisabler.CONFIG_ENTRY:
                changes["disabled_by"] = None
            if single_entry_devices:
                changes["new_config_entry_id"] = entry.entry_id
            else:
                changes["remove_config_entry_id"] = old_id
            dev_reg.async_update_device(device.id, **changes)
    except Exception:
        for e in reversed(done):
            ent_reg.async_update_entity_platform(
                e.entity_id, LEGACY_DOMAIN, new_config_entry_id=old_id, new_unique_id=e.unique_id,
            )
        if device and not single_entry_devices:
            dev_reg.async_update_device(device.id, remove_config_entry_id=entry.entry_id)
        _write_placeholders(hass, had_state)
        raise

    for e in entities:
        # The old entry was disabled as a whole; the new one is not.
        current = ent_reg.async_get(e.entity_id)
        if current and current.disabled_by is er.RegistryEntryDisabler.CONFIG_ENTRY:
            ent_reg.async_update_entity(e.entity_id, disabled_by=None)
    _write_placeholders(hass, had_state)
    return len(entities)


@callback
def _write_placeholders(hass: HomeAssistant, entity_ids: list[str]) -> None:
    """Show the entities as unavailable until the integration provides them again."""
    ent_reg = er.async_get(hass)
    for entity_id in entity_ids:
        if (e := ent_reg.async_get(entity_id)) and not e.disabled:
            e.write_unavailable_state(hass)
