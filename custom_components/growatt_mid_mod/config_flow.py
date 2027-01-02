
from __future__ import annotations
import logging
from typing import Any
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.const import CONF_HOST, CONF_PORT
from .const import (
    DOMAIN, CONF_UNIT_ID, CONF_SCAN_INTERVAL, DEFAULT_SCAN_SECONDS, DEFAULT_PORT, DEFAULT_UNIT_ID,
    CONF_MAPPING_PATH, CONF_TRANSPORT, DEFAULT_TRANSPORT,
    CONF_BAUDRATE, DEFAULT_BAUDRATE, CONF_BYTESIZE, DEFAULT_BYTESIZE,
    CONF_PARITY, DEFAULT_PARITY, CONF_STOPBITS, DEFAULT_STOPBITS,
    CONF_ADDR_OFFSET, DEFAULT_ADDR_OFFSET, MIN_SCAN_SECONDS, MAX_SCAN_SECONDS,
    CONF_SCAN_INTERVAL_MS, DEFAULT_SCAN_MS, MIN_SCAN_MS, MAX_SCAN_MS,
    CONF_DEVICE_NAME, DEFAULT_DEVICE_NAME, CONF_TAKEN_OVER_FROM,
    CONF_RESTORED_FROM,
)
from .mapping import load_register_mapping
from .takeover import deleted_installations, endpoint, legacy_entries

_LOGGER = logging.getLogger(__name__)

DATA_SCHEMA = vol.Schema({
    vol.Required(CONF_DEVICE_NAME, default=DEFAULT_DEVICE_NAME): vol.All(str, vol.Length(min=1, max=64)),
    vol.Required(CONF_HOST): vol.All(str, vol.Length(min=1)),
    vol.Optional(CONF_PORT, default=DEFAULT_PORT): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
    vol.Optional(CONF_UNIT_ID, default=DEFAULT_UNIT_ID): vol.All(vol.Coerce(int), vol.Range(min=0, max=247)),
    vol.Optional(CONF_SCAN_INTERVAL_MS, default=DEFAULT_SCAN_MS): vol.All(
        vol.Coerce(int), vol.Range(min=MIN_SCAN_MS, max=MAX_SCAN_MS)
    ),
    vol.Optional(CONF_MAPPING_PATH, default="EMBEDDED"): str,
})

# Input registers read (never written) to see whether the unit answers: 3000 is the start of
# the documented MOD TL3-XH input range, 0 is the range of other Growatt families.
PROBE_INPUT_ADDRESSES = (3000, 0)

async def _probe(host: str, port: int, unit_id: int) -> str | None:
    """Connection test for the setup form. Read-only.

    Returns None when the unit answered, else the error key. Any answer counts, including a
    Modbus exception response: a unit that refuses an address is alive. Only when no probe
    gets an answer at all is the result "no_response".
    """
    from .coordinator import make_client, modbus_call, close_client, is_rejection
    client = None
    try:
        client = make_client(host, port, timeout=5, retries=1)
        await client.connect()
        if not client.connected:
            return "cannot_connect"
        for address in PROBE_INPUT_ADDRESSES:
            try:
                if not client.connected:
                    await client.connect()
                rr = await modbus_call(client.read_input_registers, unit_id, (address, 1), ("address", "count"))
            except Exception as err:
                _LOGGER.debug("Connection test: no answer for input register %s: %s", address, err)
                continue
            if rr is None or isinstance(rr, BaseException):
                continue
            if not getattr(rr, "isError", lambda: False)() or is_rejection(rr):
                return None
        return "no_response"
    except Exception as err:
        _LOGGER.debug("Connection test failed: %s", err)
        return "cannot_connect"
    finally:
        await close_client(client)

class GrowattModbusConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._user_input: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        # A new entry next to one from version 1.x would poll the inverter twice and start new
        # history under new entity ids, so an existing 1.x entry is taken over first.
        if legacy_entries(self.hass):
            return await self.async_step_takeover()
        errors = {}
        if user_input is not None:
            host = user_input[CONF_HOST]
            port = user_input.get(CONF_PORT, DEFAULT_PORT)
            unit_id = user_input.get(CONF_UNIT_ID, DEFAULT_UNIT_ID)
            error = await _probe(host, port, unit_id)
            if error:
                errors["base"] = error

            if not errors:
                self._user_input = user_input
                return await self.async_step_restore()
        return self.async_show_form(step_id="user", data_schema=DATA_SCHEMA, errors=errors)

    async def async_step_restore(self, user_input: dict[str, Any] | None = None):
        """Offer the entities of a 1.x entry that was deleted; skipped when there is none."""
        data = self._user_input
        if user_input is None:
            from . import _auto_inject_readbacks
            mapping = await self.hass.async_add_executor_job(load_register_mapping, data.get(CONF_MAPPING_PATH))
            sensors, controls = _auto_inject_readbacks(list(mapping["sensors"]), list(mapping["controls"]))
            found = deleted_installations(self.hass, {c["unique_id"] for c in (*sensors, *controls)})
            if found:
                choices = {
                    old_id: f"{max(e.modified_at for e in entities):%Y-%m-%d} – {len(entities)} – "
                            f"{', '.join(sorted(e.entity_id for e in entities if e.domain == 'sensor')[:2])}, …"
                    for old_id, entities in found.items()
                }
                return self.async_show_form(
                    step_id="restore",
                    data_schema=vol.Schema({
                        vol.Required("restore", default=True): bool,
                        vol.Required(CONF_RESTORED_FROM, default=next(iter(choices))): vol.In(choices),
                    }),
                )
        elif user_input["restore"]:
            data = {**data, CONF_RESTORED_FROM: user_input[CONF_RESTORED_FROM]}
        device_name = data.get(CONF_DEVICE_NAME, DEFAULT_DEVICE_NAME)
        return self.async_create_entry(title=f"{device_name} @ {data[CONF_HOST]}", data=data)

    async def async_step_takeover(self, user_input: dict[str, Any] | None = None):
        """Confirm the takeover of an entry from version 1.x (domain growatt_modbus).

        Nothing changes until the form is confirmed; the work is done in takeover.py when the
        new entry is set up.
        """
        started = {e.data.get(CONF_TAKEN_OVER_FROM) for e in self._async_current_entries()}
        pending = {e.entry_id: e for e in legacy_entries(self.hass) if e.entry_id not in started}
        if not pending:
            return self.async_abort(reason="takeover_unfinished" if legacy_entries(self.hass) else "takeover_gone")
        if user_input is not None:
            old = pending.get(user_input.get(CONF_TAKEN_OVER_FROM, next(iter(pending))))
            if old is None:
                return self.async_abort(reason="takeover_gone")
            if any(endpoint(e) == endpoint(old) for e in self._async_current_entries()):
                return self.async_abort(reason="takeover_duplicate")
            return self.async_create_entry(
                title=old.title,
                data={**old.data, CONF_TAKEN_OVER_FROM: old.entry_id},
                options=dict(old.options),
            )
        fields = {}
        if len(pending) > 1:
            fields[vol.Required(CONF_TAKEN_OVER_FROM, default=next(iter(pending)))] = vol.In(
                {entry_id: e.title for entry_id, e in pending.items()}
            )
        return self.async_show_form(
            step_id="takeover",
            data_schema=vol.Schema(fields),
            description_placeholders={"entries": ", ".join(e.title for e in pending.values())},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return GrowattModbusOptionsFlow(config_entry)

class GrowattModbusOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        # Kept under our own name: the `config_entry` property of OptionsFlow does not exist
        # in Home Assistant 2024.11, and newer versions manage `config_entry` themselves.
        self._entry = config_entry

    def _entry_default(self, key: str, fallback: Any) -> Any:
        options = self._entry.options or {}
        data = self._entry.data or {}
        return options.get(key, data.get(key, fallback))

    def _entry_int_default(self, key: str, fallback: int) -> int:
        value = self._entry_default(key, fallback)
        if value is None or str(value).strip() == "":
            return fallback
        try:
            return int(value)
        except (TypeError, ValueError):
            return fallback

    def _options_schema(self) -> vol.Schema:
        transport = str(self._entry_default(CONF_TRANSPORT, DEFAULT_TRANSPORT)).lower()
        if transport not in {"tcp", "rtutcp"}:
            transport = DEFAULT_TRANSPORT
        parity = str(self._entry_default(CONF_PARITY, DEFAULT_PARITY)).upper()
        if parity not in {"N", "E", "O"}:
            parity = DEFAULT_PARITY
        # Entries from versions before 1.0 stored `scan_interval` in seconds; offer that value
        # (converted and clamped) as the default until `scan_interval_ms` is saved.
        legacy_ms = self._entry_int_default(CONF_SCAN_INTERVAL, DEFAULT_SCAN_SECONDS) * 1000
        scan_ms = max(MIN_SCAN_MS, min(MAX_SCAN_MS, self._entry_int_default(CONF_SCAN_INTERVAL_MS, legacy_ms)))
        return vol.Schema({
            vol.Optional(CONF_SCAN_INTERVAL_MS, default=scan_ms): vol.All(
                vol.Coerce(int), vol.Range(min=MIN_SCAN_MS, max=MAX_SCAN_MS)
            ),
            vol.Optional(CONF_TRANSPORT, default=transport): vol.In(["tcp", "rtutcp"]),
            vol.Optional(CONF_ADDR_OFFSET, default=self._entry_int_default(CONF_ADDR_OFFSET, DEFAULT_ADDR_OFFSET)): vol.Coerce(int),
            vol.Optional(CONF_BAUDRATE, default=self._entry_int_default(CONF_BAUDRATE, DEFAULT_BAUDRATE)): vol.All(vol.Coerce(int), vol.In([1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200])),
            vol.Optional(CONF_BYTESIZE, default=self._entry_int_default(CONF_BYTESIZE, DEFAULT_BYTESIZE)): vol.All(vol.Coerce(int), vol.In([5, 6, 7, 8])),
            vol.Optional(CONF_PARITY, default=parity): vol.In(["N", "E", "O"]),
            vol.Optional(CONF_STOPBITS, default=self._entry_int_default(CONF_STOPBITS, DEFAULT_STOPBITS)): vol.All(vol.Coerce(int), vol.In([1, 2])),
        })
    async def async_step_init(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                user_input = self._options_schema()(user_input)
            except vol.Invalid:
                errors["base"] = "invalid_input"
            else:
                user_input.pop(CONF_MAPPING_PATH, None)
                return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self._options_schema(),
            errors=errors,
        )
