"""Unit tests for the read planner. Plain pytest, Home Assistant is not needed."""
from __future__ import annotations
import importlib.util
from dataclasses import dataclass
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parent.parent / "custom_components" / "growatt_mid_mod"

# Load planner.py directly: importing the package would import Home Assistant.
_spec = importlib.util.spec_from_file_location("growatt_planner", PKG / "planner.py")
planner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(planner)


@dataclass
class Reg:
    unique_id: str
    register_type: str
    address: int
    count: int = 1


def covered(blocks, reg):
    return any(t == reg.register_type and s <= reg.address and reg.address + reg.count <= e
               for t, s, e, _ in blocks)


def check_plan(regs, blocks):
    for t, s, e, rs in blocks:
        assert 0 < e - s <= planner.MAX_BLOCK
        assert all(r.register_type == t for r in rs)
        assert all(s <= r.address and r.address + r.count <= e for r in rs)
    assert all(covered(blocks, r) for r in regs)
    assert sum(len(rs) for *_, rs in blocks) == len(regs)


def test_gaps_are_bridged_to_save_requests():
    regs = [Reg("a", "input", 3), Reg("b", "input", 50, 2), Reg("c", "input", 118)]
    blocks = planner.plan_reads(regs)
    check_plan(regs, blocks)
    assert [(t, s, e) for t, s, e, _ in blocks] == [("input", 3, 119)]


def test_block_never_longer_than_125():
    regs = [Reg(f"r{a}", "input", a) for a in range(0, 400, 7)]
    blocks = planner.plan_reads(regs)
    check_plan(regs, blocks)
    assert len(blocks) == 4   # 400 registers need at least 4 requests of 125


def test_two_word_value_not_split_at_block_edge():
    regs = [Reg("a", "input", 0), Reg("b", "input", 124, 2)]
    blocks = planner.plan_reads(regs)
    check_plan(regs, blocks)
    assert [(s, e) for _, s, e, _ in blocks] == [(0, 1), (124, 126)]


def test_input_and_holding_never_mixed_holding_first():
    regs = [Reg("i", "input", 10), Reg("h", "holding", 11), Reg("i2", "input", 12)]
    blocks = planner.plan_reads(regs)
    check_plan(regs, blocks)
    assert [(t, s, e) for t, s, e, _ in blocks] == [("holding", 11, 12), ("input", 10, 13)]


def test_overlapping_definitions_share_a_block():
    regs = [Reg("u32", "holding", 3038, 2), Reg("lo", "holding", 3039)]
    blocks = planner.plan_reads(regs)
    check_plan(regs, blocks)
    assert len(blocks) == 1 and (blocks[0][1], blocks[0][2]) == (3038, 3040)


def test_empty_plan():
    assert planner.plan_reads([]) == []
    assert planner.plan_summary([])["requests_per_cycle"] == 0


def test_enabled_subset_and_defaults():
    regs = [Reg("pv", "input", 3), Reg("soc", "input", 3171), Reg("rb_mode", "holding", 122),
            Reg("rb_other", "holding", 3036)]
    controls = [
        {"type": "select", "unique_id": "mode", "read_unique_id": "rb_mode"},
        {"type": "number", "unique_id": "other", "read_unique_id": "rb_other"},
    ]
    # Nothing in the registry yet: defaults. rb_ sensors are off, but enabled controls need them.
    assert {r.unique_id for r in planner.registers_to_read(regs, controls, {})} == {"pv", "soc", "rb_mode", "rb_other"}
    enabled = {("sensor", "soc"): False, ("number", "other"): False}
    assert {r.unique_id for r in planner.registers_to_read(regs, controls, enabled)} == {"pv", "rb_mode"}
    # A disabled control whose read-back sensor is enabled still has its register read.
    enabled = {("number", "other"): False, ("sensor", "rb_other"): True}
    assert "rb_other" in {r.unique_id for r in planner.registers_to_read(regs, controls, enabled)}
    # A sensor and a control may share a unique id; the domain tells them apart.
    regs2 = [Reg("same", "input", 3180, 2), Reg("rb_same", "holding", 3047)]
    controls2 = [{"type": "number", "unique_id": "same", "read_unique_id": "rb_same"}]
    got = planner.registers_to_read(regs2, controls2, {("sensor", "same"): False})
    assert [r.unique_id for r in got] == ["rb_same"]


def test_bundled_map_subset_needs_fewer_requests():
    yaml = pytest.importorskip("yaml")
    data = yaml.safe_load((PKG / "map.yaml").read_text(encoding="utf-8"))
    regs = [Reg(s["unique_id"], s["register_type"], int(s["address"]), int(s.get("count", 1)))
            for s in data["sensors"]]
    controls = [c for c in data["controls"] if c.get("type") == "select32"]
    for c in controls:   # what __init__ injects for a select32
        c["read_unique_id"] = f"rb_{c['unique_id']}"
        regs.append(Reg(c["read_unique_id"], "holding", int(c["base_address"]), 2))
    full = planner.plan_reads(regs)
    check_plan(regs, full)
    keep = {"pv1_voltage", "pv_input_power", "load_power", "battery_soc", "battery_charge_today"}
    enabled = {("sensor", r.unique_id): r.unique_id in keep for r in regs}
    enabled.update({("select", c["unique_id"]): False for c in controls})
    subset = planner.registers_to_read(regs, controls, enabled)
    assert {r.unique_id for r in subset} == keep
    small = planner.plan_reads(subset)
    check_plan(subset, small)
    assert len(small) < len(full)
    assert planner.plan_summary(small)["registers_per_cycle"] < planner.plan_summary(full)["registers_per_cycle"]
