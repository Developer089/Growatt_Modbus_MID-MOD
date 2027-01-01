"""Fixtures for the Home Assistant tests: a simulated inverter, no network."""
from __future__ import annotations
import asyncio
import importlib
import sys
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
# The published 1.2.0 code: git archive v1.2.0 custom_components/growatt_modbus | tar -x -C tests/v1
V1 = ROOT / "tests" / "v1"
for path in (V1, ROOT):
    sys.path.insert(0, str(path))

OLD = "growatt_modbus"
NEW = "growatt_mid_mod"


class Inverter:
    """Simulated inverter shared by the old and the new integration.

    Records who talks to it and notes every moment when both hold a connection.
    """
    def __init__(self) -> None:
        self.registers: dict[tuple[str, int], int] = defaultdict(int)
        self.reads: list[str] = []
        self.writes: list[tuple[str, str]] = []           # (domain, host)
        self.clients: list[FakeClient] = []
        self.overlaps: list[str] = []
        self.online = True
        self.gate: asyncio.Event | None = None    # when set, reads wait for it
        self.waiting = asyncio.Event()

    def set_u32(self, address: int, value: int) -> None:
        self.registers["input", address] = value >> 16
        self.registers["input", address + 1] = value & 0xFFFF

    def connected(self, domain: str) -> bool:
        return any(c.connected for c in self.clients if c.domain == domain)

    def touch(self, domain: str) -> None:
        if self.connected(OLD if domain == NEW else NEW):
            self.overlaps.append(domain)


class FakeClient:
    def __init__(self, inverter: Inverter, domain: str, host: str) -> None:
        self.inverter, self.domain, self.host, self.connected = inverter, domain, host, False
        inverter.clients.append(self)

    async def connect(self) -> bool:
        if not self.inverter.online:
            raise ConnectionError("inverter offline")
        self.connected = True
        self.inverter.touch(self.domain)
        return True

    def close(self) -> None:
        self.connected = False

    async def _read(self, kind: str, address: int, count: int):
        self.inverter.touch(self.domain)
        self.inverter.reads.append(self.domain)
        if self.inverter.gate is not None:
            self.inverter.waiting.set()
            await self.inverter.gate.wait()
        await asyncio.sleep(0)
        return SimpleNamespace(
            registers=[self.inverter.registers[kind, a] for a in range(address, address + count)],
            isError=lambda: False,
        )

    async def write_register(self, address, value, slave=1):
        self.inverter.touch(self.domain)
        self.inverter.writes.append((self.domain, self.host))
        return SimpleNamespace(isError=lambda: False)

    async def read_input_registers(self, address, count, slave=1):
        return await self._read("input", address, count)

    async def read_holding_registers(self, address, count, slave=1):
        return await self._read("holding", address, count)


@pytest.fixture
def inverter(monkeypatch):
    if not (V1 / "custom_components" / OLD / "manifest.json").exists():
        pytest.fail("1.2.0 is missing, see V1 in tests/conftest.py")
    inv = Inverter()
    for domain in (OLD, NEW):
        module = importlib.import_module(f"custom_components.{domain}.coordinator")
        monkeypatch.setattr(
            module, "AsyncModbusTcpClient", lambda host, _domain=domain, **kwargs: FakeClient(inv, _domain, host)
        )
    return inv
