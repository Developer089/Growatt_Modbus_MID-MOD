"""Read planning: which registers to poll and how to group them into requests.

Pure Python without Home Assistant imports, so it can be unit tested on its own.
"""
from __future__ import annotations
from typing import Any, Callable, Iterable, Mapping

# Modbus allows at most 125 registers in one read request.
MAX_BLOCK = 125

# Register types that are polled, in the order they are read each cycle.
READ_TYPES = ("holding", "input")

# Entity domain of each control type in the map.
CONTROL_DOMAINS = {
    "number": "number", "number32": "number",
    "select": "select", "select32": "select",
    "switch": "switch",
}


def sensor_enabled_default(unique_id: str) -> bool:
    """Whether a sensor entity is enabled when it is first created.

    The read-back sensors (rb_...) that back the controls are hidden by default.
    """
    return not str(unique_id).startswith("rb_")


def registers_to_read(registers: Iterable[Any], controls: Iterable[Mapping[str, Any]],
                      enabled: Mapping[tuple[str, str], bool]) -> list[Any]:
    """The register definitions that belong to at least one enabled entity.

    `enabled` maps (entity domain, unique id from the map) to "enabled in the entity
    registry". An entity that is not in the registry yet counts with its default:
    sensors via `sensor_enabled_default`, controls enabled. A control needs the
    register named by its `read_unique_id`.
    """
    registers = list(registers)
    need: set[str] = set()
    for r in registers:
        if enabled.get(("sensor", r.unique_id), sensor_enabled_default(r.unique_id)):
            need.add(r.unique_id)
    for c in controls:
        domain = CONTROL_DOMAINS.get(c.get("type"))
        read_uid = c.get("read_unique_id")
        if domain and read_uid and enabled.get((domain, c.get("unique_id")), True):
            need.add(read_uid)
    return [r for r in registers if r.unique_id in need]


def plan_reads(registers: Iterable[Any], max_block: int = MAX_BLOCK) -> list[tuple[str, int, int, list[Any]]]:
    """Group registers into as few read requests as possible.

    Returns blocks (register type, start, end exclusive, register definitions). A block
    never mixes register types and never spans more than `max_block` registers; it may
    contain registers nobody asked for when that saves a request, because on a slow bus
    the gap between requests costs far more than a few extra words. Registers are taken
    in address order and a block is extended as long as the next value still fits, which
    gives the smallest possible number of blocks.
    """
    blocks: list[tuple[str, int, int, list[Any]]] = []
    for rtype in READ_TYPES:
        regs = sorted((r for r in registers if r.register_type == rtype),
                      key=lambda r: (int(r.address), int(r.count)))
        cur: list | None = None
        for r in regs:
            start = int(r.address); end = start + max(1, int(r.count))
            if cur is not None and max(cur[2], end) - cur[1] <= max_block:
                cur[2] = max(cur[2], end); cur[3].append(r)
            else:
                cur = [rtype, start, end, [r]]
                blocks.append(cur)
    return [(t, s, e, rs) for t, s, e, rs in blocks]


def plan_summary(blocks: list[tuple[str, int, int, list[Any]]]) -> dict[str, Any]:
    """Numbers for diagnostics and the log: requests and registers per cycle."""
    return {
        "requests_per_cycle": len(blocks),
        "registers_per_cycle": sum(e - s for _, s, e, _ in blocks),
        "values": sum(len(rs) for *_, rs in blocks),
        "blocks": [f"{t} {s}-{e - 1}" for t, s, e, _ in blocks],
    }
