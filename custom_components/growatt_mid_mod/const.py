
from __future__ import annotations
from typing import Final

DOMAIN: Final = "growatt_mid_mod"
# Domain of versions 1.x; see takeover.py.
LEGACY_DOMAIN: Final = "growatt_modbus"
# In the entry data: id of the 1.x config entry this entry has taken over.
CONF_TAKEN_OVER_FROM: Final = "taken_over_from"
# In the entry data: id of a deleted 1.x config entry whose entities are restored.
CONF_RESTORED_FROM: Final = "restored_from"

CONF_HOST: Final = "host"
CONF_PORT: Final = "port"
CONF_UNIT_ID: Final = "unit_id"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_MAPPING_PATH: Final = "mapping_path"
CONF_TRANSPORT: Final = "transport"
CONF_BAUDRATE: Final = "baudrate"
CONF_BYTESIZE: Final = "bytesize"
CONF_PARITY: Final = "parity"
CONF_STOPBITS: Final = "stopbits"
CONF_ADDR_OFFSET: Final = "address_offset"
CONF_DEVICE_NAME: Final = "device_name"
DEFAULT_DEVICE_NAME: Final = "Growatt"

DEFAULT_PORT: Final = 502
DEFAULT_UNIT_ID: Final = 1
DEFAULT_SCAN_SECONDS: Final = 10
MIN_SCAN_SECONDS: Final = 1
MAX_SCAN_SECONDS: Final = 60

CONF_SCAN_INTERVAL_MS: Final = "scan_interval_ms"
DEFAULT_SCAN_MS: Final = 10000
MIN_SCAN_MS: Final = 50
MAX_SCAN_MS: Final = 20000
DEFAULT_TRANSPORT: Final = "tcp"
DEFAULT_ADDR_OFFSET: Final = 0

DEFAULT_BAUDRATE: Final = 9600
DEFAULT_BYTESIZE: Final = 8
DEFAULT_PARITY: Final = "N"
DEFAULT_STOPBITS: Final = 1
