"""Upgrade from 1.2.0 (domain growatt_modbus) to this version, in a real Home Assistant core.

The old side is the published 1.2.0 code, the inverter is simulated.
"""
from __future__ import annotations
import asyncio
from datetime import timedelta
from unittest.mock import patch

import pytest
import yaml
from homeassistant import loader
from homeassistant.components import automation  # noqa: F401  (fails early if the core is incomplete)
from homeassistant.config_entries import SOURCE_USER, ConfigEntryDisabler, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from conftest import NEW, OLD, ROOT
from ha_compat import MockConfigEntry, async_fire_time_changed, recorder_common

from custom_components.growatt_mid_mod.const import CONF_RESTORED_FROM, CONF_TAKEN_OVER_FROM
from custom_components.growatt_mid_mod.takeover import async_take_over

DATA = {"device_name": "FVE Growatt", "host": "192.0.2.10", "port": 502, "unit_id": 1,
        "scan_interval_ms": 10000, "mapping_path": "EMBEDDED"}
OPTIONS = {"scan_interval_ms": 20000, "transport": "tcp"}

RENAMED = "sensor.my_battery_discharge"      # unique id battery_discharge_total, input 3127-3128
COUNTER = 3127

# What a takeover may change in an entity registry entry.
CHANGED = {"platform", "config_entry_id", "unique_id", "previous_unique_id", "modified_at", "id_cache"}


def registry(hass) -> dict[str, dict]:
    """entity_id -> everything else the registry knows about the entity."""
    return {
        e.entity_id: {
            a.name: getattr(e, a.name) for a in e.__attrs_attrs__
            if a.name not in CHANGED and not a.name.startswith("_")
        }
        for e in er.async_get(hass).entities.values()
    }


def devices_of(hass, *entries) -> list[dr.DeviceEntry]:
    return [d for e in entries for d in dr.async_entries_for_config_entry(dr.async_get(hass), e.entry_id)]


def owners(hass) -> set[tuple[str, str]]:
    return {(e.platform, e.config_entry_id) for e in er.async_get(hass).entities.values()}


async def start_old(hass, **kwargs) -> MockConfigEntry:
    """A running 1.2.0 installation."""
    entry = MockConfigEntry(**{"domain": OLD, "title": "FVE Growatt @ 192.0.2.10", "data": DATA, "options": OPTIONS, **kwargs})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def customize(hass, old) -> dr.DeviceEntry:
    """What a user may have changed: renames, area, icon, disabled and hidden entities."""
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    area = ar.async_get(hass).async_create("Boiler room")

    def eid(domain, uid):
        return ent_reg.async_get_entity_id(domain, OLD, f"{old.entry_id}_{uid}")

    ent_reg.async_update_entity(
        eid("sensor", "battery_discharge_total"), new_entity_id=RENAMED, name="Discharged", icon="mdi:battery",
        area_id=area.id)
    ent_reg.async_update_entity_options(RENAMED, "sensor", {"display_precision": 1})
    ent_reg.async_update_entity(eid("sensor", "battery_charge_today"), disabled_by=er.RegistryEntryDisabler.USER)
    ent_reg.async_update_entity(eid("sensor", "battery_discharge_today"), hidden_by=er.RegistryEntryHider.USER)
    device, = devices_of(hass, old)
    return dev_reg.async_update_device(device.id, name_by_user="Inverter", area_id=area.id)


async def remove_old_folder(hass, old) -> None:
    """State after a restart without custom_components/growatt_modbus: entry present, nothing loaded."""
    await hass.config_entries.async_unload(old.entry_id)
    await hass.async_block_till_done()
    hass.data[loader.DATA_CUSTOM_COMPONENTS].pop(OLD, None)
    hass.data[loader.DATA_INTEGRATIONS].pop(OLD, None)
    hass.data[loader.DATA_COMPONENTS].pop(OLD, None)
    old._integration_for_domain = None
    hass.config.components.remove(OLD)


async def start_flow(hass):
    return await hass.config_entries.flow.async_init(NEW, context={"source": SOURCE_USER})


async def take_over(hass, user_input=None):
    """The only thing the user does: Add integration, confirm."""
    result = await start_flow(hass)
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "takeover")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input or {})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    return result["result"]


@pytest.fixture(autouse=True)
def _custom(request):
    """recorder_mock has to come before enable_custom_integrations in the older plugin."""
    if "recorder_mock" in request.fixturenames:
        request.getfixturevalue("recorder_mock")
    request.getfixturevalue("enable_custom_integrations")


@pytest.mark.parametrize("old_folder", [True, False])
async def test_everything_is_kept(hass, inverter, old_folder):
    inverter.set_u32(COUNTER, 1234)
    old = await start_old(hass)
    device = customize(hass, old)
    await hass.async_block_till_done()
    before = registry(hass)
    assert len(before) > 100
    if not old_folder:
        await remove_old_folder(hass, old)

    new = await take_over(hass)

    assert new.state is ConfigEntryState.LOADED
    assert new.title == old.title
    assert {k: v for k, v in new.data.items() if k != CONF_TAKEN_OVER_FROM} == DATA
    assert dict(new.options) == OPTIONS
    assert registry(hass) == before                     # same entity_ids, no _2, same user settings
    assert owners(hass) == {(NEW, new.entry_id)}
    assert not hass.config_entries.async_entries(OLD)
    assert not devices_of(hass, old)
    devices = devices_of(hass, new)
    assert [d.id for d in devices] == [device.id]
    assert devices[0].identifiers == {(NEW, new.entry_id)}
    assert (devices[0].name_by_user, devices[0].area_id) == ("Inverter", device.area_id)

    state = hass.states.get(RENAMED)
    assert float(state.state) == pytest.approx(123.4)
    assert (state.attributes["unit_of_measurement"], state.attributes["device_class"],
            state.attributes["state_class"]) == ("kWh", "energy", "total_increasing")
    assert not [s.entity_id for s in hass.states.async_all() if s.attributes.get("restored")]
    assert inverter.reads[-1] == NEW and not inverter.overlaps


async def test_statistics_continue(recorder_mock, hass, inverter, freezer, tmp_path):
    """One series before and after: no new ids, no gap in the sum, no reset.

    With a custom map of a few sensors: it has to survive the takeover too, and compiling 36
    periods for all 127 entities would take minutes.
    """
    full = yaml.safe_load((ROOT / "custom_components" / NEW / "map.yaml").read_text(encoding="utf-8"))
    small_map = tmp_path / "my_map.yaml"
    small_map.write_text(yaml.safe_dump({"sensors": [s for s in full["sensors"] if "battery" in s["unique_id"]][:12]}))
    start = dt_util.utcnow().replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=1)
    freezer.move_to(start)
    assert await async_setup_component(hass, "sensor", {})
    counter = 50000                                       # 0.1 kWh
    inverter.set_u32(COUNTER, counter)
    entry = await start_old(hass, data={**DATA, "mapping_path": str(small_map)})
    customize(hass, entry)
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)
    domain = OLD

    async def run(periods):
        """5-minute periods with 1 kWh each, compiled like the recorder does."""
        nonlocal counter
        for _ in range(periods):
            begin = dt_util.utcnow()
            freezer.tick(timedelta(minutes=2))
            counter += 10
            inverter.set_u32(COUNTER, counter)
            await hass.data[domain][entry.entry_id]["coordinator"].async_refresh()
            await recorder_common.async_wait_recording_done(hass)
            freezer.move_to(begin + timedelta(minutes=5))
            recorder_common.do_adhoc_statistics(hass, start=begin)
            await recorder_common.async_wait_recording_done(hass)

    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import get_metadata, statistics_during_period

    async def series(period):
        rows = await get_instance(hass).async_add_executor_job(
            lambda: statistics_during_period(hass, start, None, {RENAMED}, period, None, {"state", "sum"}))
        return rows[RENAMED]

    async def metadata():
        return await get_instance(hass).async_add_executor_job(lambda: get_metadata(hass))

    await run(12 + 5)                                     # 10:00-11:25 with version 1.2.0
    meta_before = await metadata()
    short_before = await series("5minute")
    hours_before = await series("hour")
    assert len(short_before) == 17 and len(hours_before) == 1

    freezer.tick(timedelta(seconds=30))
    entry = await take_over(hass)
    domain = NEW
    freezer.move_to(start + timedelta(minutes=85))
    await run(7 + 12)                                     # 11:25-13:00 with the new version

    assert await metadata() == meta_before                # same ids, units and names; nothing added
    short, hours = await series("5minute"), await series("hour")
    assert short[:17] == short_before and hours[:1] == hours_before
    assert len(short) == 36 and len(hours) == 3
    for rows, step in ((short, 1.0), (hours, 12.0)):
        for a, b in zip(rows, rows[1:]):
            assert b["start"] == a["end"]
            assert b["sum"] - a["sum"] == pytest.approx(step)
            assert b["state"] - a["state"] == pytest.approx(step)
    assert not inverter.overlaps


async def test_second_run_changes_nothing(hass, inverter):
    old = await start_old(hass)
    customize(hass, old)
    new = await take_over(hass)
    before = registry(hass)
    issue = f"renamed_actions_{new.entry_id}"
    ir.async_delete_issue(hass, NEW, issue)               # the user has confirmed the notice

    await async_take_over(hass, new)
    assert await hass.config_entries.async_reload(new.entry_id)
    await hass.async_block_till_done()

    assert new.state is ConfigEntryState.LOADED
    assert registry(hass) == before and owners(hass) == {(NEW, new.entry_id)}
    assert ir.async_get(hass).async_get_issue(NEW, issue) is None


async def test_interrupted_after_old_entry_was_removed(hass, inverter):
    """Power failure: config entries were saved (1 s delay), the registries were not (10 s and more)."""
    old = await start_old(hass)
    device = customize(hass, old)
    before = registry(hass)
    await remove_old_folder(hass, old)
    del hass.config_entries._entries[old.entry_id]
    new = MockConfigEntry(domain=NEW, title=old.title, data={**DATA, CONF_TAKEN_OVER_FROM: old.entry_id})
    new.add_to_hass(hass)

    assert await hass.config_entries.async_setup(new.entry_id)
    await hass.async_block_till_done()

    assert registry(hass) == before and owners(hass) == {(NEW, new.entry_id)}
    assert [d.id for d in devices_of(hass, old, new)] == [device.id]


@pytest.mark.parametrize("fail_in", ["entity", "device"])
async def test_failed_takeover_is_undone_and_can_be_retried(hass, inverter, fail_in):
    old = await start_old(hass)
    device = customize(hass, old)
    await hass.async_block_till_done()
    before = registry(hass)
    calls = 0
    registry_class, method = {
        "entity": (er.EntityRegistry, "async_update_entity_platform"),
        "device": (dr.DeviceRegistry, "async_update_device"),
    }[fail_in]
    original = getattr(registry_class, method)

    def failing(self, *args, **kwargs):
        nonlocal calls
        calls += 1
        if (fail_in == "entity" and calls == 20) or "new_identifiers" in kwargs:
            raise RuntimeError("simulated")
        return original(self, *args, **kwargs)

    failing.__signature__ = __import__("inspect").signature(original)
    with patch.object(registry_class, method, failing):
        new = await take_over(hass)

    assert new.state is ConfigEntryState.SETUP_ERROR and "simulated" in new.reason
    assert old.state is ConfigEntryState.LOADED           # the old version keeps recording
    assert registry(hass) == before and owners(hass) == {(OLD, old.entry_id)}
    left, = devices_of(hass, old)
    assert left.id == device.id and left.identifiers == {(OLD, old.entry_id)}
    assert not devices_of(hass, new)
    assert hass.states.get(RENAMED).state != "unavailable"
    assert NEW not in inverter.reads

    result = await start_flow(hass)                       # no second attempt next to the first
    assert result["reason"] == "takeover_unfinished"

    assert await hass.config_entries.async_reload(new.entry_id)
    await hass.async_block_till_done()
    assert registry(hass) == before and owners(hass) == {(NEW, new.entry_id)}
    assert not hass.config_entries.async_entries(OLD) and not inverter.overlaps


async def test_deleting_the_failed_new_entry_keeps_the_old_one(hass, inverter):
    old = await start_old(hass)
    before = registry(hass)
    with patch.object(er.EntityRegistry, "async_update_entity_platform", side_effect=RuntimeError("simulated")):
        new = await take_over(hass)
    await hass.config_entries.async_remove(new.entry_id)
    await hass.async_block_till_done()

    assert old.state is ConfigEntryState.LOADED
    assert registry(hass) == before and owners(hass) == {(OLD, old.entry_id)}
    assert len(devices_of(hass, old)) == 1
    new = await take_over(hass)
    assert registry(hass) == before and owners(hass) == {(NEW, new.entry_id)}


async def test_cancelling_the_dialog_changes_nothing(hass, inverter):
    old = await start_old(hass)
    before = registry(hass)
    result = await start_flow(hass)
    hass.config_entries.flow.async_abort(result["flow_id"])
    await hass.async_block_till_done()

    assert old.state is ConfigEntryState.LOADED and not hass.config_entries.async_entries(NEW)
    assert registry(hass) == before and owners(hass) == {(OLD, old.entry_id)}
    assert NEW not in inverter.reads

    new = await take_over(hass)
    assert registry(hass) == before and owners(hass) == {(NEW, new.entry_id)}


async def test_fresh_setup_is_not_possible_next_to_an_old_entry(hass, inverter):
    """Neither with a form that was opened before the old entry appeared."""
    result = await start_flow(hass)
    assert result["step_id"] == "user"
    old = await start_old(hass)
    before = registry(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], DATA)
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "takeover")
    await hass.async_block_till_done()
    assert registry(hass) == before and owners(hass) == {(OLD, old.entry_id)}
    assert not hass.config_entries.async_entries(NEW)


async def test_inverter_already_added_as_new_entry(hass, inverter):
    """A new entry from before the takeover existed must not poll next to the old one."""
    old = await start_old(hass)
    before = registry(hass)
    fresh = MockConfigEntry(domain=NEW, data=DATA)
    fresh.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(fresh.entry_id)
    assert fresh.state is ConfigEntryState.SETUP_ERROR and "takeover" in fresh.reason

    result = await start_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["reason"] == "takeover_duplicate"
    assert registry(hass) == before and old.state is ConfigEntryState.LOADED and not inverter.overlaps


async def test_entry_of_another_integration_is_left_alone(hass, inverter):
    """Other Growatt integrations use the domain growatt_modbus as well."""
    other = MockConfigEntry(domain=OLD, data={"host": "192.0.2.20", "port": 502, "slave_id": 1, "connection_type": "tcp"})
    other.add_to_hass(hass)
    assert (await start_flow(hass))["step_id"] == "user"
    fresh = MockConfigEntry(domain=NEW, data=DATA)
    fresh.add_to_hass(hass)
    assert await hass.config_entries.async_setup(fresh.entry_id)
    assert hass.config_entries.async_get_entry(other.entry_id) is other


async def test_two_inverters(hass, inverter):
    first = await start_old(hass)
    second = await start_old(hass, title="Second", data={**DATA, "host": "192.0.2.11", "device_name": "Second"})
    before = registry(hass)
    new_second = await take_over(hass, {CONF_TAKEN_OVER_FROM: second.entry_id})
    # The old actions belonged to the entry loaded last, which is gone now.
    await hass.services.async_call(OLD, "write_register", {"address": 3047, "value": 50}, blocking=True)
    assert inverter.writes == [(OLD, "192.0.2.10")]
    assert registry(hass) == before
    assert owners(hass) == {(OLD, first.entry_id), (NEW, new_second.entry_id)}
    assert first.state is new_second.state is ConfigEntryState.LOADED
    new_first = await take_over(hass)
    assert new_first.state is ConfigEntryState.LOADED
    assert registry(hass) == before
    assert owners(hass) == {(NEW, new_first.entry_id), (NEW, new_second.entry_id)}


async def test_second_inverter_in_the_middle_of_a_read_cycle(hass, inverter):
    """The 1.x entry that stays restarts without leaving a second connection behind."""
    first = await start_old(hass)
    second = await start_old(hass, title="Second", data={**DATA, "host": "192.0.2.11"})
    inverter.gate = asyncio.Event()
    cycle = hass.async_create_task(hass.data[OLD][first.entry_id]["coordinator"].async_refresh())
    await inverter.waiting.wait()
    result = await start_flow(hass)
    confirm = hass.async_create_task(hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TAKEN_OVER_FROM: second.entry_id}))
    for _ in range(50):
        await asyncio.sleep(0)
    inverter.gate.set()
    await cycle
    await confirm
    await hass.async_block_till_done()
    assert first.state is ConfigEntryState.LOADED
    assert [(c.domain, c.host) for c in inverter.clients if c.connected] == [(OLD, "192.0.2.10"), (NEW, "192.0.2.11")]


async def test_old_entry_disabled_by_the_user(hass, inverter):
    """Disabling the old entry first is fine; what the user disabled one by one stays disabled."""
    old = await start_old(hass)
    customize(hass, old)
    before = registry(hass)
    await hass.config_entries.async_set_disabled_by(old.entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    new = await take_over(hass)
    assert new.state is ConfigEntryState.LOADED
    assert registry(hass) == before
    assert devices_of(hass, new)[0].disabled_by is None
    assert hass.states.get(RENAMED).state != "unavailable"


async def test_old_entry_disabled_in_the_middle_of_a_read_cycle(hass, inverter):
    """Home Assistant cancels the scheduled cycle when the user disables the entry."""
    old = await start_old(hass)
    inverter.gate = asyncio.Event()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=30))
    await inverter.waiting.wait()                         # the scheduled cycle hangs in a request
    await hass.config_entries.async_set_disabled_by(old.entry_id, ConfigEntryDisabler.USER)
    old_reads = inverter.reads.count(OLD)
    inverter.gate.set()
    new = await take_over(hass)
    assert new.state is ConfigEntryState.LOADED
    assert inverter.reads.count(OLD) == old_reads
    assert not inverter.overlaps and not inverter.connected(OLD)


async def test_inverter_offline_during_takeover(hass, inverter):
    """The takeover does not need the inverter; reading starts when it answers again."""
    old = await start_old(hass)
    customize(hass, old)
    before = registry(hass)
    inverter.online = False
    new = await take_over(hass)
    assert new.state is ConfigEntryState.SETUP_RETRY
    assert registry(hass) == before and owners(hass) == {(NEW, new.entry_id)}
    assert hass.states.get(RENAMED).state == "unavailable"
    inverter.online = True
    assert await hass.config_entries.async_reload(new.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(RENAMED).state != "unavailable"


async def test_running_read_cycle_ends_first(hass, inverter):
    """1.2.0 reconnects when it is unloaded in the middle of a cycle."""
    old = await start_old(hass)
    inverter.gate = asyncio.Event()
    cycle = hass.async_create_task(hass.data[OLD][old.entry_id]["coordinator"].async_refresh())
    await inverter.waiting.wait()
    result = await start_flow(hass)
    confirm = hass.async_create_task(hass.config_entries.flow.async_configure(result["flow_id"], {}))
    for _ in range(50):
        await asyncio.sleep(0)
    assert NEW not in inverter.reads
    inverter.gate.set()
    await cycle
    await confirm
    await hass.async_block_till_done()
    assert NEW in inverter.reads and not inverter.overlaps
    assert not inverter.connected(OLD)


async def test_read_cycle_that_does_not_end(hass, inverter):
    """The new version stays away for as long as the old one may still be connected."""
    old = await start_old(hass)
    before = registry(hass)
    inverter.gate = asyncio.Event()
    cycle = hass.async_create_task(hass.data[OLD][old.entry_id]["coordinator"].async_refresh())
    await inverter.waiting.wait()
    with patch("custom_components.growatt_mid_mod.takeover._STOP_TIMEOUT_S", 0.01):
        result = await start_flow(hass)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        new = result["result"]
        for _ in range(2):                                # the retry waits as well
            assert new.state is ConfigEntryState.SETUP_RETRY
            assert registry(hass) == before and owners(hass) == {(OLD, old.entry_id)}
            assert NEW not in inverter.reads
            await hass.config_entries.async_reload(new.entry_id)
    inverter.gate.set()
    await cycle
    await hass.config_entries.async_reload(new.entry_id)
    await hass.async_block_till_done()
    assert new.state is ConfigEntryState.LOADED
    assert registry(hass) == before and owners(hass) == {(NEW, new.entry_id)}
    assert not inverter.overlaps and not inverter.connected(OLD)


async def test_start_of_both_versions(hass, inverter):
    """Restart after an interrupted takeover with the old folder still there."""
    old = await start_old(hass)
    before = registry(hass)
    await hass.config_entries.async_unload(old.entry_id)
    await hass.async_block_till_done()
    hass.config.components.remove(OLD)
    new = MockConfigEntry(domain=NEW, title=old.title, data={**DATA, CONF_TAKEN_OVER_FROM: old.entry_id})
    new.add_to_hass(hass)
    await asyncio.gather(*(hass.async_create_task(async_setup_component(hass, d, {})) for d in (NEW, OLD)))
    await hass.async_block_till_done()
    if new.state is ConfigEntryState.SETUP_RETRY:         # the old one was just starting
        await hass.config_entries.async_reload(new.entry_id)
        await hass.async_block_till_done()
    assert new.state is ConfigEntryState.LOADED
    assert registry(hass) == before and owners(hass) == {(NEW, new.entry_id)}
    assert not hass.config_entries.async_entries(OLD)
    assert not inverter.overlaps and not inverter.connected(OLD)


@pytest.mark.parametrize(("state", "expected"), [
    (ConfigEntryState.SETUP_IN_PROGRESS, ConfigEntryState.SETUP_RETRY),
    (ConfigEntryState.FAILED_UNLOAD, ConfigEntryState.SETUP_ERROR),
])
async def test_old_entry_that_cannot_be_stopped(hass, inverter, state, expected):
    old = await start_old(hass)
    before = registry(hass)
    old.mock_state(hass, state)
    new = await take_over(hass)
    assert new.state is expected
    assert registry(hass) == before and owners(hass) == {(OLD, old.entry_id)}
    assert NEW not in inverter.reads
    old.mock_state(hass, ConfigEntryState.LOADED)
    await hass.config_entries.async_reload(new.entry_id)
    await hass.async_block_till_done()
    assert registry(hass) == before and owners(hass) == {(NEW, new.entry_id)}


async def test_actions(hass, inverter):
    """Actions move to the new domain; a repair notice says so until the user confirms it."""
    assert await async_setup_component(hass, "repairs", {})
    await start_old(hass)
    new = await take_over(hass)
    names = {"write_register", "write_registers", "write_u32", "log_mapping"}
    assert OLD not in hass.services.async_services()      # they would connect through the old code
    assert names <= set(hass.services.async_services()[NEW])
    issue_id = f"renamed_actions_{new.entry_id}"
    issue = ir.async_get(hass).async_get_issue(NEW, issue_id)
    assert issue.is_fixable and issue.is_persistent

    data = hass.data["repairs"]
    manager = data["flow_manager"] if isinstance(data, dict) else data.flow_manager
    flow = await manager.async_init(NEW, data={"issue_id": issue_id})
    assert flow["step_id"] == "confirm"
    await manager.async_configure(flow["flow_id"], {})
    assert ir.async_get(hass).async_get_issue(NEW, issue_id) is None


# --- Safety net: the old entry was deleted before the new version was added ---

remembers_changes = pytest.mark.skipif(
    "name" not in {a.name for a in er.DeletedRegistryEntry.__attrs_attrs__},
    reason="this Home Assistant does not remember the changes of deleted entities",
)


def user_settings(hass) -> dict[str, dict]:
    fields = ("name", "area_id", "icon", "disabled_by", "hidden_by", "options", "labels")
    return {eid: {f: e[f] for f in fields} for eid, e in registry(hass).items()}


async def add_by_hand(hass):
    result = await start_flow(hass)
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(result["flow_id"], DATA)


@remembers_changes
async def test_deleted_installation_is_restored(hass, inverter):
    """Uninstalled first, as the Marketplace asks: ids and names come back, nothing is doubled."""
    old = await start_old(hass)
    customize(hass, old)
    before = user_settings(hass)
    await hass.config_entries.async_remove(old.entry_id)
    await hass.async_block_till_done()
    assert not registry(hass)

    result = await add_by_hand(hass)
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "restore")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"restore": True, CONF_RESTORED_FROM: old.entry_id})
    await hass.async_block_till_done()
    new = result["result"]

    assert new.state is ConfigEntryState.LOADED
    assert user_settings(hass) == before
    assert owners(hass) == {(NEW, new.entry_id)}
    assert hass.states.get(RENAMED).state != "unavailable"
    assert not er.async_get(hass).deleted_entities
    assert ir.async_get(hass).async_get_issue(NEW, f"renamed_actions_{new.entry_id}")

    assert await hass.config_entries.async_reload(new.entry_id)
    await hass.async_block_till_done()
    assert user_settings(hass) == before


@remembers_changes
async def test_deleted_installation_can_be_declined(hass, inverter):
    old = await start_old(hass)
    customize(hass, old)
    await hass.config_entries.async_remove(old.entry_id)
    await hass.async_block_till_done()
    result = await add_by_hand(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"restore": False, CONF_RESTORED_FROM: old.entry_id})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY and CONF_RESTORED_FROM not in result["data"]
    assert RENAMED not in registry(hass)
    assert owners(hass) == {(NEW, result["result"].entry_id)}


async def test_deleted_entities_of_another_integration_are_not_offered(hass, inverter):
    other = MockConfigEntry(domain=OLD, data={"host": "192.0.2.20", "slave_id": 1})
    other.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    for uid in ("grid_power", "pv_total", "battery_soc"):
        ent_reg.async_get_or_create("sensor", OLD, f"{other.entry_id}_{uid}", config_entry=other)
    await hass.config_entries.async_remove(other.entry_id)
    result = await add_by_hand(hass)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert len(ent_reg.deleted_entities) == 3
