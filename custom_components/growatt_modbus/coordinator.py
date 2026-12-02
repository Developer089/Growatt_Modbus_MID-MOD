
from __future__ import annotations
import asyncio, inspect, logging, time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Dict, List, DefaultDict, Optional
from collections import defaultdict
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
_LOGGER = logging.getLogger(__name__)

try:
    from pymodbus.client import AsyncModbusTcpClient, AsyncModbusSerialClient
except Exception as exc:
    _LOGGER.error("pymodbus import failed: %s", exc); raise

# Keyword pymodbus uses for the Modbus unit id: `device_id` (3.10+), `slave` (3.0-3.9), `unit` (older).
_UNIT_KEYWORDS = ("device_id", "slave", "unit")

async def modbus_call(method, unit_id: int, args: tuple, names: tuple[str, ...]):
    """Call a pymodbus client method with the call signature the installed version accepts.

    Tried in order: positional with the unit id, then keyword arguments with each
    known unit keyword, and only as a last resort without a unit id (the library
    default, 1). Only a TypeError raised while *binding* the arguments moves on to
    the next form; errors from the request itself propagate.
    """
    kwargs = dict(zip(names, args))
    attempts = [lambda: method(*args, unit_id)]
    attempts += [lambda kw=kw: method(**kwargs, **{kw: unit_id}) for kw in _UNIT_KEYWORDS]
    attempts += [lambda: method(*args), lambda: method(**kwargs)]
    for attempt in attempts:
        try:
            res = attempt()
        except TypeError:
            continue
        return await res if inspect.isawaitable(res) else res
    return None

async def close_client(client) -> None:
    """Close a pymodbus client; `close()` is a coroutine in some versions and plain in others."""
    if client is None:
        return
    try:
        res = client.close()
        if inspect.isawaitable(res):
            await res
    except Exception:
        pass

@dataclass
class RegisterDef:
    name: str
    unique_id: str
    register_type: str  # "input" or "holding"
    address: int
    count: int = 1
    scale: float = 1.0
    unit_of_measurement: str | None = None
    device_class: str | None = None
    state_class: str | None = None
    signed: bool = False
    options: dict[int, str] | None = None  # enum mapping for sensor (0->"text")
    entity_category: str | None = None
    mask: int | None = None  # bitmask applied to raw value before sign/scale (e.g. 0xFF for low byte)

class GrowattModbusCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """
    First cycle after startup: HOLDING registers are read FIRST (one-time).
    Next cycles: only INPUTs are polled; holdings come from cache.
    Writes update cache immediately (16b & 32b) and trigger UI refresh.
    """
    def __init__(self, hass: HomeAssistant, host: str, port: int, unit_id: int, registers, scan_interval_ms: int, transport="tcp", serial_params=None, address_offset: int = 0) -> None:
        super().__init__(hass, _LOGGER, name="growatt_modbus coordinator", update_interval=timedelta(milliseconds=scan_interval_ms))
        self._host, self._port, self._unit_id = host, port, unit_id
        self._registers: List[RegisterDef] = registers; self._transport = (transport or "tcp").lower()
        self._serial_params = serial_params or {}; self._client = None; self._lock = asyncio.Lock()
        self._write_lock = asyncio.Lock()
        self._addr_off = int(address_offset or 0)
        self._reconnect_attempts = 0
        self._max_reconnect_attempts = 5

        self._available = False
        self._optimistic: Dict[str, tuple[Any, float]] = {}  # uid -> (value, timestamp)
        self._optimistic_ttl = 5.0  # seconds
        self._hold_cache: Dict[str, Any] = {}
        # Read windows that keep failing while the rest of the cycle works (registers this
        # firmware does not have) are retried only now and then: key -> [failures, retry_at].
        self._window_fail: Dict[tuple, list] = {}
        self._window_fail_limit = 3
        self._window_retry_s = 300.0
        self._hold_regs_by_addr: DefaultDict[int, List[RegisterDef]] = defaultdict(list)
        for r in self._registers:
            if r.register_type == "holding":
                self._hold_regs_by_addr[int(r.address)].append(r)

    @property
    def available(self) -> bool:
        return self._available

    def _addr(self, addr: int) -> int: return int(addr) - self._addr_off if self._addr_off else int(addr)

    async def _ensure_client(self):
        if self._client is None:
            if self._transport == "rtutcp":
                url = f"socket://{self._host}:{self._port}"
                params = {"method":"rtu","port":url,"baudrate":int(self._serial_params.get("baudrate",9600)),"bytesize":int(self._serial_params.get("bytesize",8)),"parity":str(self._serial_params.get("parity","N")),"stopbits":int(self._serial_params.get("stopbits",1)),"timeout":5}
                self._client = AsyncModbusSerialClient(**params)
            else:
                try: self._client = AsyncModbusTcpClient(self._host, port=self._port, timeout=5)
                except TypeError: self._client = AsyncModbusTcpClient(self._host, port=self._port)
        if not bool(getattr(self._client, "connected", False)):
            try:
                await self._client.connect()
                self._reconnect_attempts = 0
            except Exception as e:
                self._reconnect_attempts += 1
                if self._reconnect_attempts >= self._max_reconnect_attempts:
                    _LOGGER.error("Modbus connection failed after %s attempts: %s", self._reconnect_attempts, e)
                raise UpdateFailed(f"Modbus connect failed (attempt {self._reconnect_attempts}): {e}") from e
        return self._client

    async def _async_update_data(self) -> dict[str, Any]:
        async with self._lock:
            try:
                result: dict[str, Any] = {}
                self._cycle_failed: list[tuple] = []; self._cycle_ok: list[tuple] = []
                inputs = [r for r in self._registers if r.register_type == "input"]
                holdings = [r for r in self._registers if r.register_type == "holding"]

                # Read ALL registers every cycle (holdings + inputs)
                if holdings:
                    await self._read_grouped(holdings, result, self._read_holding)
                    for r in holdings:
                        self._hold_cache[r.unique_id] = result.get(r.unique_id)
                if inputs:
                    await self._read_grouped(inputs, result, self._read_input)

                # One unreadable window must not take the others down, but if nothing at all
                # could be read the inverter is not answering: fail the update.
                if self._registers and not self._cycle_ok:
                    raise UpdateFailed("no register could be read")
                self._note_window_results()

                # Optimistic hold: override with written values for TTL period
                now = time.monotonic()
                expired = []
                for uid, (val, ts) in self._optimistic.items():
                    if now - ts < self._optimistic_ttl:
                        result[uid] = val
                    else:
                        expired.append(uid)
                for uid in expired:
                    del self._optimistic[uid]

                self._available = True
                return result
            except Exception as err:
                self._available = False
                if self._client and not bool(getattr(self._client, "connected", False)):
                    await close_client(self._client)
                    self._client = None
                raise UpdateFailed(err) from err

    async def _read_grouped(self, regs: list[RegisterDef], out: dict[str, Any], fn):
        regs = sorted(regs, key=lambda r: r.address)
        GAP = 4; start=None; end=None; acc=[]
        for r in regs:
            if start is None: start=r.address; end=r.address+r.count; acc=[r]; continue
            if r.address <= end+GAP: end=max(end, r.address+r.count); acc.append(r)
            else: await self._read_window(fn, out, start, end, acc); start=r.address; end=r.address+r.count; acc=[r]
        if start is not None: await self._read_window(fn, out, start, end, acc)

    def _note_window_results(self) -> None:
        """Bookkeeping after a cycle in which at least one window answered."""
        for key in self._cycle_ok:
            self._window_fail.pop(key, None)
        for key in self._cycle_failed:
            st = self._window_fail.setdefault(key, [0, 0.0]); st[0] += 1
            if st[0] >= self._window_fail_limit:
                if st[0] == self._window_fail_limit:
                    _LOGGER.warning("Registers %s %s-%s cannot be read (not supported by this firmware?); retrying every %s s",
                                    key[0], key[1], key[2] - 1, int(self._window_retry_s))
                st[1] = time.monotonic() + self._window_retry_s

    async def _read_window(self, fn, out, start, end, regs):
        key = (regs[0].register_type, start, end)
        st = self._window_fail.get(key)
        if st and st[0] >= self._window_fail_limit and time.monotonic() < st[1]:
            for r in regs: out[r.unique_id] = None
            return
        try:
            raw = await fn(start, end-start)
        except Exception as err:
            # Timeout or broken connection on this window: the following windows reconnect via
            # _ensure_client; the cycle only fails if none of them gets an answer.
            _LOGGER.debug("Reading %s registers %s-%s failed: %s", key[0], start, end - 1, err)
            raw = None
        (self._cycle_ok if raw else self._cycle_failed).append(key)
        for r in regs:
            val=None
            if raw:
                off = r.address-start; chunk = raw[off:off+r.count]
                if len(chunk) >= r.count:
                    if r.count==1:
                        v=chunk[0];
                        if r.mask is not None: v &= r.mask
                        if r.signed and v>=0x8000: v-=0x10000
                        val = v * r.scale
                    elif r.count==2:
                        high,low=chunk[0],chunk[1]; v=(high<<16)|low
                        if r.mask is not None: v &= r.mask
                        if r.signed and v>=0x80000000: v-=0x100000000
                        val = v * r.scale
            out[r.unique_id]=val

    async def _call_read(self, method_name, address, count):
        # The address offset is applied here and nowhere else on the read path.
        client = await self._ensure_client()
        return await modbus_call(getattr(client, method_name), self._unit_id, (self._addr(address), count), ("address", "count"))

    async def _read_input(self, address, count):
        rr = await self._call_read("read_input_registers", address, count)
        return None if rr is None or (getattr(rr,"isError",None) and rr.isError()) else getattr(rr,"registers",None)

    async def _read_holding(self, address, count):
        rr = await self._call_read("read_holding_registers", address, count)
        return None if rr is None or (getattr(rr,"isError",None) and rr.isError()) else getattr(rr,"registers",None)

    async def _write(self, method, address: int, args: tuple, names: tuple[str, ...]) -> bool:
        """Send one write request; False (and a log line) when it fails or the inverter rejects it."""
        try:
            rr = await modbus_call(method, self._unit_id, args, names)
        except Exception as err:
            _LOGGER.warning("Modbus write to register %s failed: %s", address, err)
            return False
        if rr is None or getattr(rr, "isError", lambda: False)():
            _LOGGER.warning("Modbus write to register %s was rejected: %s", address, rr)
            return False
        return True

    async def write_single_register(self, address: int, value: int) -> bool:
        async with self._write_lock:
            a=self._addr(address); client=await self._ensure_client()
            wire = int(value) & 0xFFFF  # signed → two's complement on the wire
            if not await self._write(client.write_register, address, (a, wire), ("address", "value")): return False
            # update cache + optimistic hold for 16-bit sensors (cache holds signed value × scale)
            now = time.monotonic()
            for r in self._hold_regs_by_addr.get(int(address), []):
                if r.count == 1:
                    v = int(value) * r.scale
                    self._hold_cache[r.unique_id] = v
                    self._optimistic[r.unique_id] = (v, now)
            await self.async_request_refresh()
            return True

    async def write_multiple_registers(self, address: int, values: list[int]) -> bool:
        async with self._write_lock:
            a=self._addr(address); client=await self._ensure_client()
            if not await self._write(client.write_registers, address, (a, values), ("address", "values")): return False

            # 16b cache + optimistic updates
            now = time.monotonic()
            for i, val in enumerate(values):
                addr_i = address + i
                for r in self._hold_regs_by_addr.get(addr_i, []):
                    if r.count == 1:
                        v = val * r.scale
                        self._hold_cache[r.unique_id] = v
                        self._optimistic[r.unique_id] = (v, now)

            # 32b cache + optimistic update
            if len(values) >= 2:
                hi, lo = values[0] & 0xFFFF, values[1] & 0xFFFF
                u32 = ((hi << 16) | lo)
                for r in self._hold_regs_by_addr.get(int(address), []):
                    if r.count == 2:
                        v = u32 * r.scale
                        self._hold_cache[r.unique_id] = v
                        self._optimistic[r.unique_id] = (v, now)

            await self.async_request_refresh()
            return True

    async def write_u32(self, base_address: int, value: int, word_order: str = "high_low") -> bool:
        v = int(value) & 0xFFFFFFFF
        hi = (v >> 16) & 0xFFFF; lo = v & 0xFFFF
        values = [hi, lo] if word_order == "high_low" else [lo, hi]
        return await self.write_multiple_registers(base_address, values)

    async def write_coil(self, address: int, value: int) -> bool:
        async with self._write_lock:
            a = self._addr(address); client = await self._ensure_client()
            if not await self._write(client.write_coil, address, (a, bool(value)), ("address", "value")): return False
            await self.async_request_refresh()
            return True

    async def async_close(self):
        await close_client(self._client)
        self._client = None
