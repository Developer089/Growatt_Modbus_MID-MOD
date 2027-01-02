# Growatt MOD/MID Modbus TCP

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00.svg?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/developer089)

Local Home Assistant integration for **Growatt MOD / MID TL3-XH three-phase hybrid inverters**. It polls the inverter over **Modbus TCP** — no cloud, no Growatt account.

> **Upgrading from 1.x? Do not update through HACS or the Marketplace, do not uninstall it and do not delete its entry first**, even if the Marketplace tells you to: uninstalling deletes your entities. Make a backup and follow [Upgrading from 1.x to 2.0](https://github.com/Developer089/Growatt_Modbus_MID-MOD#upgrading-from-1x-to-20).

### What you get

- **100% local** — nothing leaves your network.
- **Sensors:** PV strings, grid import/export, load, battery power and SOC, daily and lifetime energy counters, BMS data and per-module data for up to six battery modules.
- **Controls:** grid charge, charge stop SOC (general and from grid), max charge power from grid, discharge stop SOC in grid-first operation, export limit mode and rate, battery charge/discharge power, mode of time period 1.
- **Guided setup** with a connection test: device name, host, port, unit ID and scan interval. Transport and address offset are in the options.
- **Services** `write_register`, `write_registers` and `write_u32` for anything the entities do not cover.
- A **YAML register map** you can replace with your own.

### Supported inverters

- Tested on the Growatt **MOD 20KTL3-XH** with an **APX** battery.
- Other MOD / MID TL3-XH models are the intended target but have not been tested.

### Quick start

1. Install, then **restart Home Assistant**.
2. **Settings ▸ Devices & Services ▸ Add Integration → "Growatt MOD/MID Modbus TCP"**.
3. Enter a device name, the IP address and port (`502`) of your Modbus TCP gateway, the Modbus unit ID (`1`) and the scan interval.

> Writable settings are stored in the inverter's EEPROM. Do not write them from an automation that runs in a tight loop.

### Support

This integration is free and open source. If it saves you time, you can [buy me a coffee](https://buymeacoffee.com/developer089) — entirely optional.

---

Full entity list, options, services and troubleshooting: [README](https://github.com/Developer089/Growatt_Modbus_MID-MOD). The README is also available in Czech: [README.cs.md](https://github.com/Developer089/Growatt_Modbus_MID-MOD/blob/main/README.cs.md) (česká verze).
