# Device catalog — bundled register maps & provenance

> **Generated** by `tools/gen_device_catalog.py` from `multibus/device_templates/*.json`. Do not edit by hand — re-run the generator after changing a template.

Every built-in device map, with its Modbus transport (function code + byte/word order), the exact register table, and the **source it was verified against**. We do not fabricate maps — each entry cites its provenance. **Confidence varies by entry:** some are *vendor-verified* (confirmed against the manufacturer manual or a field-tested driver — e.g. ABB B23 vs the ABB manual, Schneider iEM3000 vs volkszaehler/mbmd, Carlo Gavazzi EM24 vs Victron), while others are *community-sourced* and their description says to verify against your specific unit's manual before billing-grade use (e.g. the Eastron SDM entries). Read each entry's Source line. `scale` is a divisor — engineering value = raw / scale.

**85 device maps.**

| Map | Vendor | Model | Registers | Transport |
|---|---|---|---|---|
| [Janitza UMG 512-PRO](#janitza-umg-512-pro) | Janitza electronics GmbH | UMG 512-PRO | 4126 | FC03 / big |
| [ABB B21 (single-phase)](#abb-b21-single-phase) | ABB | B21 (System pro M compact) | 10 | FC03 / big |
| [ABB B23 (3-phase)](#abb-b23-3-phase) | ABB | B23 (System pro M compact) | 32 | FC03 / big |
| [ABB Terra AC wallbox](#abb-terra-ac-wallbox) | ABB | Terra AC (firmware 1.8 and newer, models with Modbus) | 17 | FC03 / big |
| [Alfen Eve charging station (one socket)](#alfen-eve-charging-station-one-socket) | Alfen | Eve Single, Eve Double and other NG9xx platform stations | 27 | FC03 / big |
| [Alfen Eve charging station (station data)](#alfen-eve-charging-station-station-data) | Alfen | Eve Single, Eve Double and other NG9xx platform stations | 8 | FC03 / big |
| [BLE sensor (Theengs / BTHome → MQTT)](#ble-sensor-theengs--bthome--mqtt) | Theengs | BLE advertisement sensor | 5 | MQTT |
| [Carlo Gavazzi EM24 (AV5/AV53, 3-phase)](#carlo-gavazzi-em24-av5av53-3-phase) | Carlo Gavazzi | EM24-DIN AV5(3) | 17 | FC03 / little |
| [Carlo Gavazzi EM340 / EM330 (3-phase)](#carlo-gavazzi-em340--em330-3-phase) | Carlo Gavazzi | EM340, EM330, ET340, ET330 with RS485 (S1) | 35 | FC03 / little |
| [Carlo Gavazzi EM540 / EM530 (3-phase)](#carlo-gavazzi-em540--em530-3-phase) | Carlo Gavazzi | EM540, EM530 with RS485 (S1) | 35 | FC03 / little |
| [Carlo Gavazzi ET112 / EM112 / EM111 (1-phase)](#carlo-gavazzi-et112--em112--em111-1-phase) | Carlo Gavazzi | ET112, EM112, EM111, EM110 with RS485 (S1) | 11 | FC03 / little |
| [Chint DDSU666 (1-phase, stand-alone)](#chint-ddsu666-1-phase-stand-alone) | Chint | DDSU666 with RS485 | 8 | FC03 / big |
| [Chint DTSU666 (3-phase, stand-alone)](#chint-dtsu666-3-phase-stand-alone) | Chint | DTSU666 with RS485 (also DSSU666, 3-wire) | 30 | FC03 / big |
| [Daikin Altherma 3 through HomeHub (EKRHH)](#daikin-altherma-3-through-homehub-ekrhh) | Daikin | EKRHH HomeHub with an Altherma 3 air-to-water heat pump | 37 | FC03+FC04 / big |
| [Delta VFD-EL frequency drive](#delta-vfd-el-frequency-drive) | Delta Electronics | VFD-EL (e.g. VFD022EL43A) | 16 | FC03 / big |
| [Deye single-phase hybrid inverter](#deye-single-phase-hybrid-inverter) | Deye | SUN-xK-SG0xLP1 (e.g. SUN-8K-SG05LP1-EU) | 128 | FC03 / little |
| [Eastron SDM120 (single-phase)](#eastron-sdm120-single-phase) | Eastron | SDM120 Modbus | 35 | FC03+FC04 / big |
| [Eastron SDM230-Modbus (1-phase)](#eastron-sdm230-modbus-1-phase) | Eastron | SDM230-Modbus / SDM230-Modbus MID | 13 | FC04 / big |
| [Eastron SDM630 (3-phase)](#eastron-sdm630-3-phase) | Eastron | SDM630 Modbus V2 | 29 | FC04 / big |
| [Eastron SDM72D-M V2 (3-phase)](#eastron-sdm72d-m-v2-3-phase) | Eastron | SDM72D-M V2 (SDM72D-M-2, SDM72DM-V2) | 32 | FC04 / big |
| [FoxESS H1 hybrid inverter (first generation, LAN port)](#foxess-h1-hybrid-inverter-first-generation-lan-port) | FoxESS | H1-x.0-E, AC1 (first generation, read through the LAN port) | 22 | FC03 / big |
| [FoxESS H3 hybrid inverter (first generation)](#foxess-h3-hybrid-inverter-first-generation) | FoxESS | H3-x.0-E, AC3, AIO-H3 (and rebadged versions, for example Kuara H3) | 48 | FC03 / big |
| [FoxESS H3 Smart / H3 Pro hybrid inverter](#foxess-h3-smart--h3-pro-hybrid-inverter) | FoxESS | H3 Smart, H3 Pro (and rebadged versions, for example A-Tronix AX Plus) | 72 | FC03 / big |
| [Fronius Smart Meter 65A-3 (RTU)](#fronius-smart-meter-65a-3-rtu) | Fronius | Smart Meter 65A-3 | 30 | FC03 / little |
| [Fronius inverter (Solar API / HTTP-JSON)](#fronius-inverter-solar-api--http-json) | — | — | 7 | HTTP/JSON |
| [Fronius inverter, per-phase AC (Solar API / HTTP-JSON)](#fronius-inverter-per-phase-ac-solar-api--http-json) | — | — | 6 | HTTP/JSON |
| [Fronius Smart Meter (Solar API / HTTP-JSON)](#fronius-smart-meter-solar-api--http-json) | — | — | 31 | HTTP/JSON |
| [Fronius installation (Solar API site totals)](#fronius-installation-solar-api-site-totals) | — | — | 9 | HTTP/JSON |
| [Fronius SunSpec inverter (int+SF, via datalogger)](#fronius-sunspec-inverter-intsf-via-datalogger) | Fronius | Symo / Primo / Eco (SunSpec 103) | 69 | FC03 / big |
| [Fronius SunSpec meter (int+SF, via datalogger)](#fronius-sunspec-meter-intsf-via-datalogger) | Fronius | Smart Meter 63A/50kA (SunSpec 203) | 48 | FC03 / big |
| [Generator transfer (ESP32)](#generator-transfer-esp32) | multibus.dev | KC868-A6 | 15 | MQTT |
| [go-e Charger (Modbus TCP)](#go-e-charger-modbus-tcp) | go-e | go-e Charger Gemini / HOMEfix / HOME+ (Modbus TCP API v2) | 16 | FC03+FC04 / big |
| [GoodWe ET / EH / BT / BH hybrid inverter](#goodwe-et--eh--bt--bh-hybrid-inverter) | GoodWe | ET, EH, BT, BH series (high voltage battery) | 66 | FC03 / big |
| [Growatt SPA AC-coupled storage](#growatt-spa-ac-coupled-storage) | Growatt | SPA 3000-6000TL BL (single phase) | 36 | FC03+FC04 / big |
| [Growatt SPH hybrid inverter](#growatt-sph-hybrid-inverter) | Growatt | SPH 3000-6000TL and SPH 7000-10000TL-HU (single phase) | 57 | FC03+FC04 / big |
| [Growatt SPH TL3 three-phase hybrid inverter](#growatt-sph-tl3-three-phase-hybrid-inverter) | Growatt | SPH 4000-10000TL3 BH and BH-UP (three phase) | 67 | FC03+FC04 / big |
| [Growatt TL3-X three-phase string inverter](#growatt-tl3-x-three-phase-string-inverter) | Growatt | MOD TL3-X, MID TL3-X, MAC and MAX TL3-X | 62 | FC03+FC04 / big |
| [Growatt TL-X and TL-XH inverter](#growatt-tl-x-and-tl-xh-inverter) | Growatt | MIN TL-X, MIN TL-XH, MOD TL3-XH and MID TL3-XH | 62 | FC03+FC04 / big |
| [Huawei DTSU666-H meter (via SUN2000)](#huawei-dtsu666-h-meter-via-sun2000) | Huawei | DTSU666-H / DDSU666-H power meter behind a SUN2000 | 21 | FC03 / big |
| [Huawei LUNA2000 battery (via SUN2000)](#huawei-luna2000-battery-via-sun2000) | Huawei | LUNA2000 behind a SUN2000 hybrid inverter | 23 | FC03 / big |
| [Huawei SUN2000 inverter](#huawei-sun2000-inverter) | Huawei | SUN2000 (KTL-L1 / KTL-M0/M1/M2 and similar) | 56 | FC03 / big |
| [KEBA KeContact P30 wallbox](#keba-kecontact-p30-wallbox) | KEBA | KeContact P30 c-series and x-series | 17 | FC03 / big |
| [KEBA KeContact P40 wallbox](#keba-kecontact-p40-wallbox) | KEBA | KeContact P40 and P40 Pro | 17 | FC03 / big |
| [Kostal Plenticore inverter](#kostal-plenticore-inverter) | Kostal | PLENTICORE plus, PLENTICORE G2/G3, PLENTICORE BI, PIKO IQ | 74 | FC03 / little |
| [Generic MQTT (JSON)](#generic-mqtt-json) | Generic | MQTT JSON source | 3 | MQTT |
| [NIBE S-series ground source heat pump](#nibe-s-series-ground-source-heat-pump) | NIBE | S1155, S1255, S1156, S1256 (ground source) | 42 | FC03+FC04 / little |
| [NIBE S-series air/water heat pump with indoor module](#nibe-s-series-airwater-heat-pump-with-indoor-module) | NIBE | VVM S320, VVM S325, S320, S325, S330, S332 with an outdoor unit F2040, F2120, S2125 | 40 | FC03+FC04 / little |
| [Orno OR-WE-516 / OR-WE-517 (3-phase)](#orno-or-we-516--or-we-517-3-phase) | Orno | OR-WE-516, OR-WE-517 | 35 | FC03 / big |
| [Panasonic Aquarea with HeishaMon (MQTT)](#panasonic-aquarea-with-heishamon-mqtt) | Panasonic | Aquarea H, J, K and L series air-to-water heat pumps with a HeishaMon board | 51 | MQTT |
| [Phoenix Contact EMpro EEM-MA370 / MA371 (3-phase)](#phoenix-contact-empro-eem-ma370--ma371-3-phase) | Phoenix Contact | EEM-MA370, EEM-MA371, EEM-MB370 | 13 | FC03 / little |
| [Pylontech CAN (BMS → inverter link, listen-only)](#pylontech-can-bms--inverter-link-listen-only) | Pylontech (protocol) | Pylontech-compatible BMS CAN | 30 | CAN (listen-only) |
| [Samsung MIM-B19N Modbus interface (DVM / EHS)](#samsung-mim-b19n-modbus-interface-dvm--ehs) | Samsung | MIM-B19N / MIM-B19NT | 60 | FC03 / big |
| [Schneider iEM3000 (3-phase)](#schneider-iem3000-3-phase) | Schneider Electric | iEM3150 / iEM3155 / iEM3255 / iEM3455 / iEM3555 | 76 | FC03 / big |
| [Schneider PowerLogic PM5000 (3-phase)](#schneider-powerlogic-pm5000-3-phase) | Schneider Electric | PM5110, PM5111, PM5310, PM5320, PM5330, PM5331, PM5340, PM5341, PM5560, PM5561, PM5563, PM5570, PM5580, PM5650, PM5660, PM5661, PM5760, PM5761 | 32 | FC03 / big |
| [Seplos BMS V3 bank (via seplos-bms-mqtt)](#seplos-bms-v3-bank-via-seplos-bms-mqtt) | Seplos | BMS V3 bank | 28 | MQTT |
| [Seplos BMS V3 (via seplos-bms-mqtt)](#seplos-bms-v3-via-seplos-bms-mqtt) | Seplos | BMS V3 | 58 | MQTT |
| [Seplos BMS V2 pack (ASCII protocol, read-only)](#seplos-bms-v2-pack-ascii-protocol-read-only) | Seplos | BMS V2 | 107 | Seplos V2 ASCII (virtual map) |
| [Seplos BMS V2 pack (inter-pack tap, listen-only)](#seplos-bms-v2-pack-inter-pack-tap-listen-only) | Seplos | BMS V2 | 22 | Seplos V2 ASCII (virtual map) |
| [Seplos BMS V3 pack (RTU tap, listen-only)](#seplos-bms-v3-pack-rtu-tap-listen-only) | Seplos | BMS V3 | 84 | RTU tap FC01+FC04 / big |
| [Shelly Pro EM / EM Gen3 single-phase meters (HTTP)](#shelly-pro-em--em-gen3-single-phase-meters-http) | Shelly | Pro EM-50, EM Gen3, Pro 3EM in the monophase profile | 25 | HTTP/JSON |
| [Shelly PM Mini single-phase meter (HTTP)](#shelly-pm-mini-single-phase-meter-http) | Shelly | Plus PM Mini, PM Mini Gen3 and other devices with a PM1 component | 7 | HTTP/JSON |
| [Shelly Plus / Pro relay or plug with metering (HTTP)](#shelly-plus--pro-relay-or-plug-with-metering-http) | Shelly | Plus 1PM, Plus 2PM, Pro 1PM, Pro 2PM, Pro 4PM, Plus Plug S, Plug S Gen3 and later relays | 9 | HTTP/JSON |
| [Shelly Pro 3EM three-phase meter (HTTP)](#shelly-pro-3em-three-phase-meter-http) | Shelly | Pro 3EM, Pro 3EM-400, 3EM-63 Gen3 in the triphase profile | 30 | HTTP/JSON |
| [Siemens SENTRON PAC2200 / PAC3200 (3-phase)](#siemens-sentron-pac2200--pac3200-3-phase) | Siemens | SENTRON PAC2200, PAC3200 | 36 | FC03 / big |
| [SMA Sunny Tripower Smart Energy (hybrid)](#sma-sunny-tripower-smart-energy-hybrid) | SMA | STP5.0-3SE-40 to STP10.0-3SE-40 | 49 | FC03 / big |
| [SMA inverter (SMA Modbus profile)](#sma-inverter-sma-modbus-profile) | SMA | Sunny Boy and Sunny Tripower PV inverters | 42 | FC03 / big |
| [SMA Sunny Boy Storage](#sma-sunny-boy-storage) | SMA | SBS3.7-10, SBS5.0-10, SBS6.0-10 | 43 | FC03 / big |
| [Socomec COUNTIS E33 / E34 / E43 / E44 (3-phase)](#socomec-countis-e33--e34--e43--e44-3-phase) | Socomec | COUNTIS E33, E34, E43, E44 with RS485 Modbus | 29 | FC03 / big |
| [Socomec DIRIS A-10 (3-phase)](#socomec-diris-a-10-3-phase) | Socomec | DIRIS A-10 with RS485 Modbus (48250401) | 30 | FC03 / big |
| [SolarEdge battery 1 (via the inverter)](#solaredge-battery-1-via-the-inverter) | SolarEdge | First DC-coupled battery behind a SolarEdge StorEdge / Home Hub inverter | 18 | FC03 / little |
| [SolarEdge meter 1 (via the inverter)](#solaredge-meter-1-via-the-inverter) | SolarEdge | First Modbus meter behind a SolarEdge inverter | 42 | FC03 / big |
| [SolarEdge inverter (SunSpec)](#solaredge-inverter-sunspec) | SolarEdge | Single and three phase inverters with SetApp or display (SunSpec map) | 39 | FC03 / big |
| [Solis hybrid inverter (S5, S6)](#solis-hybrid-inverter-s5-s6) | Solis (Ginlong) | Solis S5 and S6 hybrid inverters, single and three phase (RHI, S5-EH, S6-EH) | 71 | FC04 / big |
| [Solis string inverter](#solis-string-inverter) | Solis (Ginlong) | Solis single-phase 0.7-10K and three-phase 3-136K grid-connected inverters | 52 | FC04 / big |
| [Stiebel Eltron / Tecalor heat pump with WPM (ISG)](#stiebel-eltron--tecalor-heat-pump-with-wpm-isg) | Stiebel Eltron | WPMsystem, WPM 3 and WPM 3i controllers behind an ISG web or ISG plus | 59 | FC03+FC04 / big |
| [Stiebel Eltron LWZ / Tecalor THZ ventilation heat pump (ISG)](#stiebel-eltron-lwz--tecalor-thz-ventilation-heat-pump-isg) | Stiebel Eltron | LWZ and LWA integral ventilation units, Tecalor THZ, behind an ISG web or ISG plus | 52 | FC03+FC04 / big |
| [Sungrow SG string inverter](#sungrow-sg-string-inverter) | Sungrow | SG-RS, SG-RT, SG-CX, SG-KTL-M and similar string inverters | 61 | FC04 / little |
| [Sungrow SH hybrid inverter](#sungrow-sh-hybrid-inverter) | Sungrow | SH-RS, SH-RT and SH-T residential hybrids, MG-RL | 75 | FC04 / little |
| [SunSpec inverter (generic, int + scale factor)](#sunspec-inverter-generic-int--scale-factor) | SunSpec | Any inverter with SunSpec model 101, 102 or 103 at 40000 | 47 | FC03 / big |
| [Tasmota device (relays, energy, Wi-Fi)](#tasmota-device-relays-energy-wi-fi) | Tasmota | any Tasmota device | 12 | MQTT |
| [Victron EV Charging Station](#victron-ev-charging-station) | Victron Energy | EV Charging Station and EV Charging Station NS (AC22, AC22E, AC22NS, 32A V2, 32A NS V2) | 17 | FC03 / big |
| [Victron GX (Venus OS) over MQTT](#victron-gx-venus-os-over-mqtt) | Victron Energy | GX device (Cerbo, Ekrano, Venus GX) | 38 | MQTT |
| [Waveshare Modbus relay, 8 channels](#waveshare-modbus-relay-8-channels) | Waveshare | Modbus RTU Relay 8-ch / Modbus POE ETH Relay | 10 | FC01+FC03 / big |
| [Waveshare Modbus relay, 8 channels + 8 inputs](#waveshare-modbus-relay-8-channels--8-inputs) | Waveshare | Modbus RTU Relay (D), 8-ch | 26 | FC01+FC02+FC03 / big |
| [Zigbee sensor (zigbee2mqtt)](#zigbee-sensor-zigbee2mqtt) | Zigbee2MQTT | climate / battery sensor | 6 | MQTT |

---

## Janitza UMG 512-PRO

**id** `janitza_umg512_pro` · **vendor** Janitza electronics GmbH · **model** UMG 512-PRO · **version** 1.1.0 · **registers** 4126

- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Modbus Address List

> Full Modbus register map of the Janitza UMG 512-PRO power quality analyzer, generated from the vendor Modbus address list. Curated defaults included for the common electrical measurements.

_Large built-in map (4126 registers) — not dumped here._ Categories: thd_harmonics_interharmonics (693), config_other (668), statistics_max (634), power_active (454), thd_harmonics_fft_voltage (441), statistics_mean (315), thd_harmonics_fft_current (252), statistics_min (174), energy_active (90), thd_harmonics_thd_voltage (77).

## ABB B21 (single-phase)

**id** `abb_b21` · **vendor** ABB · **model** B21 (System pro M compact) · **version** 1.0.1 · **registers** 10

- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** ABB B-series Modbus (2CDC512084D0101); cross-checked vs steefan85/ABB_B23_Energy_Meter and roastedelectrons/ABBEnergyMeter

> ABB B21 single-phase DIN-rail energy meter (B-series). Same Modbus map as the B23, populated on L1/total. Integer measurements in HOLDING registers (FC03), big-endian / high-word-first. Scales are divisors: V/10, A/100, W|var|VA/100, Hz/100, PF/1000; energy raw kWh*100 is served as canonical Wh (scale 0.1). Verified against the same authoritative B-series sources as the B23 template.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 20480 / 0x5000 | `energy_active_import` | Active energy import (total) | uint64 | 0.1 | Wh | slow |
| 20484 / 0x5004 | `energy_active_export` | Active energy export (total) | uint64 | 0.1 | Wh | slow |
| 20488 / 0x5008 | `energy_active_net` | Active energy net (total) | int64 | 0.1 | Wh | slow |
| 23296 / 0x5B00 | `voltage_l1_n` | Voltage L-N | uint32 | 10 | V | realtime |
| 23308 / 0x5B0C | `current_l1` | Current | uint32 | 100 | A | realtime |
| 23316 / 0x5B14 | `power_active_total` | Active power | int32 | 100 | W | realtime |
| 23324 / 0x5B1C | `power_reactive_total` | Reactive power | int32 | 100 | var | normal |
| 23332 / 0x5B24 | `power_apparent_total` | Apparent power | int32 | 100 | VA | normal |
| 23340 / 0x5B2C | `frequency` | Frequency | uint16 | 100 | Hz | realtime |
| 23354 / 0x5B3A | `power_factor_total` | Power factor | int16 | 1000 | — | normal |

## ABB B23 (3-phase)

**id** `abb_b23` · **vendor** ABB · **model** B23 (System pro M compact) · **version** 1.0.0 · **registers** 32

- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** ABB B23/B24 User Manual 2CMC485003M0201 ch.9 (docs/vendor/meters/abb-b23-b24-user-manual.pdf) — register-for-register confirmed; also cross-checked vs steefan85/ABB_B23_Energy_Meter and roastedelectrons/ABBEnergyMeter

> ABB B23 three-phase DIN-rail energy meter (B-series; B24 shares this map). Integer measurements in HOLDING registers (FC03), big-endian / high-word-first. 32-bit uint32/int32 for instantaneous values, 64-bit uint64/int64 for energy. Scales are divisors: V/10, A/100, W|var|VA/100, Hz/100, PF/1000; energy raw kWh|kvarh*100 is served as canonical Wh/varh (scale 0.1). Verified register-for-register against two independent open-source integrations (steefan85/ABB_B23_Energy_Meter register map + roastedelectrons/ABBEnergyMeter device CSV, which agree) and consistent with ABB manual 2CDC512084D0101.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 20480 / 0x5000 | `energy_active_import` | Active energy import (total) | uint64 | 0.1 | Wh | slow |
| 20484 / 0x5004 | `energy_active_export` | Active energy export (total) | uint64 | 0.1 | Wh | slow |
| 20488 / 0x5008 | `energy_active_net` | Active energy net (total) | int64 | 0.1 | Wh | slow |
| 20492 / 0x500C | `energy_reactive_import` | Reactive energy import (total) | uint64 | 0.1 | varh | slow |
| 20496 / 0x5010 | `energy_reactive_export` | Reactive energy export (total) | uint64 | 0.1 | varh | slow |
| 23296 / 0x5B00 | `voltage_l1_n` | Voltage L1-N | uint32 | 10 | V | realtime |
| 23298 / 0x5B02 | `voltage_l2_n` | Voltage L2-N | uint32 | 10 | V | realtime |
| 23300 / 0x5B04 | `voltage_l3_n` | Voltage L3-N | uint32 | 10 | V | realtime |
| 23302 / 0x5B06 | `voltage_l1_l2` | Voltage L1-L2 | uint32 | 10 | V | normal |
| 23304 / 0x5B08 | `voltage_l2_l3` | Voltage L3-L2 | uint32 | 10 | V | normal |
| 23306 / 0x5B0A | `voltage_l3_l1` | Voltage L1-L3 | uint32 | 10 | V | normal |
| 23308 / 0x5B0C | `current_l1` | Current L1 | uint32 | 100 | A | realtime |
| 23310 / 0x5B0E | `current_l2` | Current L2 | uint32 | 100 | A | realtime |
| 23312 / 0x5B10 | `current_l3` | Current L3 | uint32 | 100 | A | realtime |
| 23314 / 0x5B12 | `current_n` | Current Neutral | uint32 | 100 | A | normal |
| 23316 / 0x5B14 | `power_active_total` | Active power total | int32 | 100 | W | realtime |
| 23318 / 0x5B16 | `power_active_l1` | Active power L1 | int32 | 100 | W | realtime |
| 23320 / 0x5B18 | `power_active_l2` | Active power L2 | int32 | 100 | W | realtime |
| 23322 / 0x5B1A | `power_active_l3` | Active power L3 | int32 | 100 | W | realtime |
| 23324 / 0x5B1C | `power_reactive_total` | Reactive power total | int32 | 100 | var | normal |
| 23326 / 0x5B1E | `power_reactive_l1` | Reactive power L1 | int32 | 100 | var | normal |
| 23328 / 0x5B20 | `power_reactive_l2` | Reactive power L2 | int32 | 100 | var | normal |
| 23330 / 0x5B22 | `power_reactive_l3` | Reactive power L3 | int32 | 100 | var | normal |
| 23332 / 0x5B24 | `power_apparent_total` | Apparent power total | int32 | 100 | VA | normal |
| 23334 / 0x5B26 | `power_apparent_l1` | Apparent power L1 | int32 | 100 | VA | normal |
| 23336 / 0x5B28 | `power_apparent_l2` | Apparent power L2 | int32 | 100 | VA | normal |
| 23338 / 0x5B2A | `power_apparent_l3` | Apparent power L3 | int32 | 100 | VA | normal |
| 23340 / 0x5B2C | `frequency` | Frequency | uint16 | 100 | Hz | realtime |
| 23354 / 0x5B3A | `power_factor_total` | Power factor total | int16 | 1000 | — | normal |
| 23355 / 0x5B3B | `power_factor_l1` | Power factor L1 | int16 | 1000 | — | normal |
| 23356 / 0x5B3C | `power_factor_l2` | Power factor L2 | int16 | 1000 | — | normal |
| 23357 / 0x5B3D | `power_factor_l3` | Power factor L3 | int16 | 1000 | — | normal |

## ABB Terra AC wallbox

**id** `abb_terra_ac` · **vendor** ABB · **model** Terra AC (firmware 1.8 and newer, models with Modbus) · **version** 0.1.0 · **registers** 17

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** ABB Terra AC Charger Modbus Communication v1.11 (March 2025); error codes from the Terra AC user manual V004, section 6.2. Not checked on a charger.

> ABB Terra AC wallbox over Modbus TCP or RTU: charging state, error, socket, currents, voltages, power, session energy and the limits in force; charge at a current or pause in one command (charge_at, the one for rules). Switch Modbus on in the Terra Config app first. No command is enabled until you enable it on the device.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 16390 / 0x4006 | `installation_current_max` | Highest current allowed | uint32 | 1000 | A | fast |
| 16392 / 0x4008 | `error_code` | Error | uint32 | 1 | — | fast |
| 16394 / 0x400A | `socket_state` | Socket and cable | uint32 | 1 | — | fast |
| 16396 / 0x400C | `charging_state_word` | Charging state word | uint32 | 1 | — | fast |
| 16398 / 0x400E | `current_limit_actual` | Current limit in force | uint32 | 1000 | A | fast |
| 16400 / 0x4010 | `current_l1` | Current L1 | uint32 | 1000 | A | fast |
| 16402 / 0x4012 | `current_l2` | Current L2 | uint32 | 1000 | A | fast |
| 16404 / 0x4014 | `current_l3` | Current L3 | uint32 | 1000 | A | fast |
| 16406 / 0x4016 | `voltage_l1_n` | Voltage L1 | uint32 | 10 | V | fast |
| 16408 / 0x4018 | `voltage_l2_n` | Voltage L2 | uint32 | 10 | V | fast |
| 16410 / 0x401A | `voltage_l3_n` | Voltage L3 | uint32 | 10 | V | fast |
| 16412 / 0x401C | `ev_power` | Charging power | uint32 | 1 | W | fast |
| 16414 / 0x401E | `ev_energy_session` | Energy of this session | uint32 | 1 | Wh | fast |
| 16416 / 0x4020 | `comm_timeout` | Communication time-out | uint16 | 1 | s | limits |
| 16418 / 0x4022 | `ev_current_limit` | Current limit set over Modbus | uint32 | 1000 | A | limits |
| 16420 / 0x4024 | `fallback_current` | Current when communication is lost | uint16 | 1 | A | limits |
| 16640 / 0x4100 | `set_current_limit` | Set the current limit (write only) | uint32 | 1000 | A | limits |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `ev_status` | `ev_status` | `(charging_state_word // 256) % 128` | 6 states |
| `ev_connected` | `ev_connected` | `1 if 1 <= (charging_state_word // 256) % 128 <= 4 else 0` | — |

## Alfen Eve charging station (one socket)

**id** `alfen_eve` · **vendor** Alfen · **model** Eve Single, Eve Double and other NG9xx platform stations · **version** 0.1.0 · **registers** 27

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Alfen, Implementation of Modbus Slave TCP/IP for Alfen NG9xx platform, v2.3, 2020-10-30 (https://taphome.com/compatibility/devices/alfen-socket/manufacturer/modbus-register-mapping.pdf); cross-read with tabnul/alfen-eve-modbus-ha (https://github.com/tabnul/alfen-eve-modbus-ha) and evcc charger/alfen.go (https://github.com/evcc-io/evcc/blob/master/charger/alfen.go)

> One socket of an Alfen Eve charging station (NG9xx platform) over Modbus TCP: port 502, function 3, big-endian, the register numbers of the maker's document used as they are.

The unit id is the socket: 1 for the first, 2 for the second socket of an Eve Double (add a second device). The station's own data (unit 200) is in the template alfen_eve_station.

Modbus needs the Active Load Balancing licence and is switched on with the ACE Service Installer: Active balancing, data source Energy Management System, protocol TCP/IP. The station takes at most two Modbus masters at a time.

This template only reads. A station that expects an energy manager goes back to its safe current when nobody writes a setpoint within the validity time: that is how it works, not a fault of the reading.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 306 / 0x0132 | `voltage_l1_n` | Voltage L1-N | float | 1 | V | fast |
| 308 / 0x0134 | `voltage_l2_n` | Voltage L2-N | float | 1 | V | fast |
| 310 / 0x0136 | `voltage_l3_n` | Voltage L3-N | float | 1 | V | fast |
| 318 / 0x013E | `current_n` | Neutral current | float | 1 | A | fast |
| 320 / 0x0140 | `current_l1` | Current L1 | float | 1 | A | fast |
| 322 / 0x0142 | `current_l2` | Current L2 | float | 1 | A | fast |
| 324 / 0x0144 | `current_l3` | Current L3 | float | 1 | A | fast |
| 328 / 0x0148 | `power_factor_l1` | Power factor L1 | float | 1 | — | energy |
| 330 / 0x014A | `power_factor_l2` | Power factor L2 | float | 1 | — | energy |
| 332 / 0x014C | `power_factor_l3` | Power factor L3 | float | 1 | — | energy |
| 334 / 0x014E | `power_factor_total` | Power factor | float | 1 | — | energy |
| 336 / 0x0150 | `frequency` | Frequency | float | 1 | Hz | energy |
| 338 / 0x0152 | `power_active_l1` | Power L1 | float | 1 | W | fast |
| 340 / 0x0154 | `power_active_l2` | Power L2 | float | 1 | W | fast |
| 342 / 0x0156 | `power_active_l3` | Power L3 | float | 1 | W | fast |
| 344 / 0x0158 | `ev_power` | Charging power | float | 1 | W | fast |
| 352 / 0x0160 | `power_apparent_total` | Apparent power | float | 1 | VA | energy |
| 360 / 0x0168 | `power_reactive_total` | Reactive power | float | 1 | var | energy |
| 374 / 0x0176 | `ev_energy_total` | Total energy charged | double | 1 | Wh | energy |
| 1200 / 0x04B0 | `available` | Socket available | uint16 | 1 | — | fast |
| 1201 / 0x04B1 | `mode3_state` | Mode 3 state | string:5 | 1 | — | fast |
| 1206 / 0x04B6 | `ev_current_limit` | Current limit in force | float | 1 | A | fast |
| 1208 / 0x04B8 | `setpoint_valid_time` | Setpoint still valid for | uint32 | 1 | s | energy |
| 1210 / 0x04BA | `current_setpoint` | Current asked over Modbus | float | 1 | A | energy |
| 1212 / 0x04BC | `current_safe` | Safe current | float | 1 | A | energy |
| 1214 / 0x04BE | `setpoint_used` | Modbus setpoint in use | uint16 | 1 | — | energy |
| 1215 / 0x04BF | `charging_phases` | Phases used | uint16 | 1 | — | energy |

## Alfen Eve charging station (station data)

**id** `alfen_eve_station` · **vendor** Alfen · **model** Eve Single, Eve Double and other NG9xx platform stations · **version** 0.1.0 · **registers** 8

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Alfen, Implementation of Modbus Slave TCP/IP for Alfen NG9xx platform, v2.3, 2020-10-30 (https://taphome.com/compatibility/devices/alfen-socket/manufacturer/modbus-register-mapping.pdf); cross-read with tabnul/alfen-eve-modbus-ha (https://github.com/tabnul/alfen-eve-modbus-ha)

> The station part of an Alfen Eve (NG9xx platform) over Modbus TCP: board temperature, station current limit, OCPP link, firmware. Port 502, unit id 200, function 3, big-endian, the register numbers of the maker's document used as they are. The sockets, with power and energy, are units 1 and 2: template alfen_eve.

Modbus needs the Active Load Balancing licence and is switched on with the ACE Service Installer. The station takes at most two Modbus masters at a time.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 117 / 0x0075 | `manufacturer` | Manufacturer | string:5 | 1 | — | identity |
| 123 / 0x007B | `firmware_rev` | Firmware | string:17 | 1 | — | identity |
| 140 / 0x008C | `platform_type` | Platform | string:17 | 1 | — | identity |
| 157 / 0x009D | `serial` | Serial number | string:11 | 1 | — | identity |
| 1100 / 0x044C | `current_max_active` | Highest current of the station | float | 1 | A | energy |
| 1102 / 0x044E | `temperature` | Board temperature | float | 1 | °C | energy |
| 1104 / 0x0450 | `ocpp_connected` | OCPP back office | uint16 | 1 | — | energy |
| 1105 / 0x0451 | `socket_count` | Sockets | uint16 | 1 | — | identity |

## BLE sensor (Theengs / BTHome → MQTT)

**id** `ble_theengs_sensor` · **vendor** Theengs · **model** BLE advertisement sensor · **version** 1.0.0 · **registers** 5

- **Transport:** MQTT — values by `json_path` from the subscribed payload
- **Source / provenance:** https://decoder.theengs.io/devices/devices_by_brand.html

> A BLE sensor (Xiaomi LYWSD03MMC/ATC, RuuviTag, Govee, SwitchBot…) whose advertisements are decoded to MQTT JSON by Theengs Gateway or OpenMQTTGateway. Set the device connection topic to the gateway's per-device topic (e.g. home/TheengsGateway/BTtoMQTT/<MAC>). Field names follow the Theengs decoder properties (tempc/hum/batt/volt/rssi) — edit per your sensor model. BLE advertising is slow: keep generous per-row stale bounds when used in composites.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `tempc` | Temperature | float | 1 | °C | normal |
| 2 / 0x0002 | `hum` | Humidity | float | 1 | % | normal |
| 3 / 0x0003 | `batt` | Battery | float | 1 | % | normal |
| 4 / 0x0004 | `volt` | Battery voltage | float | 1 | V | normal |
| 5 / 0x0005 | `rssi` | RSSI | float | 1 | dBm | normal |

## Carlo Gavazzi EM24 (AV5/AV53, 3-phase)

**id** `carlo_gavazzi_em24` · **vendor** Carlo Gavazzi · **model** EM24-DIN AV5(3) · **version** 1.0.0 · **registers** 17

- **Transport:** FC03 (read holding registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** Victron dbus-modbus-client carlo_gavazzi.py (EM24_Meter) + Carlo Gavazzi EM24-DIN communication protocol

> Carlo Gavazzi EM24-DIN 3-phase energy meter (the legacy Victron grid meter). 32-bit measurements are signed INT32 in HOLDING registers (FC03), LOW-WORD-FIRST (little-endian, Reg_s32l). Scales are divisors: V/10, A/1000, W/10, Hz/10; energy raw kWh*10 is served as canonical Wh (scale 0.01). Register map is authoritative from Victron dbus-modbus-client/carlo_gavazzi.py (model detected via reg 0x000b == 1651) and matches this repo's production-proven em24_av53 emulation. CG meters answer both FC03 and FC04 for measurements; FC03 is canonical.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `voltage_l1_n` | Voltage L1-N | int32 | 10 | V | realtime |
| 2 / 0x0002 | `voltage_l2_n` | Voltage L2-N | int32 | 10 | V | realtime |
| 4 / 0x0004 | `voltage_l3_n` | Voltage L3-N | int32 | 10 | V | realtime |
| 11 / 0x000B | `model_id` | Meter model id | uint16 | 1 | — | slow |
| 12 / 0x000C | `current_l1` | Current L1 | int32 | 1000 | A | realtime |
| 14 / 0x000E | `current_l2` | Current L2 | int32 | 1000 | A | realtime |
| 16 / 0x0010 | `current_l3` | Current L3 | int32 | 1000 | A | realtime |
| 18 / 0x0012 | `power_active_l1` | Active power L1 | int32 | 10 | W | realtime |
| 20 / 0x0014 | `power_active_l2` | Active power L2 | int32 | 10 | W | realtime |
| 22 / 0x0016 | `power_active_l3` | Active power L3 | int32 | 10 | W | realtime |
| 40 / 0x0028 | `power_active_total` | Total active power | int32 | 10 | W | realtime |
| 51 / 0x0033 | `frequency` | Frequency | uint16 | 10 | Hz | realtime |
| 52 / 0x0034 | `energy_active_import` | Import active energy (total) | int32 | 0.01 | Wh | slow |
| 64 / 0x0040 | `energy_active_import_l1` | Import active energy L1 | int32 | 0.01 | Wh | slow |
| 66 / 0x0042 | `energy_active_import_l2` | Import active energy L2 | int32 | 0.01 | Wh | slow |
| 68 / 0x0044 | `energy_active_import_l3` | Import active energy L3 | int32 | 0.01 | Wh | slow |
| 78 / 0x004E | `energy_active_export` | Export active energy (total) | int32 | 0.01 | Wh | slow |

## Carlo Gavazzi EM340 / EM330 (3-phase)

**id** `carlo_gavazzi_em340` · **vendor** Carlo Gavazzi · **model** EM340, EM330, ET340, ET330 with RS485 (S1) · **version** 0.1.0 · **registers** 35

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** Carlo Gavazzi, EM300 and ET300 Series Communication Protocol, version 2 revision 17 (https://www.gavazziautomation.com/fileadmin/images/PIM/OTHERSTUFF/COMPRO/EM330_EM340_ET330_ET340_CP.pdf); cross-read against volkszaehler/mbmd carlogavazzi-ex3x0.go (https://github.com/volkszaehler/mbmd/blob/master/meters/rs485/carlogavazzi-ex3x0.go), victronenergy/dbus-cgwacs (https://github.com/victronenergy/dbus-cgwacs), OpenEMS MeterCarloGavazziEm300Impl for apparent and reactive power, and https://episensor.com/devices/carlo-gavazzi-em330-em340 for line and average voltages and reactive energy.

> Carlo Gavazzi three-phase energy meters with Modbus RTU (the S1 versions): EM340 and ET340, direct connection up to 65 A; EM330 and ET330, with current transformers. HOLDING registers (FC03; FC04 gives the same), 32-bit integers with the LOW word first, 16-bit for power factor and frequency. The maker numbers the registers 3xxxxx from 1: address = register - 300001 (register 300041, total active power, is address 0x0028). Energy is kept in 0.1 kWh and given in Wh. At most 20 registers in one read: the protocol document gives 50 in its text and 20 in its frame table, so the smaller one is used. Connection: RS485, factory settings address 1, 9600 baud, no parity, 1 stop bit. On the EM330 the transformer ratios are set in the meter, which then gives primary values. The EM24 and EM540 have their own templates. Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `voltage_l1_n` | Voltage L1-N | int32 | 10 | V | fast |
| 2 / 0x0002 | `voltage_l2_n` | Voltage L2-N | int32 | 10 | V | fast |
| 4 / 0x0004 | `voltage_l3_n` | Voltage L3-N | int32 | 10 | V | fast |
| 6 / 0x0006 | `voltage_l1_l2` | Voltage L1-L2 | int32 | 10 | V | normal |
| 8 / 0x0008 | `voltage_l2_l3` | Voltage L2-L3 | int32 | 10 | V | normal |
| 10 / 0x000A | `voltage_l3_l1` | Voltage L3-L1 | int32 | 10 | V | normal |
| 12 / 0x000C | `current_l1` | Current L1 | int32 | 1000 | A | fast |
| 14 / 0x000E | `current_l2` | Current L2 | int32 | 1000 | A | fast |
| 16 / 0x0010 | `current_l3` | Current L3 | int32 | 1000 | A | fast |
| 18 / 0x0012 | `power_active_l1` | Active power L1 | int32 | 10 | W | fast |
| 20 / 0x0014 | `power_active_l2` | Active power L2 | int32 | 10 | W | fast |
| 22 / 0x0016 | `power_active_l3` | Active power L3 | int32 | 10 | W | fast |
| 24 / 0x0018 | `power_apparent_l1` | Apparent power L1 | int32 | 10 | VA | normal |
| 26 / 0x001A | `power_apparent_l2` | Apparent power L2 | int32 | 10 | VA | normal |
| 28 / 0x001C | `power_apparent_l3` | Apparent power L3 | int32 | 10 | VA | normal |
| 30 / 0x001E | `power_reactive_l1` | Reactive power L1 | int32 | 10 | var | normal |
| 32 / 0x0020 | `power_reactive_l2` | Reactive power L2 | int32 | 10 | var | normal |
| 34 / 0x0022 | `power_reactive_l3` | Reactive power L3 | int32 | 10 | var | normal |
| 36 / 0x0024 | `voltage_ln_avg` | Voltage L-N average | int32 | 10 | V | normal |
| 38 / 0x0026 | `voltage_ll_avg` | Voltage L-L average | int32 | 10 | V | normal |
| 40 / 0x0028 | `power_active_total` | Active power total | int32 | 10 | W | fast |
| 42 / 0x002A | `power_apparent_total` | Apparent power total | int32 | 10 | VA | normal |
| 44 / 0x002C | `power_reactive_total` | Reactive power total | int32 | 10 | var | normal |
| 46 / 0x002E | `power_factor_l1` | Power factor L1 | int16 | 1000 | — | normal |
| 47 / 0x002F | `power_factor_l2` | Power factor L2 | int16 | 1000 | — | normal |
| 48 / 0x0030 | `power_factor_l3` | Power factor L3 | int16 | 1000 | — | normal |
| 49 / 0x0031 | `power_factor_total` | Power factor total | int16 | 1000 | — | normal |
| 51 / 0x0033 | `frequency` | Frequency | int16 | 10 | Hz | fast |
| 52 / 0x0034 | `energy_active_import` | Active energy import | int32 | 0.01 | Wh | energy |
| 54 / 0x0036 | `energy_reactive_import` | Reactive energy import | int32 | 0.01 | varh | energy |
| 64 / 0x0040 | `energy_active_import_l1` | Active energy import L1 | int32 | 0.01 | Wh | energy |
| 66 / 0x0042 | `energy_active_import_l2` | Active energy import L2 | int32 | 0.01 | Wh | energy |
| 68 / 0x0044 | `energy_active_import_l3` | Active energy import L3 | int32 | 0.01 | Wh | energy |
| 78 / 0x004E | `energy_active_export` | Active energy export | int32 | 0.01 | Wh | energy |
| 80 / 0x0050 | `energy_reactive_export` | Reactive energy export | int32 | 0.01 | varh | energy |

## Carlo Gavazzi EM540 / EM530 (3-phase)

**id** `carlo_gavazzi_em540` · **vendor** Carlo Gavazzi · **model** EM540, EM530 with RS485 (S1) · **version** 0.1.0 · **registers** 35

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** Carlo Gavazzi, EM530 and EM540 Modbus communication protocol, V1.11, August 2025 (https://www.gavazziautomation.com/fileadmin/images/PIM/OTHERSTUFF/COMPRO/EM500_CPP.pdf); cross-read against victronenergy/dbus-cgwacs Em540Commands (https://github.com/victronenergy/dbus-cgwacs) and volkszaehler/mbmd carlogavazzi-ex3x0.go (https://github.com/volkszaehler/mbmd/blob/master/meters/rs485/carlogavazzi-ex3x0.go). The rows neither of them reads say so.

> Carlo Gavazzi EM540 (direct connection up to 65 A) and EM530 (with current transformers) three-phase energy meters with Modbus RTU. HOLDING registers (FC03; FC04 gives the same), 32-bit integers with the LOW word first, 16-bit for power factor and frequency. The maker numbers the registers 3xxxxx from 1: address = register - 300001 (register 300041, total active power, is address 0x0028). Energy is kept in 0.1 kWh and given in Wh. Addresses that are not in the maker's table are refused, so keep to the rows given here. The rows are at the same addresses as on the EM340, but the protocol, the identification and the read limit are those of the EM500 series. At most 20 registers in one read: the protocol document gives 125 in its text and 20 in its frame table, so the smaller one is used. Connection: RS485, factory settings address 1, 9600 baud, no parity, 1 stop bit. On the EM530 the transformer ratios are set in the meter. Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `voltage_l1_n` | Voltage L1-N | int32 | 10 | V | fast |
| 2 / 0x0002 | `voltage_l2_n` | Voltage L2-N | int32 | 10 | V | fast |
| 4 / 0x0004 | `voltage_l3_n` | Voltage L3-N | int32 | 10 | V | fast |
| 6 / 0x0006 | `voltage_l1_l2` | Voltage L1-L2 | int32 | 10 | V | normal |
| 8 / 0x0008 | `voltage_l2_l3` | Voltage L2-L3 | int32 | 10 | V | normal |
| 10 / 0x000A | `voltage_l3_l1` | Voltage L3-L1 | int32 | 10 | V | normal |
| 12 / 0x000C | `current_l1` | Current L1 | int32 | 1000 | A | fast |
| 14 / 0x000E | `current_l2` | Current L2 | int32 | 1000 | A | fast |
| 16 / 0x0010 | `current_l3` | Current L3 | int32 | 1000 | A | fast |
| 18 / 0x0012 | `power_active_l1` | Active power L1 | int32 | 10 | W | fast |
| 20 / 0x0014 | `power_active_l2` | Active power L2 | int32 | 10 | W | fast |
| 22 / 0x0016 | `power_active_l3` | Active power L3 | int32 | 10 | W | fast |
| 24 / 0x0018 | `power_apparent_l1` | Apparent power L1 | int32 | 10 | VA | normal |
| 26 / 0x001A | `power_apparent_l2` | Apparent power L2 | int32 | 10 | VA | normal |
| 28 / 0x001C | `power_apparent_l3` | Apparent power L3 | int32 | 10 | VA | normal |
| 30 / 0x001E | `power_reactive_l1` | Reactive power L1 | int32 | 10 | var | normal |
| 32 / 0x0020 | `power_reactive_l2` | Reactive power L2 | int32 | 10 | var | normal |
| 34 / 0x0022 | `power_reactive_l3` | Reactive power L3 | int32 | 10 | var | normal |
| 36 / 0x0024 | `voltage_ln_avg` | Voltage L-N average | int32 | 10 | V | normal |
| 38 / 0x0026 | `voltage_ll_avg` | Voltage L-L average | int32 | 10 | V | normal |
| 40 / 0x0028 | `power_active_total` | Active power total | int32 | 10 | W | fast |
| 42 / 0x002A | `power_apparent_total` | Apparent power total | int32 | 10 | VA | normal |
| 44 / 0x002C | `power_reactive_total` | Reactive power total | int32 | 10 | var | normal |
| 46 / 0x002E | `power_factor_l1` | Power factor L1 | int16 | 1000 | — | normal |
| 47 / 0x002F | `power_factor_l2` | Power factor L2 | int16 | 1000 | — | normal |
| 48 / 0x0030 | `power_factor_l3` | Power factor L3 | int16 | 1000 | — | normal |
| 49 / 0x0031 | `power_factor_total` | Power factor total | int16 | 1000 | — | normal |
| 51 / 0x0033 | `frequency` | Frequency | int16 | 10 | Hz | fast |
| 52 / 0x0034 | `energy_active_import` | Active energy import | int32 | 0.01 | Wh | energy |
| 54 / 0x0036 | `energy_reactive_import` | Reactive energy import | int32 | 0.01 | varh | energy |
| 64 / 0x0040 | `energy_active_import_l1` | Active energy import L1 | int32 | 0.01 | Wh | energy |
| 66 / 0x0042 | `energy_active_import_l2` | Active energy import L2 | int32 | 0.01 | Wh | energy |
| 68 / 0x0044 | `energy_active_import_l3` | Active energy import L3 | int32 | 0.01 | Wh | energy |
| 78 / 0x004E | `energy_active_export` | Active energy export | int32 | 0.01 | Wh | energy |
| 80 / 0x0050 | `energy_reactive_export` | Reactive energy export | int32 | 0.01 | varh | energy |

## Carlo Gavazzi ET112 / EM112 / EM111 (1-phase)

**id** `carlo_gavazzi_et112` · **vendor** Carlo Gavazzi · **model** ET112, EM112, EM111, EM110 with RS485 (S1) · **version** 0.1.0 · **registers** 11

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** Carlo Gavazzi, EM100 and ET100 Series Communication Protocol, version 4.0, June 2025 (https://www.gavazziautomation.com/fileadmin/images/PIM/OTHERSTUFF/COMPRO/EM100_ET100_Series_CPP.pdf); cross-read against victronenergy/dbus-cgwacs Em112Commands (https://github.com/victronenergy/dbus-cgwacs), OpenEMS MeterCarloGavazziEm100 and, for power factor and reactive energy, https://episensor.com/devices/carlo-gavazzi-et112.

> Carlo Gavazzi single-phase energy meters with Modbus RTU (the S1 versions): ET112 and EM112 up to 100 A, EM111 and EM110. HOLDING registers (FC03; FC04 gives the same), 32-bit integers with the LOW word first, 16-bit for power factor and frequency. The maker numbers the registers 3xxxxx from 1: address = register - 300001 (register 300005, active power, is address 0x0004). Energy is kept in 0.1 kWh and given in Wh. At most 50 registers in one read, the limit of the EM111 (the EM112 and ET112 take more). Connection: RS485, factory settings address 1, 9600 baud, no parity, 1 stop bit. The ET112 has no display: compare with another meter or a clamp. Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `voltage_l1_n` | Voltage L1-N | int32 | 10 | V | fast |
| 2 / 0x0002 | `current_l1` | Current L1 | int32 | 1000 | A | fast |
| 4 / 0x0004 | `power_active_total` | Active power total | int32 | 10 | W | fast |
| 6 / 0x0006 | `power_apparent_total` | Apparent power total | int32 | 10 | VA | normal |
| 8 / 0x0008 | `power_reactive_total` | Reactive power total | int32 | 10 | var | normal |
| 14 / 0x000E | `power_factor_total` | Power factor total | int16 | 1000 | — | normal |
| 15 / 0x000F | `frequency` | Frequency | int16 | 10 | Hz | fast |
| 16 / 0x0010 | `energy_active_import` | Active energy import | int32 | 0.01 | Wh | energy |
| 18 / 0x0012 | `energy_reactive_import` | Reactive energy import | int32 | 0.01 | varh | energy |
| 32 / 0x0020 | `energy_active_export` | Active energy export | int32 | 0.01 | Wh | energy |
| 34 / 0x0022 | `energy_reactive_export` | Reactive energy export | int32 | 0.01 | varh | energy |

## Chint DDSU666 (1-phase, stand-alone)

**id** `chint_ddsu666` · **vendor** Chint · **model** DDSU666 with RS485 · **version** 0.1.0 · **registers** 8

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Chint, DDSU666 User Manual ZTY0.464.1413, March 2021 (https://chint.it/wp-content/uploads/product-docs/iStoragE/Manuali/iStoragE%20Meter%20DDSU666%20User%20Manual%20EN.pdf); cross-read against wuwentao/chint-ddsu (https://github.com/wuwentao/chint-ddsu) for every register, OpenEMS MeterChintDdsu666Impl for voltage, current, power, frequency and import, and https://episensor.com/devices/chint-ddsu666.

> Chint DDSU666 single-phase energy meter with RS485, bought as a stand-alone meter. HOLDING registers (FC03), 32-bit floats, high word first; the maker gives the addresses in hexadecimal as sent on the bus, so nothing is converted. The meter keeps power in kW and kvar and energy in kWh, given here in W, var and Wh. Connection: RS485, terminals 24 (A) and 25 (B), 9600 baud, no parity, 1 stop bit; the address is shown on the display of the meter: the manual gives 3 as the factory value, some integrations use 1. The protocol on the meter must be Modbus, not DL/T 645. Reads are at most 10 registers, so that the export counter is read on its own: older meters do not have it. NOT for the DDSU666-H and other versions made for one inverter brand: their registers differ. Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 8192 / 0x2000 | `voltage_l1_n` | Voltage L1-N | float | 1 | V | fast |
| 8194 / 0x2002 | `current_l1` | Current L1 | float | 1 | A | fast |
| 8196 / 0x2004 | `power_active_total` | Active power total | float | 0.001 | W | fast |
| 8198 / 0x2006 | `power_reactive_total` | Reactive power total | float | 0.001 | var | normal |
| 8202 / 0x200A | `power_factor_total` | Power factor total | float | 1 | — | normal |
| 8206 / 0x200E | `frequency` | Frequency | float | 1 | Hz | fast |
| 16384 / 0x4000 | `energy_active_import` | Active energy import | float | 0.001 | Wh | energy |
| 16394 / 0x400A | `energy_active_export` | Active energy export | float | 0.001 | Wh | energy |

## Chint DTSU666 (3-phase, stand-alone)

**id** `chint_dtsu666` · **vendor** Chint · **model** DTSU666 with RS485 (also DSSU666, 3-wire) · **version** 0.1.0 · **registers** 30

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Chint, DTSU666/DSSU666 User Manual ZTW0.464.0104, October 2023 (https://www.chintglobal.com/content/dam/chint/global/product-center/instruments-meters/electricity-meter/din-rail-meter/dtsu666/manual/DTSU666%20DSSU666%20User%20Manual.pdf); cross-read, every register except the line voltages, against volkszaehler/mbmd meters/rs485/dtsu666.go (https://github.com/volkszaehler/mbmd/blob/master/meters/rs485/dtsu666.go); all rows also against the register list at https://episensor.com/devices/chint-dtsu666.

> Chint DTSU666 three-phase energy meter with RS485, bought as a stand-alone meter. HOLDING registers (FC03), 32-bit floats, high word first; the maker gives the addresses in hexadecimal as sent on the bus, so nothing is converted. The measured values are scaled by the meter (voltage x10, current x1000, power x10, power factor x1000, frequency x100) and divided back here; energy is kept in kWh and given in Wh. Active power is + while the site consumes. Reads are at most 16 registers, so that they do not cross the reserved registers after the reactive power. Connection: RS485, terminals 24 (A) and 25 (B), factory settings address 1, 9600 baud, no parity, 1 stop bit. The protocol on the meter must be Modbus, not DL/T 645 (menu of the meter). Current and voltage transformers: see the notes. NOT for the meters that inverter makers deliver under the same name with their own firmware (Huawei DTSU666-H, Growatt, FoxESS, SolaX and others): their registers differ; for the Huawei one use huawei_dtsu666_via_sun2000. The 3-wire DSSU666 has no phase to neutral values. Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 4126 / 0x101E | `energy_active_import` | Active energy import | float | 0.001 | Wh | energy |
| 4128 / 0x1020 | `energy_active_import_l1` | Active energy import L1 | float | 0.001 | Wh | energy |
| 4130 / 0x1022 | `energy_active_import_l2` | Active energy import L2 | float | 0.001 | Wh | energy |
| 4132 / 0x1024 | `energy_active_import_l3` | Active energy import L3 | float | 0.001 | Wh | energy |
| 4136 / 0x1028 | `energy_active_export` | Active energy export | float | 0.001 | Wh | energy |
| 4138 / 0x102A | `energy_active_export_l1` | Active energy export L1 | float | 0.001 | Wh | energy |
| 4140 / 0x102C | `energy_active_export_l2` | Active energy export L2 | float | 0.001 | Wh | energy |
| 4142 / 0x102E | `energy_active_export_l3` | Active energy export L3 | float | 0.001 | Wh | energy |
| 8192 / 0x2000 | `voltage_l1_l2` | Voltage L1-L2 | float | 10 | V | normal |
| 8194 / 0x2002 | `voltage_l2_l3` | Voltage L2-L3 | float | 10 | V | normal |
| 8196 / 0x2004 | `voltage_l3_l1` | Voltage L3-L1 | float | 10 | V | normal |
| 8198 / 0x2006 | `voltage_l1_n` | Voltage L1-N | float | 10 | V | fast |
| 8200 / 0x2008 | `voltage_l2_n` | Voltage L2-N | float | 10 | V | fast |
| 8202 / 0x200A | `voltage_l3_n` | Voltage L3-N | float | 10 | V | fast |
| 8204 / 0x200C | `current_l1` | Current L1 | float | 1000 | A | fast |
| 8206 / 0x200E | `current_l2` | Current L2 | float | 1000 | A | fast |
| 8208 / 0x2010 | `current_l3` | Current L3 | float | 1000 | A | fast |
| 8210 / 0x2012 | `power_active_total` | Active power total | float | 10 | W | fast |
| 8212 / 0x2014 | `power_active_l1` | Active power L1 | float | 10 | W | fast |
| 8214 / 0x2016 | `power_active_l2` | Active power L2 | float | 10 | W | fast |
| 8216 / 0x2018 | `power_active_l3` | Active power L3 | float | 10 | W | fast |
| 8218 / 0x201A | `power_reactive_total` | Reactive power total | float | 10 | var | normal |
| 8220 / 0x201C | `power_reactive_l1` | Reactive power L1 | float | 10 | var | normal |
| 8222 / 0x201E | `power_reactive_l2` | Reactive power L2 | float | 10 | var | normal |
| 8224 / 0x2020 | `power_reactive_l3` | Reactive power L3 | float | 10 | var | normal |
| 8234 / 0x202A | `power_factor_total` | Power factor total | float | 1000 | — | normal |
| 8236 / 0x202C | `power_factor_l1` | Power factor L1 | float | 1000 | — | normal |
| 8238 / 0x202E | `power_factor_l2` | Power factor L2 | float | 1000 | — | normal |
| 8240 / 0x2030 | `power_factor_l3` | Power factor L3 | float | 1000 | — | normal |
| 8260 / 0x2044 | `frequency` | Frequency | float | 100 | Hz | fast |

## Daikin Altherma 3 through HomeHub (EKRHH)

**id** `daikin_homehub` · **vendor** Daikin · **model** EKRHH HomeHub with an Altherma 3 air-to-water heat pump · **version** 0.1.0 · **registers** 37

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Daikin EKRHH Installer reference guide, 4PEN744838-1E, 2026.01, chapter 9 (https://www.daikin.eu/content/dam/document-library/Installer-reference-guide/heat/accessories/ekrhh/EKRHH_Installer%20reference%20guide_4PEN744838-1E_English.pdf); cross-read with gerione/daikin-ha-ekrhh-modbus (https://github.com/gerione/daikin-ha-ekrhh-modbus) and evcc daikin-homehub.yaml (https://github.com/evcc-io/evcc/blob/master/templates/definition/charger/daikin-homehub.yaml)

> Daikin Altherma 3 air-to-water heat pumps read through a Daikin HomeHub (EKRHH), over Modbus TCP on port 502 or Modbus RTU on its RS-485 terminals (9600 baud, 8 data bits, no parity, 1 stop bit). Unit id 1 unless it was changed.

Set the HomeHub to Modbus for the heat pump in the ONECTA app first. The guide lists which indoor units and software work; multi-split air conditioners behind the same HomeHub have another map and are not covered. An Altherma 4 has Modbus of its own with differences and is not covered either.

The guide counts register offsets from 1, so the address here is the offset minus one; each row names the guide's offset. Values are input registers (function 4), settings holding registers (function 3). The guide's codes 32765, 32766 and 32767 mean not available and stay empty here. Only the main zone is included.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `heating_supply_setpoint` | Leaving water heating setpoint | int16 | 1 | °C | slow |
| 1 / 0x0001 | `cooling_supply_setpoint` | Leaving water cooling setpoint | int16 | 1 | °C | slow |
| 2 / 0x0002 | `operation_mode_set` | Mode set | int16 | 1 | — | slow |
| 3 / 0x0003 | `space_enabled` | Space heating or cooling enabled | int16 | 1 | — | slow |
| 5 / 0x0005 | `room_heating_setpoint` | Room heating setpoint | int16 | 1 | °C | slow |
| 6 / 0x0006 | `room_cooling_setpoint` | Room cooling setpoint | int16 | 1 | °C | slow |
| 9 / 0x0009 | `dhw_setpoint` | Hot water reheat setpoint | int16 | 1 | °C | slow |
| 11 / 0x000B | `dhw_reheat` | Hot water reheat | int16 | 1 | — | slow |
| 12 / 0x000C | `dhw_booster` | Hot water booster mode | int16 | 1 | — | slow |
| 52 / 0x0034 | `weather_mode` | Weather-dependent mode | int16 | 1 | — | slow |
| 53 / 0x0035 | `heating_offset` | Weather-dependent heating offset | int16 | 1 | °C | slow |
| 54 / 0x0036 | `cooling_offset` | Weather-dependent cooling offset | int16 | 1 | °C | slow |
| 55 / 0x0037 | `smart_grid_mode` | Smart grid mode | int16 | 1 | — | slow |
| 56 / 0x0038 | `power_limit_buffering` | Power limit while buffering | int16 | 0.1 | W | slow |
| 57 / 0x0039 | `power_limit` | General power limit | int16 | 0.1 | W | slow |
| 20 / 0x0014 | `unit_error` | Unit error | int16 | 1 | — | fast |
| 21 / 0x0015 | `unit_error_code` | Error code | string:1 | 1 | — | fast |
| 22 / 0x0016 | `unit_error_subcode` | Error sub code | int16 | 1 | — | fast |
| 29 / 0x001D | `circulation_pump` | Circulation pump | int16 | 1 | — | fast |
| 30 / 0x001E | `compressor` | Compressor | int16 | 1 | — | fast |
| 31 / 0x001F | `booster_heater` | Booster heater | int16 | 1 | — | fast |
| 32 / 0x0020 | `disinfection` | Disinfection | int16 | 1 | — | fast |
| 34 / 0x0022 | `defrost` | Defrost or start-up | int16 | 1 | — | fast |
| 35 / 0x0023 | `hot_start` | Hot start | int16 | 1 | — | fast |
| 36 / 0x0024 | `three_way_valve` | Three-way valve | int16 | 1 | — | fast |
| 37 / 0x0025 | `operation_mode_actual` | Works in | int16 | 1 | — | fast |
| 39 / 0x0027 | `supply_temp_phe` | Leaving water before the backup heater | int16 | 100 | °C | fast |
| 40 / 0x0028 | `supply_temp` | Leaving water temperature | int16 | 100 | °C | fast |
| 41 / 0x0029 | `return_temp` | Return water temperature | int16 | 100 | °C | fast |
| 42 / 0x002A | `dhw_temp` | Hot water temperature | int16 | 100 | °C | fast |
| 43 / 0x002B | `outdoor_temp` | Outside temperature | int16 | 100 | °C | fast |
| 44 / 0x002C | `liquid_line_temp` | Liquid refrigerant temperature | int16 | 100 | °C | fast |
| 48 / 0x0030 | `flow` | Water flow | int16 | 100 | l/min | fast |
| 49 / 0x0031 | `room_temp` | Room temperature | int16 | 100 | °C | fast |
| 50 / 0x0032 | `power_consumption` | Electric power used | int16 | 0.1 | W | fast |
| 51 / 0x0033 | `dhw_operation` | Hot water heating | int16 | 1 | — | fast |
| 52 / 0x0034 | `space_operation` | Space heating or cooling | int16 | 1 | — | fast |

## Delta VFD-EL frequency drive

**id** `delta_vfd_el` · **vendor** Delta Electronics · **model** VFD-EL (e.g. VFD022EL43A) · **version** 0.4.0 · **registers** 16

- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Delta VFD-EL User Manual, revision 2016/03 (6ELE, V1.14): Group 9 communication parameters p. 102, function codes p. 105 (03H read n≤20 words, 06H write, 08H loop detection), address list p. 108-110 (2000H-2002H, 2100H-210AH, parameter address GGnnH), Pr 02.00 p. 36. Not yet field-checked: the 0.01 Hz scaling of 2001H, 2101H bit 10, block reads of 2100H-210AH and the Pr 02.01 values are to be confirmed on a VFD022EL43A.

> Delta VFD-EL micro drive on its built-in RS-485 (RJ-45), Modbus RTU. Reads the fault code, the run state, the frequency command and output frequency, output current and voltage, the DC bus, the IGBT temperature and the drive's own communication settings; runs, stops, reverses, sets the frequency, runs at a frequency in one command (run_at, the one for rules) and resets a fault through Commands (dry run, check after write, lease back to stop). The drive answers only FC3 (up to 20 words), FC6 and FC8 and reads one parameter per request: this map writes one register per FC6 and reads one word per request. Set the drive first: Pr 09.00 address, Pr 09.01 speed, Pr 09.04 an RTU format, Pr 02.00 = 3, Pr 02.01 = RS-485 with the keypad STOP active, Pr 09.02 = 1 and Pr 09.03 = 2.0 s. No command is enabled until you enable it on the device.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 512 / 0x0200 | `frequency_source` | Frequency source (Pr 02.00) | uint16 | 1 | — | settings |
| 513 / 0x0201 | `command_source` | Operation command source (Pr 02.01) | uint16 | 1 | — | settings |
| 2306 / 0x0902 | `comm_fault_action` | Communication fault action (Pr 09.02) | uint16 | 1 | — | settings |
| 2307 / 0x0903 | `comm_timeout` | Communication time-out (Pr 09.03) | uint16 | 10 | s | settings |
| 8192 / 0x2000 | `command_word` | Command word | uint16 | 1 | — | normal |
| 8193 / 0x2001 | `frequency_setpoint` | Frequency set point (written) | uint16 | 100 | Hz | normal |
| 8194 / 0x2002 | `fault_control` | External fault / reset | uint16 | 1 | — | normal |
| 8448 / 0x2100 | `error_code` | Fault code | uint16 | 1 | — | fast |
| 8449 / 0x2101 | `status_word` | Status word | uint16 | 1 | — | fast |
| 8450 / 0x2102 | `frequency_command` | Frequency command (F) | uint16 | 100 | Hz | fast |
| 8451 / 0x2103 | `output_frequency` | Output frequency (H) | uint16 | 100 | Hz | fast |
| 8452 / 0x2104 | `output_current` | Output current | uint16 | 10 | A | fast |
| 8454 / 0x2106 | `pid_feedback` | PID feedback (analog input) | uint16 | 1 | — | normal |
| 8456 / 0x2108 | `dc_bus_voltage` | DC bus voltage | uint16 | 10 | V | fast |
| 8457 / 0x2109 | `output_voltage` | Output voltage | uint16 | 10 | V | fast |
| 8458 / 0x210A | `igbt_temperature` | IGBT temperature | uint16 | 1 | °C | normal |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `run_state` | `run_state` | `status_word % 4` | 4 states |
| `running` | `running` | `1 if status_word % 4 == 3 else 0` | — |
| `igbt_hot` | `igbt_hot` | `1 if igbt_temperature >= 80 else 0` | — |
| `reverse` | `reverse` | `1 if (status_word // 8) % 4 >= 2 else 0` | 2 states |
| `frequency_from_comm` | `frequency_from_comm` | `(status_word // 256) % 2` | — |
| `command_from_comm` | `command_from_comm` | `(status_word // 1024) % 2` | — |
| `output_apparent_power` | `output_apparent_power` | `1.732 * output_voltage * output_current` | — |

## Deye single-phase hybrid inverter

**id** `deye_hybrid_1p` · **vendor** Deye · **model** SUN-xK-SG0xLP1 (e.g. SUN-8K-SG05LP1-EU) · **version** 0.12.0 · **registers** 128

- **Transport:** FC03 (read holding registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** Deye single-phase hybrid Modbus map as published by the ha-solarman project (deye_hybrid.yaml, SUN-xK-SG01LP1/SG03LP1/SG05LP1) and cross-read against kellerza/sunsynk (src/sunsynk/definitions/single_phase.py: the same Deye/Sunsynk single-phase firmware; there a negative factor marks a signed register, not an inversion) and Deye's 'Modbus RTU protocol' for single-phase energy storage inverters. Reference only, no code copied. Checked on a SUN-8K-SG05LP1 (protocol 0x0201) on 2026-10-27; each row says whether it was. The GEN port, BMS block and battery settings (0.3.0) come from the same maps; the BMS temperature (319) from the Deye document only.

> Deye single-phase low-voltage hybrid inverter (SUN-xK-SG0xLP1 family, e.g. SUN-8K-SG05LP1-EU), mostly READ-ONLY (FC03 holding registers): every telemetry row is read-only. What can be written (charge, discharge and grid-charge currents, grid charging and where it starts, work mode, sell and zero-export power, the six time-of-use slots) goes only through the optional commands, all disabled by default, each register written with FC16 (protocol.fc16_only: the gateway never sends FC6 to it), so nothing is written until an admin enables a command on a device. Wire the inverter's RS485 "Modbus" port (not the BMS/CAN port, not the Wi-Fi logger port), Modbus RTU 9600 8N1, unit ID 1. Reads identity and serial, the running state, PV1/PV2 voltage, current and power, grid voltage, current, frequency and power, the inverter and load power, battery voltage, current, power, SOC and temperature, the GEN port (an AC-coupled microinverter there: its power, voltage and daily and total energy), the BMS block as the inverter receives it (voltage, current, temperature, SOC, charge/discharge current limits and voltages), the battery type and rated capacity settings, the load voltage, daily and total energies as counters, the inverter temperatures and the warning/fault words (bits named by the Fxx code the display shows). 32-bit totals are low word first, so the template's word order is little (CDAB); the total grid import is split across 78 and 80 (79 is the frequency) and is rebuilt as the calculated energy_active_import. Signs follow the gateway's canonical conventions: battery_power and battery_current + charging (Deye reports + discharging, so both are inverted with a negative scale), power_grid + import / - export (as Deye reports it), power_load negative = consuming (inverted). First checked on hardware on a SUN-8K-SG05LP1 (2026-10-27, no BMS connected): the rows that agreed say so, the rest are still to be verified on site against the inverter display. Version 0.4.0 adds the inverter's settings block as read-only rows (battery charge/discharge limits and SOC/voltage thresholds, grid charging, energy pattern, work mode and export, the time-of-use table, the special-functions word with the lithium-loss fault bit, the real-time clock, the grid-connected flag, the BMS alarm/fault flags and the selected BMS protocol) so the operator sees today's values; they are read, never written, and are all still to be checked on hardware.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `device_type` | Device type | uint16 | 1 | — | static |
| 2 / 0x0002 | `protocol_version` | Modbus protocol version | uint16 | 1 | — | static |
| 3 / 0x0003 | `serial` | Serial number | string:5 | 1 | — | static |
| 16 / 0x0010 | `rated_power` | Rated power | uint32 | 10 | W | static |
| 22 / 0x0016 | `rtc_year_month` | Inverter clock (year/month) | uint16 | 1 | — | static |
| 23 / 0x0017 | `rtc_day_hour` | Inverter clock (day/hour) | uint16 | 1 | — | static |
| 24 / 0x0018 | `rtc_minute_second` | Inverter clock (minute/second) | uint16 | 1 | — | static |
| 59 / 0x003B | `vendor_state` | Running state code | uint16 | 1 | — | normal |
| 62 / 0x003E | `gen_energy_today` | GEN port energy today | uint16 | 0.01 | Wh | energy |
| 63 / 0x003F | `energy_lifetime` | Cumulative production (active) | uint32 | 0.01 | Wh | energy |
| 70 / 0x0046 | `battery_energy_charged_today` | Battery charged today | uint16 | 0.01 | Wh | energy |
| 71 / 0x0047 | `battery_energy_discharged_today` | Battery discharged today | uint16 | 0.01 | Wh | energy |
| 72 / 0x0048 | `battery_energy_charged_total` | Battery charged (total) | uint32 | 0.01 | Wh | energy |
| 74 / 0x004A | `battery_energy_discharged_total` | Battery discharged (total) | uint32 | 0.01 | Wh | energy |
| 76 / 0x004C | `grid_energy_import_today` | Grid import today | uint16 | 0.01 | Wh | energy |
| 77 / 0x004D | `grid_energy_export_today` | Grid export today | uint16 | 0.01 | Wh | energy |
| 78 / 0x004E | `grid_import_total_low` | Grid import total (low word) | uint16 | 1 | — | energy |
| 79 / 0x004F | `frequency` | Grid frequency | uint16 | 100 | Hz | fast |
| 80 / 0x0050 | `grid_import_total_high` | Grid import total (high word) | uint16 | 1 | — | energy |
| 81 / 0x0051 | `energy_active_export` | Grid export (total) | uint32 | 0.01 | Wh | energy |
| 84 / 0x0054 | `load_energy_today` | Load today | uint16 | 0.01 | Wh | energy |
| 85 / 0x0055 | `load_energy_total` | Load (total) | uint32 | 0.01 | Wh | energy |
| 90 / 0x005A | `temperature_transformer` | DC transformer temperature | uint16 | 10 | °C | normal |
| 91 / 0x005B | `temperature_heatsink` | Heatsink temperature | uint16 | 10 | °C | normal |
| 92 / 0x005C | `gen_energy_total_low` | GEN port energy total (low word) | uint16 | 1 | — | energy |
| 95 / 0x005F | `gen_energy_total_high` | GEN port energy total (high word) | uint16 | 1 | — | energy |
| 96 / 0x0060 | `energy_active_generated` | PV production (total) | uint32 | 0.01 | Wh | energy |
| 100 / 0x0064 | `bms_interface_flags` | BMS interface flags | uint16 | 1 | — | normal |
| 101 / 0x0065 | `warning_word_1` | Warning word 1 | uint16 | 1 | — | normal |
| 102 / 0x0066 | `warning_word_2` | Warning word 2 | uint16 | 1 | — | normal |
| 103 / 0x0067 | `fault_word_1` | Fault word 1 | uint16 | 1 | — | normal |
| 104 / 0x0068 | `fault_word_2` | Fault word 2 | uint16 | 1 | — | normal |
| 105 / 0x0069 | `fault_word_3` | Fault word 3 | uint16 | 1 | — | normal |
| 106 / 0x006A | `fault_word_4` | Fault word 4 | uint16 | 1 | — | normal |
| 108 / 0x006C | `energy_today` | PV production today | uint16 | 0.01 | Wh | energy |
| 109 / 0x006D | `voltage_dc_mppt1` | PV1 voltage | uint16 | 10 | V | fast |
| 110 / 0x006E | `current_dc_mppt1` | PV1 current | uint16 | 10 | A | fast |
| 111 / 0x006F | `voltage_dc_mppt2` | PV2 voltage | uint16 | 10 | V | fast |
| 112 / 0x0070 | `current_dc_mppt2` | PV2 current | uint16 | 10 | A | fast |
| 150 / 0x0096 | `voltage_l1_n` | Grid voltage | uint16 | 10 | V | fast |
| 157 / 0x009D | `load_voltage` | Load voltage | uint16 | 10 | V | fast |
| 160 / 0x00A0 | `current_l1` | Grid current | int16 | 100 | A | fast |
| 164 / 0x00A4 | `inverter_current` | Inverter output current | int16 | 100 | A | fast |
| 166 / 0x00A6 | `gen_power` | GEN port power (microinverter) | int16 | 1 | W | fast |
| 169 / 0x00A9 | `power_grid` | Grid power (inverter GRID port) | int16 | 1 | W | fast |
| 172 / 0x00AC | `grid_ct_power` | Grid power (external CT) | int16 | 1 | W | fast |
| 175 / 0x00AF | `power_active_total` | Inverter power | int16 | 1 | W | fast |
| 178 / 0x00B2 | `power_load` | Load power (− consuming) | int16 | -1 | W | fast |
| 181 / 0x00B5 | `gen_voltage` | GEN port voltage | uint16 | 10 | V | fast |
| 182 / 0x00B6 | `battery_temperature` | Battery temperature | uint16 | 10 | °C | normal |
| 183 / 0x00B7 | `pack_voltage` | Battery voltage | uint16 | 100 | V | fast |
| 184 / 0x00B8 | `soc` | Battery SOC | uint16 | 1 | % | fast |
| 186 / 0x00BA | `power_dc_mppt1` | PV1 power | uint16 | 1 | W | fast |
| 187 / 0x00BB | `power_dc_mppt2` | PV2 power | uint16 | 1 | W | fast |
| 190 / 0x00BE | `battery_power` | Battery power | int16 | -1 | W | fast |
| 191 / 0x00BF | `battery_current` | Battery current | int16 | -100 | A | fast |
| 194 / 0x00C2 | `grid_connected` | Grid connected | uint16 | 1 | — | normal |
| 200 / 0x00C8 | `battery_type` | Battery type | uint16 | 1 | — | static |
| 201 / 0x00C9 | `battery_equalization_voltage` | Battery equalization voltage | uint16 | 100 | V | settings |
| 202 / 0x00CA | `battery_absorption_voltage` | Battery absorption voltage | uint16 | 100 | V | settings |
| 203 / 0x00CB | `battery_float_voltage` | Battery float voltage | uint16 | 100 | V | settings |
| 204 / 0x00CC | `battery_rated_capacity` | Battery rated capacity | uint16 | 1 | Ah | static |
| 206 / 0x00CE | `zero_export_power` | Zero-export power target | int16 | 1 | W | settings |
| 210 / 0x00D2 | `battery_max_charge_current` | Battery max charge current | uint16 | 1 | A | settings |
| 211 / 0x00D3 | `battery_max_discharge_current` | Battery max discharge current | uint16 | 1 | A | settings |
| 213 / 0x00D5 | `battery_operation_mode` | Battery operation mode | uint16 | 1 | — | settings |
| 214 / 0x00D6 | `battery_wake_up` | Battery wake-up | uint16 | 1 | — | settings |
| 217 / 0x00D9 | `battery_shutdown_soc` | Battery shutdown SOC | uint16 | 1 | % | settings |
| 218 / 0x00DA | `battery_restart_soc` | Battery restart SOC | uint16 | 1 | % | settings |
| 219 / 0x00DB | `battery_low_soc` | Battery low SOC | uint16 | 1 | % | settings |
| 220 / 0x00DC | `battery_shutdown_voltage` | Battery shutdown voltage | uint16 | 100 | V | settings |
| 221 / 0x00DD | `battery_restart_voltage` | Battery restart voltage | uint16 | 100 | V | settings |
| 222 / 0x00DE | `battery_low_voltage` | Battery low voltage | uint16 | 100 | V | settings |
| 228 / 0x00E4 | `grid_charge_start_voltage` | Grid charge start voltage | uint16 | 100 | V | settings |
| 229 / 0x00E5 | `grid_charge_start_soc` | Grid charge start SOC | uint16 | 1 | % | settings |
| 230 / 0x00E6 | `grid_charge_current` | Grid charge current | uint16 | 1 | A | settings |
| 232 / 0x00E8 | `grid_charge_enable` | Grid charging | uint16 | 1 | — | settings |
| 235 / 0x00EB | `gen_port_mode` | GEN port mode | uint16 | 1 | — | settings |
| 243 / 0x00F3 | `battery_charge_priority` | Energy pattern (battery/load first) | uint16 | 1 | — | settings |
| 244 / 0x00F4 | `work_mode` | Work mode (grid export) | uint16 | 1 | — | settings |
| 245 / 0x00F5 | `max_sell_power` | Max sell power (export limit) | uint16 | 1 | W | settings |
| 247 / 0x00F7 | `solar_sell` | Solar sell | uint16 | 1 | — | settings |
| 248 / 0x00F8 | `tou_enable` | Time-of-use enable | uint16 | 1 | — | settings |
| 250 / 0x00FA | `tou_time_1` | TOU slot 1 start time | uint16 | 1 | — | settings |
| 251 / 0x00FB | `tou_time_2` | TOU slot 2 start time | uint16 | 1 | — | settings |
| 252 / 0x00FC | `tou_time_3` | TOU slot 3 start time | uint16 | 1 | — | settings |
| 253 / 0x00FD | `tou_time_4` | TOU slot 4 start time | uint16 | 1 | — | settings |
| 254 / 0x00FE | `tou_time_5` | TOU slot 5 start time | uint16 | 1 | — | settings |
| 255 / 0x00FF | `tou_time_6` | TOU slot 6 start time | uint16 | 1 | — | settings |
| 256 / 0x0100 | `tou_power_1` | TOU slot 1 power | uint16 | 1 | W | settings |
| 257 / 0x0101 | `tou_power_2` | TOU slot 2 power | uint16 | 1 | W | settings |
| 258 / 0x0102 | `tou_power_3` | TOU slot 3 power | uint16 | 1 | W | settings |
| 259 / 0x0103 | `tou_power_4` | TOU slot 4 power | uint16 | 1 | W | settings |
| 260 / 0x0104 | `tou_power_5` | TOU slot 5 power | uint16 | 1 | W | settings |
| 261 / 0x0105 | `tou_power_6` | TOU slot 6 power | uint16 | 1 | W | settings |
| 262 / 0x0106 | `tou_voltage_1` | TOU slot 1 voltage | uint16 | 100 | V | settings |
| 263 / 0x0107 | `tou_voltage_2` | TOU slot 2 voltage | uint16 | 100 | V | settings |
| 264 / 0x0108 | `tou_voltage_3` | TOU slot 3 voltage | uint16 | 100 | V | settings |
| 265 / 0x0109 | `tou_voltage_4` | TOU slot 4 voltage | uint16 | 100 | V | settings |
| 266 / 0x010A | `tou_voltage_5` | TOU slot 5 voltage | uint16 | 100 | V | settings |
| 267 / 0x010B | `tou_voltage_6` | TOU slot 6 voltage | uint16 | 100 | V | settings |
| 268 / 0x010C | `tou_soc_1` | TOU slot 1 SOC | uint16 | 1 | % | settings |
| 269 / 0x010D | `tou_soc_2` | TOU slot 2 SOC | uint16 | 1 | % | settings |
| 270 / 0x010E | `tou_soc_3` | TOU slot 3 SOC | uint16 | 1 | % | settings |
| 271 / 0x010F | `tou_soc_4` | TOU slot 4 SOC | uint16 | 1 | % | settings |
| 272 / 0x0110 | `tou_soc_5` | TOU slot 5 SOC | uint16 | 1 | % | settings |
| 273 / 0x0111 | `tou_soc_6` | TOU slot 6 SOC | uint16 | 1 | % | settings |
| 274 / 0x0112 | `tou_flags_1` | TOU slot 1 flags | uint16 | 1 | — | settings |
| 275 / 0x0113 | `tou_flags_2` | TOU slot 2 flags | uint16 | 1 | — | settings |
| 276 / 0x0114 | `tou_flags_3` | TOU slot 3 flags | uint16 | 1 | — | settings |
| 277 / 0x0115 | `tou_flags_4` | TOU slot 4 flags | uint16 | 1 | — | settings |
| 278 / 0x0116 | `tou_flags_5` | TOU slot 5 flags | uint16 | 1 | — | settings |
| 279 / 0x0117 | `tou_flags_6` | TOU slot 6 flags | uint16 | 1 | — | settings |
| 280 / 0x0118 | `special_functions` | Special functions | uint16 | 1 | — | settings |
| 312 / 0x0138 | `charge_voltage_limit` | BMS charge voltage | uint16 | 100 | V | normal |
| 313 / 0x0139 | `discharge_voltage_limit` | BMS discharge voltage | uint16 | 100 | V | normal |
| 314 / 0x013A | `charge_current_limit` | BMS charge current limit | uint16 | 1 | A | normal |
| 315 / 0x013B | `discharge_current_limit` | BMS discharge current limit | uint16 | 1 | A | normal |
| 316 / 0x013C | `bms_soc` | BMS SOC | uint16 | 1 | % | fast |
| 317 / 0x013D | `bms_voltage` | BMS voltage | uint16 | 100 | V | fast |
| 318 / 0x013E | `bms_current` | BMS current | int16 | 1 | A | fast |
| 319 / 0x013F | `bms_temperature` | BMS temperature | uint16 | 10 | °C | normal |
| 320 / 0x0140 | `bms_max_charge_current` | BMS max charge current | uint16 | 1 | A | normal |
| 321 / 0x0141 | `bms_max_discharge_current` | BMS max discharge current | uint16 | 1 | A | normal |
| 322 / 0x0142 | `bms_alarm_flag` | BMS alarm flag | uint16 | 1 | — | normal |
| 323 / 0x0143 | `bms_fault_flag` | BMS fault flag | uint16 | 1 | — | normal |
| 324 / 0x0144 | `bms_flag_2` | BMS flag 2 | uint16 | 1 | — | normal |
| 325 / 0x0145 | `bms_protocol` | BMS protocol | uint16 | 1 | — | static |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `load_ema_1h` | `load_ema_1h` | `ema(0 - power_load, 3600)` | — |
| `energy_active_import` | `energy_active_import` | `(grid_import_total_high * 65536 + grid_import_total_low) * 100` | — |
| `gen_energy_total` | `gen_energy_total` | `(gen_energy_total_high * 65536 + gen_energy_total_low) * 100` | — |
| `power_pv` | `power_pv` | `power_dc_mppt1 + power_dc_mppt2` | — |
| `status_text` | `status/text` | `vendor_state` | 6 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state == 3 or vendor_state == 4) else 0` | — |
| `status_active` | `status/active` | `1 if vendor_state == 2 else 0` | — |

## Eastron SDM120 (single-phase)

**id** `eastron_sdm120` · **vendor** Eastron · **model** SDM120 Modbus · **version** 0.10.0 · **registers** 35

- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Eastron SDM120/SDM220 Modbus Protocol (input registers, FC04, float32)

> Eastron SDM120 single-phase energy meter (also SDM220). Measurements are 32-bit IEEE-754 floats in INPUT registers (FC4), big-endian — same base addresses as the SDM630 phase 1. Community-sourced canonical map — verify against your unit's manual. The full map (demand values, reactive energy, phase angle, configuration) is included; the core rows are the default selection and the rest are opt-in. Configuration rows (FC03) are read-only here.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `demand_time` | Demand time | float | 1 | s | slow |
| 2 / 0x0002 | `demand_period` | Demand period | float | 1 | min | slow |
| 12 / 0x000C | `relay_pulse_width` | Pulse output width | float | 1 | ms | slow |
| 18 / 0x0012 | `network_parity_stop` | Serial parity / stop bits | float | 1 | — | slow |
| 20 / 0x0014 | `meter_id` | Modbus address | float | 1 | — | slow |
| 28 / 0x001C | `baud_rate` | Baud rate | float | 1 | — | slow |
| 86 / 0x0056 | `pulse1_output_mode` | Pulse 1 output mode | float | 1 | — | slow |
| 63744 / 0xF900 | `display_scroll_time` | Display scroll time | uint32 | 65536 | s | slow |
| 63760 / 0xF910 | `pulse1_divisor` | Pulse 1 constant | uint32 | 1 | — | slow |
| 63776 / 0xF920 | `measurement_mode` | Total energy mode | uint32 | 1 | — | slow |
| 63792 / 0xF930 | `pulse_led_mode` | Pulse/LED indicator mode | uint32 | 1 | — | slow |
| 64512 / 0xFC00 | `serial` | Serial number | uint32 | 1 | — | slow |
| 64514 / 0xFC02 | `software_version` | Software version (hex) | uint32 | 65536 | — | slow |
| 0 / 0x0000 | `voltage_l1_n` | Voltage | float | 1 | V | realtime |
| 6 / 0x0006 | `current_l1` | Current | float | 1 | A | realtime |
| 12 / 0x000C | `power_active_total` | Active power | float | 1 | W | realtime |
| 18 / 0x0012 | `power_apparent_total` | Apparent power | float | 1 | VA | normal |
| 24 / 0x0018 | `power_reactive_total` | Reactive power | float | 1 | var | normal |
| 30 / 0x001E | `power_factor_total` | Power factor | float | 1 | — | normal |
| 36 / 0x0024 | `phase_angle` | Phase angle | float | 1 | ° | normal |
| 70 / 0x0046 | `frequency` | Frequency | float | 1 | Hz | realtime |
| 72 / 0x0048 | `energy_active_import` | Import active energy | float | 0.001 | Wh | slow |
| 74 / 0x004A | `energy_active_export` | Export active energy | float | 0.001 | Wh | slow |
| 76 / 0x004C | `energy_reactive_import` | Import reactive energy | float | 0.001 | varh | slow |
| 78 / 0x004E | `energy_reactive_export` | Export reactive energy | float | 0.001 | varh | slow |
| 84 / 0x0054 | `power_active_demand_total` | Total demand power (active) | float | 1 | W | normal |
| 86 / 0x0056 | `power_active_demand_total_max` | Maximum total demand power (active) | float | 1 | W | slow |
| 88 / 0x0058 | `power_active_demand_import` | Import demand power (active) | float | 1 | W | normal |
| 90 / 0x005A | `power_active_demand_import_max` | Maximum import demand power (active) | float | 1 | W | slow |
| 92 / 0x005C | `power_active_demand_export` | Export demand power (active) | float | 1 | W | normal |
| 94 / 0x005E | `power_active_demand_export_max` | Maximum export demand power (active) | float | 1 | W | slow |
| 258 / 0x0102 | `current_demand_total` | Total demand current | float | 1 | A | normal |
| 264 / 0x0108 | `current_demand_total_max` | Maximum total demand current | float | 1 | A | slow |
| 342 / 0x0156 | `energy_active_total` | Total active energy | float | 0.001 | Wh | slow |
| 344 / 0x0158 | `energy_reactive_total` | Total reactive energy | float | 0.001 | varh | slow |

## Eastron SDM230-Modbus (1-phase)

**id** `eastron_sdm230` · **vendor** Eastron · **model** SDM230-Modbus / SDM230-Modbus MID · **version** 0.1.0 · **registers** 13

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Eastron, SDM230Modbus Protocol V1.3 (https://d320a1b4.delivery.rocketcdn.me/wp-content/uploads/2023/10/sdm230-2t-mid-energiemeters-eastron-en-pro-modbus-2023.pdf); cross-read, every register, against volkszaehler/mbmd meters/rs485/sdm230.go (https://github.com/volkszaehler/mbmd/blob/master/meters/rs485/sdm230.go).

> Eastron SDM230-Modbus single-phase energy meter, direct connection. INPUT registers (FC04), 32-bit floats, high word first. The maker numbers the registers 3xxxx from 1: address = register - 30001 (register 30013, active power, is address 0x000C). Energy is kept by the meter in kWh and kvarh and given here in Wh and varh. The maker allows at most 40 values (80 registers) in one read. Connection: RS485, two wires; the address, baud rate and parity are set with the button of the meter or by Modbus. Address 1 and 2400 baud are the factory values of the protocol document; some deliveries come at 9600, so read both on the display. The SDM220 and SDM120 are other meters: use eastron_sdm120 for the SDM120. Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `voltage_l1_n` | Voltage L1-N | float | 1 | V | fast |
| 6 / 0x0006 | `current_l1` | Current L1 | float | 1 | A | fast |
| 12 / 0x000C | `power_active_total` | Active power total | float | 1 | W | fast |
| 18 / 0x0012 | `power_apparent_total` | Apparent power total | float | 1 | VA | normal |
| 24 / 0x0018 | `power_reactive_total` | Reactive power total | float | 1 | var | normal |
| 30 / 0x001E | `power_factor_total` | Power factor total | float | 1 | — | normal |
| 70 / 0x0046 | `frequency` | Frequency | float | 1 | Hz | fast |
| 72 / 0x0048 | `energy_active_import` | Active energy import | float | 0.001 | Wh | energy |
| 74 / 0x004A | `energy_active_export` | Active energy export | float | 0.001 | Wh | energy |
| 76 / 0x004C | `energy_reactive_import` | Reactive energy import | float | 0.001 | varh | energy |
| 78 / 0x004E | `energy_reactive_export` | Reactive energy export | float | 0.001 | varh | energy |
| 342 / 0x0156 | `energy_active_total` | Active energy total | float | 0.001 | Wh | energy |
| 344 / 0x0158 | `energy_reactive_total` | Reactive energy total | float | 0.001 | varh | energy |

## Eastron SDM630 (3-phase)

**id** `eastron_sdm630` · **vendor** Eastron · **model** SDM630 Modbus V2 · **version** 0.9.0 · **registers** 29

- **Transport:** FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Eastron SDM630 Modbus Protocol V2 (input registers, FC04, float32)

> Eastron SDM630 3-phase energy meter. Measurements are 32-bit IEEE-754 floats in INPUT registers (FC4), big-endian. Community-sourced canonical map — verify against your unit's manual before relying on it for billing.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `voltage_l1_n` | Voltage L1-N | float | 1 | V | realtime |
| 2 / 0x0002 | `voltage_l2_n` | Voltage L2-N | float | 1 | V | realtime |
| 4 / 0x0004 | `voltage_l3_n` | Voltage L3-N | float | 1 | V | realtime |
| 6 / 0x0006 | `current_l1` | Current L1 | float | 1 | A | realtime |
| 8 / 0x0008 | `current_l2` | Current L2 | float | 1 | A | realtime |
| 10 / 0x000A | `current_l3` | Current L3 | float | 1 | A | realtime |
| 12 / 0x000C | `power_active_l1` | Active power L1 | float | 1 | W | realtime |
| 14 / 0x000E | `power_active_l2` | Active power L2 | float | 1 | W | realtime |
| 16 / 0x0010 | `power_active_l3` | Active power L3 | float | 1 | W | realtime |
| 18 / 0x0012 | `power_apparent_l1` | Apparent power L1 | float | 1 | VA | normal |
| 20 / 0x0014 | `power_apparent_l2` | Apparent power L2 | float | 1 | VA | normal |
| 22 / 0x0016 | `power_apparent_l3` | Apparent power L3 | float | 1 | VA | normal |
| 24 / 0x0018 | `power_reactive_l1` | Reactive power L1 | float | 1 | var | normal |
| 26 / 0x001A | `power_reactive_l2` | Reactive power L2 | float | 1 | var | normal |
| 28 / 0x001C | `power_reactive_l3` | Reactive power L3 | float | 1 | var | normal |
| 30 / 0x001E | `power_factor_l1` | Power factor L1 | float | 1 | — | normal |
| 32 / 0x0020 | `power_factor_l2` | Power factor L2 | float | 1 | — | normal |
| 34 / 0x0022 | `power_factor_l3` | Power factor L3 | float | 1 | — | normal |
| 52 / 0x0034 | `power_active_total` | Total active power | float | 1 | W | realtime |
| 56 / 0x0038 | `power_apparent_total` | Total apparent power | float | 1 | VA | normal |
| 60 / 0x003C | `power_reactive_total` | Total reactive power | float | 1 | var | normal |
| 62 / 0x003E | `power_factor_total` | Total power factor | float | 1 | — | normal |
| 70 / 0x0046 | `frequency` | Frequency | float | 1 | Hz | realtime |
| 72 / 0x0048 | `energy_active_import` | Import active energy | float | 0.001 | Wh | slow |
| 74 / 0x004A | `energy_active_export` | Export active energy | float | 0.001 | Wh | slow |
| 76 / 0x004C | `energy_reactive_import` | Import reactive energy | float | 0.001 | varh | slow |
| 78 / 0x004E | `energy_reactive_export` | Export reactive energy | float | 0.001 | varh | slow |
| 342 / 0x0156 | `energy_active_total` | Total active energy | float | 0.001 | Wh | slow |
| 344 / 0x0158 | `energy_reactive_total` | Total reactive energy | float | 0.001 | varh | slow |

## Eastron SDM72D-M V2 (3-phase)

**id** `eastron_sdm72` · **vendor** Eastron · **model** SDM72D-M V2 (SDM72D-M-2, SDM72DM-V2) · **version** 0.1.0 · **registers** 32

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Eastron, SDM72D-M-2 User Manual V1.1.1, 2023 (https://xn--stromzhler-v5a.eu/media/5f/b6/aa/1696582672/sdm72dm-v2.pdf); cross-read against volkszaehler/mbmd meters/rs485/sdm72v2.go (https://github.com/volkszaehler/mbmd/blob/master/meters/rs485/sdm72v2.go) and, for the line voltages, the average voltage and the neutral current, the register list at https://episensor.com/devices/eastron-sdm72dm-v2.

> Eastron SDM72D-M version 2 three-phase energy meter, direct connection up to 100 A. INPUT registers (FC04), 32-bit floats, high word first. The maker numbers the registers 3xxxx from 1: address = register - 30001 (register 30053, total active power, is address 0x0034). Energy is kept by the meter in kWh and kvarh and given here in Wh and varh. At most 30 values (60 registers) in one read. Connection: RS485, factory settings address 1, 9600 baud, no parity, 1 stop bit. Only for version 2: the first SDM72D-M (without V2) answers only total power, total, import and export energy at the same addresses, and its other registers do not exist. Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `voltage_l1_n` | Voltage L1-N | float | 1 | V | fast |
| 2 / 0x0002 | `voltage_l2_n` | Voltage L2-N | float | 1 | V | fast |
| 4 / 0x0004 | `voltage_l3_n` | Voltage L3-N | float | 1 | V | fast |
| 6 / 0x0006 | `current_l1` | Current L1 | float | 1 | A | fast |
| 8 / 0x0008 | `current_l2` | Current L2 | float | 1 | A | fast |
| 10 / 0x000A | `current_l3` | Current L3 | float | 1 | A | fast |
| 12 / 0x000C | `power_active_l1` | Active power L1 | float | 1 | W | fast |
| 14 / 0x000E | `power_active_l2` | Active power L2 | float | 1 | W | fast |
| 16 / 0x0010 | `power_active_l3` | Active power L3 | float | 1 | W | fast |
| 18 / 0x0012 | `power_apparent_l1` | Apparent power L1 | float | 1 | VA | normal |
| 20 / 0x0014 | `power_apparent_l2` | Apparent power L2 | float | 1 | VA | normal |
| 22 / 0x0016 | `power_apparent_l3` | Apparent power L3 | float | 1 | VA | normal |
| 24 / 0x0018 | `power_reactive_l1` | Reactive power L1 | float | 1 | var | normal |
| 26 / 0x001A | `power_reactive_l2` | Reactive power L2 | float | 1 | var | normal |
| 28 / 0x001C | `power_reactive_l3` | Reactive power L3 | float | 1 | var | normal |
| 30 / 0x001E | `power_factor_l1` | Power factor L1 | float | 1 | — | normal |
| 32 / 0x0020 | `power_factor_l2` | Power factor L2 | float | 1 | — | normal |
| 34 / 0x0022 | `power_factor_l3` | Power factor L3 | float | 1 | — | normal |
| 42 / 0x002A | `voltage_ln_avg` | Voltage L-N average | float | 1 | V | normal |
| 52 / 0x0034 | `power_active_total` | Active power total | float | 1 | W | fast |
| 56 / 0x0038 | `power_apparent_total` | Apparent power total | float | 1 | VA | normal |
| 60 / 0x003C | `power_reactive_total` | Reactive power total | float | 1 | var | normal |
| 62 / 0x003E | `power_factor_total` | Power factor total | float | 1 | — | normal |
| 70 / 0x0046 | `frequency` | Frequency | float | 1 | Hz | fast |
| 72 / 0x0048 | `energy_active_import` | Active energy import | float | 0.001 | Wh | energy |
| 74 / 0x004A | `energy_active_export` | Active energy export | float | 0.001 | Wh | energy |
| 200 / 0x00C8 | `voltage_l1_l2` | Voltage L1-L2 | float | 1 | V | normal |
| 202 / 0x00CA | `voltage_l2_l3` | Voltage L2-L3 | float | 1 | V | normal |
| 204 / 0x00CC | `voltage_l3_l1` | Voltage L3-L1 | float | 1 | V | normal |
| 224 / 0x00E0 | `current_n` | Neutral current | float | 1 | A | normal |
| 342 / 0x0156 | `energy_active_total` | Active energy total | float | 0.001 | Wh | energy |
| 344 / 0x0158 | `energy_reactive_total` | Reactive energy total | float | 0.001 | varh | energy |

## FoxESS H1 hybrid inverter (first generation, LAN port)

**id** `foxess_h1_hybrid` · **vendor** FoxESS · **model** H1-x.0-E, AC1 (first generation, read through the LAN port) · **version** 0.1.0 · **registers** 22

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** No maker document for this generation. nathanmarlor/foxess_modbus (https://github.com/nathanmarlor/foxess_modbus); cross-read against joverell/foxess-modbus (https://github.com/joverell/foxess-modbus), the register list of StealthChesnut/HA-FoxESS-Modbus (https://github.com/StealthChesnut/HA-FoxESS-Modbus/wiki) and evcc template fox-ess-h1 (https://github.com/evcc-io/evcc). Not yet tried on a device.

> FoxESS single phase hybrid inverters H1 and AC1 of the first generation, read through the inverter's LAN port (31000 register block, holding registers), read-only: two PV inputs, AC voltage, current, power, frequency, grid and load power, backup output, battery, temperatures and state. IMPORTANT: FoxESS's current Modbus document does not cover this generation; the map is what independent open integrations use and agree on. Over RS485 the same inverter serves these values at other addresses (input registers from 11000), so this template is for the LAN port only. The LAN port does not serve the energy counters, so there are none here. The H1-G2, the KH and the US version have differences and are not covered. Addresses are protocol addresses; function code 3. Connection: Modbus TCP on port 502; unit ID 247 (factory setting). Signs: Fox counts + for battery discharge and for feed-in; both are inverted here to + charging and + import, and the load to - consuming.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 31000 / 0x7918 | `voltage_dc_mppt1` | PV1 voltage | int16 | 10 | V | fast |
| 31001 / 0x7919 | `current_dc_mppt1` | PV1 current | int16 | 10 | A | fast |
| 31002 / 0x791A | `power_dc_mppt1` | PV1 power | int16 | 1 | W | fast |
| 31003 / 0x791B | `voltage_dc_mppt2` | PV2 voltage | int16 | 10 | V | fast |
| 31004 / 0x791C | `current_dc_mppt2` | PV2 current | int16 | 10 | A | fast |
| 31005 / 0x791D | `power_dc_mppt2` | PV2 power | int16 | 1 | W | fast |
| 31006 / 0x791E | `voltage_l1_n` | Grid voltage | uint16 | 10 | V | fast |
| 31007 / 0x791F | `current_l1` | Inverter current | int16 | 10 | A | fast |
| 31008 / 0x7920 | `power_active_total` | Inverter power | int16 | 1 | W | fast |
| 31009 / 0x7921 | `frequency` | Grid frequency | uint16 | 100 | Hz | fast |
| 31010 / 0x7922 | `backup_voltage` | Backup voltage | uint16 | 10 | V | fast |
| 31012 / 0x7924 | `backup_power` | Backup power | int16 | 1 | W | fast |
| 31013 / 0x7925 | `backup_frequency` | Backup frequency | uint16 | 100 | Hz | fast |
| 31014 / 0x7926 | `power_grid` | Grid power | int16 | -1 | W | fast |
| 31016 / 0x7928 | `power_load` | House load | int16 | -1 | W | fast |
| 31018 / 0x792A | `temperature` | Inverter temperature | int16 | 10 | °C | fast |
| 31019 / 0x792B | `temperature_cabinet` | Ambient temperature | int16 | 10 | °C | fast |
| 31020 / 0x792C | `pack_voltage` | Battery voltage | int16 | 10 | V | fast |
| 31022 / 0x792E | `battery_power` | Battery power | int16 | -1 | W | fast |
| 31023 / 0x792F | `battery_temperature` | Battery temperature | int16 | 10 | °C | fast |
| 31024 / 0x7930 | `soc` | State of charge | uint16 | 1 | % | fast |
| 31027 / 0x7933 | `vendor_state` | Inverter state | uint16 | 1 | — | fast |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `power_pv` | `power_pv` | `power_dc_mppt1 + power_dc_mppt2` | — |
| `status_text` | `status/text` | `vendor_state` | 6 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state == 4 or vendor_state == 5) else 0` | — |

## FoxESS H3 hybrid inverter (first generation)

**id** `foxess_h3_hybrid` · **vendor** FoxESS · **model** H3-x.0-E, AC3, AIO-H3 (and rebadged versions, for example Kuara H3) · **version** 0.1.0 · **registers** 48

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** No maker document for this generation. nathanmarlor/foxess_modbus (https://github.com/nathanmarlor/foxess_modbus); cross-read against jrx-code/foxess-modbus (https://github.com/jrx-code/foxess-modbus), joverell/foxess-modbus (https://github.com/joverell/foxess-modbus) and evcc template fox-ess-h3 (https://github.com/evcc-io/evcc). Not yet tried on a device.

> FoxESS three phase hybrid inverters of the first H3 generation (31000 register block), read-only: two PV inputs, AC voltages, currents and power per phase, grid and load power, backup output, battery, temperatures, total and daily energy. IMPORTANT: FoxESS's current Modbus document covers only the newer H3 Smart / H3 Pro map (template foxess_h3_smart_pro); this one is what independent open integrations use and agree on. H3 Smart and H3 Pro do not have these registers. Addresses are protocol addresses; function code 3 (holding), 32 bit values high word first. Connection: RS485 through an adapter (9600 8N1); unit ID 247 (factory setting). Open integrations read this generation over RS485; whether its LAN port serves the same registers is not confirmed. Signs: Fox counts + for battery discharge and for feed-in; both are inverted here to + charging and + import. The three phases are added up in power_active_total, power_grid and power_load. Battery energy of the day is left out: newer manager firmware (1.93 and later) writes other numbers there.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 30000 / 0x7530 | `model` | Model | string:15 | 1 | — | static |
| 31000 / 0x7918 | `voltage_dc_mppt1` | PV1 voltage | int16 | 10 | V | fast |
| 31001 / 0x7919 | `current_dc_mppt1` | PV1 current | int16 | 10 | A | fast |
| 31002 / 0x791A | `power_dc_mppt1` | PV1 power | int16 | 1 | W | fast |
| 31003 / 0x791B | `voltage_dc_mppt2` | PV2 voltage | int16 | 10 | V | fast |
| 31004 / 0x791C | `current_dc_mppt2` | PV2 current | int16 | 10 | A | fast |
| 31005 / 0x791D | `power_dc_mppt2` | PV2 power | int16 | 1 | W | fast |
| 31006 / 0x791E | `voltage_l1_n` | L1-N voltage | uint16 | 10 | V | fast |
| 31007 / 0x791F | `voltage_l2_n` | L2-N voltage | uint16 | 10 | V | fast |
| 31008 / 0x7920 | `voltage_l3_n` | L3-N voltage | uint16 | 10 | V | fast |
| 31009 / 0x7921 | `current_l1` | L1 inverter current | int16 | 10 | A | fast |
| 31010 / 0x7922 | `current_l2` | L2 inverter current | int16 | 10 | A | fast |
| 31011 / 0x7923 | `current_l3` | L3 inverter current | int16 | 10 | A | fast |
| 31012 / 0x7924 | `power_active_l1` | L1 inverter power | int16 | 1 | W | fast |
| 31013 / 0x7925 | `power_active_l2` | L2 inverter power | int16 | 1 | W | fast |
| 31014 / 0x7926 | `power_active_l3` | L3 inverter power | int16 | 1 | W | fast |
| 31015 / 0x7927 | `frequency` | Grid frequency | uint16 | 100 | Hz | fast |
| 31022 / 0x792E | `backup_power_l1` | L1 backup power | int16 | 1 | W | fast |
| 31023 / 0x792F | `backup_power_l2` | L2 backup power | int16 | 1 | W | fast |
| 31024 / 0x7930 | `backup_power_l3` | L3 backup power | int16 | 1 | W | fast |
| 31025 / 0x7931 | `backup_frequency` | Backup frequency | uint16 | 100 | Hz | fast |
| 31026 / 0x7932 | `grid_power_l1` | Grid power L1 | int16 | -1 | W | fast |
| 31027 / 0x7933 | `grid_power_l2` | Grid power L2 | int16 | -1 | W | fast |
| 31028 / 0x7934 | `grid_power_l3` | Grid power L3 | int16 | -1 | W | fast |
| 31029 / 0x7935 | `load_power_l1` | L1 load | int16 | 1 | W | fast |
| 31030 / 0x7936 | `load_power_l2` | L2 load | int16 | 1 | W | fast |
| 31031 / 0x7937 | `load_power_l3` | L3 load | int16 | 1 | W | fast |
| 31032 / 0x7938 | `temperature` | Inverter temperature | int16 | 10 | °C | fast |
| 31033 / 0x7939 | `temperature_cabinet` | Ambient temperature | int16 | 10 | °C | fast |
| 31034 / 0x793A | `pack_voltage` | Battery voltage | uint16 | 10 | V | fast |
| 31036 / 0x793C | `battery_power` | Battery power | int16 | -1 | W | fast |
| 31037 / 0x793D | `battery_temperature` | Battery temperature | int16 | 10 | °C | fast |
| 31038 / 0x793E | `soc` | State of charge | uint16 | 1 | % | fast |
| 31041 / 0x7941 | `vendor_state` | State code | uint16 | 1 | — | fast |
| 32000 / 0x7D00 | `energy_active_generated` | PV energy (total) | uint32 | 0.01 | Wh | energy |
| 32002 / 0x7D02 | `energy_today` | PV energy today | uint16 | 0.01 | Wh | energy |
| 32003 / 0x7D03 | `battery_energy_charged_total` | Charged (total) | uint32 | 0.01 | Wh | energy |
| 32006 / 0x7D06 | `battery_energy_discharged_total` | Discharged (total) | uint32 | 0.01 | Wh | energy |
| 32009 / 0x7D09 | `energy_active_export` | Exported to the grid | uint32 | 0.01 | Wh | energy |
| 32011 / 0x7D0B | `grid_energy_export_today` | Exported today | uint16 | 0.01 | Wh | energy |
| 32012 / 0x7D0C | `energy_active_import` | Drawn from the grid | uint32 | 0.01 | Wh | energy |
| 32014 / 0x7D0E | `grid_energy_import_today` | Drawn today | uint16 | 0.01 | Wh | energy |
| 32015 / 0x7D0F | `inverter_output_energy_total` | Inverter output (total) | uint32 | 0.01 | Wh | energy |
| 32017 / 0x7D11 | `inverter_output_energy_today` | Inverter output today | uint16 | 0.01 | Wh | energy |
| 32018 / 0x7D12 | `inverter_input_energy_total` | Inverter input (total) | uint32 | 0.01 | Wh | energy |
| 32020 / 0x7D14 | `inverter_input_energy_today` | Inverter input today | uint16 | 0.01 | Wh | energy |
| 32021 / 0x7D15 | `load_energy_total` | Load energy (total) | uint32 | 0.01 | Wh | energy |
| 32023 / 0x7D17 | `load_energy_today` | Load energy today | uint16 | 0.01 | Wh | energy |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `power_active_total` | `power_active_total` | `power_active_l1 + power_active_l2 + power_active_l3` | — |
| `power_grid` | `power_grid` | `grid_power_l1 + grid_power_l2 + grid_power_l3` | — |
| `power_load` | `power_load` | `0 - (load_power_l1 + load_power_l2 + load_power_l3)` | — |
| `power_pv` | `power_pv` | `power_dc_mppt1 + power_dc_mppt2` | — |

## FoxESS H3 Smart / H3 Pro hybrid inverter

**id** `foxess_h3_smart_pro` · **vendor** FoxESS · **model** H3 Smart, H3 Pro (and rebadged versions, for example A-Tronix AX Plus) · **version** 0.1.0 · **registers** 72

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** FoxESS 'FOX Inverter Modbus definition' V1.05.04.00, 2025-12-15 (copy: https://github.com/wimb0/home-assistant-nextenergy-battery-modbus); cross-read against nathanmarlor/foxess_modbus (https://github.com/nathanmarlor/foxess_modbus) and evcc template fox-ess-h3-smart (https://github.com/evcc-io/evcc). Not yet tried on a device.

> FoxESS three phase hybrid inverters of the H3 Smart and H3 Pro series, read-only: status, four PV inputs, AC voltages, currents and power, house load, backup output, battery, grid meter, total and daily energy. This is the register map of FoxESS's current Modbus document; the older H3 and the H1 have other registers (templates foxess_h3_hybrid and foxess_h1_hybrid). The document's register numbers are protocol addresses, used as they are; function code 3, 32 bit values high word first. Connection: RS485 (9600 8N1) or the inverter's LAN port with Modbus TCP on port 502; unit ID 247 (factory setting). Signs: Fox counts + for battery discharge and for feed-in; both are inverted here to + charging and + import, and the load to - consuming. The H3 Smart answers the battery management registers (37609-37620 and 37632-37636) only one at a time, so each has a poll group of its own. H3 Pro models have up to six PV inputs; inputs 5 and 6 are not read here. Battery values come from battery 1; battery_power is both batteries together.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 30000 / 0x7530 | `model` | Model | string:16 | 1 | — | static |
| 36001 / 0x8CA1 | `master_version` | Master firmware | uint16 | 1 | — | static3 |
| 36003 / 0x8CA3 | `manager_version` | Manager firmware | uint16 | 1 | — | static3 |
| 37611 / 0x92EB | `battery_temperature` | Battery temperature | int16 | 10 | °C | bms_temp |
| 37612 / 0x92EC | `soc` | State of charge | uint16 | 1 | % | bms_soc |
| 37619 / 0x92F3 | `max_cell_voltage` | Highest cell voltage | uint16 | 1000 | V | bms_cell_max |
| 37620 / 0x92F4 | `min_cell_voltage` | Lowest cell voltage | uint16 | 1000 | V | bms_cell_min |
| 37632 / 0x9300 | `energy_remaining` | Remaining energy | uint16 | 0.1 | Wh | bms_energy |
| 38814 / 0x979E | `power_grid` | Grid power | int32 | -10 | W | fast |
| 38816 / 0x97A0 | `grid_power_l1` | Grid power L1 | int32 | -10 | W | fast |
| 38818 / 0x97A2 | `grid_power_l2` | Grid power L2 | int32 | -10 | W | fast |
| 38820 / 0x97A4 | `grid_power_l3` | Grid power L3 | int32 | -10 | W | fast |
| 39018 / 0x986A | `serial` | Serial number | string:16 | 1 | — | static2 |
| 39063 / 0x9897 | `state_1` | Inverter status | uint16 | 1 | — | normal |
| 39065 / 0x9899 | `off_grid` | Off-grid flag | uint32 | 1 | — | normal |
| 39067 / 0x989B | `alarm_1` | Alarm 1 | uint16 | 1 | — | normal |
| 39068 / 0x989C | `alarm_2` | Alarm 2 | uint16 | 1 | — | normal |
| 39069 / 0x989D | `alarm_3` | Alarm 3 | uint16 | 1 | — | normal |
| 39070 / 0x989E | `voltage_dc_mppt1` | PV1 voltage | int16 | 10 | V | fast |
| 39071 / 0x989F | `current_dc_mppt1` | PV1 current | int16 | 100 | A | fast |
| 39072 / 0x98A0 | `voltage_dc_mppt2` | PV2 voltage | int16 | 10 | V | fast |
| 39073 / 0x98A1 | `current_dc_mppt2` | PV2 current | int16 | 100 | A | fast |
| 39074 / 0x98A2 | `voltage_dc_mppt3` | PV3 voltage | int16 | 10 | V | fast |
| 39075 / 0x98A3 | `current_dc_mppt3` | PV3 current | int16 | 100 | A | fast |
| 39076 / 0x98A4 | `voltage_dc_mppt4` | PV4 voltage | int16 | 10 | V | fast |
| 39077 / 0x98A5 | `current_dc_mppt4` | PV4 current | int16 | 100 | A | fast |
| 39123 / 0x98D3 | `voltage_l1_n` | L1-N voltage | int16 | 10 | V | fast |
| 39124 / 0x98D4 | `voltage_l2_n` | L2-N voltage | int16 | 10 | V | fast |
| 39125 / 0x98D5 | `voltage_l3_n` | L3-N voltage | int16 | 10 | V | fast |
| 39126 / 0x98D6 | `current_l1` | L1 inverter current | int32 | 1000 | A | fast |
| 39128 / 0x98D8 | `current_l2` | L2 inverter current | int32 | 1000 | A | fast |
| 39130 / 0x98DA | `current_l3` | L3 inverter current | int32 | 1000 | A | fast |
| 39134 / 0x98DE | `power_active_total` | Inverter power | int32 | 1 | W | fast |
| 39136 / 0x98E0 | `power_reactive_total` | Inverter reactive power | int32 | 1 | var | fast |
| 39139 / 0x98E3 | `frequency` | Grid frequency | int16 | 100 | Hz | fast |
| 39141 / 0x98E5 | `temperature` | Internal temperature | int16 | 10 | °C | fast |
| 39201 / 0x9921 | `backup_voltage_l1` | L1 backup voltage | uint16 | 10 | V | fast |
| 39202 / 0x9922 | `backup_voltage_l2` | L2 backup voltage | uint16 | 10 | V | fast |
| 39203 / 0x9923 | `backup_voltage_l3` | L3 backup voltage | uint16 | 10 | V | fast |
| 39210 / 0x992A | `backup_power_l1` | L1 backup power | int32 | 1 | W | fast |
| 39212 / 0x992C | `backup_power_l2` | L2 backup power | int32 | 1 | W | fast |
| 39214 / 0x992E | `backup_power_l3` | L3 backup power | int32 | 1 | W | fast |
| 39219 / 0x9933 | `load_power_l1` | L1 load | int32 | 1 | W | fast |
| 39221 / 0x9935 | `load_power_l2` | L2 load | int32 | 1 | W | fast |
| 39223 / 0x9937 | `load_power_l3` | L3 load | int32 | 1 | W | fast |
| 39225 / 0x9939 | `power_load` | House load | int32 | -1 | W | fast |
| 39227 / 0x993B | `pack_voltage` | Battery 1 voltage | int16 | 10 | V | fast |
| 39228 / 0x993C | `battery_current` | Battery 1 current | int32 | -1000 | A | fast |
| 39237 / 0x9945 | `battery_power` | Battery power | int32 | -1 | W | fast |
| 39248 / 0x9950 | `power_active_l1` | L1 inverter power | int32 | 1 | W | fast |
| 39250 / 0x9952 | `power_active_l2` | L2 inverter power | int32 | 1 | W | fast |
| 39252 / 0x9954 | `power_active_l3` | L3 inverter power | int32 | 1 | W | fast |
| 39279 / 0x996F | `power_dc_mppt1` | PV1 power | int32 | 1 | W | fast |
| 39281 / 0x9971 | `power_dc_mppt2` | PV2 power | int32 | 1 | W | fast |
| 39283 / 0x9973 | `power_dc_mppt3` | PV3 power | int32 | 1 | W | fast |
| 39285 / 0x9975 | `power_dc_mppt4` | PV4 power | int32 | 1 | W | fast |
| 39601 / 0x9AB1 | `energy_active_generated` | PV energy (total) | uint32 | 0.1 | Wh | energy |
| 39603 / 0x9AB3 | `energy_today` | PV energy today | uint32 | 0.1 | Wh | energy |
| 39605 / 0x9AB5 | `battery_energy_charged_total` | Charged (total) | uint32 | 0.1 | Wh | energy |
| 39607 / 0x9AB7 | `battery_energy_charged_today` | Charged today | uint32 | 0.1 | Wh | energy |
| 39609 / 0x9AB9 | `battery_energy_discharged_total` | Discharged (total) | uint32 | 0.1 | Wh | energy |
| 39611 / 0x9ABB | `battery_energy_discharged_today` | Discharged today | uint32 | 0.1 | Wh | energy |
| 39613 / 0x9ABD | `energy_active_export` | Exported to the grid | uint32 | 0.1 | Wh | energy |
| 39615 / 0x9ABF | `grid_energy_export_today` | Exported today | uint32 | 0.1 | Wh | energy |
| 39617 / 0x9AC1 | `energy_active_import` | Drawn from the grid | uint32 | 0.1 | Wh | energy |
| 39619 / 0x9AC3 | `grid_energy_import_today` | Drawn today | uint32 | 0.1 | Wh | energy |
| 39621 / 0x9AC5 | `inverter_output_energy_total` | Inverter output (total) | uint32 | 0.1 | Wh | energy |
| 39623 / 0x9AC7 | `inverter_output_energy_today` | Inverter output today | uint32 | 0.1 | Wh | energy |
| 39625 / 0x9AC9 | `inverter_input_energy_total` | Inverter input (total) | uint32 | 0.1 | Wh | energy |
| 39627 / 0x9ACB | `inverter_input_energy_today` | Inverter input today | uint32 | 0.1 | Wh | energy |
| 39629 / 0x9ACD | `load_energy_total` | Load energy (total) | uint32 | 0.1 | Wh | energy |
| 39631 / 0x9ACF | `load_energy_today` | Load energy today | uint32 | 0.1 | Wh | energy |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `power_pv` | `power_pv` | `power_dc_mppt1 + power_dc_mppt2 + power_dc_mppt3 + power_dc_mppt4` | — |

## Fronius Smart Meter 65A-3 (RTU)

**id** `fronius_smart_meter_65a` · **vendor** Fronius · **model** Smart Meter 65A-3 · **version** 1.0.0 · **registers** 30

- **Transport:** FC03 (read holding registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** Field-verified against a physical Fronius Smart Meter 65A-3 over Modbus RTU (2026-08-11): |P|<=S per phase, S^2~=P^2+Q^2, PF=P/S, Freq=50Hz.

> Fronius Smart Meter 65A-3, 3-phase, wired DIRECTLY to your own RS-485 line (Modbus RTU, or an RTU-over-TCP serial bridge). Register map field-verified against the physical meter: INT32 low-word-first (CDAB), holding registers from address 0. Use this ONLY for a direct serial connection to the meter itself. If the meter hangs off a Fronius DataManager/datalogger (the usual PV-system wiring, meter at unit 240), use the separate 'Fronius SunSpec meter (int+SF, via datalogger)' template instead: same hardware, completely different register map.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `voltage_l1_n` | Voltage L1-N | int32 | 10.0 | V | realtime |
| 2 / 0x0002 | `voltage_l2_n` | Voltage L2-N | int32 | 10.0 | V | realtime |
| 4 / 0x0004 | `voltage_l3_n` | Voltage L3-N | int32 | 10.0 | V | realtime |
| 6 / 0x0006 | `voltage_l1_l2` | Voltage L1-L2 | int32 | 10.0 | V | realtime |
| 8 / 0x0008 | `voltage_l2_l3` | Voltage L2-L3 | int32 | 10.0 | V | realtime |
| 10 / 0x000A | `voltage_l3_l1` | Voltage L3-L1 | int32 | 10.0 | V | realtime |
| 11 / 0x000B | `model_id` | Meter model id | uint16 | 1.0 | — | slow |
| 12 / 0x000C | `current_l1` | Current L1 | int32 | 1000.0 | A | realtime |
| 14 / 0x000E | `current_l2` | Current L2 | int32 | 1000.0 | A | realtime |
| 16 / 0x0010 | `current_l3` | Current L3 | int32 | 1000.0 | A | realtime |
| 18 / 0x0012 | `power_active_l1` | Active Power L1 | int32 | 10.0 | W | realtime |
| 20 / 0x0014 | `power_active_l2` | Active Power L2 | int32 | 10.0 | W | realtime |
| 22 / 0x0016 | `power_active_l3` | Active Power L3 | int32 | 10.0 | W | realtime |
| 24 / 0x0018 | `power_apparent_l1` | Apparent Power L1 | int32 | 10.0 | VA | normal |
| 26 / 0x001A | `power_apparent_l2` | Apparent Power L2 | int32 | 10.0 | VA | normal |
| 28 / 0x001C | `power_apparent_l3` | Apparent Power L3 | int32 | 10.0 | VA | normal |
| 30 / 0x001E | `power_reactive_l1` | Reactive Power L1 | int32 | 10.0 | var | normal |
| 32 / 0x0020 | `power_reactive_l2` | Reactive Power L2 | int32 | 10.0 | var | normal |
| 34 / 0x0022 | `power_reactive_l3` | Reactive Power L3 | int32 | 10.0 | var | normal |
| 36 / 0x0024 | `voltage_ln_avg` | Voltage L-N sys | int32 | 10.0 | V | normal |
| 38 / 0x0026 | `voltage_ll_avg` | Voltage L-L sys | int32 | 10.0 | V | normal |
| 40 / 0x0028 | `power_active_total` | Active Power Total | int32 | 10.0 | W | realtime |
| 42 / 0x002A | `power_apparent_total` | Apparent Power Total | int32 | 10.0 | VA | normal |
| 44 / 0x002C | `power_reactive_total` | Reactive Power Total | int32 | 10.0 | var | normal |
| 49 / 0x0031 | `frequency` | Frequency | uint16 | 10.0 | Hz | normal |
| 51 / 0x0033 | `power_factor_total` | Power Factor sys | int16 | 1000.0 | — | normal |
| 52 / 0x0034 | `energy_active_import` | Energy Import Total | int32 | 0.01 | Wh | slow |
| 78 / 0x004E | `energy_active_export` | Energy Export Total | int32 | 0.01 | Wh | slow |
| 4096 / 0x1000 | `firmware_rev` | Firmware / revision | uint16 | 1.0 | — | slow |
| 20480 / 0x5000 | `serial` | Serial / ID (ASCII) | string:7 | 1.0 | — | slow |

## Fronius inverter (Solar API / HTTP-JSON)

**id** `fronius_solar_api_inverter` · **vendor** — · **model** — · **version** — · **registers** 7

- **Transport:** HTTP/JSON — values by `json_path`

> ONE HTTP request per inverter to the DataManager's Solar API (GetInverterRealtimeData.cgi?Scope=Device&DeviceId=${unit_id}&DataCollection=CommonInverterData).

Measured on a DataManager: 54 ms median per call (25 calls, worst 197 ms) against 1945-2376 ms for a single Modbus read of the same box, and those calls over live Modbus polling caused zero overruns and left Modbus latency unchanged - the web server answers from the cache it fills off its own RS-485 side. That cache refreshes about every 2.6 s, so polling faster than 5 s buys nothing real.

This collection carries ONE ac voltage and ONE ac current, not per phase: the per-phase values live in a different collection (3PInverterData) and would cost a second request. They stay on Modbus, together with the four things the Solar API cannot give at all - power factor, reactive and apparent power, the SunSpec event flags, and the per-string MPPT block.

NIGHT BEHAVIOUR, measured: when an inverter stops producing, the DataManager OMITS PAC, FAC, UAC and IAC from the response entirely — it does not return them as zero, and the call still succeeds with Status.Code 0. Only UDC, IDC and the energy counters remain. So this source simply stops offering those fields at dusk, which is correct and needs no special handling: under the source model a field nobody offers falls to whichever source still does, and a SunSpec source beside this one keeps supplying them all night. Do not 'fix' the absence by defaulting them to zero — a fabricated zero is indistinguishable from a real one.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `power_active_total` | Total active power | float | 1 | W | realtime |
| 2 / 0x0002 | `frequency` | Frequency | float | 1 | Hz | realtime |
| 3 / 0x0003 | `voltage_ln_avg` | AC voltage | float | 1 | V | realtime |
| 4 / 0x0004 | `current_total` | Total AC current | float | 1 | A | realtime |
| 5 / 0x0005 | `voltage_dc` | DC voltage | float | 1 | V | realtime |
| 6 / 0x0006 | `current_dc` | DC current | float | 1 | A | realtime |
| 7 / 0x0007 | `energy_active_generated` | Total energy generated | float | 1 | Wh | normal |

## Fronius inverter, per-phase AC (Solar API / HTTP-JSON)

**id** `fronius_solar_api_inverter_3p` · **vendor** — · **model** — · **version** — · **registers** 6

- **Transport:** HTTP/JSON — values by `json_path`

> ONE HTTP request per inverter to the DataManager's Solar API (GetInverterRealtimeData.cgi?Scope=Device&DeviceId=${unit_id}&DataCollection=3PInverterData): the three line-to-neutral voltages and the three phase currents that CommonInverterData does not carry.

Why a second source (2026-09-14): an over-voltage rule needs max(L1, L2, L3) soon. On SunSpec those live in the 'normal' block, and four inverters sharing one datalogger can need 21-33 s to sweep that block. This call costs the web server ~54 ms and does not touch the Modbus side, so the phase voltages arrive every 5 s and the SunSpec block can slow to 60 s for the things only it carries (PF, VA/var, event flags, temperatures, MPPT).

The addresses are the SunSpec model-101/103 addresses of the same points on purpose: the field's identity (HA unique_id, InfluxDB address tag) does not change with the source that happens to own it. Declare this source BEFORE the SunSpec one so it owns the six fields; keep stale_after_s so SunSpec fills them when the DataManager's web server stalls or sleeps at night.

NIGHT: like CommonInverterData, the DataManager omits UAC_*/IAC_* once the inverter stops producing (the call still succeeds); the fields then fall to the SunSpec source. Do not default them to zero.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 40072 / 0x9C88 | `current_l1` | L1 current | float | 1 | A | realtime |
| 40073 / 0x9C89 | `current_l2` | L2 current | float | 1 | A | realtime |
| 40074 / 0x9C8A | `current_l3` | L3 current | float | 1 | A | realtime |
| 40079 / 0x9C8F | `voltage_l1_n` | L1-N voltage | float | 1 | V | realtime |
| 40080 / 0x9C90 | `voltage_l2_n` | L2-N voltage | float | 1 | V | realtime |
| 40081 / 0x9C91 | `voltage_l3_n` | L3-N voltage | float | 1 | V | realtime |

## Fronius Smart Meter (Solar API / HTTP-JSON)

**id** `fronius_solar_api_meter` · **vendor** — · **model** — · **version** — · **registers** 31

- **Transport:** HTTP/JSON — values by `json_path`

> ONE HTTP request per poll to the Fronius DataManager's Solar API: GetMeterRealtimeData.cgi?Scope=Device&DeviceId=<id>. Built from a real capture (2026-10-22: DataManager card SW 3.34.1-5, Smart Meter TS 5kA-3, meter id 1). Use it when the meter cannot be read over Modbus; with Modbus available, fronius_sunspec_meter carries more (per-phase energies, average voltages).

LOAD ON THE DATALOGGER: every register is in one poll group, so the meter costs exactly one GET per interval: 12 requests/min at the default 5 s, 30/min at 2 s. The inverters and the site poll the same web server, and the DataManager refreshes its values only about every 2.5 s, so polling faster than 5 s buys nothing. Keep it at 5 s or slower.

THE ID IN THE URL is the meter's Solar API id, as discovery reports it (1 on the captured installation, not 0). It is written into the URL literally; the unit stays the meter's Modbus address (240), so the device id and its history do not change when the meter moves between HTTP and Modbus. Do not put ${unit_id} in this source's URL: with unit 240 it would ask for DeviceId=240 and get nothing.

SIGNS: power_active_total > 0 is import from the grid, < 0 is export. energy_active_import is the Consumed counter, energy_active_export the Produced one. Power factor is a ±1 fraction as the meter gives it, negative while importing.

The addresses are the SunSpec model-203 addresses of the same points (as in fronius_sunspec_meter), so a field keeps its identity (HA unique_id, InfluxDB series) whichever way the meter is read. Model and serial are text and cannot be read over this path. A GEN24 / Tauro datalogger names its meter fields differently (SMARTMETER_*) and needs its own template.

NIGHT: the DataManager sleeps at night; the source goes offline like the other Solar API sources. No field is defaulted to zero.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 40071 / 0x9C87 | `current_total` | Total / sum current | float | 1 | A | realtime |
| 40072 / 0x9C88 | `current_l1` | L1 current | float | 1 | A | realtime |
| 40073 / 0x9C89 | `current_l2` | L2 current | float | 1 | A | realtime |
| 40074 / 0x9C8A | `current_l3` | L3 current | float | 1 | A | realtime |
| 40077 / 0x9C8D | `voltage_l1_n` | L1–N RMS voltage | float | 1 | V | realtime |
| 40078 / 0x9C8E | `voltage_l2_n` | L2–N RMS voltage | float | 1 | V | realtime |
| 40079 / 0x9C8F | `voltage_l3_n` | L3–N RMS voltage | float | 1 | V | realtime |
| 40081 / 0x9C91 | `voltage_l1_l2` | L1–L2 line voltage | float | 1 | V | realtime |
| 40082 / 0x9C92 | `voltage_l2_l3` | L2–L3 line voltage | float | 1 | V | realtime |
| 40083 / 0x9C93 | `voltage_l3_l1` | L3–L1 line voltage | float | 1 | V | realtime |
| 40085 / 0x9C95 | `frequency` | Grid frequency | float | 1 | Hz | realtime |
| 40087 / 0x9C97 | `power_active_total` | Total active power | float | 1 | W | realtime |
| 40088 / 0x9C98 | `power_active_l1` | L1 active power | float | 1 | W | realtime |
| 40089 / 0x9C99 | `power_active_l2` | L2 active power | float | 1 | W | realtime |
| 40090 / 0x9C9A | `power_active_l3` | L3 active power | float | 1 | W | realtime |
| 40092 / 0x9C9C | `power_apparent_total` | Total apparent power | float | 1 | VA | realtime |
| 40093 / 0x9C9D | `power_apparent_l1` | L1 apparent power | float | 1 | VA | realtime |
| 40094 / 0x9C9E | `power_apparent_l2` | L2 apparent power | float | 1 | VA | realtime |
| 40095 / 0x9C9F | `power_apparent_l3` | L3 apparent power | float | 1 | VA | realtime |
| 40097 / 0x9CA1 | `power_reactive_total` | Total reactive power | float | 1 | var | realtime |
| 40098 / 0x9CA2 | `power_reactive_l1` | L1 reactive power | float | 1 | var | realtime |
| 40099 / 0x9CA3 | `power_reactive_l2` | L2 reactive power | float | 1 | var | realtime |
| 40100 / 0x9CA4 | `power_reactive_l3` | L3 reactive power | float | 1 | var | realtime |
| 40102 / 0x9CA6 | `power_factor_total` | System power factor | float | 1 | — | realtime |
| 40103 / 0x9CA7 | `power_factor_l1` | L1 power factor | float | 1 | — | realtime |
| 40104 / 0x9CA8 | `power_factor_l2` | L2 power factor | float | 1 | — | realtime |
| 40105 / 0x9CA9 | `power_factor_l3` | L3 power factor | float | 1 | — | realtime |
| 40107 / 0x9CAB | `energy_active_export` | Total exported active energy | float | 1 | Wh | realtime |
| 40115 / 0x9CB3 | `energy_active_import` | Total imported active energy | float | 1 | Wh | realtime |
| 40200 / 0x9D08 | `energy_reactive_import` | Total reactive energy, consumed | float | 1 | varh | realtime |
| 40201 / 0x9D09 | `energy_reactive_export` | Total reactive energy, produced | float | 1 | varh | realtime |

## Fronius installation (Solar API site totals)

**id** `fronius_solar_api_site` · **vendor** — · **model** — · **version** — · **registers** 9

- **Transport:** HTTP/JSON — values by `json_path`

> The whole INSTALLATION in one call — GetPowerFlowRealtimeData.fcgi — not a device on a bus.

Measured on a DataManager: 89 ms per call, and the values behind it refresh every 2.5-3.3 s. Polling faster than about 2 s returns the same number twice; the datalogger polls its own RS-485 side on its own rhythm and we cannot outrun it.

What makes this worth a source of its own: house load, autonomy and self-consumption are NOT derivable from the inverters. Nothing in an inverter's register map knows what the house consumed. Sum the inverters and you get generation; you still cannot say how much of it stayed on site.

Grid and battery power ship UNTICKED. A meter wired at the grid connection reports the same flow first-hand and faster (measured: 1.1 s against 2.5 s here), so taking it from the site view would be a slower second copy. Tick them only when there is no such meter.

Sign convention follows the source: grid negative while exporting, battery negative while charging. Flipping it would make our number disagree with the inverter's own display.

The URL carries no ${unit_id}: an installation is one thing, so this group holds exactly one unit.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `power_pv` | PV generation | float | 1 | W | realtime |
| 2 / 0x0002 | `power_load` | Load seen by Fronius (− consuming) | float | 1 | W | realtime |
| 3 / 0x0003 | `power_grid` | Grid power | float | 1 | W | realtime |
| 4 / 0x0004 | `power_battery` | Battery power | float | 1 | W | realtime |
| 5 / 0x0005 | `autonomy` | Autonomy | float | 1 | % | realtime |
| 6 / 0x0006 | `self_consumption` | Self-consumption | float | 1 | % | realtime |
| 7 / 0x0007 | `energy_today` | Energy today | float | 1 | Wh | normal |
| 8 / 0x0008 | `energy_year` | Energy this year | float | 1 | Wh | normal |
| 9 / 0x0009 | `energy_lifetime` | Energy lifetime | float | 1 | Wh | normal |

## Fronius SunSpec inverter (int+SF, via datalogger)

**id** `fronius_sunspec_inverter` · **vendor** Fronius · **model** Symo / Primo / Eco (SunSpec 103) · **version** 2.3.2 · **registers** 69

- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** SunSpec Information Models (int+SF); register map verified live against a production Fronius fleet (raw-frame decode parity, 2026-09-11)

> Fronius inverter read THROUGH its DataManager/datalogger over Modbus TCP, in the SunSpec int + scale-factor register mode (models 1/103/160: AC block, DC block, temperatures, status/events, per-string MPPT, identity). Registers are CANONICAL: this device publishes the same topics/fields/measurements as every other MBG device (power/active/total, dc/power, mppt/1/power …); a legacy SunSpec-name tree (…/W, …/PhVphA) is available via mqtt.compat_aliases. Use this when the datalogger's Modbus TCP slave is enabled and set to 'int+SF' (the Fronius default). For SEVERAL inverters behind one datalogger, add a `endpoints:` entry with this template and the unit IDs (1, 2, ...) — each unit becomes its own device. CAUTION: dataloggers serve only a few concurrent Modbus clients; if another system polls the same datalogger, keep poll intervals modest (10-15 s) or reduce the number of units read in parallel. Power factor is normalized to the ±1 fraction every other gateway device publishes (SunSpec reports it as a percentage, so the map carries scale: 100 on top of the dynamic scale factor). The operating state is also shipped decoded: status/text (vendor wording), status/alarm and status/active are derived measurements the template brings with it, so every unit of an endpoint speaks the same status without anyone retyping a formula. Register selection is what this hardware actually answers: the model-103 DC current/voltage and every temperature point (cabinet, heatsink, transformer, other, and both MPPT probes) read the SunSpec not-implemented sentinel on a Symo and are left out of the curated set — they stay in the map, selectable, for models that do implement them. The MPPT block sits 135 registers past the AC block, so it can never share a read with it; it polls on its own slower cadence instead of making every AC sweep cost two transactions.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 40004 / 0x9C44 | `manufacturer` | Device manufacturer | string:16 | 1 | — | static |
| 40020 / 0x9C54 | `model` | Device model name | string:16 | 1 | — | static |
| 40052 / 0x9C74 | `serial` | Meter serial / identification | string:16 | 1 | — | static |
| 40071 / 0x9C87 | `current_total` | Total / sum current | uint16 | 1 | A | normal |
| 40072 / 0x9C88 | `current_l1` | L1 current | uint16 | 1 | A | normal |
| 40073 / 0x9C89 | `current_l2` | L2 current | uint16 | 1 | A | normal |
| 40074 / 0x9C8A | `current_l3` | L3 current | uint16 | 1 | A | normal |
| 40075 / 0x9C8B | `a_sf` | A Scale Factor | int16 | 1 | — | normal |
| 40076 / 0x9C8C | `voltage_l1_l2` | L1–L2 line voltage | uint16 | 1 | V | normal |
| 40077 / 0x9C8D | `voltage_l2_l3` | L2–L3 line voltage | uint16 | 1 | V | normal |
| 40078 / 0x9C8E | `voltage_l3_l1` | L3–L1 line voltage | uint16 | 1 | V | normal |
| 40079 / 0x9C8F | `voltage_l1_n` | L1–N RMS voltage | uint16 | 1 | V | normal |
| 40080 / 0x9C90 | `voltage_l2_n` | L2–N RMS voltage | uint16 | 1 | V | normal |
| 40081 / 0x9C91 | `voltage_l3_n` | L3–N RMS voltage | uint16 | 1 | V | normal |
| 40082 / 0x9C92 | `v_sf` | V Scale Factor | int16 | 1 | — | normal |
| 40083 / 0x9C93 | `power_active_total` | Total active power | int16 | 1 | W | normal |
| 40084 / 0x9C94 | `w_sf` | W Scale Factor | int16 | 1 | — | normal |
| 40085 / 0x9C95 | `frequency` | Grid frequency | uint16 | 1 | Hz | normal |
| 40086 / 0x9C96 | `hz_sf` | HZ Scale Factor | int16 | 1 | — | normal |
| 40087 / 0x9C97 | `power_apparent_total` | Total apparent power | int16 | 1 | VA | normal |
| 40088 / 0x9C98 | `va_sf` | VA Scale Factor | int16 | 1 | — | normal |
| 40089 / 0x9C99 | `power_reactive_total` | Total reactive power | int16 | 1 | var | normal |
| 40090 / 0x9C9A | `var_sf` | VAR Scale Factor | int16 | 1 | — | normal |
| 40091 / 0x9C9B | `power_factor_total` | System power factor | int16 | 100 | — | normal |
| 40092 / 0x9C9C | `pf_sf` | PF Scale Factor | int16 | 1 | — | normal |
| 40093 / 0x9C9D | `energy_active_generated` | Lifetime generated active energy | uint32 | 1 | Wh | normal |
| 40095 / 0x9C9F | `wh_sf` | WH Scale Factor | int16 | 1 | — | normal |
| 40096 / 0x9CA0 | `current_dc` | DC bus current | uint16 | 1 | A | normal |
| 40097 / 0x9CA1 | `dca_sf` | DCA Scale Factor | int16 | 1 | — | normal |
| 40098 / 0x9CA2 | `voltage_dc` | DC bus voltage | uint16 | 1 | V | normal |
| 40099 / 0x9CA3 | `dcv_sf` | DCV Scale Factor | int16 | 1 | — | normal |
| 40100 / 0x9CA4 | `power_dc` | DC bus power | int16 | 1 | W | normal |
| 40101 / 0x9CA5 | `dcw_sf` | DCW Scale Factor | int16 | 1 | — | normal |
| 40102 / 0x9CA6 | `temperature_cabinet` | Cabinet temperature | int16 | 1 | °C | normal |
| 40103 / 0x9CA7 | `temperature_heatsink` | Heatsink temperature | int16 | 1 | °C | normal |
| 40104 / 0x9CA8 | `temperature_transformer` | Transformer temperature | int16 | 1 | °C | normal |
| 40105 / 0x9CA9 | `temperature_other` | Other/auxiliary temperature | int16 | 1 | °C | normal |
| 40106 / 0x9CAA | `tmp_sf` | TMP Scale Factor | int16 | 1 | — | normal |
| 40107 / 0x9CAB | `operating_state` | Operating state code (e.g. SunSpec St) | uint16 | 1 | — | normal |
| 40108 / 0x9CAC | `vendor_state` | Vendor-specific state code | uint16 | 1 | — | normal |
| 40109 / 0x9CAD | `event_flags_1` | Standard event flags word 1 | uint32 | 1 | — | normal |
| 40111 / 0x9CAF | `event_flags_2` | Standard event flags word 2 | uint32 | 1 | — | normal |
| 40113 / 0x9CB1 | `vendor_event_flags_1` | Vendor event flags word 1 | uint32 | 1 | — | normal |
| 40115 / 0x9CB3 | `vendor_event_flags_2` | Vendor event flags word 2 | uint32 | 1 | — | normal |
| 40117 / 0x9CB5 | `vendor_event_flags_3` | Vendor event flags word 3 | uint32 | 1 | — | normal |
| 40119 / 0x9CB7 | `vendor_event_flags_4` | Vendor event flags word 4 | uint32 | 1 | — | normal |
| 40227 / 0x9D23 | `controls_model_id` | SunSpec model id (123) | uint16 | 1 | — | controls |
| 40231 / 0x9D27 | `controls_connected` | Connected (model 123) | uint16 | 1 | — | controls |
| 40232 / 0x9D28 | `power_limit_pct` | Active power limit | uint16 | 1 | % | controls |
| 40233 / 0x9D29 | `power_limit_win_s` | Power limit window | uint16 | 1 | s | controls |
| 40234 / 0x9D2A | `power_limit_revert_s` | Power limit reverts after | uint16 | 1 | s | controls |
| 40235 / 0x9D2B | `power_limit_ramp_s` | Power limit ramp time | uint16 | 1 | s | controls |
| 40236 / 0x9D2C | `power_limit_enabled` | Power limit enabled | uint16 | 1 | — | controls |
| 40250 / 0x9D3A | `wmaxlimpct_sf` | WMaxLimPct Scale Factor | int16 | 1 | — | controls |
| 40255 / 0x9D3F | `dca_mppt_sf` | DCA MPPT Scale Factor | int16 | 1 | — | slow |
| 40256 / 0x9D40 | `dcv_mppt_sf` | DCV MPPT Scale Factor | int16 | 1 | — | slow |
| 40257 / 0x9D41 | `dcw_mppt_sf` | DCW MPPT Scale Factor | int16 | 1 | — | slow |
| 40258 / 0x9D42 | `dcwh_mppt_sf` | DCWH MPPT Scale Factor | int16 | 1 | — | slow |
| 40261 / 0x9D45 | `mppt_modules` | Number of MPPT modules/strings | uint16 | 1 | — | slow |
| 40272 / 0x9D50 | `current_dc_mppt1` | MPPT string 1 DC current | uint16 | 1 | A | slow |
| 40273 / 0x9D51 | `voltage_dc_mppt1` | MPPT string 1 DC voltage | uint16 | 1 | V | slow |
| 40274 / 0x9D52 | `power_dc_mppt1` | MPPT string 1 DC power | uint16 | 1 | W | slow |
| 40275 / 0x9D53 | `energy_dc_mppt1` | MPPT string 1 lifetime DC energy | uint32 | 1 | Wh | slow |
| 40279 / 0x9D57 | `temperature_mppt1` | MPPT string 1 temperature | int16 | 1 | °C | normal |
| 40292 / 0x9D64 | `current_dc_mppt2` | MPPT string 2 DC current | uint16 | 1 | A | slow |
| 40293 / 0x9D65 | `voltage_dc_mppt2` | MPPT string 2 DC voltage | uint16 | 1 | V | slow |
| 40294 / 0x9D66 | `power_dc_mppt2` | MPPT string 2 DC power | uint16 | 1 | W | slow |
| 40295 / 0x9D67 | `energy_dc_mppt2` | MPPT string 2 lifetime DC energy | uint32 | 1 | Wh | slow |
| 40299 / 0x9D6B | `temperature_mppt2` | MPPT string 2 temperature | int16 | 1 | °C | normal |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `operating_state` | 13 states |
| `status_alarm` | `status/alarm` | `1 if (operating_state == 5 or operating_state == 7 or operating_state == 9 or operating_state == 10 or operating_state == 11 or operating_state == 13) else 0` | — |
| `status_active` | `status/active` | `1 if (operating_state == 4 or operating_state == 5) else 0` | — |

## Fronius SunSpec meter (int+SF, via datalogger)

**id** `fronius_sunspec_meter` · **vendor** Fronius · **model** Smart Meter 63A/50kA (SunSpec 203) · **version** 2.1.0 · **registers** 48

- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** SunSpec Information Models (int+SF); register map verified live against a production Fronius fleet (raw-frame decode parity, 2026-09-11)

> Fronius Smart Meter read THROUGH the DataManager/datalogger over Modbus TCP (SunSpec model 203, int + scale factor; full 3-phase set + per-phase import/export energies). Registers are CANONICAL (voltage/l1_n, power/active/total, energy/active/import …) — same output shape as every other MBG meter; the legacy SunSpec-name tree is available via mqtt.compat_aliases. The meter appears on the datalogger at unit ID 240 (default; 241/242 for additional meters). Use this when the meter hangs off a Fronius datalogger — for a Smart Meter wired DIRECTLY to your own RS-485 (RTU or an RTU-TCP bridge), use the separate 'Fronius Smart Meter 65A-3 (RTU)' template instead: same hardware, completely different register map. Power factor is normalized to the ±1 fraction every other gateway device publishes (SunSpec reports it as a percentage, so the map carries scale: 100 on top of the dynamic scale factor).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 40004 / 0x9C44 | `manufacturer` | Device manufacturer | string:16 | 1 | — | static |
| 40020 / 0x9C54 | `model` | Device model name | string:16 | 1 | — | static |
| 40052 / 0x9C74 | `serial` | Meter serial / identification | string:16 | 1 | — | static |
| 40071 / 0x9C87 | `current_total` | Total / sum current | int16 | 1 | A | normal |
| 40072 / 0x9C88 | `current_l1` | L1 current | int16 | 1 | A | normal |
| 40073 / 0x9C89 | `current_l2` | L2 current | int16 | 1 | A | normal |
| 40074 / 0x9C8A | `current_l3` | L3 current | int16 | 1 | A | normal |
| 40075 / 0x9C8B | `a_sf` | A Scale Factor | int16 | 1 | — | normal |
| 40076 / 0x9C8C | `voltage_ln_avg` | Average phase-to-neutral voltage | int16 | 1 | V | normal |
| 40077 / 0x9C8D | `voltage_l1_n` | L1–N RMS voltage | int16 | 1 | V | normal |
| 40078 / 0x9C8E | `voltage_l2_n` | L2–N RMS voltage | int16 | 1 | V | normal |
| 40079 / 0x9C8F | `voltage_l3_n` | L3–N RMS voltage | int16 | 1 | V | normal |
| 40080 / 0x9C90 | `voltage_ll_avg` | Average line-to-line voltage | int16 | 1 | V | normal |
| 40081 / 0x9C91 | `voltage_l1_l2` | L1–L2 line voltage | int16 | 1 | V | normal |
| 40082 / 0x9C92 | `voltage_l2_l3` | L2–L3 line voltage | int16 | 1 | V | normal |
| 40083 / 0x9C93 | `voltage_l3_l1` | L3–L1 line voltage | int16 | 1 | V | normal |
| 40084 / 0x9C94 | `v_sf` | V Scale Factor | int16 | 1 | — | normal |
| 40085 / 0x9C95 | `frequency` | Grid frequency | int16 | 1 | Hz | normal |
| 40086 / 0x9C96 | `hz_sf` | HZ Scale Factor | int16 | 1 | — | normal |
| 40087 / 0x9C97 | `power_active_total` | Total active power | int16 | 1 | W | normal |
| 40088 / 0x9C98 | `power_active_l1` | L1 active power | int16 | 1 | W | normal |
| 40089 / 0x9C99 | `power_active_l2` | L2 active power | int16 | 1 | W | normal |
| 40090 / 0x9C9A | `power_active_l3` | L3 active power | int16 | 1 | W | normal |
| 40091 / 0x9C9B | `w_sf` | W Scale Factor | int16 | 1 | — | normal |
| 40092 / 0x9C9C | `power_apparent_total` | Total apparent power | int16 | 1 | VA | normal |
| 40093 / 0x9C9D | `power_apparent_l1` | L1 apparent power | int16 | 1 | VA | normal |
| 40094 / 0x9C9E | `power_apparent_l2` | L2 apparent power | int16 | 1 | VA | normal |
| 40095 / 0x9C9F | `power_apparent_l3` | L3 apparent power | int16 | 1 | VA | normal |
| 40096 / 0x9CA0 | `va_sf` | VA Scale Factor | int16 | 1 | — | normal |
| 40097 / 0x9CA1 | `power_reactive_total` | Total reactive power | int16 | 1 | var | normal |
| 40098 / 0x9CA2 | `power_reactive_l1` | L1 reactive power | int16 | 1 | var | normal |
| 40099 / 0x9CA3 | `power_reactive_l2` | L2 reactive power | int16 | 1 | var | normal |
| 40100 / 0x9CA4 | `power_reactive_l3` | L3 reactive power | int16 | 1 | var | normal |
| 40101 / 0x9CA5 | `var_sf` | VAR Scale Factor | int16 | 1 | — | normal |
| 40102 / 0x9CA6 | `power_factor_total` | System power factor | int16 | 100 | — | normal |
| 40103 / 0x9CA7 | `power_factor_l1` | L1 power factor | int16 | 100 | — | normal |
| 40104 / 0x9CA8 | `power_factor_l2` | L2 power factor | int16 | 100 | — | normal |
| 40105 / 0x9CA9 | `power_factor_l3` | L3 power factor | int16 | 100 | — | normal |
| 40106 / 0x9CAA | `pf_sf` | PF Scale Factor | int16 | 1 | — | normal |
| 40107 / 0x9CAB | `energy_active_export` | Total exported active energy | uint32 | 1 | Wh | normal |
| 40109 / 0x9CAD | `energy_active_export_l1` | L1 exported active energy | uint32 | 1 | Wh | normal |
| 40111 / 0x9CAF | `energy_active_export_l2` | L2 exported active energy | uint32 | 1 | Wh | normal |
| 40113 / 0x9CB1 | `energy_active_export_l3` | L3 exported active energy | uint32 | 1 | Wh | normal |
| 40115 / 0x9CB3 | `energy_active_import` | Total imported active energy | uint32 | 1 | Wh | normal |
| 40117 / 0x9CB5 | `energy_active_import_l1` | L1 imported active energy | uint32 | 1 | Wh | normal |
| 40119 / 0x9CB7 | `energy_active_import_l2` | L2 imported active energy | uint32 | 1 | Wh | normal |
| 40121 / 0x9CB9 | `energy_active_import_l3` | L3 imported active energy | uint32 | 1 | Wh | normal |
| 40123 / 0x9CBB | `wh_sf` | WH Scale Factor | int16 | 1 | — | normal |

## Generator transfer (ESP32)

**id** `generator_transfer_esp` · **vendor** multibus.dev · **model** KC868-A6 · **version** 0.2.0 · **registers** 15

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** MQTT — values by `json_path` from the subscribed payload
- **Source / provenance:** https://github.com/sm26449/multi-bus-gateway-esphome

> Reads the board that moves the load from the grid to a generator and back (ESPHome, KinCony KC868-A6, an example of the ESP nodes project). Preview: compiled and simulated, never run on a panel; the two contactors must be interlocked mechanically and electrically. The board decides on its own and goes on without this gateway; from here it is watched, and a test run or a block can be asked for. Subscribe topic: the board's topic with /# (generator/transfer/#).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `transfer_state` | State | uint16 | 1 | — | push |
| 2 / 0x0002 | `fault` | Fault | uint16 | 1 | — | push |
| 3 / 0x0003 | `starts` | Generator start attempts since the board started | uint32 | 1 | — | push |
| 4 / 0x0004 | `warning` | Warning | uint16 | 1 | — | push |
| 10 / 0x000A | `grid_ok` | Grid | uint16 | 1 | — | push |
| 11 / 0x000B | `grid_side` | Grid contactor | uint16 | 1 | — | push |
| 12 / 0x000C | `gen_side` | Generator contactor | uint16 | 1 | — | push |
| 13 / 0x000D | `gen_ok` | Generator voltage | uint16 | 1 | — | push |
| 14 / 0x000E | `gen_alarm` | Generator alarm contact | uint16 | 1 | — | push |
| 15 / 0x000F | `automatic` | Selector | uint16 | 1 | — | push |
| 16 / 0x0010 | `inputs_ok` | Inputs of the board | uint16 | 1 | — | push |
| 20 / 0x0014 | `run` | Generator asked to run | uint16 | 1 | — | push |
| 21 / 0x0015 | `horn` | Horn | uint16 | 1 | — | push |
| 30 / 0x001E | `blocked` | Automatic start blocked | uint16 | 1 | — | push |
| 31 / 0x001F | `test` | Test run | uint16 | 1 | — | push |

## go-e Charger (Modbus TCP)

**id** `go_e_charger` · **vendor** go-e · **model** go-e Charger Gemini / HOMEfix / HOME+ (Modbus TCP API v2) · **version** 0.1.0 · **registers** 16

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** go-eCharger-API-v2, its Modbus document (goecharger on GitHub, read 2026-12-25). Not checked on a charger.

> go-e wallbox on its own Modbus TCP: car state, error, voltages, currents, power, session and total energy; charge at a current or pause in one command (charge_at, the one for rules). Switch Modbus on in the app first (Internet, Advanced settings). No command is enabled until you enable it on the device.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 211 / 0x00D3 | `installation_current_max` | Highest current allowed | uint16 | 1 | A | slow |
| 299 / 0x012B | `ev_current_limit` | Charging current set | uint16 | 1 | A | fast |
| 332 / 0x014C | `phase_switch_mode` | Phase switching | uint16 | 1 | — | slow |
| 337 / 0x0151 | `force_state` | Charging release | uint16 | 1 | — | fast |
| 100 / 0x0064 | `car_state` | Charger state code | uint16 | 1 | — | fast |
| 101 / 0x0065 | `cable_current_max` | Cable rating | uint16 | 1 | A | slow |
| 107 / 0x006B | `error_code` | Error | uint16 | 1 | — | fast |
| 108 / 0x006C | `voltage_l1_n` | Voltage L1 | uint32 | 1 | V | slow |
| 110 / 0x006E | `voltage_l2_n` | Voltage L2 | uint32 | 1 | V | slow |
| 112 / 0x0070 | `voltage_l3_n` | Voltage L3 | uint32 | 1 | V | slow |
| 114 / 0x0072 | `current_l1` | Current L1 | uint32 | 10 | A | fast |
| 116 / 0x0074 | `current_l2` | Current L2 | uint32 | 10 | A | fast |
| 118 / 0x0076 | `current_l3` | Current L3 | uint32 | 10 | A | fast |
| 120 / 0x0078 | `ev_power` | Charging power | uint32 | 100 | W | fast |
| 128 / 0x0080 | `ev_energy_total` | Energy in total | uint32 | 0.01 | Wh | slow |
| 132 / 0x0084 | `ev_energy_session` | Energy of this session | uint32 | 360 | Wh | slow |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `ev_status` | `ev_status` | `car_state` | 5 states |
| `ev_connected` | `ev_connected` | `1 if car_state >= 2 else 0` | — |

## GoodWe ET / EH / BT / BH hybrid inverter

**id** `goodwe_et_hybrid` · **vendor** GoodWe · **model** ET, EH, BT, BH series (high voltage battery) · **version** 0.1.0 · **registers** 66

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** GoodWe 'EMS Protocol (Read Only) for ET/EH/BH/BT Series', V1.7, 2020-02-26 (copy: https://forum.iobroker.net/assets/uploads/files/1666333836822-goodwe_modbus_protocol_hybrid_et_eh_bh_bt__arm205-hv__v1.7-_-read-only_20200226-1.pdf) and GoodWe Modbus map ARM745, 2022-12-31 (copy: https://forum.iobroker.net/assets/uploads/files/1703579717824-arm.745.esg2.et30.modbus.protocol.map.20221231..v1.pdf); cross-read against marcelblijleven/goodwe (https://github.com/marcelblijleven/goodwe) and evcc template goodwe-hybrid (https://github.com/evcc-io/evcc). Not yet tried on a device.

> GoodWe hybrid inverters with a high voltage battery (ET, EH, BT, BH series), read-only: PV inputs, AC power per phase, house and backup load, battery, smart meter at the grid connection, battery management values, total and daily energy, status and errors. GoodWe's register numbers are protocol addresses, used as they are; function code 3, high word first. Connection: RS485 on the EMS port of the inverter, 9600 8N1, unit ID 247 (can be set 1-247); or a LAN / WiFi communication module that offers Modbus TCP (port 502). Modules that speak only GoodWe's own UDP protocol cannot be used. Signs: GoodWe counts + for battery discharge and for export at the meter; both are inverted here to + charging and + import, and the load to - consuming. Models: single phase EH and BH have no L2 and L3 values; smaller models have two PV inputs. The 32 bit meter values need ARM firmware newer than 09. A second battery (some ET 15-30 kW) is not read.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 35001 / 0x88B9 | `rated_power` | Rated power | uint16 | 1 | W | static |
| 35003 / 0x88BB | `serial` | Serial number | string:8 | 1 | — | static |
| 35011 / 0x88C3 | `model` | Model | string:5 | 1 | — | static |
| 35103 / 0x891F | `voltage_dc_mppt1` | PV1 voltage | uint16 | 10 | V | fast |
| 35104 / 0x8920 | `current_dc_mppt1` | PV1 current | uint16 | 10 | A | fast |
| 35105 / 0x8921 | `power_dc_mppt1` | PV1 power | uint32 | 1 | W | fast |
| 35107 / 0x8923 | `voltage_dc_mppt2` | PV2 voltage | uint16 | 10 | V | fast |
| 35108 / 0x8924 | `current_dc_mppt2` | PV2 current | uint16 | 10 | A | fast |
| 35109 / 0x8925 | `power_dc_mppt2` | PV2 power | uint32 | 1 | W | fast |
| 35111 / 0x8927 | `voltage_dc_mppt3` | PV3 voltage | uint16 | 10 | V | fast |
| 35112 / 0x8928 | `current_dc_mppt3` | PV3 current | uint16 | 10 | A | fast |
| 35113 / 0x8929 | `power_dc_mppt3` | PV3 power | uint32 | 1 | W | fast |
| 35115 / 0x892B | `voltage_dc_mppt4` | PV4 voltage | uint16 | 10 | V | fast |
| 35116 / 0x892C | `current_dc_mppt4` | PV4 current | uint16 | 10 | A | fast |
| 35117 / 0x892D | `power_dc_mppt4` | PV4 power | uint32 | 1 | W | fast |
| 35121 / 0x8931 | `voltage_l1_n` | L1-N voltage | uint16 | 10 | V | fast |
| 35122 / 0x8932 | `current_l1` | L1 current | uint16 | 10 | A | fast |
| 35123 / 0x8933 | `frequency` | Grid frequency | uint16 | 100 | Hz | fast |
| 35125 / 0x8935 | `power_active_l1` | L1 inverter power | int16 | 1 | W | fast |
| 35126 / 0x8936 | `voltage_l2_n` | L2-N voltage | uint16 | 10 | V | fast |
| 35127 / 0x8937 | `current_l2` | L2 current | uint16 | 10 | A | fast |
| 35130 / 0x893A | `power_active_l2` | L2 inverter power | int16 | 1 | W | fast |
| 35131 / 0x893B | `voltage_l3_n` | L3-N voltage | uint16 | 10 | V | fast |
| 35132 / 0x893C | `current_l3` | L3 current | uint16 | 10 | A | fast |
| 35135 / 0x893F | `power_active_l3` | L3 inverter power | int16 | 1 | W | fast |
| 35136 / 0x8940 | `grid_mode` | Grid status | uint16 | 1 | — | fast |
| 35138 / 0x8942 | `power_active_total` | Inverter power | int16 | 1 | W | fast |
| 35145 / 0x8949 | `backup_voltage_l1` | Backup L1 voltage | uint16 | 10 | V | fast |
| 35170 / 0x8962 | `backup_power` | Backup load | int16 | 1 | W | fast |
| 35172 / 0x8964 | `power_load` | House load | int16 | -1 | W | fast |
| 35174 / 0x8966 | `temperature` | Internal temperature | int16 | 10 | °C | fast |
| 35176 / 0x8968 | `temperature_heatsink` | Heatsink temperature | int16 | 10 | °C | fast |
| 35178 / 0x896A | `voltage_dc` | DC bus voltage | uint16 | 10 | V | fast |
| 35180 / 0x896C | `pack_voltage` | Battery voltage | uint16 | 10 | V | fast |
| 35181 / 0x896D | `battery_current` | Battery current | int16 | -10 | A | fast |
| 35182 / 0x896E | `battery_power` | Battery power | int32 | -1 | W | fast |
| 35184 / 0x8970 | `battery_status` | Battery mode | uint16 | 1 | — | fast |
| 35187 / 0x8973 | `vendor_state` | Work mode | uint16 | 1 | — | fast |
| 35189 / 0x8975 | `error_bits` | Errors | uint32 | 1 | — | fast |
| 35191 / 0x8977 | `energy_active_generated` | PV energy (total) | uint32 | 0.01 | Wh | energy |
| 35193 / 0x8979 | `energy_today` | PV energy today | uint32 | 0.01 | Wh | energy |
| 35195 / 0x897B | `energy_active_export` | Exported to the grid | uint32 | 0.01 | Wh | energy |
| 35197 / 0x897D | `uptime_hours` | Feeding hours | uint32 | 1 | h | energy |
| 35199 / 0x897F | `grid_energy_export_today` | Exported today | uint16 | 0.01 | Wh | energy |
| 35200 / 0x8980 | `energy_active_import` | Drawn from the grid | uint32 | 0.01 | Wh | energy |
| 35202 / 0x8982 | `grid_energy_import_today` | Drawn today | uint16 | 0.01 | Wh | energy |
| 35203 / 0x8983 | `load_energy_total` | Load energy (total) | uint32 | 0.01 | Wh | energy |
| 35205 / 0x8985 | `load_energy_today` | Load energy today | uint16 | 0.01 | Wh | energy |
| 35206 / 0x8986 | `battery_energy_charged_total` | Charged (total) | uint32 | 0.01 | Wh | energy |
| 35208 / 0x8988 | `battery_energy_charged_today` | Charged today | uint16 | 0.01 | Wh | energy |
| 35209 / 0x8989 | `battery_energy_discharged_total` | Discharged (total) | uint32 | 0.01 | Wh | energy |
| 35211 / 0x898B | `battery_energy_discharged_today` | Discharged today | uint16 | 0.01 | Wh | energy |
| 36004 / 0x8CA4 | `meter_status` | Meter communication | uint16 | 1 | — | meter |
| 36019 / 0x8CB3 | `grid_power_l1` | Grid power L1 | int32 | -1 | W | meter |
| 36021 / 0x8CB5 | `grid_power_l2` | Grid power L2 | int32 | -1 | W | meter |
| 36023 / 0x8CB7 | `grid_power_l3` | Grid power L3 | int32 | -1 | W | meter |
| 36025 / 0x8CB9 | `power_grid` | Grid power | int32 | -1 | W | meter |
| 37003 / 0x908B | `battery_temperature` | Battery temperature | int16 | 10 | °C | bms |
| 37004 / 0x908C | `charge_current_limit` | Charge current limit | uint16 | 1 | A | bms |
| 37005 / 0x908D | `discharge_current_limit` | Discharge current limit | uint16 | 1 | A | bms |
| 37007 / 0x908F | `soc` | State of charge | uint16 | 1 | % | bms |
| 37008 / 0x9090 | `soh` | State of health | uint16 | 1 | % | bms |
| 37020 / 0x909C | `max_cell_temp` | Highest cell temperature | int16 | 10 | °C | bms |
| 37021 / 0x909D | `min_cell_temp` | Lowest cell temperature | int16 | 10 | °C | bms |
| 37022 / 0x909E | `max_cell_voltage` | Highest cell voltage | uint16 | 1000 | V | bms |
| 37023 / 0x909F | `min_cell_voltage` | Lowest cell voltage | uint16 | 1000 | V | bms |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `power_pv` | `power_pv` | `power_dc_mppt1 + power_dc_mppt2 + power_dc_mppt3 + power_dc_mppt4` | — |
| `status_text` | `status/text` | `vendor_state` | 6 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state == 3 or error_bits > 0) else 0` | — |

## Growatt SPA AC-coupled storage

**id** `growatt_spa` · **vendor** Growatt · **model** SPA 3000-6000TL BL (single phase) · **version** 0.1.0 · **registers** 36

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Growatt 'Growatt Inverter Modbus RTU Protocol II' V1.24, https://raw.githubusercontent.com/johanmeijer/grott/master/documentatie/Growatt-Inverter-Modbus-RTU-Protocol-II-V1-24-English-new.pdf ; cross-read against 0xAHA/Growatt_ModbusTCP (https://github.com/0xAHA/Growatt_ModbusTCP), wills106/homeassistant-solax-modbus (plugin_growatt, https://github.com/wills106/homeassistant-solax-modbus), WouterTuinstra/Homeassistant-Growatt-Local-Modbus (https://github.com/WouterTuinstra/Homeassistant-Growatt-Local-Modbus) and evcc (https://github.com/evcc-io/evcc). Reference only, no code copied.

> Growatt SPA single-phase AC-coupled battery inverters without PV inputs, read-only (FC04 input registers 1000-1124 and 2000-2124, identity over FC03): SPA 3000-6000TL BL. Connect to the inverter's RS485 terminals (often in the COM or SYS COM connector) at 9600 8N1 through a serial gateway or adapter; the default unit ID is 1, set on the inverter's display or in the app. The ShineWiFi and ShineLAN sticks are not Modbus servers. The document gives the protocol addresses themselves: no offset. 32-bit values are high word first (word order big). The maker asks for at least 850 ms between two requests, better 1 s, and at most 125 registers in one read: set the endpoint minimum gap of the connection to 1 s. battery_power is charge minus discharge, + charging; power_grid is import minus export, + import; power_load is negative while consuming. The three-phase SPA TL3 is not covered: one owner reports that it does not answer these ranges. The 2000 range has the maker's document and one project that read it on an SPA 3000TL behind it. The SPH inverters with PV have their own template (growatt_sph, growatt_sph_tl3).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 9 / 0x0009 | `firmware_version` | Firmware version | string:3 | 1 | — | static |
| 12 / 0x000C | `firmware_version_control` | Control firmware version | string:3 | 1 | — | static |
| 23 / 0x0017 | `serial` | Serial number | string:5 | 1 | — | static |
| 43 / 0x002B | `model_id` | Device type code | uint16 | 1 | — | static |
| 88 / 0x0058 | `modbus_version` | Modbus protocol version | uint16 | 100 | — | static |
| 1000 / 0x03E8 | `vendor_state` | System work mode code | uint16 | 1 | — | normal |
| 1009 / 0x03F1 | `battery_discharge_power` | Battery discharge power | uint32 | 10 | W | battery |
| 1011 / 0x03F3 | `battery_charge_power` | Battery charge power | uint32 | 10 | W | battery |
| 1013 / 0x03F5 | `pack_voltage` | Battery voltage | uint16 | 10 | V | battery |
| 1014 / 0x03F6 | `soc` | Battery state of charge | uint16 | 1 | % | battery |
| 1021 / 0x03FD | `grid_import_power` | Grid import power | uint32 | 10 | W | flow |
| 1029 / 0x0405 | `grid_export_power` | Grid export power | int32 | 10 | W | flow |
| 1037 / 0x040D | `power_load` | Load power | uint32 | -10 | W | flow |
| 1040 / 0x0410 | `battery_temperature` | Battery temperature | int16 | 10 | °C | battery_info |
| 1044 / 0x0414 | `grid_energy_import_today` | Grid import today | uint32 | 0.01 | Wh | storage_energy |
| 1046 / 0x0416 | `energy_active_import` | Grid import total | uint32 | 0.01 | Wh | storage_energy |
| 1048 / 0x0418 | `grid_energy_export_today` | Grid export today | uint32 | 0.01 | Wh | storage_energy |
| 1050 / 0x041A | `energy_active_export` | Grid export total | uint32 | 0.01 | Wh | storage_energy |
| 1052 / 0x041C | `battery_energy_discharged_today` | Battery discharged today | uint32 | 0.01 | Wh | storage_energy |
| 1054 / 0x041E | `battery_energy_discharged_total` | Battery discharged total | uint32 | 0.01 | Wh | storage_energy |
| 1056 / 0x0420 | `battery_energy_charged_today` | Battery charged today | uint32 | 0.01 | Wh | storage_energy |
| 1058 / 0x0422 | `battery_energy_charged_total` | Battery charged total | uint32 | 0.01 | Wh | storage_energy |
| 1060 / 0x0424 | `load_energy_today` | Load energy today | uint32 | 0.01 | Wh | storage_energy |
| 1062 / 0x0426 | `load_energy_total` | Load energy total | uint32 | 0.01 | Wh | storage_energy |
| 1088 / 0x0440 | `battery_current` | Battery current | int16 | 100 | A | bms_current |
| 1095 / 0x0447 | `cycles` | Battery cycles | uint16 | 1 | — | bms |
| 1096 / 0x0448 | `soh` | Battery state of health | uint16 | 1 | % | bms |
| 2035 / 0x07F3 | `power_active_total` | Active power | int32 | 10 | W | ac |
| 2037 / 0x07F5 | `frequency` | Grid frequency | uint16 | 100 | Hz | ac |
| 2038 / 0x07F6 | `voltage_l1_n` | Voltage L1 | uint16 | 10 | V | ac |
| 2039 / 0x07F7 | `current_l1` | Current L1 | uint16 | 10 | A | ac |
| 2040 / 0x07F8 | `power_apparent_total` | Apparent power | uint32 | 10 | VA | ac |
| 2053 / 0x0805 | `ac_energy_today` | AC output today | uint32 | 0.01 | Wh | ac_energy |
| 2055 / 0x0807 | `energy_active_generated` | AC output total | uint32 | 0.01 | Wh | ac_energy |
| 2093 / 0x082D | `temperature` | Inverter temperature | int16 | 10 | °C | ac_temperature |
| 2094 / 0x082E | `temperature_heatsink` | Power module temperature | int16 | 10 | °C | ac_temperature |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `vendor_state` | 8 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state == 3) else 0` | — |
| `status_active` | `status/active` | `1 if (vendor_state >= 5) else 0` | — |
| `power_grid` | `power_grid` | `grid_import_power - max(grid_export_power, 0)` | — |
| `battery_power` | `battery_power` | `battery_charge_power - battery_discharge_power` | — |
| `battery_status` | `battery_status` | `1 if battery_charge_power > battery_discharge_power else (2 if battery_discharge_power > 0 else 0)` | 3 states |

## Growatt SPH hybrid inverter

**id** `growatt_sph` · **vendor** Growatt · **model** SPH 3000-6000TL and SPH 7000-10000TL-HU (single phase) · **version** 0.1.0 · **registers** 57

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Growatt 'Growatt Inverter Modbus RTU Protocol II' V1.24, https://raw.githubusercontent.com/johanmeijer/grott/master/documentatie/Growatt-Inverter-Modbus-RTU-Protocol-II-V1-24-English-new.pdf ; cross-read against 0xAHA/Growatt_ModbusTCP (https://github.com/0xAHA/Growatt_ModbusTCP), wills106/homeassistant-solax-modbus (plugin_growatt, https://github.com/wills106/homeassistant-solax-modbus), WouterTuinstra/Homeassistant-Growatt-Local-Modbus (https://github.com/WouterTuinstra/Homeassistant-Growatt-Local-Modbus) and evcc (https://github.com/evcc-io/evcc). Reference only, no code copied.

> Growatt SPH storage inverters with PV and battery, read-only (FC04 input registers 0-124 and 1000-1124, identity over FC03): SPH 3000-6000TL and SPH 7000-10000TL-HU, single phase. Connect to the inverter's RS485 terminals (often in the COM or SYS COM connector) at 9600 8N1 through a serial gateway or adapter; the default unit ID is 1, set on the inverter's display or in the app. The ShineWiFi and ShineLAN sticks are not Modbus servers. The document gives the protocol addresses themselves: no offset. 32-bit values are high word first (word order big). The maker asks for at least 850 ms between two requests, better 1 s, and at most 125 registers in one read: set the endpoint minimum gap of the connection to 1 s. battery_power is charge minus discharge, + charging; power_grid is import minus export, + import; power_load is negative while consuming. energy_today is the sum of the PV inputs; the AC output counters (53, 55) also hold what the battery gives. The three-phase SPH TL3 gives other voltages in the same registers: use growatt_sph_tl3. The AC-coupled SPA storage has no PV and other AC registers: it has its own template (growatt_spa).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 9 / 0x0009 | `firmware_version` | Firmware version | string:3 | 1 | — | static |
| 12 / 0x000C | `firmware_version_control` | Control firmware version | string:3 | 1 | — | static |
| 23 / 0x0017 | `serial` | Serial number | string:5 | 1 | — | static |
| 43 / 0x002B | `model_id` | Device type code | uint16 | 1 | — | static |
| 88 / 0x0058 | `modbus_version` | Modbus protocol version | uint16 | 100 | — | static |
| 1 / 0x0001 | `power_pv` | PV power | uint32 | 10 | W | fast |
| 3 / 0x0003 | `voltage_dc_mppt1` | PV1 voltage | uint16 | 10 | V | fast |
| 4 / 0x0004 | `current_dc_mppt1` | PV1 current | uint16 | 10 | A | fast |
| 5 / 0x0005 | `power_dc_mppt1` | PV1 power | uint32 | 10 | W | fast |
| 7 / 0x0007 | `voltage_dc_mppt2` | PV2 voltage | uint16 | 10 | V | fast |
| 8 / 0x0008 | `current_dc_mppt2` | PV2 current | uint16 | 10 | A | fast |
| 9 / 0x0009 | `power_dc_mppt2` | PV2 power | uint32 | 10 | W | fast |
| 11 / 0x000B | `voltage_dc_mppt3` | PV3 voltage | uint16 | 10 | V | fast |
| 12 / 0x000C | `current_dc_mppt3` | PV3 current | uint16 | 10 | A | fast |
| 13 / 0x000D | `power_dc_mppt3` | PV3 power | uint32 | 10 | W | fast |
| 35 / 0x0023 | `power_active_total` | Active power | int32 | 10 | W | fast |
| 37 / 0x0025 | `frequency` | Grid frequency | uint16 | 100 | Hz | fast |
| 38 / 0x0026 | `voltage_l1_n` | Voltage L1 | uint16 | 10 | V | fast |
| 39 / 0x0027 | `current_l1` | Current L1 | uint16 | 10 | A | fast |
| 53 / 0x0035 | `ac_energy_today` | AC output today | uint32 | 0.01 | Wh | energy |
| 55 / 0x0037 | `energy_active_generated` | AC output total | uint32 | 0.01 | Wh | energy |
| 59 / 0x003B | `pv1_energy_today` | PV1 energy today | uint32 | 0.01 | Wh | energy |
| 63 / 0x003F | `pv2_energy_today` | PV2 energy today | uint32 | 0.01 | Wh | energy |
| 67 / 0x0043 | `pv3_energy_today` | PV3 energy today | uint32 | 0.01 | Wh | energy |
| 91 / 0x005B | `energy_lifetime` | PV energy total | uint32 | 0.01 | Wh | energy |
| 93 / 0x005D | `temperature` | Inverter temperature | int16 | 10 | °C | normal |
| 94 / 0x005E | `temperature_heatsink` | Power module temperature | int16 | 10 | °C | normal |
| 95 / 0x005F | `temperature_boost` | Boost temperature | int16 | 10 | °C | normal |
| 105 / 0x0069 | `fault_code` | Fault code | uint16 | 1 | — | normal |
| 112 / 0x0070 | `battery_energy_ac_charged_today` | Battery charged from AC today | uint32 | 0.01 | Wh | energy |
| 114 / 0x0072 | `battery_energy_ac_charged_total` | Battery charged from AC total | uint32 | 0.01 | Wh | energy |
| 118 / 0x0076 | `priority_mode` | Priority | uint16 | 1 | — | normal |
| 1000 / 0x03E8 | `vendor_state` | System work mode code | uint16 | 1 | — | normal |
| 1009 / 0x03F1 | `battery_discharge_power` | Battery discharge power | uint32 | 10 | W | battery |
| 1011 / 0x03F3 | `battery_charge_power` | Battery charge power | uint32 | 10 | W | battery |
| 1013 / 0x03F5 | `pack_voltage` | Battery voltage | uint16 | 10 | V | battery |
| 1014 / 0x03F6 | `soc` | Battery state of charge | uint16 | 1 | % | battery |
| 1021 / 0x03FD | `grid_import_power` | Grid import power | uint32 | 10 | W | flow |
| 1029 / 0x0405 | `grid_export_power` | Grid export power | int32 | 10 | W | flow |
| 1037 / 0x040D | `power_load` | Load power | uint32 | -10 | W | flow |
| 1040 / 0x0410 | `battery_temperature` | Battery temperature | int16 | 10 | °C | battery_info |
| 1044 / 0x0414 | `grid_energy_import_today` | Grid import today | uint32 | 0.01 | Wh | storage_energy |
| 1046 / 0x0416 | `energy_active_import` | Grid import total | uint32 | 0.01 | Wh | storage_energy |
| 1048 / 0x0418 | `grid_energy_export_today` | Grid export today | uint32 | 0.01 | Wh | storage_energy |
| 1050 / 0x041A | `energy_active_export` | Grid export total | uint32 | 0.01 | Wh | storage_energy |
| 1052 / 0x041C | `battery_energy_discharged_today` | Battery discharged today | uint32 | 0.01 | Wh | storage_energy |
| 1054 / 0x041E | `battery_energy_discharged_total` | Battery discharged total | uint32 | 0.01 | Wh | storage_energy |
| 1056 / 0x0420 | `battery_energy_charged_today` | Battery charged today | uint32 | 0.01 | Wh | storage_energy |
| 1058 / 0x0422 | `battery_energy_charged_total` | Battery charged total | uint32 | 0.01 | Wh | storage_energy |
| 1060 / 0x0424 | `load_energy_today` | Load energy today | uint32 | 0.01 | Wh | storage_energy |
| 1062 / 0x0426 | `load_energy_total` | Load energy total | uint32 | 0.01 | Wh | storage_energy |
| 1067 / 0x042B | `backup_frequency` | Backup frequency | uint16 | 100 | Hz | backup |
| 1068 / 0x042C | `backup_voltage_l1` | Backup voltage L1 | uint16 | 10 | V | backup |
| 1069 / 0x042D | `backup_current_l1` | Backup current L1 | uint16 | 10 | A | backup |
| 1070 / 0x042E | `backup_apparent_power_l1` | Backup apparent power L1 | uint32 | 10 | VA | backup |
| 1095 / 0x0447 | `cycles` | Battery cycles | uint16 | 1 | — | bms |
| 1096 / 0x0448 | `soh` | Battery state of health | uint16 | 1 | % | bms |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `vendor_state` | 8 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state == 3) else 0` | — |
| `status_active` | `status/active` | `1 if (vendor_state >= 5) else 0` | — |
| `power_grid` | `power_grid` | `grid_import_power - max(grid_export_power, 0)` | — |
| `battery_power` | `battery_power` | `battery_charge_power - battery_discharge_power` | — |
| `battery_status` | `battery_status` | `1 if battery_charge_power > battery_discharge_power else (2 if battery_discharge_power > 0 else 0)` | 3 states |
| `energy_today` | `energy_today` | `pv1_energy_today + pv2_energy_today + pv3_energy_today` | — |

## Growatt SPH TL3 three-phase hybrid inverter

**id** `growatt_sph_tl3` · **vendor** Growatt · **model** SPH 4000-10000TL3 BH and BH-UP (three phase) · **version** 0.1.0 · **registers** 67

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Growatt 'Growatt Inverter Modbus RTU Protocol II' V1.24, https://raw.githubusercontent.com/johanmeijer/grott/master/documentatie/Growatt-Inverter-Modbus-RTU-Protocol-II-V1-24-English-new.pdf ; cross-read against 0xAHA/Growatt_ModbusTCP (https://github.com/0xAHA/Growatt_ModbusTCP), wills106/homeassistant-solax-modbus (plugin_growatt, https://github.com/wills106/homeassistant-solax-modbus), WouterTuinstra/Homeassistant-Growatt-Local-Modbus (https://github.com/WouterTuinstra/Homeassistant-Growatt-Local-Modbus) and evcc (https://github.com/evcc-io/evcc). Reference only, no code copied.

> Growatt SPH storage inverters with PV and battery, read-only (FC04 input registers 0-124 and 1000-1124, identity over FC03): SPH 4000-10000TL3 BH and BH-UP, three phase. Connect to the inverter's RS485 terminals (often in the COM or SYS COM connector) at 9600 8N1 through a serial gateway or adapter; the default unit ID is 1, set on the inverter's display or in the app. The ShineWiFi and ShineLAN sticks are not Modbus servers. The document gives the protocol addresses themselves: no offset. 32-bit values are high word first (word order big). The maker asks for at least 850 ms between two requests, better 1 s, and at most 125 registers in one read: set the endpoint minimum gap of the connection to 1 s. battery_power is charge minus discharge, + charging; power_grid is import minus export, + import; power_load is negative while consuming. energy_today is the sum of the PV inputs; the AC output counters (53, 55) also hold what the battery gives. Registers 38, 42 and 46 hold line voltages on this model: the document calls them phase voltages, three inverters measured by the Growatt_ModbusTCP project gave 390-416 V. The single-phase SPH has its own template (growatt_sph). The AC-coupled SPA storage has no PV and other AC registers: it has its own template (growatt_spa).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 9 / 0x0009 | `firmware_version` | Firmware version | string:3 | 1 | — | static |
| 12 / 0x000C | `firmware_version_control` | Control firmware version | string:3 | 1 | — | static |
| 23 / 0x0017 | `serial` | Serial number | string:5 | 1 | — | static |
| 43 / 0x002B | `model_id` | Device type code | uint16 | 1 | — | static |
| 88 / 0x0058 | `modbus_version` | Modbus protocol version | uint16 | 100 | — | static |
| 1 / 0x0001 | `power_pv` | PV power | uint32 | 10 | W | fast |
| 3 / 0x0003 | `voltage_dc_mppt1` | PV1 voltage | uint16 | 10 | V | fast |
| 4 / 0x0004 | `current_dc_mppt1` | PV1 current | uint16 | 10 | A | fast |
| 5 / 0x0005 | `power_dc_mppt1` | PV1 power | uint32 | 10 | W | fast |
| 7 / 0x0007 | `voltage_dc_mppt2` | PV2 voltage | uint16 | 10 | V | fast |
| 8 / 0x0008 | `current_dc_mppt2` | PV2 current | uint16 | 10 | A | fast |
| 9 / 0x0009 | `power_dc_mppt2` | PV2 power | uint32 | 10 | W | fast |
| 11 / 0x000B | `voltage_dc_mppt3` | PV3 voltage | uint16 | 10 | V | fast |
| 12 / 0x000C | `current_dc_mppt3` | PV3 current | uint16 | 10 | A | fast |
| 13 / 0x000D | `power_dc_mppt3` | PV3 power | uint32 | 10 | W | fast |
| 35 / 0x0023 | `power_active_total` | Active power | int32 | 10 | W | fast |
| 37 / 0x0025 | `frequency` | Grid frequency | uint16 | 100 | Hz | fast |
| 38 / 0x0026 | `voltage_l1_l2` | Voltage L1-L2 | uint16 | 10 | V | fast |
| 39 / 0x0027 | `current_l1` | Current L1 | uint16 | 10 | A | fast |
| 42 / 0x002A | `voltage_l2_l3` | Voltage L2-L3 | uint16 | 10 | V | fast |
| 43 / 0x002B | `current_l2` | Current L2 | uint16 | 10 | A | fast |
| 46 / 0x002E | `voltage_l3_l1` | Voltage L3-L1 | uint16 | 10 | V | fast |
| 47 / 0x002F | `current_l3` | Current L3 | uint16 | 10 | A | fast |
| 53 / 0x0035 | `ac_energy_today` | AC output today | uint32 | 0.01 | Wh | energy |
| 55 / 0x0037 | `energy_active_generated` | AC output total | uint32 | 0.01 | Wh | energy |
| 59 / 0x003B | `pv1_energy_today` | PV1 energy today | uint32 | 0.01 | Wh | energy |
| 63 / 0x003F | `pv2_energy_today` | PV2 energy today | uint32 | 0.01 | Wh | energy |
| 67 / 0x0043 | `pv3_energy_today` | PV3 energy today | uint32 | 0.01 | Wh | energy |
| 91 / 0x005B | `energy_lifetime` | PV energy total | uint32 | 0.01 | Wh | energy |
| 93 / 0x005D | `temperature` | Inverter temperature | int16 | 10 | °C | normal |
| 94 / 0x005E | `temperature_heatsink` | Power module temperature | int16 | 10 | °C | normal |
| 95 / 0x005F | `temperature_boost` | Boost temperature | int16 | 10 | °C | normal |
| 105 / 0x0069 | `fault_code` | Fault code | uint16 | 1 | — | normal |
| 112 / 0x0070 | `battery_energy_ac_charged_today` | Battery charged from AC today | uint32 | 0.01 | Wh | energy |
| 114 / 0x0072 | `battery_energy_ac_charged_total` | Battery charged from AC total | uint32 | 0.01 | Wh | energy |
| 118 / 0x0076 | `priority_mode` | Priority | uint16 | 1 | — | normal |
| 1000 / 0x03E8 | `vendor_state` | System work mode code | uint16 | 1 | — | normal |
| 1009 / 0x03F1 | `battery_discharge_power` | Battery discharge power | uint32 | 10 | W | battery |
| 1011 / 0x03F3 | `battery_charge_power` | Battery charge power | uint32 | 10 | W | battery |
| 1013 / 0x03F5 | `pack_voltage` | Battery voltage | uint16 | 10 | V | battery |
| 1014 / 0x03F6 | `soc` | Battery state of charge | uint16 | 1 | % | battery |
| 1021 / 0x03FD | `grid_import_power` | Grid import power | uint32 | 10 | W | flow |
| 1029 / 0x0405 | `grid_export_power` | Grid export power | int32 | 10 | W | flow |
| 1037 / 0x040D | `power_load` | Load power | uint32 | -10 | W | flow |
| 1040 / 0x0410 | `battery_temperature` | Battery temperature | int16 | 10 | °C | battery_info |
| 1044 / 0x0414 | `grid_energy_import_today` | Grid import today | uint32 | 0.01 | Wh | storage_energy |
| 1046 / 0x0416 | `energy_active_import` | Grid import total | uint32 | 0.01 | Wh | storage_energy |
| 1048 / 0x0418 | `grid_energy_export_today` | Grid export today | uint32 | 0.01 | Wh | storage_energy |
| 1050 / 0x041A | `energy_active_export` | Grid export total | uint32 | 0.01 | Wh | storage_energy |
| 1052 / 0x041C | `battery_energy_discharged_today` | Battery discharged today | uint32 | 0.01 | Wh | storage_energy |
| 1054 / 0x041E | `battery_energy_discharged_total` | Battery discharged total | uint32 | 0.01 | Wh | storage_energy |
| 1056 / 0x0420 | `battery_energy_charged_today` | Battery charged today | uint32 | 0.01 | Wh | storage_energy |
| 1058 / 0x0422 | `battery_energy_charged_total` | Battery charged total | uint32 | 0.01 | Wh | storage_energy |
| 1060 / 0x0424 | `load_energy_today` | Load energy today | uint32 | 0.01 | Wh | storage_energy |
| 1062 / 0x0426 | `load_energy_total` | Load energy total | uint32 | 0.01 | Wh | storage_energy |
| 1067 / 0x042B | `backup_frequency` | Backup frequency | uint16 | 100 | Hz | backup |
| 1068 / 0x042C | `backup_voltage_l1` | Backup voltage L1 | uint16 | 10 | V | backup |
| 1069 / 0x042D | `backup_current_l1` | Backup current L1 | uint16 | 10 | A | backup |
| 1070 / 0x042E | `backup_apparent_power_l1` | Backup apparent power L1 | uint32 | 10 | VA | backup |
| 1072 / 0x0430 | `backup_voltage_l2` | Backup voltage L2 | uint16 | 10 | V | backup |
| 1073 / 0x0431 | `backup_current_l2` | Backup current L2 | uint16 | 10 | A | backup |
| 1074 / 0x0432 | `backup_apparent_power_l2` | Backup apparent power L2 | uint32 | 10 | VA | backup |
| 1076 / 0x0434 | `backup_voltage_l3` | Backup voltage L3 | uint16 | 10 | V | backup |
| 1077 / 0x0435 | `backup_current_l3` | Backup current L3 | uint16 | 10 | A | backup |
| 1078 / 0x0436 | `backup_apparent_power_l3` | Backup apparent power L3 | uint32 | 10 | VA | backup |
| 1095 / 0x0447 | `cycles` | Battery cycles | uint16 | 1 | — | bms |
| 1096 / 0x0448 | `soh` | Battery state of health | uint16 | 1 | % | bms |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `vendor_state` | 8 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state == 3) else 0` | — |
| `status_active` | `status/active` | `1 if (vendor_state >= 5) else 0` | — |
| `power_grid` | `power_grid` | `grid_import_power - max(grid_export_power, 0)` | — |
| `battery_power` | `battery_power` | `battery_charge_power - battery_discharge_power` | — |
| `battery_status` | `battery_status` | `1 if battery_charge_power > battery_discharge_power else (2 if battery_discharge_power > 0 else 0)` | 3 states |
| `energy_today` | `energy_today` | `pv1_energy_today + pv2_energy_today + pv3_energy_today` | — |

## Growatt TL3-X three-phase string inverter

**id** `growatt_tl3x` · **vendor** Growatt · **model** MOD TL3-X, MID TL3-X, MAC and MAX TL3-X · **version** 0.1.0 · **registers** 62

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Growatt 'Growatt Inverter Modbus RTU Protocol II' V1.24, https://raw.githubusercontent.com/johanmeijer/grott/master/documentatie/Growatt-Inverter-Modbus-RTU-Protocol-II-V1-24-English-new.pdf ; cross-read against 0xAHA/Growatt_ModbusTCP (https://github.com/0xAHA/Growatt_ModbusTCP), wills106/homeassistant-solax-modbus (plugin_growatt, https://github.com/wills106/homeassistant-solax-modbus), WouterTuinstra/Homeassistant-Growatt-Local-Modbus (https://github.com/WouterTuinstra/Homeassistant-Growatt-Local-Modbus) and evcc (https://github.com/evcc-io/evcc). Reference only, no code copied.

> Growatt three-phase string inverters without battery, read-only (FC04 input registers 0-124, identity over FC03): MOD 3-15KTL3-X, MID 15-40KTL3-X, MAC and MAX. Connect to the inverter's RS485 terminals (often in the COM or SYS COM connector) at 9600 8N1 through a serial gateway or adapter; the default unit ID is 1, set on the inverter's display or in the app. The ShineWiFi and ShineLAN sticks are not Modbus servers. The document gives the protocol addresses themselves: no offset. 32-bit values are high word first (word order big). The maker asks for at least 850 ms between two requests, better 1 s, and at most 125 registers in one read: set the endpoint minimum gap of the connection to 1 s. PV5-PV8 are a separate read, for the MAC and MAX models. The older TL3-S series has another layout in the same range and is not covered. This range has no grid meter values. Single-phase MIN TL-X and the hybrids (TL-XH, TL3-XH) use the 3000 range and have their own template (growatt_tlx); SPH and SPA storage have growatt_sph, growatt_sph_tl3 and growatt_spa.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 9 / 0x0009 | `firmware_version` | Firmware version | string:3 | 1 | — | static |
| 12 / 0x000C | `firmware_version_control` | Control firmware version | string:3 | 1 | — | static |
| 23 / 0x0017 | `serial` | Serial number | string:5 | 1 | — | static |
| 43 / 0x002B | `model_id` | Device type code | uint16 | 1 | — | static |
| 88 / 0x0058 | `modbus_version` | Modbus protocol version | uint16 | 100 | — | static |
| 0 / 0x0000 | `vendor_state` | Inverter state code | uint16 | 1 | — | normal |
| 1 / 0x0001 | `power_pv` | PV power | uint32 | 10 | W | fast |
| 3 / 0x0003 | `voltage_dc_mppt1` | PV1 voltage | uint16 | 10 | V | fast |
| 4 / 0x0004 | `current_dc_mppt1` | PV1 current | uint16 | 10 | A | fast |
| 5 / 0x0005 | `power_dc_mppt1` | PV1 power | uint32 | 10 | W | fast |
| 7 / 0x0007 | `voltage_dc_mppt2` | PV2 voltage | uint16 | 10 | V | fast |
| 8 / 0x0008 | `current_dc_mppt2` | PV2 current | uint16 | 10 | A | fast |
| 9 / 0x0009 | `power_dc_mppt2` | PV2 power | uint32 | 10 | W | fast |
| 11 / 0x000B | `voltage_dc_mppt3` | PV3 voltage | uint16 | 10 | V | fast |
| 12 / 0x000C | `current_dc_mppt3` | PV3 current | uint16 | 10 | A | fast |
| 13 / 0x000D | `power_dc_mppt3` | PV3 power | uint32 | 10 | W | fast |
| 15 / 0x000F | `voltage_dc_mppt4` | PV4 voltage | uint16 | 10 | V | fast |
| 16 / 0x0010 | `current_dc_mppt4` | PV4 current | uint16 | 10 | A | fast |
| 17 / 0x0011 | `power_dc_mppt4` | PV4 power | uint32 | 10 | W | fast |
| 19 / 0x0013 | `voltage_dc_mppt5` | PV5 voltage | uint16 | 10 | V | pv_5_8 |
| 20 / 0x0014 | `current_dc_mppt5` | PV5 current | uint16 | 10 | A | pv_5_8 |
| 21 / 0x0015 | `power_dc_mppt5` | PV5 power | uint32 | 10 | W | pv_5_8 |
| 23 / 0x0017 | `voltage_dc_mppt6` | PV6 voltage | uint16 | 10 | V | pv_5_8 |
| 24 / 0x0018 | `current_dc_mppt6` | PV6 current | uint16 | 10 | A | pv_5_8 |
| 25 / 0x0019 | `power_dc_mppt6` | PV6 power | uint32 | 10 | W | pv_5_8 |
| 27 / 0x001B | `voltage_dc_mppt7` | PV7 voltage | uint16 | 10 | V | pv_5_8 |
| 28 / 0x001C | `current_dc_mppt7` | PV7 current | uint16 | 10 | A | pv_5_8 |
| 29 / 0x001D | `power_dc_mppt7` | PV7 power | uint32 | 10 | W | pv_5_8 |
| 31 / 0x001F | `voltage_dc_mppt8` | PV8 voltage | uint16 | 10 | V | pv_5_8 |
| 32 / 0x0020 | `current_dc_mppt8` | PV8 current | uint16 | 10 | A | pv_5_8 |
| 33 / 0x0021 | `power_dc_mppt8` | PV8 power | uint32 | 10 | W | pv_5_8 |
| 35 / 0x0023 | `power_active_total` | Active power | int32 | 10 | W | fast |
| 37 / 0x0025 | `frequency` | Grid frequency | uint16 | 100 | Hz | fast |
| 38 / 0x0026 | `voltage_l1_n` | Voltage L1 | uint16 | 10 | V | fast |
| 39 / 0x0027 | `current_l1` | Current L1 | uint16 | 10 | A | fast |
| 42 / 0x002A | `voltage_l2_n` | Voltage L2 | uint16 | 10 | V | fast |
| 43 / 0x002B | `current_l2` | Current L2 | uint16 | 10 | A | fast |
| 46 / 0x002E | `voltage_l3_n` | Voltage L3 | uint16 | 10 | V | fast |
| 47 / 0x002F | `current_l3` | Current L3 | uint16 | 10 | A | fast |
| 50 / 0x0032 | `voltage_l1_l2` | Voltage L1-L2 | uint16 | 10 | V | fast |
| 51 / 0x0033 | `voltage_l2_l3` | Voltage L2-L3 | uint16 | 10 | V | fast |
| 52 / 0x0034 | `voltage_l3_l1` | Voltage L3-L1 | uint16 | 10 | V | fast |
| 53 / 0x0035 | `energy_today` | Energy today | uint32 | 0.01 | Wh | energy |
| 55 / 0x0037 | `energy_lifetime` | Energy total | uint32 | 0.01 | Wh | energy |
| 57 / 0x0039 | `running_time_total` | Running time total | uint32 | 7200 | h | energy |
| 59 / 0x003B | `pv1_energy_today` | PV1 energy today | uint32 | 0.01 | Wh | energy |
| 61 / 0x003D | `pv1_energy_total` | PV1 energy total | uint32 | 0.01 | Wh | energy |
| 63 / 0x003F | `pv2_energy_today` | PV2 energy today | uint32 | 0.01 | Wh | energy |
| 65 / 0x0041 | `pv2_energy_total` | PV2 energy total | uint32 | 0.01 | Wh | energy |
| 67 / 0x0043 | `pv3_energy_today` | PV3 energy today | uint32 | 0.01 | Wh | energy |
| 69 / 0x0045 | `pv3_energy_total` | PV3 energy total | uint32 | 0.01 | Wh | energy |
| 71 / 0x0047 | `pv4_energy_today` | PV4 energy today | uint32 | 0.01 | Wh | energy |
| 73 / 0x0049 | `pv4_energy_total` | PV4 energy total | uint32 | 0.01 | Wh | energy |
| 91 / 0x005B | `pv_energy_total` | PV energy total | uint32 | 0.01 | Wh | energy |
| 93 / 0x005D | `temperature` | Inverter temperature | int16 | 10 | °C | normal |
| 94 / 0x005E | `temperature_heatsink` | Power module temperature | int16 | 10 | °C | normal |
| 95 / 0x005F | `temperature_boost` | Boost temperature | int16 | 10 | °C | normal |
| 98 / 0x0062 | `bus_voltage_p` | P bus voltage | uint16 | 10 | V | normal |
| 99 / 0x0063 | `bus_voltage_n` | N bus voltage | uint16 | 10 | V | normal |
| 104 / 0x0068 | `derating_mode` | Derating mode | uint16 | 1 | — | normal |
| 105 / 0x0069 | `fault_code` | Fault code | uint16 | 1 | — | normal |
| 112 / 0x0070 | `warning_code` | Warning code | uint16 | 1 | — | normal |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `vendor_state` | 3 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state == 3) else 0` | — |
| `status_active` | `status/active` | `1 if (vendor_state == 1) else 0` | — |

## Growatt TL-X and TL-XH inverter

**id** `growatt_tlx` · **vendor** Growatt · **model** MIN TL-X, MIN TL-XH, MOD TL3-XH and MID TL3-XH · **version** 0.1.0 · **registers** 62

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Growatt 'Growatt Inverter Modbus RTU Protocol II' V1.24, https://raw.githubusercontent.com/johanmeijer/grott/master/documentatie/Growatt-Inverter-Modbus-RTU-Protocol-II-V1-24-English-new.pdf ; cross-read against 0xAHA/Growatt_ModbusTCP (https://github.com/0xAHA/Growatt_ModbusTCP), wills106/homeassistant-solax-modbus (plugin_growatt, https://github.com/wills106/homeassistant-solax-modbus), WouterTuinstra/Homeassistant-Growatt-Local-Modbus (https://github.com/WouterTuinstra/Homeassistant-Growatt-Local-Modbus) and evcc (https://github.com/evcc-io/evcc). Reference only, no code copied.

> Growatt inverters of the 3000 register range, read-only (FC04 input registers, identity over FC03): MIN 2500-10000TL-X (single-phase string), MIN TL-XH (single-phase hybrid, with a battery) and MOD and MID TL3-XH (three-phase hybrid). Connect to the inverter's RS485 terminals (often in the COM or SYS COM connector) at 9600 8N1 through a serial gateway or adapter; the default unit ID is 1, set on the inverter's display or in the app. The ShineWiFi and ShineLAN sticks are not Modbus servers. The document gives the protocol addresses themselves: no offset. 32-bit values are high word first (word order big). The maker asks for at least 850 ms between two requests, better 1 s, and at most 125 registers in one read: set the endpoint minimum gap of the connection to 1 s. The battery rows (3125-3181) are reads of their own: on a string inverter they read 0 or are refused, delete them there. battery_power is charge minus discharge, + charging; power_grid is import minus export, + import; power_load is negative while consuming. The grid and load rows need a meter or CT on the inverter. The three-phase string models MOD, MID and MAX TL3-X use another register range and have their own template (growatt_tl3x). MIN TL-XH2 answers another range (31000) and is not covered.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 9 / 0x0009 | `firmware_version` | Firmware version | string:3 | 1 | — | static |
| 12 / 0x000C | `firmware_version_control` | Control firmware version | string:3 | 1 | — | static |
| 43 / 0x002B | `model_id` | Device type code | uint16 | 1 | — | static |
| 88 / 0x0058 | `modbus_version` | Modbus protocol version | uint16 | 100 | — | static |
| 3001 / 0x0BB9 | `serial` | Serial number | string:15 | 1 | — | serial |
| 3000 / 0x0BB8 | `vendor_state` | Inverter state code | uint16 | 1 | — | normal |
| 3001 / 0x0BB9 | `power_pv` | PV power | uint32 | 10 | W | fast |
| 3003 / 0x0BBB | `voltage_dc_mppt1` | PV1 voltage | uint16 | 10 | V | fast |
| 3004 / 0x0BBC | `current_dc_mppt1` | PV1 current | uint16 | 10 | A | fast |
| 3005 / 0x0BBD | `power_dc_mppt1` | PV1 power | uint32 | 10 | W | fast |
| 3007 / 0x0BBF | `voltage_dc_mppt2` | PV2 voltage | uint16 | 10 | V | fast |
| 3008 / 0x0BC0 | `current_dc_mppt2` | PV2 current | uint16 | 10 | A | fast |
| 3009 / 0x0BC1 | `power_dc_mppt2` | PV2 power | uint32 | 10 | W | fast |
| 3011 / 0x0BC3 | `voltage_dc_mppt3` | PV3 voltage | uint16 | 10 | V | fast |
| 3012 / 0x0BC4 | `current_dc_mppt3` | PV3 current | uint16 | 10 | A | fast |
| 3013 / 0x0BC5 | `power_dc_mppt3` | PV3 power | uint32 | 10 | W | fast |
| 3015 / 0x0BC7 | `voltage_dc_mppt4` | PV4 voltage | uint16 | 10 | V | fast |
| 3016 / 0x0BC8 | `current_dc_mppt4` | PV4 current | uint16 | 10 | A | fast |
| 3017 / 0x0BC9 | `power_dc_mppt4` | PV4 power | uint32 | 10 | W | fast |
| 3023 / 0x0BCF | `power_active_total` | Active power | int32 | 10 | W | fast |
| 3025 / 0x0BD1 | `frequency` | Grid frequency | uint16 | 100 | Hz | fast |
| 3026 / 0x0BD2 | `voltage_l1_n` | Voltage L1 | uint16 | 10 | V | fast |
| 3027 / 0x0BD3 | `current_l1` | Current L1 | uint16 | 10 | A | fast |
| 3030 / 0x0BD6 | `voltage_l2_n` | Voltage L2 | uint16 | 10 | V | fast |
| 3031 / 0x0BD7 | `current_l2` | Current L2 | uint16 | 10 | A | fast |
| 3034 / 0x0BDA | `voltage_l3_n` | Voltage L3 | uint16 | 10 | V | fast |
| 3035 / 0x0BDB | `current_l3` | Current L3 | uint16 | 10 | A | fast |
| 3041 / 0x0BE1 | `grid_import_power` | Grid import power | uint32 | 10 | W | flow |
| 3043 / 0x0BE3 | `grid_export_power` | Grid export power | int32 | 10 | W | flow |
| 3045 / 0x0BE5 | `power_load` | Load power | uint32 | -10 | W | flow |
| 3049 / 0x0BE9 | `energy_today` | Energy today | uint32 | 0.01 | Wh | energy |
| 3051 / 0x0BEB | `energy_lifetime` | Energy total | uint32 | 0.01 | Wh | energy |
| 3053 / 0x0BED | `pv_energy_total` | PV energy total | uint32 | 0.01 | Wh | energy |
| 3055 / 0x0BEF | `pv1_energy_today` | PV1 energy today | uint32 | 0.01 | Wh | energy |
| 3057 / 0x0BF1 | `pv1_energy_total` | PV1 energy total | uint32 | 0.01 | Wh | energy |
| 3059 / 0x0BF3 | `pv2_energy_today` | PV2 energy today | uint32 | 0.01 | Wh | energy |
| 3061 / 0x0BF5 | `pv2_energy_total` | PV2 energy total | uint32 | 0.01 | Wh | energy |
| 3063 / 0x0BF7 | `pv3_energy_today` | PV3 energy today | uint32 | 0.01 | Wh | energy |
| 3065 / 0x0BF9 | `pv3_energy_total` | PV3 energy total | uint32 | 0.01 | Wh | energy |
| 3067 / 0x0BFB | `grid_energy_import_today` | Grid import today | uint32 | 0.01 | Wh | energy |
| 3069 / 0x0BFD | `energy_active_import` | Grid import total | uint32 | 0.01 | Wh | energy |
| 3071 / 0x0BFF | `grid_energy_export_today` | Grid export today | uint32 | 0.01 | Wh | energy |
| 3073 / 0x0C01 | `energy_active_export` | Grid export total | uint32 | 0.01 | Wh | energy |
| 3075 / 0x0C03 | `load_energy_today` | Load energy today | uint32 | 0.01 | Wh | energy |
| 3077 / 0x0C05 | `load_energy_total` | Load energy total | uint32 | 0.01 | Wh | energy |
| 3083 / 0x0C0B | `pv_energy_today` | PV energy today | uint32 | 0.01 | Wh | energy |
| 3086 / 0x0C0E | `derating_mode` | Derating mode | uint16 | 1 | — | normal |
| 3093 / 0x0C15 | `temperature` | Inverter temperature | int16 | 10 | °C | normal |
| 3094 / 0x0C16 | `temperature_heatsink` | Power module temperature | int16 | 10 | °C | normal |
| 3105 / 0x0C21 | `fault_code` | Fault code | uint16 | 1 | — | normal |
| 3106 / 0x0C22 | `warning_code` | Warning code | uint16 | 1 | — | normal |
| 3125 / 0x0C35 | `battery_energy_discharged_today` | Battery discharged today | uint32 | 0.01 | Wh | battery_energy |
| 3127 / 0x0C37 | `battery_energy_discharged_total` | Battery discharged total | uint32 | 0.01 | Wh | battery_energy |
| 3129 / 0x0C39 | `battery_energy_charged_today` | Battery charged today | uint32 | 0.01 | Wh | battery_energy |
| 3131 / 0x0C3B | `battery_energy_charged_total` | Battery charged total | uint32 | 0.01 | Wh | battery_energy |
| 3133 / 0x0C3D | `battery_energy_ac_charged_today` | Battery charged from AC today | uint32 | 0.01 | Wh | battery_energy |
| 3135 / 0x0C3F | `battery_energy_ac_charged_total` | Battery charged from AC total | uint32 | 0.01 | Wh | battery_energy |
| 3144 / 0x0C48 | `priority_mode` | Priority | uint16 | 1 | — | battery |
| 3169 / 0x0C61 | `pack_voltage` | Battery voltage | uint16 | 100 | V | battery |
| 3171 / 0x0C63 | `soc` | Battery state of charge | uint16 | 1 | % | battery |
| 3178 / 0x0C6A | `battery_discharge_power` | Battery discharge power | uint32 | 10 | W | battery |
| 3180 / 0x0C6C | `battery_charge_power` | Battery charge power | uint32 | 10 | W | battery |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `vendor_state % 256` | 4 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state % 256 == 3) else 0` | — |
| `status_active` | `status/active` | `1 if (vendor_state % 256 == 1) else 0` | — |
| `power_grid` | `power_grid` | `grid_import_power - max(grid_export_power, 0)` | — |
| `battery_power` | `battery_power` | `battery_charge_power - battery_discharge_power` | — |
| `battery_status` | `battery_status` | `1 if battery_charge_power > battery_discharge_power else (2 if battery_discharge_power > 0 else 0)` | 3 states |

## Huawei DTSU666-H meter (via SUN2000)

**id** `huawei_dtsu666_via_sun2000` · **vendor** Huawei · **model** DTSU666-H / DDSU666-H power meter behind a SUN2000 · **version** 0.1.0 · **registers** 21

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Huawei 'Solar Inverter Modbus Interface Definitions', power meter registers 37100-37137; cross-read against wlcrs/huawei-solar-lib (grid_exported_energy 37119, grid_accumulated_energy 37121, power_meter_active_power 37113). Not yet checked on hardware.

> The grid meter a Huawei SUN2000 reads on its own RS485 bus (DTSU666-H three-phase or DDSU666-H single-phase), served by the INVERTER at 37100-37137: status, phase and line voltages, phase currents, total and per-phase active power, reactive power, PF, frequency, exported/imported and reactive energy. Add it as a second device on the same connection and unit ID as the huawei_sun2000 device, only where the site has the meter. Sign: Huawei counts + as export (feed-in); this template inverts active power and phase currents with a negative scale so they follow the gateway's meter convention, + = import from the grid; register 37119 (Huawei's 'positive' energy) is the export counter, 37121 the import counter. Reactive power keeps Huawei's sign. Field notes: enable Modbus TCP on the SDongle in FusionSolar (Dongle parameters -> Modbus TCP -> Enable unrestricted); unit ID = the inverter's RS485 address (usually 1); the dongle serves ONE Modbus client only, so keep a single gateway connection and poll every 10-30 s; port 502 on the SDongle, 6607 on the inverter's own WLAN access point; Modbus RTU direct on the inverter's RS485 is 9600 8N1. The inverter is the master of its RS485 bus to the DTSU666 meter: never add a second master there, use the listen-only rtu_tap mode to watch it. SunSpec (40000) is a quick alternative without battery, meter or alarms.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 37100 / 0x90EC | `meter_status` | Meter status | uint16 | 1 | — | normal |
| 37101 / 0x90ED | `voltage_l1_n` | Phase A voltage | int32 | 10 | V | fast |
| 37103 / 0x90EF | `voltage_l2_n` | Phase B voltage | int32 | 10 | V | fast |
| 37105 / 0x90F1 | `voltage_l3_n` | Phase C voltage | int32 | 10 | V | fast |
| 37107 / 0x90F3 | `current_l1` | Phase A current | int32 | -100 | A | fast |
| 37109 / 0x90F5 | `current_l2` | Phase B current | int32 | -100 | A | fast |
| 37111 / 0x90F7 | `current_l3` | Phase C current | int32 | -100 | A | fast |
| 37113 / 0x90F9 | `power_active_total` | Active power | int32 | -1 | W | fast |
| 37115 / 0x90FB | `power_reactive_total` | Reactive power | int32 | 1 | var | fast |
| 37117 / 0x90FD | `power_factor_total` | Power factor | int16 | 1000 | — | fast |
| 37118 / 0x90FE | `frequency` | Frequency | int16 | 100 | Hz | fast |
| 37119 / 0x90FF | `energy_active_export` | Exported energy | int32 | 0.1 | Wh | energy |
| 37121 / 0x9101 | `energy_active_import` | Imported energy | int32 | 0.1 | Wh | energy |
| 37123 / 0x9103 | `energy_reactive_total` | Accumulated reactive energy | int32 | 0.1 | varh | energy |
| 37125 / 0x9105 | `meter_type` | Meter type | uint16 | 1 | — | static |
| 37126 / 0x9106 | `voltage_l1_l2` | Line voltage A-B | int32 | 10 | V | normal |
| 37128 / 0x9108 | `voltage_l2_l3` | Line voltage B-C | int32 | 10 | V | normal |
| 37130 / 0x910A | `voltage_l3_l1` | Line voltage C-A | int32 | 10 | V | normal |
| 37132 / 0x910C | `power_active_l1` | Phase A active power | int32 | -1 | W | fast |
| 37134 / 0x910E | `power_active_l2` | Phase B active power | int32 | -1 | W | fast |
| 37136 / 0x9110 | `power_active_l3` | Phase C active power | int32 | -1 | W | fast |

## Huawei LUNA2000 battery (via SUN2000)

**id** `huawei_luna2000` · **vendor** Huawei · **model** LUNA2000 behind a SUN2000 hybrid inverter · **version** 0.1.0 · **registers** 23

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Huawei 'Solar Inverter Modbus Interface Definitions', energy storage registers 37000-37048 and 37758-37787; cross-read against wlcrs/huawei-solar-lib (storage_* and storage_unit_1_* definitions). Not yet checked on hardware.

> The LUNA2000 battery a Huawei SUN2000 hybrid inverter manages, served by the INVERTER: the storage aggregate block at 37758-37787 (rated capacity, SOC, running status, bus voltage and current, charge/discharge power, total and daily charged/discharged energy) carries the canonical names; battery unit 1 at 37000-37025 (status, power, bus voltage, SOC, working mode, rated powers, fault ID, temperature, remaining time) and the maximum charge/discharge power (37046/37048) are diagnostics. Add it as a further device on the same connection and unit ID as the huawei_sun2000 device, only where the site has a LUNA2000. Sign: Huawei reports + while charging, which is already the gateway's battery_power/battery_current convention: nothing is inverted. Read-only: no working-mode or charge command. Field notes: enable Modbus TCP on the SDongle in FusionSolar (Dongle parameters -> Modbus TCP -> Enable unrestricted); unit ID = the inverter's RS485 address (usually 1); the dongle serves ONE Modbus client only, so keep a single gateway connection and poll every 10-30 s; port 502 on the SDongle, 6607 on the inverter's own WLAN access point; Modbus RTU direct on the inverter's RS485 is 9600 8N1. The inverter is the master of its RS485 bus to the DTSU666 meter: never add a second master there, use the listen-only rtu_tap mode to watch it. SunSpec (40000) is a quick alternative without battery, meter or alarms.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 37000 / 0x9088 | `unit1_status` | Unit 1 running status | uint16 | 1 | — | normal |
| 37001 / 0x9089 | `unit1_power` | Unit 1 charge/discharge power | int32 | 1 | W | fast |
| 37003 / 0x908B | `unit1_bus_voltage` | Unit 1 bus voltage | uint16 | 10 | V | normal |
| 37004 / 0x908C | `unit1_soc` | Unit 1 SOC | uint16 | 10 | % | normal |
| 37006 / 0x908E | `working_mode` | Working mode | uint16 | 1 | — | normal |
| 37007 / 0x908F | `unit1_rated_charge_power` | Unit 1 rated charge power | uint32 | 1 | W | static |
| 37009 / 0x9091 | `unit1_rated_discharge_power` | Unit 1 rated discharge power | uint32 | 1 | W | static |
| 37014 / 0x9096 | `unit1_fault_id` | Unit 1 fault ID | uint16 | 1 | — | normal |
| 37021 / 0x909D | `unit1_bus_current` | Unit 1 bus current | int16 | 10 | A | normal |
| 37022 / 0x909E | `unit1_temperature` | Unit 1 temperature | int16 | 10 | °C | normal |
| 37025 / 0x90A1 | `unit1_remaining_time` | Unit 1 remaining charge/discharge time | uint16 | 1 | min | normal |
| 37046 / 0x90B6 | `max_charge_power` | Maximum charge power | uint32 | 1 | W | static |
| 37048 / 0x90B8 | `max_discharge_power` | Maximum discharge power | uint32 | 1 | W | static |
| 37758 / 0x937E | `rated_capacity` | Rated capacity | uint32 | 1 | Wh | static |
| 37760 / 0x9380 | `soc` | SOC | uint16 | 10 | % | fast |
| 37762 / 0x9382 | `battery_status` | Running status | uint16 | 1 | — | normal |
| 37763 / 0x9383 | `pack_voltage` | Bus voltage | uint16 | 10 | V | fast |
| 37764 / 0x9384 | `battery_current` | Bus current | int16 | 10 | A | fast |
| 37765 / 0x9385 | `battery_power` | Charge/discharge power | int32 | 1 | W | fast |
| 37780 / 0x9394 | `battery_energy_charged_total` | Charged (total) | uint32 | 0.1 | Wh | energy |
| 37782 / 0x9396 | `battery_energy_discharged_total` | Discharged (total) | uint32 | 0.1 | Wh | energy |
| 37784 / 0x9398 | `battery_energy_charged_today` | Charged today | uint32 | 0.1 | Wh | energy |
| 37786 / 0x939A | `battery_energy_discharged_today` | Discharged today | uint32 | 0.1 | Wh | energy |

## Huawei SUN2000 inverter

**id** `huawei_sun2000` · **vendor** Huawei · **model** SUN2000 (KTL-L1 / KTL-M0/M1/M2 and similar) · **version** 0.1.0 · **registers** 56

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Huawei 'Solar Inverter Modbus Interface Definitions' (Huawei SUN2000 Modbus interface, register 30000-32114 tables, device status codes, State/Alarm bit fields); cross-read against wlcrs/huawei-solar-lib register definitions. Not yet checked on hardware.

> Huawei SUN2000 string or hybrid inverter over Modbus TCP (SDongle or the inverter's WLAN) or Modbus RTU, read-only: identity 30000-30076 (model, serial, PN, firmware, strings, MPPTs, rated and maximum power), the State 1/2/3 and Alarm 1/2/3 bit fields at 32000-32010, PV1-PV8 voltage and current from 32016, the AC block 32064-32094 (input power, line and phase voltages and currents, active and reactive power, PF, frequency, efficiency, internal temperature, insulation, device status, fault code, startup/shutdown time) and the total (32106) and daily (32114) yield, served in Wh. Big-endian, high word first. The DTSU666 meter and the LUNA2000 battery behind the inverter have their own templates (huawei_dtsu666_via_sun2000, huawei_luna2000): add them as further devices on the same connection and unit ID, only where the site has them. PV5-PV8 are a separate read, so a model with four strings that refuses them does not lose PV1-PV4. Field notes: enable Modbus TCP on the SDongle in FusionSolar (Dongle parameters -> Modbus TCP -> Enable unrestricted); unit ID = the inverter's RS485 address (usually 1); the dongle serves ONE Modbus client only, so keep a single gateway connection and poll every 10-30 s; port 502 on the SDongle, 6607 on the inverter's own WLAN access point; Modbus RTU direct on the inverter's RS485 is 9600 8N1. The inverter is the master of its RS485 bus to the DTSU666 meter: never add a second master there, use the listen-only rtu_tap mode to watch it. SunSpec (40000) is a quick alternative without battery, meter or alarms.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 30000 / 0x7530 | `model` | Model | string:15 | 1 | — | static |
| 30015 / 0x753F | `serial` | Serial number | string:10 | 1 | — | static |
| 30025 / 0x7549 | `part_number` | Part number (PN) | string:10 | 1 | — | static |
| 30035 / 0x7553 | `firmware_version` | Firmware version | string:15 | 1 | — | static |
| 30050 / 0x7562 | `software_version` | Software version | string:15 | 1 | — | static |
| 30070 / 0x7576 | `model_id` | Model ID | uint16 | 1 | — | static |
| 30071 / 0x7577 | `pv_string_count` | Number of PV strings | uint16 | 1 | — | static |
| 30072 / 0x7578 | `mppt_modules` | Number of MPP trackers | uint16 | 1 | — | static |
| 30073 / 0x7579 | `rated_power` | Rated power | uint32 | 1 | W | static |
| 30075 / 0x757B | `max_active_power` | Maximum active power | uint32 | 1 | W | static |
| 32000 / 0x7D00 | `state_1` | State 1 | uint16 | 1 | — | normal |
| 32002 / 0x7D02 | `state_2` | State 2 | uint16 | 1 | — | normal |
| 32003 / 0x7D03 | `state_3` | State 3 | uint32 | 1 | — | normal |
| 32008 / 0x7D08 | `alarm_1` | Alarm 1 | uint16 | 1 | — | normal |
| 32009 / 0x7D09 | `alarm_2` | Alarm 2 | uint16 | 1 | — | normal |
| 32010 / 0x7D0A | `alarm_3` | Alarm 3 | uint16 | 1 | — | normal |
| 32016 / 0x7D10 | `voltage_dc_mppt1` | PV1 voltage | int16 | 10 | V | fast |
| 32017 / 0x7D11 | `current_dc_mppt1` | PV1 current | int16 | 100 | A | fast |
| 32018 / 0x7D12 | `voltage_dc_mppt2` | PV2 voltage | int16 | 10 | V | fast |
| 32019 / 0x7D13 | `current_dc_mppt2` | PV2 current | int16 | 100 | A | fast |
| 32020 / 0x7D14 | `voltage_dc_mppt3` | PV3 voltage | int16 | 10 | V | fast |
| 32021 / 0x7D15 | `current_dc_mppt3` | PV3 current | int16 | 100 | A | fast |
| 32022 / 0x7D16 | `voltage_dc_mppt4` | PV4 voltage | int16 | 10 | V | fast |
| 32023 / 0x7D17 | `current_dc_mppt4` | PV4 current | int16 | 100 | A | fast |
| 32024 / 0x7D18 | `voltage_dc_mppt5` | PV5 voltage | int16 | 10 | V | pv_extra |
| 32025 / 0x7D19 | `current_dc_mppt5` | PV5 current | int16 | 100 | A | pv_extra |
| 32026 / 0x7D1A | `voltage_dc_mppt6` | PV6 voltage | int16 | 10 | V | pv_extra |
| 32027 / 0x7D1B | `current_dc_mppt6` | PV6 current | int16 | 100 | A | pv_extra |
| 32028 / 0x7D1C | `voltage_dc_mppt7` | PV7 voltage | int16 | 10 | V | pv_extra |
| 32029 / 0x7D1D | `current_dc_mppt7` | PV7 current | int16 | 100 | A | pv_extra |
| 32030 / 0x7D1E | `voltage_dc_mppt8` | PV8 voltage | int16 | 10 | V | pv_extra |
| 32031 / 0x7D1F | `current_dc_mppt8` | PV8 current | int16 | 100 | A | pv_extra |
| 32064 / 0x7D40 | `power_dc` | Input power | int32 | 1 | W | fast |
| 32066 / 0x7D42 | `voltage_l1_l2` | Line voltage A-B | uint16 | 10 | V | fast |
| 32067 / 0x7D43 | `voltage_l2_l3` | Line voltage B-C | uint16 | 10 | V | fast |
| 32068 / 0x7D44 | `voltage_l3_l1` | Line voltage C-A | uint16 | 10 | V | fast |
| 32069 / 0x7D45 | `voltage_l1_n` | Phase A voltage | uint16 | 10 | V | fast |
| 32070 / 0x7D46 | `voltage_l2_n` | Phase B voltage | uint16 | 10 | V | fast |
| 32071 / 0x7D47 | `voltage_l3_n` | Phase C voltage | uint16 | 10 | V | fast |
| 32072 / 0x7D48 | `current_l1` | Phase A current | int32 | 1000 | A | fast |
| 32074 / 0x7D4A | `current_l2` | Phase B current | int32 | 1000 | A | fast |
| 32076 / 0x7D4C | `current_l3` | Phase C current | int32 | 1000 | A | fast |
| 32078 / 0x7D4E | `power_active_peak_today` | Peak active power today | int32 | 1 | W | normal |
| 32080 / 0x7D50 | `power_active_total` | Active power | int32 | 1 | W | fast |
| 32082 / 0x7D52 | `power_reactive_total` | Reactive power | int32 | 1 | var | fast |
| 32084 / 0x7D54 | `power_factor_total` | Power factor | int16 | 1000 | — | fast |
| 32085 / 0x7D55 | `frequency` | Grid frequency | uint16 | 100 | Hz | fast |
| 32086 / 0x7D56 | `efficiency` | Efficiency | uint16 | 100 | % | normal |
| 32087 / 0x7D57 | `temperature_cabinet` | Internal temperature | int16 | 10 | °C | normal |
| 32088 / 0x7D58 | `insulation_resistance` | Insulation resistance | uint16 | 1000 | MΩ | normal |
| 32089 / 0x7D59 | `vendor_state` | Device status code | uint16 | 1 | — | normal |
| 32090 / 0x7D5A | `fault_code` | Fault code | uint16 | 1 | — | normal |
| 32091 / 0x7D5B | `startup_time` | Startup time | uint32 | 1 | — | normal |
| 32093 / 0x7D5D | `shutdown_time` | Shutdown time | uint32 | 1 | — | normal |
| 32106 / 0x7D6A | `energy_active_generated` | Total yield | uint32 | 0.1 | Wh | energy |
| 32114 / 0x7D72 | `energy_today` | Daily yield | uint32 | 0.1 | Wh | energy |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `vendor_state` | 31 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state == 768 or fault_code > 0) else 0` | — |
| `status_active` | `status/active` | `1 if (vendor_state == 512 or vendor_state == 513 or vendor_state == 514 or vendor_state == 515) else 0` | — |

## KEBA KeContact P30 wallbox

**id** `keba_p30` · **vendor** KEBA · **model** KeContact P30 c-series and x-series · **version** 0.1.0 · **registers** 17

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** KEBA KeContact P30 Modbus TCP Programmer's Guide V1.07 (https://taphome.com/compatibility/devices/keba-kecontact-p30-charging-station/manufacturer/modbus-tcp-programmers-guide.pdf); cross-read with evcc charger/keba-modbus.go (https://github.com/evcc-io/evcc/blob/master/charger/keba-modbus.go)

> KEBA KeContact P30 wallbox over Modbus TCP: port 502, unit id 255, read with function 3. The register numbers of the maker's guide are used as they are, nothing is subtracted; every value is 32 bits, high word first.

Switch it on first: on the c-series DIP switch DSW1.3 (firmware 3.10.16 or newer), on the x-series in the web interface (software 1.11 or newer). Do not use Modbus TCP and the UDP interface at the same time. A station without a meter gives 0 for power and energy. For a P40 use keba_p40.

The station answers one value (two registers) per request and wants half a second between requests, so the often-read group is kept small. The RFID tag of the session is left out on purpose: it is personal data.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1000 / 0x03E8 | `ev_status` | Charging state | uint32 | 1 | — | fast |
| 1004 / 0x03EC | `cable_state` | Cable and car | uint32 | 1 | — | fast |
| 1006 / 0x03EE | `error_code` | Error code | uint32 | 1 | — | energy |
| 1008 / 0x03F0 | `current_l1` | Current L1 | uint32 | 1000 | A | fast |
| 1010 / 0x03F2 | `current_l2` | Current L2 | uint32 | 1000 | A | fast |
| 1012 / 0x03F4 | `current_l3` | Current L3 | uint32 | 1000 | A | fast |
| 1014 / 0x03F6 | `serial` | Serial number | uint32 | 1 | — | identity |
| 1016 / 0x03F8 | `product_code` | Product code | uint32 | 1 | — | identity |
| 1018 / 0x03FA | `firmware_code` | Firmware version (code) | uint32 | 1 | — | identity |
| 1020 / 0x03FC | `ev_power` | Charging power | uint32 | 1000 | W | fast |
| 1036 / 0x040C | `ev_energy_total` | Total energy charged | uint32 | 10 | Wh | energy |
| 1040 / 0x0410 | `voltage_l1_n` | Voltage L1 | uint32 | 1 | V | energy |
| 1042 / 0x0412 | `voltage_l2_n` | Voltage L2 | uint32 | 1 | V | energy |
| 1044 / 0x0414 | `voltage_l3_n` | Voltage L3 | uint32 | 1 | V | energy |
| 1100 / 0x044C | `ev_current_limit` | Current limit in force | uint32 | 1000 | A | energy |
| 1110 / 0x0456 | `current_max_supported` | Highest current of the hardware | uint32 | 1000 | A | identity |
| 1502 / 0x05DE | `ev_energy_session` | Energy of this session | uint32 | 10 | Wh | fast |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `ev_connected` | `ev_connected` | `state_is(cable_state, "Car connected, not locked", "Car connected, locked")` | — |

## KEBA KeContact P40 wallbox

**id** `keba_p40` · **vendor** KEBA · **model** KeContact P40 and P40 Pro · **version** 0.1.0 · **registers** 17

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** KEBA KeContact P40 Modbus TCP Programmer's Guide V1.02 (https://solar-distribution.baywa-re.de/out/media/12_-_KEBA_KC_P40_kecontactp40modbustcp_pgen.pdf); cross-read with evcc charger/keba-modbus.go (https://github.com/evcc-io/evcc/blob/master/charger/keba-modbus.go)

> KEBA KeContact P40 wallbox over Modbus TCP: port 502, unit id 255, read with function 3. The register numbers of the maker's guide are used as they are, nothing is subtracted; every value is 32 bits, high word first.

Switch Modbus TCP on in the KEBA eMobility App first. The energy counters are in 0.1 Wh from software 1.2.1 on; older software gives whole Wh, so update it first. A P30 has another product and firmware coding: use keba_p30 for it.

The station answers one value (two registers) per request and wants half a second between requests, so the often-read group is kept small. The RFID tag of the session is left out on purpose: it is personal data.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1000 / 0x03E8 | `ev_status` | Charging state | uint32 | 1 | — | fast |
| 1004 / 0x03EC | `cable_state` | Cable and car | uint32 | 1 | — | fast |
| 1006 / 0x03EE | `error_code` | Error code | uint32 | 1 | — | energy |
| 1008 / 0x03F0 | `current_l1` | Current L1 | uint32 | 1000 | A | fast |
| 1010 / 0x03F2 | `current_l2` | Current L2 | uint32 | 1000 | A | fast |
| 1012 / 0x03F4 | `current_l3` | Current L3 | uint32 | 1000 | A | fast |
| 1014 / 0x03F6 | `serial` | Serial number | uint32 | 1 | — | identity |
| 1016 / 0x03F8 | `product_code` | Product code | uint32 | 1 | — | identity |
| 1018 / 0x03FA | `firmware_code` | Firmware version (code) | uint32 | 1 | — | identity |
| 1020 / 0x03FC | `ev_power` | Charging power | uint32 | 1000 | W | fast |
| 1036 / 0x040C | `ev_energy_total` | Total energy charged | uint32 | 10 | Wh | energy |
| 1040 / 0x0410 | `voltage_l1_n` | Voltage L1 | uint32 | 1 | V | energy |
| 1042 / 0x0412 | `voltage_l2_n` | Voltage L2 | uint32 | 1 | V | energy |
| 1044 / 0x0414 | `voltage_l3_n` | Voltage L3 | uint32 | 1 | V | energy |
| 1100 / 0x044C | `ev_current_limit` | Current limit in force | uint32 | 1000 | A | energy |
| 1110 / 0x0456 | `current_max_supported` | Highest current of the hardware | uint32 | 1000 | A | identity |
| 1502 / 0x05DE | `ev_energy_session` | Energy of this session | uint32 | 10 | Wh | fast |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `ev_connected` | `ev_connected` | `state_is(cable_state, "Car connected, not locked", "Car connected, locked")` | — |

## Kostal Plenticore inverter

**id** `kostal_plenticore` · **vendor** Kostal · **model** PLENTICORE plus, PLENTICORE G2/G3, PLENTICORE BI, PIKO IQ · **version** 0.1.0 · **registers** 74

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** KOSTAL 'Interface description MODBUS (TCP) & SunSpec', edition 11/2026 (https://www.kostal-solar-electric.com/fileadmin/downloadcenter/kse/BA/Protokollbeschreibung/BA_KOSTAL_Interface_MODBUS-TCP_SunSpec_with_Control.pdf) and the 2020 edition; cross-read against HerrHozi/Kostal (https://github.com/HerrHozi/Kostal), CrunkA3/ha_kostal_plenticore_modbus (https://github.com/CrunkA3/ha_kostal_plenticore_modbus), kilianknoll/kostal-modbusquery (https://github.com/kilianknoll/kostal-modbusquery) and evcc template kostal-plenticore-gen2 (https://github.com/evcc-io/evcc). Not yet tried on a device.

> Kostal PLENTICORE hybrid or PV inverter over Modbus TCP with Kostal's own register map, read-only: identity, inverter state, AC power per phase and total, DC inputs, battery (SOC, voltage, current, power, temperature, cycles), the energy meter at the grid connection, house load by source and energy counters. The register numbers in Kostal's document are protocol addresses, used as they are; function code 3. Word order: low word first (CDAB), which is Kostal's factory setting 'little-endian (CDAB) Standard Modbus'; if the inverter is set to 'big-endian (ABCD) Sunspec', change the device's word order too. Connection: turn Modbus on in the inverter's web interface: Settings, Modbus / SunSpec (TCP); port 1502, unit ID 71 (can be changed there). Keep to one Modbus client. Sign: battery current and power are inverted to + charging; the grid meter is + import already when it is installed at the grid connection. Models: a PLENTICORE BI is a battery inverter without PV inputs, a PIKO IQ or a PLENTICORE without a battery has no battery: those values mean nothing there. Needs firmware UI 01.30 (first generation), SW 02.22 (G2) or SW 3.07.10 (G3) or newer for the whole map.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 6 / 0x0006 | `part_number` | Article number | string:8 | 1 | — | static |
| 46 / 0x002E | `firmware_version` | IO controller software | string:8 | 1 | — | static |
| 56 / 0x0038 | `vendor_state` | Inverter state | uint32 | 1 | — | normal |
| 98 / 0x0062 | `temperature` | Controller temperature | float | 1 | °C | normal |
| 100 / 0x0064 | `power_dc` | Total DC power | float | 1 | W | fast |
| 106 / 0x006A | `load_from_battery` | Load covered by battery | float | 1 | W | fast |
| 108 / 0x006C | `load_from_grid` | Load covered by grid | float | 1 | W | fast |
| 110 / 0x006E | `load_energy_from_battery` | Load energy from battery | float | 1 | Wh | energy |
| 112 / 0x0070 | `load_energy_from_grid` | Load energy from grid | float | 1 | Wh | energy |
| 114 / 0x0072 | `load_energy_from_pv` | Load energy from PV | float | 1 | Wh | energy |
| 116 / 0x0074 | `load_from_pv` | Load covered by PV | float | 1 | W | fast |
| 118 / 0x0076 | `load_energy_total` | Load energy (total) | float | 1 | Wh | energy |
| 120 / 0x0078 | `insulation_resistance` | Insulation resistance | float | 1 | Ohm | normal |
| 150 / 0x0096 | `power_factor_total` | Power factor | float | 1 | — | fast |
| 152 / 0x0098 | `frequency` | Grid frequency | float | 1 | Hz | fast |
| 154 / 0x009A | `current_l1` | L1 current | float | 1 | A | fast |
| 156 / 0x009C | `power_active_l1` | L1 active power | float | 1 | W | fast |
| 158 / 0x009E | `voltage_l1_n` | L1-N voltage | float | 1 | V | fast |
| 160 / 0x00A0 | `current_l2` | L2 current | float | 1 | A | fast |
| 162 / 0x00A2 | `power_active_l2` | L2 active power | float | 1 | W | fast |
| 164 / 0x00A4 | `voltage_l2_n` | L2-N voltage | float | 1 | V | fast |
| 166 / 0x00A6 | `current_l3` | L3 current | float | 1 | A | fast |
| 168 / 0x00A8 | `power_active_l3` | L3 active power | float | 1 | W | fast |
| 170 / 0x00AA | `voltage_l3_n` | L3-N voltage | float | 1 | V | fast |
| 172 / 0x00AC | `power_active_total` | Active power | float | 1 | W | fast |
| 174 / 0x00AE | `power_reactive_total` | Reactive power | float | 1 | var | fast |
| 178 / 0x00B2 | `power_apparent_total` | Apparent power | float | 1 | VA | fast |
| 194 / 0x00C2 | `cycles` | Battery cycles | float | 1 | — | normal |
| 200 / 0x00C8 | `battery_current` | Battery current | float | -1 | A | fast |
| 210 / 0x00D2 | `soc` | State of charge | float | 1 | % | fast |
| 214 / 0x00D6 | `battery_temperature` | Battery temperature | float | 1 | °C | normal |
| 216 / 0x00D8 | `pack_voltage` | Battery voltage | float | 1 | V | fast |
| 222 / 0x00DE | `grid_current_l1` | Meter L1 current | float | 1 | A | fast |
| 224 / 0x00E0 | `grid_power_l1` | Meter L1 power | float | 1 | W | fast |
| 230 / 0x00E6 | `grid_voltage_l1` | Meter L1 voltage | float | 1 | V | fast |
| 232 / 0x00E8 | `grid_current_l2` | Meter L2 current | float | 1 | A | fast |
| 234 / 0x00EA | `grid_power_l2` | Meter L2 power | float | 1 | W | fast |
| 240 / 0x00F0 | `grid_voltage_l2` | Meter L2 voltage | float | 1 | V | fast |
| 242 / 0x00F2 | `grid_current_l3` | Meter L3 current | float | 1 | A | fast |
| 244 / 0x00F4 | `grid_power_l3` | Meter L3 power | float | 1 | W | fast |
| 250 / 0x00FA | `grid_voltage_l3` | Meter L3 voltage | float | 1 | V | fast |
| 252 / 0x00FC | `power_grid` | Grid power | float | 1 | W | fast |
| 254 / 0x00FE | `grid_reactive_power` | Meter reactive power | float | 1 | var | fast |
| 258 / 0x0102 | `current_dc_mppt1` | DC1 current | float | 1 | A | fast |
| 260 / 0x0104 | `power_dc_mppt1` | DC1 power | float | 1 | W | fast |
| 266 / 0x010A | `voltage_dc_mppt1` | DC1 voltage | float | 1 | V | fast |
| 268 / 0x010C | `current_dc_mppt2` | DC2 current | float | 1 | A | fast |
| 270 / 0x010E | `power_dc_mppt2` | DC2 power | float | 1 | W | fast |
| 276 / 0x0114 | `voltage_dc_mppt2` | DC2 voltage | float | 1 | V | fast |
| 278 / 0x0116 | `current_dc_mppt3` | DC3 current | float | 1 | A | fast |
| 280 / 0x0118 | `power_dc_mppt3` | DC3 power | float | 1 | W | fast |
| 286 / 0x011E | `voltage_dc_mppt3` | DC3 voltage | float | 1 | V | fast |
| 320 / 0x0140 | `energy_active_generated` | Total yield | float | 1 | Wh | energy |
| 322 / 0x0142 | `energy_today` | Yield today | float | 1 | Wh | energy |
| 324 / 0x0144 | `energy_year` | Yield this year | float | 1 | Wh | energy |
| 326 / 0x0146 | `energy_month` | Yield this month | float | 1 | Wh | energy |
| 531 / 0x0213 | `rated_power` | Maximum power | uint16 | 1 | W | static |
| 535 / 0x0217 | `manufacturer` | Manufacturer | string:16 | 1 | — | static |
| 559 / 0x022F | `serial` | Serial number | string:16 | 1 | — | static |
| 582 / 0x0246 | `battery_power` | Battery power | int16 | -1 | W | fast |
| 768 / 0x0300 | `model` | Product name | string:32 | 1 | — | static |
| 800 / 0x0320 | `power_class` | Power class | string:32 | 1 | — | static |
| 1046 / 0x0416 | `battery_energy_charged_dc` | Battery charged, DC side | float | 1 | Wh | energy2 |
| 1048 / 0x0418 | `battery_energy_discharged_dc` | Battery discharged, DC side | float | 1 | Wh | energy2 |
| 1050 / 0x041A | `battery_energy_charged_ac` | Battery charged, AC side | float | 1 | Wh | energy2 |
| 1052 / 0x041C | `battery_energy_to_grid` | Battery to grid | float | 1 | Wh | energy2 |
| 1054 / 0x041E | `battery_energy_from_grid` | Grid to battery | float | 1 | Wh | energy2 |
| 1056 / 0x0420 | `pv_energy_total` | PV energy, DC | float | 1 | Wh | energy2 |
| 1058 / 0x0422 | `energy_dc_mppt1` | PV1 energy | float | 1 | Wh | energy2 |
| 1060 / 0x0424 | `energy_dc_mppt2` | PV2 energy | float | 1 | Wh | energy2 |
| 1062 / 0x0426 | `energy_dc_mppt3` | PV3 energy | float | 1 | Wh | energy2 |
| 1064 / 0x0428 | `ac_energy_to_grid` | AC side to grid | float | 1 | Wh | energy2 |
| 1066 / 0x042A | `power_pv` | PV power | float | 1 | W | fast2 |
| 1068 / 0x042C | `battery_work_capacity` | Battery work capacity | float | 1 | Wh | normal2 |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `power_load` | `power_load` | `0 - (load_from_battery + load_from_grid + load_from_pv)` | — |
| `status_text` | `status/text` | `vendor_state` | 18 states |
| `status_active` | `status/active` | `1 if (vendor_state == 6 or vendor_state == 7) else 0` | — |

## Generic MQTT (JSON)

**id** `mqtt_json_generic` · **vendor** Generic · **model** MQTT JSON source · **version** 1.0.0 · **registers** 3

- **Transport:** MQTT — values by `json_path` from the subscribed payload

> Starter map for a device that publishes JSON on MQTT (Shelly, Tasmota, Zigbee2MQTT, ESPHome, custom). Each measurement reads a topic and a json_path into the payload — edit these to match your device, then add or remove rows in Measurements.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `power` | Power | float | 1 | W | normal |
| 2 / 0x0002 | `voltage` | Voltage | float | 1 | V | normal |
| 3 / 0x0003 | `current` | Current | float | 1 | A | normal |

## NIBE S-series ground source heat pump

**id** `nibe_s_series` · **vendor** NIBE · **model** S1155, S1255, S1156, S1256 (ground source) · **version** 0.1.0 · **registers** 42

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** NIBE, Technical information MODBUS S-series, M12676EN, TIF EN 2349 (https://headless.nibe.eu/download/18.3bd9d98318c457ffd811678/1703680919076/M12676EN2.pdf) and the older TIF EN 2118; cross-read with the yozik04/nibe register lists (https://github.com/yozik04/nibe) and evcc nibe-s-series.yaml (https://github.com/evcc-io/evcc/blob/master/templates/definition/charger/nibe-s-series.yaml)

> NIBE S-series ground source heat pumps with a variable-speed compressor, over the Modbus TCP server built into the control: port 502, unit id 1. Switch it on in menu 7.5.9; software 2.2.1 or newer is needed. Air/water systems with an indoor module and an outdoor unit use nibe_s_series_air; the older F-series has other registers and needs the MODBUS 40 accessory.

The addresses are the ids of the maker's list, used as they are (community lists that write 30001 or 40001 plus the id mean the same register). Values are input registers (function 4), settings holding registers (function 3). 32-bit values come low word first. One-byte values fill a whole register.

The control takes at most 20 registers in one request and 100 registers per second. Which rows a model has depends on its accessories: the control can export its own list to a USB memory in menu 7.5.9. A row that your model does not have stays empty or is refused: remove it.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 18 / 0x0012 | `degree_minutes` | Degree minutes | int16 | 10 | — | fast |
| 26 / 0x001A | `heating_curve` | Heating curve | int16 | 1 | — | slow |
| 30 / 0x001E | `heating_offset` | Heating curve offset | int16 | 1 | — | slow |
| 56 / 0x0038 | `dhw_demand` | Hot water demand | int16 | 1 | — | slow |
| 237 / 0x00ED | `operating_mode` | Operating mode | uint16 | 1 | — | slow |
| 1 / 0x0001 | `outdoor_temp` | Outdoor temperature | int16 | 10 | °C | fast |
| 5 / 0x0005 | `supply_temp` | Supply temperature | int16 | 10 | °C | fast |
| 7 / 0x0007 | `return_temp` | Return temperature | int16 | 10 | °C | fast |
| 8 / 0x0008 | `dhw_top_temp` | Hot water top | int16 | 10 | °C | fast |
| 9 / 0x0009 | `dhw_charging_temp` | Hot water charging | int16 | 10 | °C | fast |
| 10 / 0x000A | `brine_in_temp` | Brine in | int16 | 10 | °C | fast |
| 11 / 0x000B | `brine_out_temp` | Brine out | int16 | 10 | °C | fast |
| 12 / 0x000C | `condenser_temp` | Condenser supply | int16 | 10 | °C | fast |
| 13 / 0x000D | `discharge_temp` | Discharge gas | int16 | 10 | °C | fast |
| 14 / 0x000E | `liquid_line_temp` | Liquid line | int16 | 10 | °C | fast |
| 16 / 0x0010 | `suction_gas_temp` | Suction gas | int16 | 10 | °C | fast |
| 26 / 0x001A | `room_temp` | Room temperature 1 | int16 | 10 | °C | slow |
| 39 / 0x0027 | `external_supply_temp` | External supply temperature | int16 | 10 | °C | fast |
| 40 / 0x0028 | `flow` | Water flow | int16 | 10 | l/min | fast |
| 46 / 0x002E | `current_l3` | Current sensor BE3 | uint32 | 10 | A | fast |
| 48 / 0x0030 | `current_l2` | Current sensor BE2 | uint32 | 10 | A | fast |
| 50 / 0x0032 | `current_l1` | Current sensor BE1 | uint32 | 10 | A | fast |
| 86 / 0x0056 | `compressor_sensor_temp` | Compressor sensor | int16 | 10 | °C | fast |
| 1017 / 0x03F9 | `calculated_supply_temp` | Calculated supply temperature | int16 | 10 | °C | fast |
| 1025 / 0x0401 | `additional_heat_hours` | Additional heat running time | int32 | 10 | h | energy |
| 1028 / 0x0404 | `priority` | Works on now | uint16 | 1 | — | fast |
| 1029 / 0x0405 | `additional_heat_step` | Additional heat step | uint16 | 1 | — | fast |
| 1046 / 0x0416 | `compressor_frequency` | Compressor frequency | uint16 | 10 | Hz | fast |
| 1083 / 0x043B | `compressor_starts` | Compressor starts | int32 | 1 | — | slow |
| 1087 / 0x043F | `compressor_hours` | Compressor running time | int32 | 1 | h | slow |
| 1100 / 0x044C | `compressor_status` | Compressor | uint16 | 1 | — | fast |
| 1102 / 0x044E | `heating_pump_speed` | Heating medium pump speed | uint16 | 1 | % | fast |
| 1104 / 0x0450 | `brine_pump_speed` | Brine pump speed | uint16 | 1 | % | fast |
| 1575 / 0x0627 | `heat_energy_dhw` | Heat made for hot water | uint32 | 0.01 | Wh | energy |
| 1577 / 0x0629 | `heat_energy_heating` | Heat made for heating | uint32 | 0.01 | Wh | energy |
| 1583 / 0x062F | `heat_energy_dhw_compressor` | Heat for hot water, compressor only | uint32 | 0.01 | Wh | energy |
| 1585 / 0x0631 | `heat_energy_heating_compressor` | Heat for heating, compressor only | uint32 | 0.01 | Wh | energy |
| 1975 / 0x07B7 | `alarm_number` | Alarm number | uint16 | 1 | — | slow |
| 2014 / 0x07DE | `dhw_start_temp` | Hot water start sensor | int16 | 10 | °C | fast |
| 2196 / 0x0894 | `dhw_valve` | Hot water valve | int16 | 1 | — | fast |
| 2305 / 0x0901 | `power_consumption` | Electric power used | uint32 | 0.1 | W | fast |
| 3823 / 0x0EEF | `energy_consumption` | Electric energy used | uint32 | 0.01 | Wh | energy |

## NIBE S-series air/water heat pump with indoor module

**id** `nibe_s_series_air` · **vendor** NIBE · **model** VVM S320, VVM S325, S320, S325, S330, S332 with an outdoor unit F2040, F2120, S2125 · **version** 0.1.0 · **registers** 40

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** NIBE, Technical information MODBUS S-series, M12676EN, TIF EN 2349 (https://headless.nibe.eu/download/18.3bd9d98318c457ffd811678/1703680919076/M12676EN2.pdf) and the older TIF EN 2118; cross-read with the yozik04/nibe register lists (https://github.com/yozik04/nibe) and evcc nibe-s-series.yaml (https://github.com/evcc-io/evcc/blob/master/templates/definition/charger/nibe-s-series.yaml)

> NIBE S-series indoor modules with one air/water outdoor unit, over the Modbus TCP server built into the control: port 502, unit id 1. Switch it on in menu 7.5.9; software 2.2.1 or newer is needed. Ground source models use nibe_s_series; the older F-series has other registers and needs the MODBUS 40 accessory.

The addresses are the ids of the maker's list, used as they are (community lists that write 30001 or 40001 plus the id mean the same register). Values are input registers (function 4), settings holding registers (function 3). 32-bit values come low word first. One-byte values fill a whole register.

The control takes at most 20 registers in one request and 100 registers per second. Which rows a model has depends on its accessories: the control can export its own list to a USB memory in menu 7.5.9. A row that your model does not have stays empty or is refused: remove it.

This map is for outdoor unit 1 (EB101). The S330 and S332 were read only in the second source, not in the maker's document.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 18 / 0x0012 | `degree_minutes` | Degree minutes | int16 | 10 | — | fast |
| 26 / 0x001A | `heating_curve` | Heating curve | int16 | 1 | — | slow |
| 30 / 0x001E | `heating_offset` | Heating curve offset | int16 | 1 | — | slow |
| 56 / 0x0038 | `dhw_demand` | Hot water demand | int16 | 1 | — | slow |
| 237 / 0x00ED | `operating_mode` | Operating mode | uint16 | 1 | — | slow |
| 1 / 0x0001 | `outdoor_temp` | Outdoor temperature | int16 | 10 | °C | fast |
| 5 / 0x0005 | `supply_temp` | Supply temperature | int16 | 10 | °C | fast |
| 7 / 0x0007 | `return_temp` | Return temperature | int16 | 10 | °C | fast |
| 8 / 0x0008 | `dhw_top_temp` | Hot water top | int16 | 10 | °C | fast |
| 9 / 0x0009 | `dhw_charging_temp` | Hot water charging | int16 | 10 | °C | fast |
| 26 / 0x001A | `room_temp` | Room temperature 1 | int16 | 10 | °C | slow |
| 40 / 0x0028 | `flow` | Water flow | int16 | 10 | l/min | fast |
| 46 / 0x002E | `current_l3` | Current sensor BE3 | uint32 | 10 | A | fast |
| 48 / 0x0030 | `current_l2` | Current sensor BE2 | uint32 | 10 | A | fast |
| 50 / 0x0032 | `current_l1` | Current sensor BE1 | uint32 | 10 | A | fast |
| 400 / 0x0190 | `outdoor_alarm_number` | Outdoor unit alarm number | uint16 | 1 | — | slow |
| 550 / 0x0226 | `low_pressure_temp` | Low pressure as temperature | int16 | 10 | °C | fast |
| 551 / 0x0227 | `high_pressure_temp` | High pressure as temperature | int16 | 10 | °C | fast |
| 1017 / 0x03F9 | `calculated_supply_temp` | Calculated supply temperature | int16 | 10 | °C | fast |
| 1025 / 0x0401 | `additional_heat_hours` | Additional heat running time | int32 | 10 | h | energy |
| 1028 / 0x0404 | `priority` | Works on now | uint16 | 1 | — | fast |
| 1029 / 0x0405 | `additional_heat_step` | Additional heat step | uint16 | 1 | — | fast |
| 1475 / 0x05C3 | `outdoor_unit_return_temp` | Outdoor unit return | int16 | 10 | °C | fast |
| 1478 / 0x05C6 | `condenser_temp` | Condenser supply | int16 | 10 | °C | fast |
| 1479 / 0x05C7 | `discharge_temp` | Discharge gas | int16 | 10 | °C | fast |
| 1480 / 0x05C8 | `liquid_line_temp` | Liquid line | int16 | 10 | °C | fast |
| 1481 / 0x05C9 | `suction_gas_temp` | Suction gas | int16 | 10 | °C | fast |
| 1489 / 0x05D1 | `compressor_starts` | Compressor starts | int32 | 1 | — | slow |
| 1575 / 0x0627 | `heat_energy_dhw` | Heat made for hot water | uint32 | 0.01 | Wh | energy |
| 1577 / 0x0629 | `heat_energy_heating` | Heat made for heating | uint32 | 0.01 | Wh | energy |
| 1583 / 0x062F | `heat_energy_dhw_compressor` | Heat for hot water, compressor only | uint32 | 0.01 | Wh | energy |
| 1585 / 0x0631 | `heat_energy_heating_compressor` | Heat for heating, compressor only | uint32 | 0.01 | Wh | energy |
| 1621 / 0x0655 | `outdoor_unit_air_temp` | Air temperature at the outdoor unit | int16 | 10 | °C | fast |
| 1622 / 0x0656 | `evaporator_temp` | Evaporator | int16 | 10 | °C | fast |
| 1636 / 0x0664 | `heating_pump_speed` | Heating medium pump speed | uint16 | 1 | % | fast |
| 1803 / 0x070B | `compressor_frequency` | Compressor frequency | int16 | 10 | Hz | fast |
| 1805 / 0x070D | `defrost` | Defrost | uint16 | 1 | — | fast |
| 1975 / 0x07B7 | `alarm_number` | Alarm number | uint16 | 1 | — | slow |
| 2305 / 0x0901 | `power_consumption` | Electric power used | uint32 | 0.1 | W | fast |
| 3823 / 0x0EEF | `energy_consumption` | Electric energy used | uint32 | 0.01 | Wh | energy |

## Orno OR-WE-516 / OR-WE-517 (3-phase)

**id** `orno_we516` · **vendor** Orno · **model** OR-WE-516, OR-WE-517 · **version** 0.1.0 · **registers** 35

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Orno, OR-WE-513/516/517 Service and assembly manual, 11/2017, for the connection (https://files.orno.pl/manuals/OR-WE-513,516,517_manual_EN.pdf); registers: the list taken from Orno's configuration software, https://github.com/volkszaehler/mbmd/issues/127; cross-read, every register, against OpenEMS MeterBgeTechDrt428M2Impl, the same meter under the name B+G E-Tech DRT428M-2 (https://github.com/OpenEMS/openems/tree/develop/io.openems.edge.meter.bgetech), and, without the import, export and reactive energy, https://gist.github.com/patagonaa/a40529d352873377f352fa2c97266f8f.

> Orno OR-WE-516 and OR-WE-517 three-phase energy meters, direct connection up to 80 A. HOLDING registers (FC03), 32-bit floats, high word first; the addresses are the ones sent on the bus, nothing is converted. Power is kept in kW, kvar and kVA and energy in kWh and kvarh, given here in W, var, VA, Wh and varh. Connection: RS485, factory settings address 1, 9600 baud, EVEN parity, 1 stop bit. The two models answer the same rows here; the OR-WE-517 also counts four tariffs, left out. The OR-WE-504, 514, 515 and 525 have other registers. The registers are not from a document of the maker: Orno's manual gives the connection but no register table. They come from other published sources, a list that a user took from Orno's configuration program and independent integrations. B+G E-Tech sells the same meter as DRT428M. Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 14 / 0x000E | `voltage_l1_n` | Voltage L1-N | float | 1 | V | fast |
| 16 / 0x0010 | `voltage_l2_n` | Voltage L2-N | float | 1 | V | fast |
| 18 / 0x0012 | `voltage_l3_n` | Voltage L3-N | float | 1 | V | fast |
| 20 / 0x0014 | `frequency` | Frequency | float | 1 | Hz | fast |
| 22 / 0x0016 | `current_l1` | Current L1 | float | 1 | A | fast |
| 24 / 0x0018 | `current_l2` | Current L2 | float | 1 | A | fast |
| 26 / 0x001A | `current_l3` | Current L3 | float | 1 | A | fast |
| 28 / 0x001C | `power_active_total` | Active power total | float | 0.001 | W | fast |
| 30 / 0x001E | `power_active_l1` | Active power L1 | float | 0.001 | W | fast |
| 32 / 0x0020 | `power_active_l2` | Active power L2 | float | 0.001 | W | fast |
| 34 / 0x0022 | `power_active_l3` | Active power L3 | float | 0.001 | W | fast |
| 36 / 0x0024 | `power_reactive_total` | Reactive power total | float | 0.001 | var | normal |
| 38 / 0x0026 | `power_reactive_l1` | Reactive power L1 | float | 0.001 | var | normal |
| 40 / 0x0028 | `power_reactive_l2` | Reactive power L2 | float | 0.001 | var | normal |
| 42 / 0x002A | `power_reactive_l3` | Reactive power L3 | float | 0.001 | var | normal |
| 44 / 0x002C | `power_apparent_total` | Apparent power total | float | 0.001 | VA | normal |
| 46 / 0x002E | `power_apparent_l1` | Apparent power L1 | float | 0.001 | VA | normal |
| 48 / 0x0030 | `power_apparent_l2` | Apparent power L2 | float | 0.001 | VA | normal |
| 50 / 0x0032 | `power_apparent_l3` | Apparent power L3 | float | 0.001 | VA | normal |
| 52 / 0x0034 | `power_factor_total` | Power factor total | float | 1 | — | normal |
| 54 / 0x0036 | `power_factor_l1` | Power factor L1 | float | 1 | — | normal |
| 56 / 0x0038 | `power_factor_l2` | Power factor L2 | float | 1 | — | normal |
| 58 / 0x003A | `power_factor_l3` | Power factor L3 | float | 1 | — | normal |
| 256 / 0x0100 | `energy_active_total` | Active energy total | float | 0.001 | Wh | energy |
| 264 / 0x0108 | `energy_active_import` | Active energy import | float | 0.001 | Wh | energy |
| 266 / 0x010A | `energy_active_import_l1` | Active energy import L1 | float | 0.001 | Wh | energy |
| 268 / 0x010C | `energy_active_import_l2` | Active energy import L2 | float | 0.001 | Wh | energy |
| 270 / 0x010E | `energy_active_import_l3` | Active energy import L3 | float | 0.001 | Wh | energy |
| 272 / 0x0110 | `energy_active_export` | Active energy export | float | 0.001 | Wh | energy |
| 274 / 0x0112 | `energy_active_export_l1` | Active energy export L1 | float | 0.001 | Wh | energy |
| 276 / 0x0114 | `energy_active_export_l2` | Active energy export L2 | float | 0.001 | Wh | energy |
| 278 / 0x0116 | `energy_active_export_l3` | Active energy export L3 | float | 0.001 | Wh | energy |
| 280 / 0x0118 | `energy_reactive_total` | Reactive energy total | float | 0.001 | varh | energy |
| 288 / 0x0120 | `energy_reactive_import` | Reactive energy import | float | 0.001 | varh | energy |
| 296 / 0x0128 | `energy_reactive_export` | Reactive energy export | float | 0.001 | varh | energy |

## Panasonic Aquarea with HeishaMon (MQTT)

**id** `panasonic_heishamon` · **vendor** Panasonic · **model** Aquarea H, J, K and L series air-to-water heat pumps with a HeishaMon board · **version** 0.1.0 · **registers** 51

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** MQTT — values by `json_path` from the subscribed payload
- **Source / provenance:** HeishaMon MQTT topics (https://github.com/heishamon/HeishaMon/blob/main/MQTT-Topics.md) and decoding source (https://github.com/heishamon/HeishaMon/tree/main/HeishaMon), read 2026-12-31; cross-read with kamaradclimber/heishamon-homeassistant (https://github.com/kamaradclimber/heishamon-homeassistant)

> Panasonic Aquarea air-to-water heat pumps read from the MQTT topics of a HeishaMon board on the heat pump's CN-CNT connector. HeishaMon is a community project, not a Panasonic product, and its topics are what this template follows.

Set the broker in HeishaMon's web page, then give this device the base topic set there: panasonic_heat_pump unless it was changed. The rows are main/... and extra/... under it; LWT tells whether the board is online. The board sends a value when it changes and everything again at its full resend interval; values are retained.

K and L series give their powers in the extra topics, older series in the main ones: remove the six rows that stay empty. Topic groups can be switched off in HeishaMon's settings; a group that is off sends nothing. Read only: no command topic is used.

The addresses are only row numbers; what is read is the topic.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `heatpump_state` | Heat pump | int16 | 1 | — | push |
| 2 / 0x0002 | `operating_mode` | Operating mode | int16 | 1 | — | push |
| 3 / 0x0003 | `error` | Error | string:8 | 1 | — | push |
| 4 / 0x0004 | `defrost` | Defrost | int16 | 1 | — | push |
| 5 / 0x0005 | `three_way_valve` | Three-way valve | int16 | 1 | — | push |
| 6 / 0x0006 | `quiet_level` | Quiet mode level | int16 | 1 | — | push |
| 7 / 0x0007 | `outdoor_temp` | Outside temperature | float | 1 | °C | push |
| 8 / 0x0008 | `room_temp` | Room temperature | float | 1 | °C | push |
| 9 / 0x0009 | `zone1_temp` | Zone 1 temperature | float | 1 | °C | push |
| 10 / 0x000A | `zone2_temp` | Zone 2 temperature | float | 1 | °C | push |
| 11 / 0x000B | `supply_temp` | Water outlet | float | 1 | °C | push |
| 12 / 0x000C | `return_temp` | Water inlet | float | 1 | °C | push |
| 13 / 0x000D | `supply_target_temp` | Water outlet target | float | 1 | °C | push |
| 14 / 0x000E | `flow` | Water flow | float | 1 | l/min | push |
| 15 / 0x000F | `pump_speed` | Pump speed | float | 1 | rpm | push |
| 16 / 0x0010 | `zone1_water_temp` | Zone 1 water | float | 1 | °C | push |
| 17 / 0x0011 | `zone1_water_target_temp` | Zone 1 water target | float | 1 | °C | push |
| 18 / 0x0012 | `zone2_water_temp` | Zone 2 water | float | 1 | °C | push |
| 19 / 0x0013 | `zone2_water_target_temp` | Zone 2 water target | float | 1 | °C | push |
| 20 / 0x0014 | `buffer_temp` | Buffer temperature | float | 1 | °C | push |
| 21 / 0x0015 | `dhw_temp` | Hot water temperature | float | 1 | °C | push |
| 22 / 0x0016 | `dhw_target_temp` | Hot water target | float | 1 | °C | push |
| 23 / 0x0017 | `force_dhw` | Forced hot water | int16 | 1 | — | push |
| 24 / 0x0018 | `sterilization` | Sterilization | int16 | 1 | — | push |
| 25 / 0x0019 | `outdoor_pipe_temp` | Outside pipe | float | 1 | °C | push |
| 26 / 0x001A | `fan1_speed` | Fan 1 speed | float | 1 | rpm | push |
| 27 / 0x001B | `fan2_speed` | Fan 2 speed | float | 1 | rpm | push |
| 28 / 0x001C | `compressor_frequency` | Compressor frequency | float | 1 | Hz | push |
| 29 / 0x001D | `compressor_current` | Outdoor unit current | float | 1 | A | push |
| 30 / 0x001E | `discharge_temp` | Discharge gas | float | 1 | °C | push |
| 31 / 0x001F | `indoor_pipe_temp` | Inside pipe | float | 1 | °C | push |
| 32 / 0x0020 | `inverter_module_temp` | Inverter module | float | 1 | °C | push |
| 33 / 0x0021 | `high_pressure` | High pressure | float | 1 | kgf/cm2 | push |
| 34 / 0x0022 | `internal_heater` | Internal backup heater | int16 | 1 | — | push |
| 35 / 0x0023 | `external_heater` | External heater | int16 | 1 | — | push |
| 36 / 0x0024 | `power_consumption_heating` | Electric power, heating | float | 1 | W | push |
| 37 / 0x0025 | `power_consumption_cooling` | Electric power, cooling | float | 1 | W | push |
| 38 / 0x0026 | `power_consumption_dhw` | Electric power, hot water | float | 1 | W | push |
| 39 / 0x0027 | `heat_power_heating` | Heat power, heating | float | 1 | W | push |
| 40 / 0x0028 | `heat_power_cooling` | Cooling power | float | 1 | W | push |
| 41 / 0x0029 | `heat_power_dhw` | Heat power, hot water | float | 1 | W | push |
| 42 / 0x002A | `power_consumption_heating_extra` | Electric power, heating (K and L series) | float | 1 | W | push |
| 43 / 0x002B | `power_consumption_cooling_extra` | Electric power, cooling (K and L series) | float | 1 | W | push |
| 44 / 0x002C | `power_consumption_dhw_extra` | Electric power, hot water (K and L series) | float | 1 | W | push |
| 45 / 0x002D | `heat_power_heating_extra` | Heat power, heating (K and L series) | float | 1 | W | push |
| 46 / 0x002E | `heat_power_cooling_extra` | Cooling power (K and L series) | float | 1 | W | push |
| 47 / 0x002F | `heat_power_dhw_extra` | Heat power, hot water (K and L series) | float | 1 | W | push |
| 48 / 0x0030 | `operating_hours` | Operating hours | float | 1 | h | push |
| 49 / 0x0031 | `compressor_starts` | Starts | float | 1 | — | push |
| 50 / 0x0032 | `room_heater_hours` | Electric heater hours, room | float | 1 | h | push |
| 51 / 0x0033 | `dhw_heater_hours` | Electric heater hours, hot water | float | 1 | h | push |

## Phoenix Contact EMpro EEM-MA370 / MA371 (3-phase)

**id** `phoenix_eem_ma370` · **vendor** Phoenix Contact · **model** EEM-MA370, EEM-MA371, EEM-MB370 · **version** 0.1.0 · **registers** 13

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** No register table of the maker; other published sources: OpenEMS PhoenixContactMeterImpl, written for the EEM-MB370 (https://github.com/OpenEMS/openems/tree/develop/io.openems.edge.meter.phoenixcontact), the register layout of the EEM-MA/MB3xx at https://docs.smart-stuff.nl/koppelingen/modbus-rtu-tcp/phoenix-eem-mx3xx, and https://episensor.com/devices/phoenix-contact-eem-ma370 (frequency, total active power, function codes and word order). Also the user manual of the Xemex smart connect, which imitates the EEM-MA370 (https://pimassetsprdst.blob.core.windows.net/assets/apc_Original/84/13/154058413.pdf), for every register except the frequency; and the online help of Phoenix Contact for the word order, the function codes, 32780 and 32790 (https://www.phoenixcontact.com/empro-help/rm/tasks/Communication/Data_types_and_registers.htm, https://www.phoenixcontact.com/empro-help/pm/tasks/Network%20settings/Modbus/Modbus_mapping.htm). Connection: https://voltmasters.io/en/docs/device-integrations/energy-meters/phoenix-contact/.

> Phoenix Contact EMpro three-phase energy meters EEM-MA370, EEM-MA371 and EEM-MB370. HOLDING registers (FC03; FC04 gives the same), 32-bit floats with the LOW word first. The register numbers are the addresses sent on the bus: nothing is converted (32790 is 0x8016). Values are in V, A, W, Hz and Wh, on the primary side of the current transformers set in the meter. Connection: Modbus TCP on port 502; in the web page of the meter Modbus TCP must be enabled and the compatibility mode disabled. The -R versions also have Modbus RTU: take the serial settings from the meter. Phoenix Contact's own register table could not be opened for this template: the registers come from other published sources, and only those on which independent sources agree are here. The maker's online help confirms the function codes, the word order, the frequency (32780) and the total active power (32790). Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 32774 / 0x8006 | `voltage_l1_n` | Voltage L1-N | float | 1 | V | fast |
| 32776 / 0x8008 | `voltage_l2_n` | Voltage L2-N | float | 1 | V | fast |
| 32778 / 0x800A | `voltage_l3_n` | Voltage L3-N | float | 1 | V | fast |
| 32780 / 0x800C | `frequency` | Frequency | float | 1 | Hz | fast |
| 32782 / 0x800E | `current_l1` | Current L1 | float | 1 | A | fast |
| 32784 / 0x8010 | `current_l2` | Current L2 | float | 1 | A | fast |
| 32786 / 0x8012 | `current_l3` | Current L3 | float | 1 | A | fast |
| 32790 / 0x8016 | `power_active_total` | Active power total | float | 1 | W | fast |
| 32798 / 0x801E | `power_active_l1` | Active power L1 | float | 1 | W | fast |
| 32800 / 0x8020 | `power_active_l2` | Active power L2 | float | 1 | W | fast |
| 32802 / 0x8022 | `power_active_l3` | Active power L3 | float | 1 | W | fast |
| 33024 / 0x8100 | `energy_active_import` | Active energy import | float | 1 | Wh | energy |
| 33030 / 0x8106 | `energy_active_export` | Active energy export | float | 1 | Wh | energy |

## Pylontech CAN (BMS → inverter link, listen-only)

**id** `pylontech_can_inverter` · **vendor** Pylontech (protocol) · **model** Pylontech-compatible BMS CAN · **version** 0.1.0 · **registers** 30

- **Transport:** CAN **listen-only** — signals by frame id and bits, DBC semantics · 500 kbit/s
- **Source / provenance:** Pylontech 'PYLON CANBUS Protocol' V1.2 (2018-04-08); Seplos 'CANBUS Protocol V1.0' (2020, akkudoktor.net mirror); LuxPower 'Battery communication CAN Protocol' V04 (2024-03-13); cross-checked (no code taken) against esphome-yambms packages/yambms/yambms_canbus.yaml (Sleeper85, GPLv3); verified on a 2-minute candump of a Deye SG05LP1 ↔ Seplos V2 bank (tests/fixtures/can/deye_seplos_v2_20261026.candump, listen-only, 2026-10-26).

> The BMS → inverter link most batteries speak (Pylontech, Seplos V2/V3, JK and Daly in Pylontech mode), read LISTEN-ONLY with protocol can: the gateway never transmits on it. Standard 11-bit frames, little endian, 500 kbit/s, one frame set per second; the inverter answers 0x305 every second. Core frames (0x351, 0x355, 0x356, 0x359, 0x35C, 0x35E) follow Pylontech's document; rows marked UNVERIFIED come from one vendor's extension (Seplos 0x370/0x371, LuxPower capacity and cycles) and were checked only on the bench capture of a Seplos V2 bank talking to a Deye. Cell voltages and per-pack data stay on the inter-pack maps (seplos_bms_v3_rtu_tap, seplos_bms_v2); field names match them.

| CAN id | Bits (start+length, order) | Name | Description | Type | Scale | Unit |
|---|---|---|---|---|---|---|
| 0x305 | 0+64 little | `inverter_keepalive` | Inverter keepalive (0x305) | uint64 | 1 | — |
| 0x351 | 0+16 little | `charge_voltage_limit` | Charge voltage limit (CVL) | uint16 | 10 | V |
| 0x351 | 16+16 little | `charge_current_limit` | Charge current limit (CCL) | int16 | 10 | A |
| 0x351 | 32+16 little | `discharge_current_limit` | Discharge current limit (DCL) | int16 | 10 | A |
| 0x351 | 48+16 little | `discharge_voltage_limit` | Discharge voltage limit (DVL) | uint16 | 10 | V |
| 0x355 | 0+16 little | `soc` | State of charge | uint16 | 1 | % |
| 0x355 | 16+16 little | `soh` | State of health | uint16 | 1 | % |
| 0x356 | 0+16 little | `pack_voltage` | Battery voltage | int16 | 100 | V |
| 0x356 | 16+16 little | `battery_current` | Battery current (+ charging) | int16 | 10 | A |
| 0x356 | 32+16 little | `battery_temperature` | Battery temperature | int16 | 10 | °C |
| 0x359 | 0+16 little | `protection_flags` | Protection (0x359 bytes 0-1) | uint16 | 1 | — |
| 0x359 | 16+16 little | `alarm_flags` | Warnings (0x359 bytes 2-3) | uint16 | 1 | — |
| 0x359 | 32+8 little | `module_count` | Modules in parallel | uint16 | 1 | — |
| 0x359 | 40+16 little | `total_capacity` | Battery capacity | uint16 | 1 | Ah |
| 0x359 | 56+8 little | `online_packs` | Packs online (DIP addresses) | uint16 | 1 | — |
| 0x35C | 3+1 little | `full_charge_request` | Full charge request | uint16 | 1 | — |
| 0x35C | 4+1 little | `force_charge_2` | Force charge request II | uint16 | 1 | — |
| 0x35C | 5+1 little | `force_charge_1` | Force charge request I | uint16 | 1 | — |
| 0x35C | 6+1 little | `discharge_enable` | Discharge enable | uint16 | 1 | — |
| 0x35C | 7+1 little | `charge_enable` | Charge enable | uint16 | 1 | — |
| 0x35C | 16+16 little | `cycles` | Cycle count | uint16 | 1 | — |
| 0x35E | 0+64 little | `manufacturer` | Manufacturer | string:4 | 1 | — |
| 0x370 | 0+16 little | `max_cell_temp` | Highest cell temperature | int16 | 10 | °C |
| 0x370 | 16+16 little | `min_cell_temp` | Lowest cell temperature | int16 | 10 | °C |
| 0x370 | 32+16 little | `max_cell_voltage` | Highest cell voltage | uint16 | 1000 | V |
| 0x370 | 48+16 little | `min_cell_voltage` | Lowest cell voltage | uint16 | 1000 | V |
| 0x371 | 0+16 little | `max_cell_temp_id` | Highest-temperature cell (id) | int16 | 1 | — |
| 0x371 | 16+16 little | `min_cell_temp_id` | Lowest-temperature cell (id) | int16 | 1 | — |
| 0x371 | 32+16 little | `max_cell_voltage_id` | Highest-voltage cell (id) | int16 | 1 | — |
| 0x371 | 48+16 little | `min_cell_voltage_id` | Lowest-voltage cell (id) | int16 | 1 | — |

## Samsung MIM-B19N Modbus interface (DVM / EHS)

**id** `samsung_mim_b19n` · **vendor** Samsung · **model** MIM-B19N / MIM-B19NT · **version** 1.6.5 · **registers** 60

- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Samsung DB68-07538A-03 Installation manual, Modbus Interface Module MIM-B19N/MIM-B19NT, Table 2 (Modbus register table), p. 13-16; the addresses match what a unit in service answers (FC3, address 50 x28). Field-checked 2026-10-08 on a DVM-S with an HE hydro kit at IU 0: 0x7FFF on the hot water temperature = no tank sensor. Extra registers: Table 3 of DB68-07538A-03 (2022) for the official IDs; community IDs from ZimKev's MIM-B19N notes (EHS) and the 'More Hidden Registers' list.

> Samsung Modbus Interface Module on a DVM/EHS outdoor unit (R1-R2), read over Modbus RTU 9600 8E1. Outdoor block at 0-2, then the indoor unit at address 0 (a hydro kit / EHS, an indoor unit) at 50-79: on/off, mode, set and room temperatures, water in/out, water set point, domestic hot water. Indoor unit N sits at 50 + N*50 + offset (duplicate the rows for more units). The setup steps activate the module's extra values (NASA message ids written to 6000/7000 — a write to the interface module, not a command to the unit). Control registers are written only through the template's Commands (range-checked, spaced 2 s apart, verified by read-back): every write to a holding register is a control command to the unit, so none is enabled until you enable it on the device.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `mim_status` | Interface module status | uint16 | 1 | — | slow |
| 1 / 0x0001 | `outdoor_error_code` | Outdoor unit error code | uint16 | 1 | — | slow |
| 2 / 0x0002 | `outdoor_defrost` | Defrost | uint16 | 1 | — | normal |
| 4 / 0x0004 | `outdoor_operation` | Outdoor operation | uint16 | 1 | — | normal |
| 5 / 0x0005 | `compressor_running` | Compressor | uint16 | 1 | — | normal |
| 6 / 0x0006 | `outdoor_temperature` | Outdoor temperature | int16 | 10 | °C | normal |
| 7 / 0x0007 | `pressure_high` | High pressure | int16 | 10 | kgf/cm² | normal |
| 8 / 0x0008 | `pressure_low` | Low pressure | int16 | 10 | kgf/cm² | normal |
| 9 / 0x0009 | `discharge_temperature` | Discharge temperature | int16 | 10 | °C | normal |
| 10 / 0x000A | `compressor_current` | Compressor current | uint16 | 10 | A | normal |
| 11 / 0x000B | `condenser_out_temperature` | Heat exchanger outlet (cond-out) | int16 | 10 | °C | normal |
| 12 / 0x000C | `suction_temperature` | Suction temperature | int16 | 10 | °C | normal |
| 13 / 0x000D | `outdoor_error_detail` | Outdoor error code (NASA) | uint16 | 1 | — | normal |
| 14 / 0x000E | `compressor_frequency` | Compressor frequency | uint16 | 1 | Hz | normal |
| 15 / 0x000F | `compressor_target_frequency` | Compressor target frequency | uint16 | 1 | Hz | normal |
| 16 / 0x0010 | `dc_link_voltage` | DC link voltage | uint16 | 1 | V | normal |
| 17 / 0x0011 | `outdoor_fan_speed` | Outdoor fan | uint16 | 1 | — | normal |
| 18 / 0x0012 | `base_heater` | Base heater | uint16 | 1 | — | normal |
| 19 / 0x0013 | `ipm_temperature` | Inverter (IPM) temperature | int16 | 10 | °C | normal |
| 20 / 0x0014 | `compressor_top_temperature` | Compressor top temperature | int16 | 10 | °C | normal |
| 21 / 0x0015 | `outdoor_power_test` | Outdoor power (test) | uint16 | 1 | W | normal |
| 22 / 0x0016 | `outdoor_energy_test` | Outdoor energy, cumulative (test) | uint16 | 1 | — | normal |
| 23 / 0x0017 | `eva_in_temperature` | EVA-in temperature (outdoor coil inlet) | int16 | 10 | °C | normal |
| 24 / 0x0018 | `condensing_saturation_temperature` | High-pressure saturation temperature | int16 | 10 | °C | normal |
| 25 / 0x0019 | `evaporating_saturation_temperature` | Low-pressure saturation temperature | int16 | 10 | °C | normal |
| 26 / 0x001A | `eev_main_position` | Main expansion valve (EEV1) position | uint16 | 1 | steps | normal |
| 27 / 0x001B | `evi_in_temperature` | EVI-in temperature | int16 | 10 | °C | normal |
| 28 / 0x001C | `evi_out_temperature` | EVI-out temperature | int16 | 10 | °C | normal |
| 50 / 0x0032 | `iu0_comm_status` | Indoor unit communication | uint16 | 1 | — | slow |
| 51 / 0x0033 | `iu0_unit_type` | Indoor unit type | uint16 | 1 | — | slow |
| 52 / 0x0034 | `iu0_power` | On / off | uint16 | 1 | — | normal |
| 53 / 0x0035 | `iu0_mode` | Operation mode | uint16 | 1 | — | normal |
| 56 / 0x0038 | `iu0_filter_alarm` | Filter alarm | uint16 | 1 | — | slow |
| 58 / 0x003A | `iu0_set_temperature` | Set temperature | int16 | 10 | °C | normal |
| 59 / 0x003B | `iu0_room_temperature` | Room temperature | int16 | 10 | °C | normal |
| 63 / 0x003F | `iu0_error_code` | Indoor unit error code | uint16 | 1 | — | normal |
| 65 / 0x0041 | `iu0_water_in_temperature` | Water in | int16 | 10 | °C | normal |
| 66 / 0x0042 | `iu0_water_out_temperature` | Water out | int16 | 10 | °C | normal |
| 68 / 0x0044 | `iu0_water_out_set` | Water out set point | int16 | 10 | °C | normal |
| 72 / 0x0048 | `iu0_dhw_power` | Hot water | uint16 | 1 | — | normal |
| 73 / 0x0049 | `iu0_dhw_mode` | Hot water mode | uint16 | 1 | — | normal |
| 74 / 0x004A | `iu0_dhw_set` | Hot water set point | int16 | 10 | °C | normal |
| 75 / 0x004B | `iu0_dhw_temperature` | Hot water temperature | int16 | 10 | °C | normal |
| 78 / 0x004E | `iu0_quiet` | Quiet mode | uint16 | 1 | — | slow |
| 79 / 0x004F | `iu0_away` | Away (outing) mode | uint16 | 1 | — | slow |
| 82 / 0x0052 | `valve_3way` | 3-way valve | uint16 | 1 | — | normal |
| 83 / 0x0053 | `backup_heater` | Backup heater | uint16 | 1 | — | normal |
| 84 / 0x0054 | `booster_heater` | Booster heater | uint16 | 1 | — | normal |
| 85 / 0x0055 | `water_pump_pwm` | Water pump | uint16 | 1 | % | normal |
| 86 / 0x0056 | `water_flow` | Water flow | uint16 | 10 | L/min | normal |
| 87 / 0x0057 | `room_sensor_temperature` | Room sensor temperature | int16 | 10 | °C | normal |
| 88 / 0x0058 | `heater_out_temperature` | Heater outlet temperature | int16 | 10 | °C | normal |
| 89 / 0x0059 | `water_out_target` | Water-out target (actual) | int16 | 10 | °C | normal |
| 90 / 0x005A | `water_law_temperature` | Water law (weather curve) temperature | int16 | 10 | °C | normal |
| 91 / 0x005B | `dhw_tank_temperature` | Hot water tank temperature | int16 | 10 | °C | normal |
| 92 / 0x005C | `compressor_limit` | Compressor frequency limit (FR) | uint16 | 1 | — | normal |
| 93 / 0x005D | `thermo_on` | Thermo on | uint16 | 1 | — | normal |
| 94 / 0x005E | `indoor_defrost` | Defrost (indoor) | uint16 | 1 | — | normal |
| 95 / 0x005F | `heat_output_test` | Heat produced, last minute (test) | uint16 | 1 | — | normal |
| 96 / 0x0060 | `heat_total_test` | Heat produced, total (test) | uint16 | 1 | — | normal |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `iu0_water_delta_t` | `iu0_water_delta_t` | `iu0_water_out_temperature - iu0_water_in_temperature` | — |
| `water_flow_assumed` | `water_flow_assumed` | `15` | — |
| `heat_output_estimated` | `heat_output_estimated` | `water_flow_assumed / 60 * 4.186 * iu0_water_delta_t if compressor_frequency > 0 and iu0_water_delta_t > 0 else 0` | — |
| `power_electric_estimated` | `power_electric_estimated` | `1.732 * 400 * compressor_current * 0.95 if compressor_frequency > 0 else 0` | — |
| `cop_estimated` | `cop_estimated` | `heat_output_estimated / (first(power_electric, power_electric_estimated) / 1000) if first(power_electric, power_electric_estimated) > 1500 and heat_output_estimated > 0 else 0` | — |
| `discharge_hot` | `discharge_hot` | `1 if discharge_temperature > 100 else 0` | — |
| `low_flow_suspect` | `low_flow_suspect` | `1 if compressor_frequency > 30 and iu0_water_delta_t > 8 else 0` | — |
| `suction_superheat` | `suction_superheat` | `suction_temperature - evaporating_saturation_temperature` | — |
| `discharge_superheat` | `discharge_superheat` | `discharge_temperature - condensing_saturation_temperature` | — |
| `refrigerant_lift` | `refrigerant_lift` | `condensing_saturation_temperature - evaporating_saturation_temperature` | — |
| `evaporator_approach` | `evaporator_approach` | `outdoor_temperature - evaporating_saturation_temperature` | — |

## Schneider iEM3000 (3-phase)

**id** `schneider_iem3000` · **vendor** Schneider Electric · **model** iEM3150 / iEM3155 / iEM3255 / iEM3455 / iEM3555 · **version** 1.1.1 · **registers** 76

- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** volkszaehler/mbmd meters/rs485/iem3000.go (field-tested; cites Schneider DOCA0005). Official register list saved at docs/vendor/meters/schneider-iem3000-modbus-register-list.pdf (image-only PDF, not machine-parsed).

> Schneider Electric iEM3000-series DIN-rail energy meter (Modbus models iEM3150/3155/3250/3255/3350/3355/3450/3455/3550/3555). HOLDING registers (FC03), big-endian / high-word-first. Instantaneous values are Float32; energy is INT64. Addresses are 0-based PDU (= Schneider register number − 1, e.g. Active power total register 3060 → address 3059). Schneider reports power float32 in kW and energy int64 in Wh; scales convert to canonical W / Wh (power /0.001; energy is already Wh, scale 1). Voltage/current/frequency float32 are already in V/A/Hz (scale 1). The core rows are verified register-for-register against the field-tested volkszaehler/mbmd iem3000 driver (which cites Schneider DOCA0005). Since 1.1.0 the template carries the rest of DOCA0005EN-07 (line voltages, power factor, partial/tariff/phase energy, digital I/O, overload alarm, identification, communication settings) plus a few community rows marked as such; the core rows are the default selection, the rest are opt-in. Settings are read-only here. Not mapped: DATETIME registers and the float32 energy block at 45099 (it repeats the int64 counters). Since 1.1.1 (TPL-IEM3155-1, a field iEM3150 behind an RS485-TCP gateway): one read asks for at most 11 registers (12 were refused, 11 answered) and every INT64 counter treats the meter's not-available answer (FFC0 0000 FFC0 0000, a counter the model does not keep — export on the import-only iEM3150) and INT64 min as missing.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 29 / 0x001D | `meter_name` | Meter name | string:20 | 1 | — | slow |
| 49 / 0x0031 | `meter_model` | Meter model | string:20 | 1 | — | slow |
| 69 / 0x0045 | `manufacturer` | Manufacturer | string:20 | 1 | — | slow |
| 129 / 0x0081 | `serial` | Serial number | uint32 | 1 | — | slow |
| 1636 / 0x0664 | `firmware_rev` | Firmware version | uint16 | 1 | — | slow |
| 2003 / 0x07D3 | `operation_timer` | Meter operation timer | uint32 | 1 | s | slow |
| 2013 / 0x07DD | `number_of_phases` | Number of phases | uint16 | 1 | — | slow |
| 2014 / 0x07DE | `number_of_wires` | Number of wires | uint16 | 1 | — | slow |
| 2015 / 0x07DF | `power_system` | Power system | uint16 | 1 | — | slow |
| 2016 / 0x07E0 | `nominal_frequency` | Nominal frequency | uint16 | 1 | Hz | slow |
| 2128 / 0x0850 | `pulse_duration` | Energy pulse duration | uint16 | 1 | ms | slow |
| 2131 / 0x0853 | `pulse_weight` | Energy pulse weight | float | 1 | pulse/kWh | slow |
| 2999 / 0x0BB7 | `current_l1` | Current L1 | float | 1 | A | realtime |
| 3001 / 0x0BB9 | `current_l2` | Current L2 | float | 1 | A | realtime |
| 3003 / 0x0BBB | `current_l3` | Current L3 | float | 1 | A | realtime |
| 3005 / 0x0BBD | `current_n` | Neutral current | float | 1 | A | normal |
| 3009 / 0x0BC1 | `current_avg` | Current average | float | 1 | A | normal |
| 3019 / 0x0BCB | `voltage_l1_l2` | Voltage L1-L2 | float | 1 | V | normal |
| 3021 / 0x0BCD | `voltage_l2_l3` | Voltage L2-L3 | float | 1 | V | normal |
| 3023 / 0x0BCF | `voltage_l3_l1` | Voltage L3-L1 | float | 1 | V | normal |
| 3025 / 0x0BD1 | `voltage_ll_avg` | Voltage L-L average | float | 1 | V | normal |
| 3027 / 0x0BD3 | `voltage_l1_n` | Voltage L1-N | float | 1 | V | realtime |
| 3029 / 0x0BD5 | `voltage_l2_n` | Voltage L2-N | float | 1 | V | realtime |
| 3031 / 0x0BD7 | `voltage_l3_n` | Voltage L3-N | float | 1 | V | realtime |
| 3035 / 0x0BDB | `voltage_ln_avg` | Voltage L-N average | float | 1 | V | normal |
| 3053 / 0x0BED | `power_active_l1` | Active power L1 | float | 0.001 | W | realtime |
| 3055 / 0x0BEF | `power_active_l2` | Active power L2 | float | 0.001 | W | realtime |
| 3057 / 0x0BF1 | `power_active_l3` | Active power L3 | float | 0.001 | W | realtime |
| 3059 / 0x0BF3 | `power_active_total` | Active power total | float | 0.001 | W | realtime |
| 3061 / 0x0BF5 | `power_reactive_l1` | Reactive power L1 | float | 0.001 | var | normal |
| 3063 / 0x0BF7 | `power_reactive_l2` | Reactive power L2 | float | 0.001 | var | normal |
| 3065 / 0x0BF9 | `power_reactive_l3` | Reactive power L3 | float | 0.001 | var | normal |
| 3067 / 0x0BFB | `power_reactive_total` | Reactive power total | float | 0.001 | var | normal |
| 3069 / 0x0BFD | `power_apparent_l1` | Apparent power L1 | float | 0.001 | VA | normal |
| 3071 / 0x0BFF | `power_apparent_l2` | Apparent power L2 | float | 0.001 | VA | normal |
| 3073 / 0x0C01 | `power_apparent_l3` | Apparent power L3 | float | 0.001 | VA | normal |
| 3075 / 0x0C03 | `power_apparent_total` | Apparent power total | float | 0.001 | VA | normal |
| 3077 / 0x0C05 | `power_factor_l1_quadrant` | Power factor L1 (quadrant form) | float | 1 | — | normal |
| 3079 / 0x0C07 | `power_factor_l2_quadrant` | Power factor L2 (quadrant form) | float | 1 | — | normal |
| 3081 / 0x0C09 | `power_factor_l3_quadrant` | Power factor L3 (quadrant form) | float | 1 | — | normal |
| 3083 / 0x0C0B | `power_factor_quadrant` | Power factor (quadrant form) | float | 1 | — | normal |
| 3109 / 0x0C25 | `frequency` | Frequency | float | 1 | Hz | realtime |
| 3191 / 0x0C77 | `power_factor_total` | Power factor total (IEC) | float | 1 | — | normal |
| 3193 / 0x0C79 | `power_factor_lead_lag` | Power factor total (lead/lag) | float | 1 | — | normal |
| 3203 / 0x0C83 | `energy_active_import` | Active energy import (total) | int64 | 1.0 | Wh | slow |
| 3207 / 0x0C87 | `energy_active_export` | Active energy export (total) | int64 | 1.0 | Wh | slow |
| 3219 / 0x0C93 | `energy_reactive_import` | Reactive energy import (total) | int64 | 1.0 | varh | slow |
| 3223 / 0x0C97 | `energy_reactive_export` | Reactive energy export (total) | int64 | 1.0 | varh | slow |
| 3255 / 0x0CB7 | `energy_active_import_partial` | Partial active energy import | int64 | 1.0 | Wh | slow |
| 3271 / 0x0CC7 | `energy_reactive_import_partial` | Partial reactive energy import | int64 | 1.0 | varh | slow |
| 3517 / 0x0DBD | `energy_active_import_l1` | Active energy import L1 | int64 | 1.0 | Wh | slow |
| 3521 / 0x0DC1 | `energy_active_import_l2` | Active energy import L2 | int64 | 1.0 | Wh | slow |
| 3525 / 0x0DC5 | `energy_active_import_l3` | Active energy import L3 | int64 | 1.0 | Wh | slow |
| 3557 / 0x0DE5 | `input_metering_count` | Input metering accumulation | int64 | 1.0 | — | slow |
| 4190 / 0x105E | `tariff_active` | Active tariff | uint16 | 1 | — | normal |
| 4195 / 0x1063 | `energy_active_import_rate_a` | Active energy import, rate A | int64 | 1.0 | Wh | slow |
| 4199 / 0x1067 | `energy_active_import_rate_b` | Active energy import, rate B | int64 | 1.0 | Wh | slow |
| 4203 / 0x106B | `energy_active_import_rate_c` | Active energy import, rate C | int64 | 1.0 | Wh | slow |
| 4207 / 0x106F | `energy_active_import_rate_d` | Active energy import, rate D | int64 | 1.0 | Wh | slow |
| 6500 / 0x1964 | `modbus_address` | Modbus address | uint16 | 1 | — | slow |
| 6501 / 0x1965 | `baud_rate` | Baud rate | uint16 | 1 | — | slow |
| 6502 / 0x1966 | `parity` | Parity | uint16 | 1 | — | slow |
| 7273 / 0x1C69 | `digital_input_mode` | Digital input mode | uint16 | 1 | — | slow |
| 8904 / 0x22C8 | `digital_input_status` | Digital input | uint32 | 1 | — | normal |
| 9672 / 0x25C8 | `digital_output_mode` | Digital output mode | uint16 | 1 | — | slow |
| 45000 / 0xAFC8 | `overload_alarm_setup` | Overload alarm | uint16 | 1 | — | slow |
| 45001 / 0xAFC9 | `overload_alarm_pickup` | Overload alarm pickup | float | 0.001 | W | slow |
| 45004 / 0xAFCC | `overload_alarm_active` | Overload alarm active | uint16 | 1 | — | normal |
| 45005 / 0xAFCD | `overload_alarm_unacknowledged` | Overload alarm unacknowledged | uint16 | 1 | — | slow |
| 45010 / 0xAFD2 | `overload_alarm_last_value` | Overload alarm last value | float | 0.001 | W | slow |
| 45127 / 0xB047 | `energy_reactive_import_l1` | Reactive energy import L1 | float | 0.001 | varh | slow |
| 45129 / 0xB049 | `energy_reactive_import_l2` | Reactive energy import L2 | float | 0.001 | varh | slow |
| 45131 / 0xB04B | `energy_reactive_import_l3` | Reactive energy import L3 | float | 0.001 | varh | slow |
| 57000 / 0xDEA8 | `phase1_name` | Phase 1 name | string:5 | 1 | — | slow |
| 57005 / 0xDEAD | `phase2_name` | Phase 2 name | string:5 | 1 | — | slow |
| 57010 / 0xDEB2 | `phase3_name` | Phase 3 name | string:5 | 1 | — | slow |

## Schneider PowerLogic PM5000 (3-phase)

**id** `schneider_pm5000` · **vendor** Schneider Electric · **model** PM5110, PM5111, PM5310, PM5320, PM5330, PM5331, PM5340, PM5341, PM5560, PM5561, PM5563, PM5570, PM5580, PM5650, PM5660, PM5661, PM5760, PM5761 · **version** 0.1.0 · **registers** 32

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Schneider Electric, PM51xx_PM53xx_PMC Register List v2011_v2021_R01 and PM556x Public Modbus Register List, 10 August 2023, both attached to https://www.se.com/us/en/faqs/FA234017/; cross-read against https://episensor.com/devices/schneider-powerlogic-pm5000 (PM5110 and PM5560) and, for the 64-bit counters and the model, the maps at https://proxus.io/tools/modbus-register-maps/schneider-electric/pm5100-pm5300/ and https://proxus.io/tools/modbus-register-maps/schneider-electric/pm5500-pm5600-pm5700/.

> Schneider Electric PowerLogic PM5000 power meters: PM5100, PM5300, PM5500, PM5600 and PM5700 series. HOLDING registers (FC03), high word first: 32-bit floats for the measured values, 64-bit integers in Wh, varh and VAh for the energy. Schneider numbers the registers from 1: address = register - 1 (register 3060, total active power, is address 3059). Power is kept in kW, kvar and kVA and given here in W, var and VA. Reads are at most 26 registers, which keeps them clear of the two registers after the phase voltages that the lists do not name. Connection: Modbus TCP on port 502 for the models with Ethernet (PM5320, PM5340, PM5341, PM5500 and up), Modbus RTU on RS485 for the others. The PM5500 manual uses 19200 baud, even parity, unit 1 for the first connection over RS485; read the settings on the display. The current and voltage transformer ratios are set in the meter, which then gives primary values. Only the rows that both register lists give for all these models. Not for the PM5350, PM2000 or iEM3000 (the last has schneider_iem3000). Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 49 / 0x0031 | `model` | Model | string:20 | 1 | — | static |
| 2999 / 0x0BB7 | `current_l1` | Current L1 | float | 1 | A | fast |
| 3001 / 0x0BB9 | `current_l2` | Current L2 | float | 1 | A | fast |
| 3003 / 0x0BBB | `current_l3` | Current L3 | float | 1 | A | fast |
| 3009 / 0x0BC1 | `current_avg` | Current average | float | 1 | A | normal |
| 3019 / 0x0BCB | `voltage_l1_l2` | Voltage L1-L2 | float | 1 | V | normal |
| 3021 / 0x0BCD | `voltage_l2_l3` | Voltage L2-L3 | float | 1 | V | normal |
| 3023 / 0x0BCF | `voltage_l3_l1` | Voltage L3-L1 | float | 1 | V | normal |
| 3025 / 0x0BD1 | `voltage_ll_avg` | Voltage L-L average | float | 1 | V | normal |
| 3027 / 0x0BD3 | `voltage_l1_n` | Voltage L1-N | float | 1 | V | fast |
| 3029 / 0x0BD5 | `voltage_l2_n` | Voltage L2-N | float | 1 | V | fast |
| 3031 / 0x0BD7 | `voltage_l3_n` | Voltage L3-N | float | 1 | V | fast |
| 3035 / 0x0BDB | `voltage_ln_avg` | Voltage L-N average | float | 1 | V | normal |
| 3053 / 0x0BED | `power_active_l1` | Active power L1 | float | 0.001 | W | fast |
| 3055 / 0x0BEF | `power_active_l2` | Active power L2 | float | 0.001 | W | fast |
| 3057 / 0x0BF1 | `power_active_l3` | Active power L3 | float | 0.001 | W | fast |
| 3059 / 0x0BF3 | `power_active_total` | Active power total | float | 0.001 | W | fast |
| 3061 / 0x0BF5 | `power_reactive_l1` | Reactive power L1 | float | 0.001 | var | normal |
| 3063 / 0x0BF7 | `power_reactive_l2` | Reactive power L2 | float | 0.001 | var | normal |
| 3065 / 0x0BF9 | `power_reactive_l3` | Reactive power L3 | float | 0.001 | var | normal |
| 3067 / 0x0BFB | `power_reactive_total` | Reactive power total | float | 0.001 | var | normal |
| 3069 / 0x0BFD | `power_apparent_l1` | Apparent power L1 | float | 0.001 | VA | normal |
| 3071 / 0x0BFF | `power_apparent_l2` | Apparent power L2 | float | 0.001 | VA | normal |
| 3073 / 0x0C01 | `power_apparent_l3` | Apparent power L3 | float | 0.001 | VA | normal |
| 3075 / 0x0C03 | `power_apparent_total` | Apparent power total | float | 0.001 | VA | normal |
| 3109 / 0x0C25 | `frequency` | Frequency | float | 1 | Hz | fast |
| 3191 / 0x0C77 | `power_factor_total` | Power factor total | float | 1 | — | normal |
| 3203 / 0x0C83 | `energy_active_import` | Active energy import | int64 | 1 | Wh | energy |
| 3207 / 0x0C87 | `energy_active_export` | Active energy export | int64 | 1 | Wh | energy |
| 3219 / 0x0C93 | `energy_reactive_import` | Reactive energy import | int64 | 1 | varh | energy |
| 3223 / 0x0C97 | `energy_reactive_export` | Reactive energy export | int64 | 1 | varh | energy |
| 3235 / 0x0CA3 | `energy_apparent` | Apparent energy | int64 | 1 | VAh | energy |

## Seplos BMS V3 bank (via seplos-bms-mqtt)

**id** `seplos_bms_bank_mqtt` · **vendor** Seplos · **model** BMS V3 bank · **version** 1.0 · **registers** 28

- **Transport:** MQTT — values by `json_path` from the subscribed payload

> The whole battery BANK as one device: the seplos-bms-mqtt collector aggregates its packs under seplos/pack/pack_* (sums, averages, min/max, worst-cell). Set the device input topic to seplos/pack/# — register topics are relative. Pairs with seplos_bms_mqtt for per-pack detail.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `average_soc` | State of charge (avg) | float | 1 | % | normal |
| 2 / 0x0002 | `total_power` | Total power (− charging) | float | 1 | W | normal |
| 3 / 0x0003 | `total_voltage` | Bank voltage (avg) | float | 1 | V | normal |
| 4 / 0x0004 | `total_current` | Total current (+ charging) | float | 1 | A | normal |
| 5 / 0x0005 | `status` | Status | uint16 | 1 | — | normal |
| 6 / 0x0006 | `energy_remaining` | Energy remaining | float | 0.001 | Wh | normal |
| 7 / 0x0007 | `energy_to_full` | Energy to full | float | 0.001 | Wh | normal |
| 8 / 0x0008 | `batteries_online` | Packs online | float | 1 | — | normal |
| 9 / 0x0009 | `cell_delta` | Cell delta (worst) | float | 1 | mV | normal |
| 10 / 0x000A | `soc_spread` | SOC spread | float | 1 | % | normal |
| 11 / 0x000B | `min_soc` | SOC (min pack) | float | 1 | % | normal |
| 12 / 0x000C | `max_soc` | SOC (max pack) | float | 1 | % | normal |
| 13 / 0x000D | `min_soh` | SOH (min pack) | float | 1 | % | normal |
| 14 / 0x000E | `remaining_capacity` | Remaining capacity | float | 1 | Ah | normal |
| 15 / 0x000F | `total_capacity` | Total capacity | float | 1 | Ah | normal |
| 16 / 0x0010 | `max_cycles` | Cycles (max pack) | float | 1 | — | normal |
| 17 / 0x0011 | `avg_cell_voltage` | Cell voltage (avg) | float | 1 | V | normal |
| 18 / 0x0012 | `min_cell_voltage` | Cell voltage (min) | float | 1 | V | normal |
| 19 / 0x0013 | `max_cell_voltage` | Cell voltage (max) | float | 1 | V | normal |
| 20 / 0x0014 | `balancing_cells` | Cells balancing | float | 1 | — | normal |
| 21 / 0x0015 | `avg_temp` | Temperature (avg) | float | 1 | °C | normal |
| 22 / 0x0016 | `min_temp` | Temperature (min) | float | 1 | °C | normal |
| 23 / 0x0017 | `max_temp` | Temperature (max) | float | 1 | °C | normal |
| 24 / 0x0018 | `max_charge_current` | Charge current limit | float | 1 | A | normal |
| 25 / 0x0019 | `max_discharge_current` | Discharge current limit | float | 1 | A | normal |
| 26 / 0x001A | `total_alarms` | Active alarms | float | 1 | — | normal |
| 27 / 0x001B | `total_protections` | Active protections | float | 1 | — | normal |
| 28 / 0x001C | `last_update` | Last aggregate | string:8 | 1 | — | normal |

## Seplos BMS V3 (via seplos-bms-mqtt)

**id** `seplos_bms_mqtt` · **vendor** Seplos · **model** BMS V3 · **version** 1.0 · **registers** 58

- **Transport:** MQTT — values by `json_path` from the subscribed payload

> One battery pack of the seplos-bms-mqtt collector (https://github.com/sm2669/seplos-bms-mqtt): the collector passively snoops the RS485 pack bus and publishes seplos/battery_N/<field>; this template ingests the full field set over MQTT. Set the device input topic to seplos/battery_N/# — register topics are RELATIVE (~/).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `alarm_cell_overvolt` | Alarm Cell Overvolt | float | 1 | — | normal |
| 2 / 0x0002 | `alarm_cell_temp` | Alarm Cell Temp | float | 1 | — | normal |
| 3 / 0x0003 | `alarm_cell_undervolt` | Alarm Cell Undervolt | float | 1 | — | normal |
| 4 / 0x0004 | `alarm_count` | Alarm Count | float | 1 | — | normal |
| 5 / 0x0005 | `ambient_temp` | Ambient Temp | float | 1 | °C | normal |
| 6 / 0x0006 | `average_cell_temp` | Average Cell Temp | float | 1 | °C | normal |
| 7 / 0x0007 | `average_cell_voltage` | Average Cell Voltage | float | 1 | V | normal |
| 8 / 0x0008 | `balancing_bits` | Balancing Bits | float | 1 | — | normal |
| 9 / 0x0009 | `balancing_count` | Balancing Count | float | 1 | — | normal |
| 10 / 0x000A | `cell_1` | Cell 1 | float | 1 | V | normal |
| 11 / 0x000B | `cell_10` | Cell 10 | float | 1 | V | normal |
| 12 / 0x000C | `cell_11` | Cell 11 | float | 1 | V | normal |
| 13 / 0x000D | `cell_12` | Cell 12 | float | 1 | V | normal |
| 14 / 0x000E | `cell_13` | Cell 13 | float | 1 | V | normal |
| 15 / 0x000F | `cell_14` | Cell 14 | float | 1 | V | normal |
| 16 / 0x0010 | `cell_15` | Cell 15 | float | 1 | V | normal |
| 17 / 0x0011 | `cell_16` | Cell 16 | float | 1 | V | normal |
| 18 / 0x0012 | `cell_2` | Cell 2 | float | 1 | V | normal |
| 19 / 0x0013 | `cell_3` | Cell 3 | float | 1 | V | normal |
| 20 / 0x0014 | `cell_4` | Cell 4 | float | 1 | V | normal |
| 21 / 0x0015 | `cell_5` | Cell 5 | float | 1 | V | normal |
| 22 / 0x0016 | `cell_6` | Cell 6 | float | 1 | V | normal |
| 23 / 0x0017 | `cell_7` | Cell 7 | float | 1 | V | normal |
| 24 / 0x0018 | `cell_8` | Cell 8 | float | 1 | V | normal |
| 25 / 0x0019 | `cell_9` | Cell 9 | float | 1 | V | normal |
| 26 / 0x001A | `cell_delta` | Cell Delta | float | 1 | mV | normal |
| 27 / 0x001B | `cell_temp_1` | Cell Temp 1 | float | 1 | °C | normal |
| 28 / 0x001C | `cell_temp_2` | Cell Temp 2 | float | 1 | °C | normal |
| 29 / 0x001D | `cell_temp_3` | Cell Temp 3 | float | 1 | °C | normal |
| 30 / 0x001E | `cell_temp_4` | Cell Temp 4 | float | 1 | °C | normal |
| 31 / 0x001F | `current` | Current (+ charging) | float | 1 | A | normal |
| 32 / 0x0020 | `cycles` | Cycles | float | 1 | cycles | normal |
| 33 / 0x0021 | `failure_count` | Failure Count | float | 1 | — | normal |
| 34 / 0x0022 | `max_cell_temp` | Max Cell Temp | float | 1 | °C | normal |
| 35 / 0x0023 | `max_cell_voltage` | Max Cell Voltage | float | 1 | V | normal |
| 36 / 0x0024 | `maxchgcurt` | MaxChgCurt | float | 1 | A | normal |
| 37 / 0x0025 | `maxdiscurt` | MaxDisCurt | float | 1 | A | normal |
| 38 / 0x0026 | `min_cell_temp` | Min Cell Temp | float | 1 | °C | normal |
| 39 / 0x0027 | `min_cell_voltage` | Min Cell Voltage | float | 1 | V | normal |
| 40 / 0x0028 | `mosfet_temp` | MOSFET Temp | float | 1 | °C | normal |
| 41 / 0x0029 | `pack_voltage` | Pack Voltage | float | 1 | V | normal |
| 42 / 0x002A | `power` | Power (− charging) | float | 1 | W | normal |
| 43 / 0x002B | `protection_count` | Protection Count | float | 1 | — | normal |
| 44 / 0x002C | `remaining_capacity` | Remaining Capacity | float | 1 | Ah | normal |
| 45 / 0x002D | `soc` | SOC | float | 1 | % | normal |
| 46 / 0x002E | `soh` | SOH | float | 1 | % | normal |
| 47 / 0x002F | `total_capacity` | Total Capacity | float | 1 | Ah | normal |
| 48 / 0x0030 | `total_discharge_capacity` | Total Discharge Capacity | float | 1 | Ah | normal |
| 49 / 0x0031 | `balancing_active` | Balancing Active | uint16 | 1 | — | normal |
| 50 / 0x0032 | `fet_charge` | FET Charge | uint16 | 1 | — | normal |
| 51 / 0x0033 | `fet_discharge` | FET Discharge | uint16 | 1 | — | normal |
| 52 / 0x0034 | `fet_heater` | FET Heater | uint16 | 1 | — | normal |
| 53 / 0x0035 | `heating_active` | Heating Active | uint16 | 1 | — | normal |
| 54 / 0x0036 | `fet_current_limit` | FET Current Limit | uint16 | 1 | — | normal |
| 55 / 0x0037 | `status` | Status | uint16 | 1 | — | normal |
| 56 / 0x0038 | `state` | Collector availability | uint16 | 1 | — | normal |
| 57 / 0x0039 | `balancing_cells` | Balancing cells | string:8 | 1 | — | normal |
| 58 / 0x003A | `last_update` | Last BMS frame | string:8 | 1 | — | normal |

## Seplos BMS V2 pack (ASCII protocol, read-only)

**id** `seplos_bms_v2` · **vendor** Seplos · **model** BMS V2 · **version** 0.1.1 · **registers** 107

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** Seplos V2 ASCII protocol (read-only; poll or listen) — rows read the driver's fixed virtual input map · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Seplos 'BMS communication protocol V2.0' (RS485, ASCII): commands 0x42, 0x44 and 0x51, and the community decoders built on it.

> One Seplos V2 battery pack read over its RS485 ASCII protocol (CID1 0x46), protocol seplos_v2 (a serial port on this host) or seplos_v2-tcp (a serial bridge's raw TCP port). READ-ONLY: the driver only encodes the read commands 0x42 (telemetry), 0x44 (alarms) and 0x51 (identity); nothing on the pack can be changed. NOT YET VERIFIED ON HARDWARE — built from the published V2.0 protocol; the bench confirms or corrects it. Set unit_id to the pack address (ADR, the pack's DIP switch). connection.mode: poll (the gateway is the master and asks this pack) or listen (passive: it decodes a master pack's exchanges and never transmits). NEVER POLL A BUS WHERE A MASTER PACK ALREADY POLLS (the inter-pack bus of a multi-pack bank): listen there. Rows read the driver's fixed virtual map, so one template serves 15- and 16-cell packs; a value the pack does not report stays absent. Field names follow seplos_bms_v3_rtu_tap wherever the meaning is the same, so dashboards carry over.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `cell_1` | Cell 1 | uint16 | 1000 | V | realtime |
| 1 / 0x0001 | `cell_2` | Cell 2 | uint16 | 1000 | V | realtime |
| 2 / 0x0002 | `cell_3` | Cell 3 | uint16 | 1000 | V | realtime |
| 3 / 0x0003 | `cell_4` | Cell 4 | uint16 | 1000 | V | realtime |
| 4 / 0x0004 | `cell_5` | Cell 5 | uint16 | 1000 | V | realtime |
| 5 / 0x0005 | `cell_6` | Cell 6 | uint16 | 1000 | V | realtime |
| 6 / 0x0006 | `cell_7` | Cell 7 | uint16 | 1000 | V | realtime |
| 7 / 0x0007 | `cell_8` | Cell 8 | uint16 | 1000 | V | realtime |
| 8 / 0x0008 | `cell_9` | Cell 9 | uint16 | 1000 | V | realtime |
| 9 / 0x0009 | `cell_10` | Cell 10 | uint16 | 1000 | V | realtime |
| 10 / 0x000A | `cell_11` | Cell 11 | uint16 | 1000 | V | realtime |
| 11 / 0x000B | `cell_12` | Cell 12 | uint16 | 1000 | V | realtime |
| 12 / 0x000C | `cell_13` | Cell 13 | uint16 | 1000 | V | realtime |
| 13 / 0x000D | `cell_14` | Cell 14 | uint16 | 1000 | V | realtime |
| 14 / 0x000E | `cell_15` | Cell 15 | uint16 | 1000 | V | realtime |
| 15 / 0x000F | `cell_16` | Cell 16 | uint16 | 1000 | V | realtime |
| 32 / 0x0020 | `cell_count` | Cell Count | uint16 | 1 | — | realtime |
| 33 / 0x0021 | `temp_sensor_count` | Temperature Sensor Count | uint16 | 1 | — | realtime |
| 34 / 0x0022 | `cell_temp_1` | Cell Temp 1 | int16 | 10 | °C | realtime |
| 35 / 0x0023 | `cell_temp_2` | Cell Temp 2 | int16 | 10 | °C | realtime |
| 36 / 0x0024 | `cell_temp_3` | Cell Temp 3 | int16 | 10 | °C | realtime |
| 37 / 0x0025 | `cell_temp_4` | Cell Temp 4 | int16 | 10 | °C | realtime |
| 48 / 0x0030 | `battery_current` | Current (+ charging) | int16 | 100 | A | realtime |
| 49 / 0x0031 | `pack_voltage` | Pack Voltage | uint16 | 100 | V | realtime |
| 50 / 0x0032 | `remaining_capacity` | Remaining Capacity | uint16 | 100 | Ah | realtime |
| 51 / 0x0033 | `total_capacity` | Total Capacity | uint16 | 100 | Ah | realtime |
| 52 / 0x0034 | `soc` | State of Charge | uint16 | 10 | % | realtime |
| 53 / 0x0035 | `rated_capacity` | Rated Capacity | uint16 | 100 | Ah | realtime |
| 54 / 0x0036 | `cycles` | Cycles | uint16 | 1 | cycles | realtime |
| 55 / 0x0037 | `soh` | State of Health | uint16 | 10 | % | realtime |
| 56 / 0x0038 | `port_voltage` | Port Voltage | uint16 | 100 | V | realtime |
| 64 / 0x0040 | `max_cell_voltage` | Max Cell Voltage | uint16 | 1000 | V | realtime |
| 65 / 0x0041 | `min_cell_voltage` | Min Cell Voltage | uint16 | 1000 | V | realtime |
| 66 / 0x0042 | `average_cell_voltage` | Average Cell Voltage | uint16 | 1000 | V | realtime |
| 68 / 0x0044 | `max_cell_temp` | Max Cell Temp | int16 | 10 | °C | realtime |
| 69 / 0x0045 | `min_cell_temp` | Min Cell Temp | int16 | 10 | °C | realtime |
| 70 / 0x0046 | `average_cell_temp` | Average Cell Temp | int16 | 10 | °C | realtime |
| 71 / 0x0047 | `ambient_temp` | Ambient Temp | int16 | 10 | °C | realtime |
| 72 / 0x0048 | `mosfet_temp` | MOSFET Temp | int16 | 10 | °C | realtime |
| 73 / 0x0049 | `max_cell_number` | Cell with the Max Voltage | uint16 | 1 | — | realtime |
| 74 / 0x004A | `min_cell_number` | Cell with the Min Voltage | uint16 | 1 | — | realtime |
| 308 / 0x0134 | `alarm_event_1` | Alarm Event 1 | uint16 | 1 | — | normal |
| 309 / 0x0135 | `alarm_event_2` | Alarm Event 2 | uint16 | 1 | — | normal |
| 310 / 0x0136 | `alarm_event_3` | Alarm Event 3 | uint16 | 1 | — | normal |
| 311 / 0x0137 | `alarm_event_4` | Alarm Event 4 | uint16 | 1 | — | normal |
| 312 / 0x0138 | `alarm_event_5` | Alarm Event 5 | uint16 | 1 | — | normal |
| 313 / 0x0139 | `alarm_event_6` | Alarm Event 6 | uint16 | 1 | — | normal |
| 314 / 0x013A | `switch_state` | Switch State | uint16 | 1 | — | normal |
| 317 / 0x013D | `status` | Status | uint16 | 1 | — | normal |
| 320 / 0x0140 | `alarm_event_7` | Alarm Event 7 | uint16 | 1 | — | normal |
| 321 / 0x0141 | `alarm_event_8` | Alarm Event 8 | uint16 | 1 | — | normal |
| 352 / 0x0160 | `failure_voltage_sensor` | Failure Voltage Sensor | uint16 | 1 | — | normal |
| 353 / 0x0161 | `failure_ntc` | Failure NTC | uint16 | 1 | — | normal |
| 354 / 0x0162 | `failure_current_sensor` | Failure Current Sensor | uint16 | 1 | — | normal |
| 355 / 0x0163 | `failure_key_switch` | Failure Key Switch | uint16 | 1 | — | normal |
| 356 / 0x0164 | `failure_cell_diff` | Failure Cell Diff | uint16 | 1 | — | normal |
| 357 / 0x0165 | `failure_charge_mosfet` | Failure Chg MOSFET | uint16 | 1 | — | normal |
| 358 / 0x0166 | `failure_discharge_mosfet` | Failure Dis MOSFET | uint16 | 1 | — | normal |
| 359 / 0x0167 | `failure_current_limit` | Failure Current Limit Switch | uint16 | 1 | — | normal |
| 360 / 0x0168 | `alarm_cell_high_v` | Cell High V | uint16 | 1 | — | normal |
| 361 / 0x0169 | `alarm_cell_overvolt_prot` | Cell Overvolt Prot | uint16 | 1 | — | normal |
| 362 / 0x016A | `alarm_cell_low_v` | Cell Low V | uint16 | 1 | — | normal |
| 363 / 0x016B | `alarm_cell_undervolt_prot` | Cell Undervolt Prot | uint16 | 1 | — | normal |
| 364 / 0x016C | `alarm_pack_high_v` | Pack High V | uint16 | 1 | — | normal |
| 365 / 0x016D | `alarm_pack_overvolt_prot` | Pack Overvolt Prot | uint16 | 1 | — | normal |
| 366 / 0x016E | `alarm_pack_low_v` | Pack Low V | uint16 | 1 | — | normal |
| 367 / 0x016F | `alarm_pack_undervolt_prot` | Pack Undervolt Prot | uint16 | 1 | — | normal |
| 368 / 0x0170 | `alarm_charge_high_temp` | Charge High Temp | uint16 | 1 | — | normal |
| 369 / 0x0171 | `alarm_charge_overtemp_prot` | Charge Overtemp Prot | uint16 | 1 | — | normal |
| 370 / 0x0172 | `alarm_charge_low_temp` | Charge Low Temp | uint16 | 1 | — | normal |
| 371 / 0x0173 | `alarm_charge_undertemp_prot` | Charge Undertemp Prot | uint16 | 1 | — | normal |
| 372 / 0x0174 | `alarm_discharge_high_temp` | Discharge High Temp | uint16 | 1 | — | normal |
| 373 / 0x0175 | `alarm_discharge_overtemp_prot` | Discharge Overtemp Prot | uint16 | 1 | — | normal |
| 374 / 0x0176 | `alarm_discharge_low_temp` | Discharge Low Temp | uint16 | 1 | — | normal |
| 375 / 0x0177 | `alarm_discharge_undertemp_prot` | Discharge Undertemp Prot | uint16 | 1 | — | normal |
| 376 / 0x0178 | `alarm_ambient_high_temp` | Ambient High Temp | uint16 | 1 | — | normal |
| 377 / 0x0179 | `alarm_ambient_overtemp_prot` | Ambient Overtemp Prot | uint16 | 1 | — | normal |
| 378 / 0x017A | `alarm_ambient_low_temp` | Ambient Low Temp | uint16 | 1 | — | normal |
| 379 / 0x017B | `alarm_ambient_undertemp_prot` | Ambient Undertemp Prot | uint16 | 1 | — | normal |
| 380 / 0x017C | `alarm_mosfet_overtemp_prot` | MOSFET Overtemp Prot | uint16 | 1 | — | normal |
| 381 / 0x017D | `alarm_mosfet_high_temp` | MOSFET High Temp | uint16 | 1 | — | normal |
| 382 / 0x017E | `heating_active` | Low-temperature Heating | uint16 | 1 | — | normal |
| 384 / 0x0180 | `alarm_charge_current` | Charge Overcurrent Alarm | uint16 | 1 | — | normal |
| 385 / 0x0181 | `alarm_charge_overcurrent_prot` | Charge Overcurrent Prot | uint16 | 1 | — | normal |
| 386 / 0x0182 | `alarm_discharge_current` | Discharge Overcurrent Alarm | uint16 | 1 | — | normal |
| 387 / 0x0183 | `alarm_discharge_overcurrent_prot` | Discharge Overcurrent Prot | uint16 | 1 | — | normal |
| 388 / 0x0184 | `alarm_transient_overcurrent_prot` | Transient Overcurrent Prot | uint16 | 1 | — | normal |
| 389 / 0x0185 | `alarm_short_circuit_prot` | Short Circuit Prot | uint16 | 1 | — | normal |
| 394 / 0x018A | `alarm_soc_low` | SOC Low | uint16 | 1 | — | normal |
| 395 / 0x018B | `alarm_soc_prot` | SOC Prot | uint16 | 1 | — | normal |
| 400 / 0x0190 | `fet_discharge` | FET Discharge | uint16 | 1 | — | normal |
| 401 / 0x0191 | `fet_charge` | FET Charge | uint16 | 1 | — | normal |
| 402 / 0x0192 | `fet_current_limit` | FET Current Limit | uint16 | 1 | — | normal |
| 403 / 0x0193 | `fet_heater` | FET Heater | uint16 | 1 | — | normal |
| 480 / 0x01E0 | `balancing_bits` | Balancing Mask | uint16 | 1 | — | normal |
| 481 / 0x01E1 | `disconnection_bits` | Cell Disconnection Mask | uint16 | 1 | — | normal |
| 482 / 0x01E2 | `alarm_cell_undervolt` | Cell Undervolt Mask | uint16 | 1 | — | normal |
| 483 / 0x01E3 | `alarm_cell_overvolt` | Cell Overvolt Mask | uint16 | 1 | — | normal |
| 484 / 0x01E4 | `alarm_cell_temp` | Temperature Alarm Mask | uint16 | 1 | — | normal |
| 485 / 0x01E5 | `alarm_layout_uncertain` | Alarm Layout Uncertain | uint16 | 1 | — | normal |
| 512 / 0x0200 | `device_name` | Device Name | string:5 | 1 | — | slow |
| 517 / 0x0205 | `software_version` | Software Version | uint16 | 1 | — | slow |
| 518 / 0x0206 | `manufacturer` | Manufacturer | string:10 | 1 | — | slow |
| 3840 / 0x0F00 | `response_ms` | Response Time | uint16 | 1 | ms | realtime |
| 3841 / 0x0F01 | `checksum_errors` | Checksum Errors | uint16 | 1 | — | realtime |
| 3842 / 0x0F02 | `timeouts` | Timeouts | uint16 | 1 | — | realtime |
| 3843 / 0x0F03 | `rtn_errors` | Error Answers (RTN) | uint16 | 1 | — | realtime |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `battery_power` | `battery_power` | `battery_current * pack_voltage` | — |
| `cell_delta` | `cell_delta` | `(max_cell_voltage - min_cell_voltage) * 1000` | — |
| `balancing_count` | `balancing_count` | `popcount(balancing_bits)` | — |
| `alarm_count` | `alarm_count` | `alarm_cell_high_v + alarm_cell_overvolt_prot + alarm_cell_low_v + alarm_cell_undervolt_prot + alarm_pack_high_v + alarm_pack_overvolt_prot + alarm_pack_low_v + alarm_pack_undervolt_prot + alarm_charge_high_temp + alarm_charge_overtemp_prot + alarm_charge_low_temp + alarm_charge_undertemp_prot + alarm_discharge_high_temp + alarm_discharge_overtemp_prot + alarm_discharge_low_temp + alarm_discharge_undertemp_prot + alarm_ambient_high_temp + alarm_ambient_overtemp_prot + alarm_mosfet_high_temp + alarm_mosfet_overtemp_prot + alarm_charge_current + alarm_charge_overcurrent_prot + alarm_discharge_current + alarm_discharge_overcurrent_prot + alarm_short_circuit_prot + alarm_soc_low` | — |
| `warning_count` | `warning_count` | `alarm_cell_high_v + alarm_cell_low_v + alarm_pack_high_v + alarm_pack_low_v + alarm_charge_high_temp + alarm_charge_low_temp + alarm_discharge_high_temp + alarm_discharge_low_temp + alarm_ambient_high_temp + alarm_mosfet_high_temp + alarm_charge_current + alarm_discharge_current + alarm_soc_low` | — |
| `protection_count` | `protection_count` | `alarm_cell_overvolt_prot + alarm_cell_undervolt_prot + alarm_pack_overvolt_prot + alarm_pack_undervolt_prot + alarm_charge_overtemp_prot + alarm_charge_undertemp_prot + alarm_discharge_overtemp_prot + alarm_discharge_undertemp_prot + alarm_ambient_overtemp_prot + alarm_mosfet_overtemp_prot + alarm_charge_overcurrent_prot + alarm_discharge_overcurrent_prot + alarm_short_circuit_prot + alarm_soc_prot + alarm_transient_overcurrent_prot` | — |
| `failure_count` | `failure_count` | `failure_voltage_sensor + failure_ntc + failure_current_sensor + failure_key_switch + failure_cell_diff + failure_charge_mosfet + failure_discharge_mosfet + failure_current_limit` | — |
| `energy_remaining` | `energy_remaining` | `remaining_capacity * pack_voltage` | — |
| `energy_to_full` | `energy_to_full` | `(total_capacity - remaining_capacity) * pack_voltage` | — |

## Seplos BMS V2 pack (inter-pack tap, listen-only)

**id** `seplos_bms_v2_tap` · **vendor** Seplos · **model** BMS V2 · **version** 0.1.0 · **registers** 22

- **Transport:** Seplos V2 ASCII protocol (read-only; **listen only** (the inter-pack tap)) — rows read the driver's fixed virtual input map · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** No published layout for CID2 0x5A: the Seplos 'BMS communication protocol V2.0' covers 0x42/0x44/0x47/0x51, and no community decoder handled 0x5A (searched 2026-10-26). Layout from the passive capture tests/fixtures/seplos_v2/ttySC0-interpack-20261026.capture (listen-only), cross-checked with the CAN 0x355/0x356/0x370 frames of the same bank.

> One Seplos V2 slave pack of a parallel bank, HEARD on the inter-pack RS485 bus, where the master pack asks each slave for a summary (CID2 0x5A) about once a second. protocol seplos_v2 (a serial port here) or seplos_v2-tcp (a bridge's raw TCP port) with connection.mode listen: the template refuses poll, and the gateway never transmits on that bus. Set unit_id to the pack's ADR (1, 2, ...). The master pack is not on this bus: read it from the CAN link with pylontech_can_inverter. The 0x5A layout is in no published document: it was read off a bench capture (3 x 280 Ah packs, 2026-10-26) and checked against the CAN link of the same bank; each row's description says verified or ASSUMED. The summary carries no per-cell voltages, no cycles and no alarms. Names are the canonical battery names (docs/canonical-fields.md).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1024 / 0x0400 | `summary_head` | Summary word 0 | uint16 | 1 | — | tap |
| 1025 / 0x0401 | `max_cell_voltage` | Highest cell | uint16 | 1000 | V | tap |
| 1026 / 0x0402 | `min_cell_voltage` | Lowest cell | uint16 | 1000 | V | tap |
| 1028 / 0x0404 | `temp_max` | Highest temperature | int16 | 10 | °C | tap |
| 1029 / 0x0405 | `temp_min` | Lowest temperature | int16 | 10 | °C | tap |
| 1030 / 0x0406 | `battery_current` | Current (+ charging) | int16 | 100 | A | tap |
| 1031 / 0x0407 | `pack_voltage` | Pack voltage | uint16 | 100 | V | tap |
| 1032 / 0x0408 | `remaining_capacity` | Remaining capacity | uint16 | 100 | Ah | tap |
| 1033 / 0x0409 | `total_capacity` | Full capacity | uint16 | 100 | Ah | tap |
| 1034 / 0x040A | `soc` | State of charge | uint16 | 10 | % | tap |
| 1035 / 0x040B | `port_voltage` | Port voltage | uint16 | 100 | V | tap |
| 1051 / 0x041B | `summary_word_11` | Summary word 11 | uint16 | 1 | — | tap |
| 1052 / 0x041C | `summary_word_12` | Summary word 12 | uint16 | 1 | — | tap |
| 1053 / 0x041D | `summary_word_13` | Summary word 13 | uint16 | 1 | — | tap |
| 1054 / 0x041E | `summary_word_14` | Summary word 14 | uint16 | 1 | — | tap |
| 1055 / 0x041F | `summary_word_15` | Summary word 15 | uint16 | 1 | — | tap |
| 1087 / 0x043F | `summary_length` | Summary length | uint16 | 1 | B | tap |
| 3840 / 0x0F00 | `response_ms` | Response time | uint16 | 1 | ms | tap |
| 3841 / 0x0F01 | `checksum_errors` | Checksum errors | uint16 | 1 | — | tap |
| 3843 / 0x0F03 | `rtn_errors` | Error answers | uint16 | 1 | — | tap |
| 3845 / 0x0F05 | `good_answers` | Good answers | uint16 | 1 | — | tap |
| 3846 / 0x0F06 | `decode_errors` | Undecodable answers | uint16 | 1 | — | tap |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `battery_power` | `battery_power` | `battery_current * pack_voltage` | — |
| `cell_delta` | `cell_delta` | `max(0, (max_cell_voltage - min_cell_voltage) * 1000)` | — |
| `energy_remaining` | `energy_remaining` | `remaining_capacity * pack_voltage` | — |
| `energy_to_full` | `energy_to_full` | `(total_capacity - remaining_capacity) * pack_voltage` | — |

## Seplos BMS V3 pack (RTU tap, listen-only)

**id** `seplos_bms_v3_rtu_tap` · **vendor** Seplos · **model** BMS V3 · **version** 1.10.0 · **registers** 84

- **Transport:** Modbus RTU **listen-only tap** (decodes another master's exchanges): FC01 (read coils), FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**

> One Seplos V3 battery pack observed on the inter-pack RS485 bus via protocol rtu_tap (the master pack is the bus master — never poll this bus actively). Telemetry blocks PIA (0x1000, FC04) and PIB (0x1100, FC04); names mirror seplos_bms_mqtt 1:1 so the two read paths compare side by side. Alarm/status coils (PIC 0x1200, FC01) decode in BIT-address space: a coil register reads one bit, a uint16 coil packs 16 bits LSB-first — the same math the collector uses for its masks. Derived counts (alarm_count, balancing_count/cells) are Phase-2 calc registers. Set unit_id to the pack address (1..16). Publishing defaults are ON for every field the retired seplos-modbus-mqtt collector published (topics byte-identical under mqtt.topic_prefix seplos/battery_${unit_id}); the internal per-bit alarms stay MQTT-off and feed the counts.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 4608 / 0x1200 | `alarm_cell_undervolt` | Cell Undervolt Mask | uint16 | 1 | — | realtime |
| 4624 / 0x1210 | `alarm_cell_overvolt` | Cell Overvolt Mask | uint16 | 1 | — | realtime |
| 4640 / 0x1220 | `alarm_cell_temp` | Cell Temp Alarm Mask | uint16 | 1 | — | realtime |
| 4656 / 0x1230 | `balancing_bits` | Balancing Mask | uint16 | 1 | — | realtime |
| 4672 / 0x1240 | `status` | Status | uint16 | 1 | — | realtime |
| 4680 / 0x1248 | `alarm_cell_high_v` | Cell High V | uint16 | 1 | — | realtime |
| 4681 / 0x1249 | `alarm_cell_overvolt_prot` | Cell OV Prot | uint16 | 1 | — | realtime |
| 4682 / 0x124A | `alarm_cell_low_v` | Cell Low V | uint16 | 1 | — | realtime |
| 4683 / 0x124B | `alarm_cell_undervolt_prot` | Cell UV Prot | uint16 | 1 | — | realtime |
| 4684 / 0x124C | `alarm_pack_high_v` | Pack High V | uint16 | 1 | — | realtime |
| 4685 / 0x124D | `alarm_pack_overvolt_prot` | Pack OV Prot | uint16 | 1 | — | realtime |
| 4686 / 0x124E | `alarm_pack_low_v` | Pack Low V | uint16 | 1 | — | realtime |
| 4687 / 0x124F | `alarm_pack_undervolt_prot` | Pack UV Prot | uint16 | 1 | — | realtime |
| 4688 / 0x1250 | `alarm_charge_high_temp` | Chg High Temp | uint16 | 1 | — | realtime |
| 4689 / 0x1251 | `alarm_charge_overtemp_prot` | Chg OT Prot | uint16 | 1 | — | realtime |
| 4690 / 0x1252 | `alarm_charge_low_temp` | Chg Low Temp | uint16 | 1 | — | realtime |
| 4691 / 0x1253 | `alarm_charge_undertemp_prot` | Chg UT Prot | uint16 | 1 | — | realtime |
| 4692 / 0x1254 | `alarm_discharge_high_temp` | Dis High Temp | uint16 | 1 | — | realtime |
| 4693 / 0x1255 | `alarm_discharge_overtemp_prot` | Dis OT Prot | uint16 | 1 | — | realtime |
| 4694 / 0x1256 | `alarm_discharge_low_temp` | Dis Low Temp | uint16 | 1 | — | realtime |
| 4695 / 0x1257 | `alarm_discharge_undertemp_prot` | Dis UT Prot | uint16 | 1 | — | realtime |
| 4696 / 0x1258 | `alarm_ambient_high_temp` | Ambient High Temp | uint16 | 1 | — | realtime |
| 4697 / 0x1259 | `alarm_ambient_overtemp_prot` | Ambient OT Prot | uint16 | 1 | — | realtime |
| 4700 / 0x125C | `alarm_mosfet_high_temp` | MOSFET High Temp | uint16 | 1 | — | realtime |
| 4701 / 0x125D | `alarm_mosfet_overtemp_prot` | MOSFET OT Prot | uint16 | 1 | — | realtime |
| 4702 / 0x125E | `heating_active` | Heating | uint16 | 1 | — | realtime |
| 4704 / 0x1260 | `alarm_charge_current` | Chg Current | uint16 | 1 | — | realtime |
| 4705 / 0x1261 | `alarm_charge_overcurrent_prot` | Chg OC Prot | uint16 | 1 | — | realtime |
| 4706 / 0x1262 | `alarm_charge_overcurrent_2_prot` | Chg OC2 Prot | uint16 | 1 | — | realtime |
| 4707 / 0x1263 | `alarm_discharge_current` | Dis Current | uint16 | 1 | — | realtime |
| 4708 / 0x1264 | `alarm_discharge_overcurrent_prot` | Dis OC Prot | uint16 | 1 | — | realtime |
| 4709 / 0x1265 | `alarm_discharge_overcurrent_2_prot` | Dis OC2 Prot | uint16 | 1 | — | realtime |
| 4710 / 0x1266 | `alarm_short_circuit_prot` | Short Circuit Prot | uint16 | 1 | — | realtime |
| 4722 / 0x1272 | `alarm_soc_low` | SOC Low | uint16 | 1 | — | realtime |
| 4723 / 0x1273 | `alarm_soc_prot` | SOC Prot | uint16 | 1 | — | realtime |
| 4724 / 0x1274 | `alarm_cell_diff` | Cell Diff Alarm | uint16 | 1 | — | realtime |
| 4728 / 0x1278 | `fet_discharge` | FET Discharge | uint16 | 1 | — | realtime |
| 4729 / 0x1279 | `fet_charge` | FET Charge | uint16 | 1 | — | realtime |
| 4730 / 0x127A | `fet_current_limit` | FET Current Limit | uint16 | 1 | — | realtime |
| 4731 / 0x127B | `fet_heater` | FET Heater | uint16 | 1 | — | realtime |
| 4736 / 0x1280 | `balancing_active` | Balancing | uint16 | 1 | — | realtime |
| 4744 / 0x1288 | `failure_ntc` | Failure NTC | uint16 | 1 | — | realtime |
| 4745 / 0x1289 | `failure_afe` | Failure AFE | uint16 | 1 | — | realtime |
| 4746 / 0x128A | `failure_charge_mosfet` | Failure Chg MOSFET | uint16 | 1 | — | realtime |
| 4747 / 0x128B | `failure_discharge_mosfet` | Failure Dis MOSFET | uint16 | 1 | — | realtime |
| 4748 / 0x128C | `failure_cell_diff` | Failure Cell Diff | uint16 | 1 | — | realtime |
| 4096 / 0x1000 | `pack_voltage` | Pack Voltage | uint16 | 100 | V | realtime |
| 4097 / 0x1001 | `current` | Current (+ charging) | int16 | 100 | A | realtime |
| 4098 / 0x1002 | `remaining_capacity` | Remaining Capacity | uint16 | 100 | Ah | realtime |
| 4099 / 0x1003 | `total_capacity` | Total Capacity | uint16 | 100 | Ah | realtime |
| 4100 / 0x1004 | `total_discharge_capacity` | Total Discharge Capacity | uint16 | 0.1 | Ah | realtime |
| 4101 / 0x1005 | `soc` | SOC | uint16 | 10 | % | realtime |
| 4102 / 0x1006 | `soh` | SOH | uint16 | 10 | % | realtime |
| 4103 / 0x1007 | `cycles` | Cycles | uint16 | 1 | cycles | realtime |
| 4104 / 0x1008 | `average_cell_voltage` | Average Cell Voltage | uint16 | 1000 | V | realtime |
| 4105 / 0x1009 | `average_cell_temp` | Average Cell Temp | uint16 | 10 | °C | realtime |
| 4106 / 0x100A | `max_cell_voltage` | Max Cell Voltage | uint16 | 1000 | V | realtime |
| 4107 / 0x100B | `min_cell_voltage` | Min Cell Voltage | uint16 | 1000 | V | realtime |
| 4108 / 0x100C | `max_cell_temp` | Max Cell Temp | uint16 | 10 | °C | realtime |
| 4109 / 0x100D | `min_cell_temp` | Min Cell Temp | uint16 | 10 | °C | realtime |
| 4111 / 0x100F | `maxdiscurt` | Max discharge current (BMS limit) | uint16 | 1 | A | realtime |
| 4112 / 0x1010 | `maxchgcurt` | Max charge current (BMS limit) | uint16 | 1 | A | realtime |
| 4352 / 0x1100 | `cell_1` | Cell 1 | uint16 | 1000 | V | realtime |
| 4353 / 0x1101 | `cell_2` | Cell 2 | uint16 | 1000 | V | realtime |
| 4354 / 0x1102 | `cell_3` | Cell 3 | uint16 | 1000 | V | realtime |
| 4355 / 0x1103 | `cell_4` | Cell 4 | uint16 | 1000 | V | realtime |
| 4356 / 0x1104 | `cell_5` | Cell 5 | uint16 | 1000 | V | realtime |
| 4357 / 0x1105 | `cell_6` | Cell 6 | uint16 | 1000 | V | realtime |
| 4358 / 0x1106 | `cell_7` | Cell 7 | uint16 | 1000 | V | realtime |
| 4359 / 0x1107 | `cell_8` | Cell 8 | uint16 | 1000 | V | realtime |
| 4360 / 0x1108 | `cell_9` | Cell 9 | uint16 | 1000 | V | realtime |
| 4361 / 0x1109 | `cell_10` | Cell 10 | uint16 | 1000 | V | realtime |
| 4362 / 0x110A | `cell_11` | Cell 11 | uint16 | 1000 | V | realtime |
| 4363 / 0x110B | `cell_12` | Cell 12 | uint16 | 1000 | V | realtime |
| 4364 / 0x110C | `cell_13` | Cell 13 | uint16 | 1000 | V | realtime |
| 4365 / 0x110D | `cell_14` | Cell 14 | uint16 | 1000 | V | realtime |
| 4366 / 0x110E | `cell_15` | Cell 15 | uint16 | 1000 | V | realtime |
| 4367 / 0x110F | `cell_16` | Cell 16 | uint16 | 1000 | V | realtime |
| 4368 / 0x1110 | `cell_temp_1` | Cell Temp 1 | uint16 | 10 | °C | realtime |
| 4369 / 0x1111 | `cell_temp_2` | Cell Temp 2 | uint16 | 10 | °C | realtime |
| 4370 / 0x1112 | `cell_temp_3` | Cell Temp 3 | uint16 | 10 | °C | realtime |
| 4371 / 0x1113 | `cell_temp_4` | Cell Temp 4 | uint16 | 10 | °C | realtime |
| 4376 / 0x1118 | `ambient_temp` | Ambient Temp | uint16 | 10 | °C | realtime |
| 4377 / 0x1119 | `mosfet_temp` | MOSFET Temp | uint16 | 10 | °C | realtime |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `power` | `power` | `0 - current * pack_voltage` | — |
| `cell_delta` | `cell_delta` | `(max_cell_voltage - min_cell_voltage) * 1000` | — |
| `balancing_count` | `balancing_count` | `popcount(balancing_bits)` | — |
| `alarm_count` | `alarm_count` | `alarm_cell_high_v + alarm_cell_overvolt_prot + alarm_cell_low_v + alarm_cell_undervolt_prot + alarm_pack_high_v + alarm_pack_overvolt_prot + alarm_pack_low_v + alarm_pack_undervolt_prot + alarm_charge_high_temp + alarm_charge_overtemp_prot + alarm_charge_low_temp + alarm_charge_undertemp_prot + alarm_discharge_high_temp + alarm_discharge_overtemp_prot + alarm_discharge_low_temp + alarm_discharge_undertemp_prot + alarm_ambient_high_temp + alarm_ambient_overtemp_prot + alarm_mosfet_high_temp + alarm_mosfet_overtemp_prot + alarm_charge_current + alarm_charge_overcurrent_prot + alarm_discharge_current + alarm_discharge_overcurrent_prot + alarm_short_circuit_prot + alarm_soc_low + alarm_cell_diff` | — |
| `warning_count` | `warning_count` | `alarm_cell_high_v + alarm_cell_low_v + alarm_pack_high_v + alarm_pack_low_v + alarm_charge_high_temp + alarm_charge_low_temp + alarm_discharge_high_temp + alarm_discharge_low_temp + alarm_ambient_high_temp + alarm_mosfet_high_temp + alarm_charge_current + alarm_discharge_current + alarm_soc_low + alarm_cell_diff` | — |
| `protection_count` | `protection_count` | `alarm_cell_overvolt_prot + alarm_cell_undervolt_prot + alarm_pack_overvolt_prot + alarm_pack_undervolt_prot + alarm_charge_overtemp_prot + alarm_charge_undertemp_prot + alarm_discharge_overtemp_prot + alarm_discharge_undertemp_prot + alarm_ambient_overtemp_prot + alarm_mosfet_overtemp_prot + alarm_charge_overcurrent_prot + alarm_charge_overcurrent_2_prot + alarm_discharge_overcurrent_prot + alarm_discharge_overcurrent_2_prot + alarm_short_circuit_prot + alarm_soc_prot` | — |
| `failure_count` | `failure_count` | `failure_ntc + failure_afe + failure_charge_mosfet + failure_discharge_mosfet + failure_cell_diff` | — |
| `energy_remaining` | `energy_remaining` | `remaining_capacity * pack_voltage` | — |
| `energy_to_full` | `energy_to_full` | `(total_capacity - remaining_capacity) * pack_voltage` | — |

## Shelly Pro EM / EM Gen3 single-phase meters (HTTP)

**id** `shelly_em1` · **vendor** Shelly · **model** Pro EM-50, EM Gen3, Pro 3EM in the monophase profile · **version** 0.1.0 · **registers** 25

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** HTTP/JSON — values by `json_path`
- **Source / provenance:** Shelly Gen2+ device API documentation, version 1.0, read 2026-12-31, EM1 (https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/EM1), EM1Data (https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/EM1Data); cross-read with the Home Assistant shelly integration (https://github.com/home-assistant/core/blob/dev/homeassistant/components/shelly/sensor.py) and evcc (https://github.com/evcc-io/evcc/blob/master/meter/shelly/gen2.go)

> Shelly current-transformer meters whose channels are independent single-phase meters (components em1:N and em1data:N), read over their local HTTP RPC: one GET of /rpc/Shelly.GetStatus on port 80 gives all channels, so the device costs one request per interval. No cloud account is needed.

Pro EM-50 and EM Gen3 have channels 1 and 2; a Pro 3EM in the monophase profile has 1 to 3. Channel 1 here is em1:0 in the device. Rows of a channel the device does not have stay empty: remove them. A Pro 3EM in its factory (triphase) profile needs shelly_pro_3em instead.

Local access must be without a password: this source does not do the digest authentication of these devices.

The addresses are only row numbers; what is read is the JSON path. Power is plus for import when the current transformer points the right way.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `power_active_ch1` | Channel 1: active power | float | 1 | W | fast |
| 2 / 0x0002 | `voltage_ch1` | Channel 1: voltage | float | 1 | V | fast |
| 3 / 0x0003 | `current_ch1` | Channel 1: current | float | 1 | A | fast |
| 4 / 0x0004 | `power_apparent_ch1` | Channel 1: apparent power | float | 1 | VA | fast |
| 5 / 0x0005 | `power_factor_ch1` | Channel 1: power factor | float | 1 | — | fast |
| 6 / 0x0006 | `frequency_ch1` | Channel 1: frequency | float | 1 | Hz | fast |
| 7 / 0x0007 | `energy_active_import_ch1` | Channel 1: active energy import | float | 1 | Wh | fast |
| 8 / 0x0008 | `energy_active_export_ch1` | Channel 1: active energy export | float | 1 | Wh | fast |
| 9 / 0x0009 | `power_active_ch2` | Channel 2: active power | float | 1 | W | fast |
| 10 / 0x000A | `voltage_ch2` | Channel 2: voltage | float | 1 | V | fast |
| 11 / 0x000B | `current_ch2` | Channel 2: current | float | 1 | A | fast |
| 12 / 0x000C | `power_apparent_ch2` | Channel 2: apparent power | float | 1 | VA | fast |
| 13 / 0x000D | `power_factor_ch2` | Channel 2: power factor | float | 1 | — | fast |
| 14 / 0x000E | `frequency_ch2` | Channel 2: frequency | float | 1 | Hz | fast |
| 15 / 0x000F | `energy_active_import_ch2` | Channel 2: active energy import | float | 1 | Wh | fast |
| 16 / 0x0010 | `energy_active_export_ch2` | Channel 2: active energy export | float | 1 | Wh | fast |
| 17 / 0x0011 | `power_active_ch3` | Channel 3: active power | float | 1 | W | fast |
| 18 / 0x0012 | `voltage_ch3` | Channel 3: voltage | float | 1 | V | fast |
| 19 / 0x0013 | `current_ch3` | Channel 3: current | float | 1 | A | fast |
| 20 / 0x0014 | `power_apparent_ch3` | Channel 3: apparent power | float | 1 | VA | fast |
| 21 / 0x0015 | `power_factor_ch3` | Channel 3: power factor | float | 1 | — | fast |
| 22 / 0x0016 | `frequency_ch3` | Channel 3: frequency | float | 1 | Hz | fast |
| 23 / 0x0017 | `energy_active_import_ch3` | Channel 3: active energy import | float | 1 | Wh | fast |
| 24 / 0x0018 | `energy_active_export_ch3` | Channel 3: active energy export | float | 1 | Wh | fast |
| 25 / 0x0019 | `uptime` | Uptime | float | 1 | s | fast |

## Shelly PM Mini single-phase meter (HTTP)

**id** `shelly_gen2_pm1` · **vendor** Shelly · **model** Plus PM Mini, PM Mini Gen3 and other devices with a PM1 component · **version** 0.1.0 · **registers** 7

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** HTTP/JSON — values by `json_path`
- **Source / provenance:** Shelly Gen2+ device API documentation, version 1.0, read 2026-12-31, PM1 (https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/PM1); cross-read with the Home Assistant shelly integration (https://github.com/home-assistant/core/blob/dev/homeassistant/components/shelly/sensor.py) and evcc (https://github.com/evcc-io/evcc/blob/master/meter/shelly/gen2.go)

> Shelly inline power meters without a relay (PM1 component), read over their local HTTP RPC: GET /rpc/PM1.GetStatus?id=N on port 80; the device id asked for when you add it is the channel, 0 on the one-channel models. No cloud account is needed.

Local access must be without a password: this source does not do the digest authentication of these devices.

The addresses are only row numbers; what is read is the JSON path.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `power_active_total` | Active power | float | 1 | W | fast |
| 2 / 0x0002 | `voltage_l1_n` | Voltage | float | 1 | V | fast |
| 3 / 0x0003 | `current_l1` | Current | float | 1 | A | fast |
| 4 / 0x0004 | `power_factor_total` | Power factor | float | 1 | — | fast |
| 5 / 0x0005 | `frequency` | Frequency | float | 1 | Hz | fast |
| 6 / 0x0006 | `energy_active_total` | Active energy, both directions | float | 1 | Wh | fast |
| 7 / 0x0007 | `energy_active_export` | Active energy returned | float | 1 | Wh | fast |

## Shelly Plus / Pro relay or plug with metering (HTTP)

**id** `shelly_gen2_switch` · **vendor** Shelly · **model** Plus 1PM, Plus 2PM, Pro 1PM, Pro 2PM, Pro 4PM, Plus Plug S, Plug S Gen3 and later relays · **version** 0.1.0 · **registers** 9

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** HTTP/JSON — values by `json_path`
- **Source / provenance:** Shelly Gen2+ device API documentation, version 1.0, read 2026-12-31, Switch (https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Switch); cross-read with the Home Assistant shelly integration (https://github.com/home-assistant/core/blob/dev/homeassistant/components/shelly/sensor.py) and evcc (https://github.com/evcc-io/evcc/blob/master/meter/shelly/gen2.go)

> One relay channel of a Shelly device of the second or a later generation (Plus, Pro, Gen3, Gen4), read over its local HTTP RPC: GET /rpc/Switch.GetStatus?id=N on port 80. No cloud account is needed. Read only: this template does not switch the relay.

The device id asked for when you add it is the channel: 0 for the first relay (all plugs and the 1PM models have only this one), 1 for the second relay of a 2PM, up to 3 on a Pro 4PM. Add one device per channel.

Models without a power meter (Plus 1, Pro 3) give only the relay state and the temperature. A PM Mini has no relay: use shelly_gen2_pm1. A device set as a roller shutter has no switch channels. Shelly devices of the first generation have another API and are not covered.

Local access must be without a password: this source does not do the digest authentication of these devices.

The addresses are only row numbers; what is read is the JSON path.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `output` | Relay | uint16 | 1 | — | fast |
| 2 / 0x0002 | `power_active_total` | Active power | float | 1 | W | fast |
| 3 / 0x0003 | `voltage_l1_n` | Voltage | float | 1 | V | fast |
| 4 / 0x0004 | `current_l1` | Current | float | 1 | A | fast |
| 5 / 0x0005 | `power_factor_total` | Power factor | float | 1 | — | fast |
| 6 / 0x0006 | `frequency` | Frequency | float | 1 | Hz | fast |
| 7 / 0x0007 | `energy_active_total` | Active energy, both directions | float | 1 | Wh | fast |
| 8 / 0x0008 | `energy_active_export` | Active energy returned | float | 1 | Wh | fast |
| 9 / 0x0009 | `temperature` | Internal temperature | float | 1 | °C | fast |

## Shelly Pro 3EM three-phase meter (HTTP)

**id** `shelly_pro_3em` · **vendor** Shelly · **model** Pro 3EM, Pro 3EM-400, 3EM-63 Gen3 in the triphase profile · **version** 0.1.0 · **registers** 30

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** HTTP/JSON — values by `json_path`
- **Source / provenance:** Shelly Gen2+ device API documentation, version 1.0, read 2026-12-31, EM (https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/EM), EMData (https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/EMData), Shelly Pro 3 EM (https://shelly-api-docs.shelly.cloud/gen2/Devices/Gen2/ShellyPro3EM); cross-read with the Home Assistant shelly integration (https://github.com/home-assistant/core/blob/dev/homeassistant/components/shelly/sensor.py) and evcc (https://github.com/evcc-io/evcc/blob/master/meter/shelly/gen2.go)

> Shelly three-phase energy meters of the second and later generations, read over their local HTTP RPC: one GET of /rpc/Shelly.GetStatus on port 80 gives everything, so every row is in one poll group and the meter costs one request per interval. No cloud account is needed.

For the triphase profile (the factory setting, components em:0 and emdata:0). In the monophase profile the device has three separate meters (em1:0 to em1:2) instead: use the Shelly single-phase meter template (shelly_em1) for it. The older Shelly 3EM of the first generation has another API and is not covered.

Local access must be without a password: this source does not do the digest authentication of these devices.

The addresses are only row numbers; what is read is the JSON path. Power is plus for import and minus for export when the current transformers point the right way; the device has a reverse setting per phase for one that does not.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `power_active_total` | Total active power | float | 1 | W | fast |
| 2 / 0x0002 | `power_active_l1` | L1 active power | float | 1 | W | fast |
| 3 / 0x0003 | `power_active_l2` | L2 active power | float | 1 | W | fast |
| 4 / 0x0004 | `power_active_l3` | L3 active power | float | 1 | W | fast |
| 5 / 0x0005 | `current_total` | Total current | float | 1 | A | fast |
| 6 / 0x0006 | `current_l1` | L1 current | float | 1 | A | fast |
| 7 / 0x0007 | `current_l2` | L2 current | float | 1 | A | fast |
| 8 / 0x0008 | `current_l3` | L3 current | float | 1 | A | fast |
| 9 / 0x0009 | `current_n` | Neutral current | float | 1 | A | fast |
| 10 / 0x000A | `voltage_l1_n` | L1-N voltage | float | 1 | V | fast |
| 11 / 0x000B | `voltage_l2_n` | L2-N voltage | float | 1 | V | fast |
| 12 / 0x000C | `voltage_l3_n` | L3-N voltage | float | 1 | V | fast |
| 13 / 0x000D | `power_apparent_total` | Total apparent power | float | 1 | VA | fast |
| 14 / 0x000E | `power_apparent_l1` | L1 apparent power | float | 1 | VA | fast |
| 15 / 0x000F | `power_apparent_l2` | L2 apparent power | float | 1 | VA | fast |
| 16 / 0x0010 | `power_apparent_l3` | L3 apparent power | float | 1 | VA | fast |
| 17 / 0x0011 | `power_factor_l1` | L1 power factor | float | 1 | — | fast |
| 18 / 0x0012 | `power_factor_l2` | L2 power factor | float | 1 | — | fast |
| 19 / 0x0013 | `power_factor_l3` | L3 power factor | float | 1 | — | fast |
| 20 / 0x0014 | `frequency` | Frequency | float | 1 | Hz | fast |
| 21 / 0x0015 | `energy_active_import` | Active energy import | float | 1 | Wh | fast |
| 22 / 0x0016 | `energy_active_export` | Active energy export | float | 1 | Wh | fast |
| 23 / 0x0017 | `energy_active_import_l1` | L1 active energy import | float | 1 | Wh | fast |
| 24 / 0x0018 | `energy_active_export_l1` | L1 active energy export | float | 1 | Wh | fast |
| 25 / 0x0019 | `energy_active_import_l2` | L2 active energy import | float | 1 | Wh | fast |
| 26 / 0x001A | `energy_active_export_l2` | L2 active energy export | float | 1 | Wh | fast |
| 27 / 0x001B | `energy_active_import_l3` | L3 active energy import | float | 1 | Wh | fast |
| 28 / 0x001C | `energy_active_export_l3` | L3 active energy export | float | 1 | Wh | fast |
| 29 / 0x001D | `temperature` | Internal temperature | float | 1 | °C | fast |
| 30 / 0x001E | `uptime` | Uptime | float | 1 | s | fast |

## Siemens SENTRON PAC2200 / PAC3200 (3-phase)

**id** `siemens_pac` · **vendor** Siemens · **model** SENTRON PAC2200, PAC3200 · **version** 0.1.0 · **registers** 36

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Siemens, PAC2200 Equipment Manual 12/2022, L1V30415167B-06 (https://cache.industry.siemens.com/dl/files/835/109746835/att_1123515/v2/MAN_L1V30415167B-06_en_en-US.pdf) and SENTRON PAC3200 Manual, A5E01168664B-04 (https://cache.industry.siemens.com/dl/files/150/26504150/att_906558/v1/A5E01168664B-04_EN-US_122016_201612221316360495.pdf); cross-read against OpenEMS MeterSiemensPac2200Impl, volkszaehler/mbmd meters/rs485/pac2200.go (https://github.com/volkszaehler/mbmd/blob/master/meters/rs485/pac2200.go), https://episensor.com/devices/siemens-pac3200 and https://episensor.com/devices/siemens-sentron-pac2200. mbmd reads the frequency at 46; both manuals and the other sources give 55, used here.

> Siemens SENTRON PAC2200 and PAC3200 power meters. HOLDING registers (FC03; FC04 gives the same), 32-bit floats and, for energy, 64-bit floats, high word first. The offsets of the maker are the addresses sent on the bus: nothing is converted (a client that counts from 40001 shows offset 65 as 40066). Only the rows both models have are here; offset 71 is the neutral current on the PAC2200 but the voltage unbalance on the PAC3200, so it is left out, as is the harmonic distortion only the PAC3200 has. Connection: Modbus TCP on port 502 (the PAC2200 with Ethernet; every PAC3200). The PAC3200 leaves the factory set to SEAbus TCP: change Protocol to MODBUS TCP under Settings, Communication and restart it. Modbus RTU on the PAC2200 with RS485 or on the RS485 module of the PAC3200: factory settings address 126, 19200 baud, no parity, 2 stop bits. The current transformer ratio is set in the meter, which then gives primary values. Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `voltage_l1_n` | Voltage L1-N | float | 1 | V | fast |
| 3 / 0x0003 | `voltage_l2_n` | Voltage L2-N | float | 1 | V | fast |
| 5 / 0x0005 | `voltage_l3_n` | Voltage L3-N | float | 1 | V | fast |
| 7 / 0x0007 | `voltage_l1_l2` | Voltage L1-L2 | float | 1 | V | normal |
| 9 / 0x0009 | `voltage_l2_l3` | Voltage L2-L3 | float | 1 | V | normal |
| 11 / 0x000B | `voltage_l3_l1` | Voltage L3-L1 | float | 1 | V | normal |
| 13 / 0x000D | `current_l1` | Current L1 | float | 1 | A | fast |
| 15 / 0x000F | `current_l2` | Current L2 | float | 1 | A | fast |
| 17 / 0x0011 | `current_l3` | Current L3 | float | 1 | A | fast |
| 19 / 0x0013 | `power_apparent_l1` | Apparent power L1 | float | 1 | VA | normal |
| 21 / 0x0015 | `power_apparent_l2` | Apparent power L2 | float | 1 | VA | normal |
| 23 / 0x0017 | `power_apparent_l3` | Apparent power L3 | float | 1 | VA | normal |
| 25 / 0x0019 | `power_active_l1` | Active power L1 | float | 1 | W | fast |
| 27 / 0x001B | `power_active_l2` | Active power L2 | float | 1 | W | fast |
| 29 / 0x001D | `power_active_l3` | Active power L3 | float | 1 | W | fast |
| 31 / 0x001F | `power_reactive_l1` | Reactive power L1 | float | 1 | var | normal |
| 33 / 0x0021 | `power_reactive_l2` | Reactive power L2 | float | 1 | var | normal |
| 35 / 0x0023 | `power_reactive_l3` | Reactive power L3 | float | 1 | var | normal |
| 37 / 0x0025 | `power_factor_l1` | Power factor L1 | float | 1 | — | normal |
| 39 / 0x0027 | `power_factor_l2` | Power factor L2 | float | 1 | — | normal |
| 41 / 0x0029 | `power_factor_l3` | Power factor L3 | float | 1 | — | normal |
| 55 / 0x0037 | `frequency` | Frequency | float | 1 | Hz | fast |
| 57 / 0x0039 | `voltage_ln_avg` | Voltage L-N average | float | 1 | V | normal |
| 59 / 0x003B | `voltage_ll_avg` | Voltage L-L average | float | 1 | V | normal |
| 61 / 0x003D | `current_avg` | Current average | float | 1 | A | normal |
| 63 / 0x003F | `power_apparent_total` | Apparent power total | float | 1 | VA | normal |
| 65 / 0x0041 | `power_active_total` | Active power total | float | 1 | W | fast |
| 67 / 0x0043 | `power_reactive_total` | Reactive power total | float | 1 | var | normal |
| 69 / 0x0045 | `power_factor_total` | Power factor total | float | 1 | — | normal |
| 801 / 0x0321 | `energy_active_import` | Active energy import | double | 1 | Wh | energy |
| 805 / 0x0325 | `energy_active_import_t2` | Active energy import, tariff 2 | double | 1 | Wh | energy |
| 809 / 0x0329 | `energy_active_export` | Active energy export | double | 1 | Wh | energy |
| 813 / 0x032D | `energy_active_export_t2` | Active energy export, tariff 2 | double | 1 | Wh | energy |
| 817 / 0x0331 | `energy_reactive_import` | Reactive energy import | double | 1 | varh | energy |
| 825 / 0x0339 | `energy_reactive_export` | Reactive energy export | double | 1 | varh | energy |
| 833 / 0x0341 | `energy_apparent` | Apparent energy | double | 1 | VAh | energy |

## SMA Sunny Tripower Smart Energy (hybrid)

**id** `sma_hybrid` · **vendor** SMA · **model** STP5.0-3SE-40 to STP10.0-3SE-40 · **version** 0.1.0 · **registers** 49

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** SMA 'Parameters and measured values STPxx-3SE-40', firmware 3.01.09.R, V11 (https://files.sma.de/downloads/PARAMETER-HTML_STPxx-3SE-40_30109R_V11.zip); cross-read against evcc template sma-hybrid (https://github.com/evcc-io/evcc) and SMA's MODBUS-HTML_SBS3.7-6.0-10-V13. Connection: Technical information 'SMA and SunSpec Modbus interface' version 1.0 (https://files.sma.de/downloads/SMA-Modbus-general-TI-en-10.pdf). Not yet tried on a device.

> SMA Sunny Tripower Smart Energy hybrid inverter with the SMA Modbus profile, read-only: condition, AC power, voltages and currents, two PV inputs, battery (state of charge, power, current, voltage, temperature, energy), power and energy at the grid connection and yield. Addresses are the numbers printed by SMA, used unchanged as the protocol address (the minus-one rule applies only to SMA's separate SunSpec map). Function code 3 (4 works as well), big-endian. Connection: Modbus TCP on port 502, unit ID 3; turn it on as installer: Device Parameters, External Communication, Modbus, TCP Server, Yes. SMA asks for at least ten seconds between reads. A value that does not exist on a model answers SMA's 'not available' number and stays empty, so one map can cover many models. The inverter reports charging and discharging power, and grid import and export, as two positive numbers each; battery_power (+ charging) and power_grid (+ import) are calculated from them. The grid values need an SMA Energy Meter or Sunny Home Manager. The Sunny Boy Storage has another set of registers: template sma_sunny_boy_storage.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 30051 / 0x7563 | `device_class` | Device class | uint32 | 1 | — | static |
| 30053 / 0x7565 | `device_type` | Device type code | uint32 | 1 | — | static |
| 30057 / 0x7569 | `serial` | Serial number | uint32 | 1 | — | static |
| 30201 / 0x75F9 | `condition` | Condition | uint32 | 1 | — | normal |
| 30217 / 0x7609 | `grid_relay` | Grid relay | uint32 | 1 | — | normal |
| 30529 / 0x7741 | `energy_active_generated` | Total yield | uint32 | 1 | Wh | energy |
| 30535 / 0x7747 | `energy_today` | Yield today | uint32 | 1 | Wh | energy |
| 30581 / 0x7775 | `energy_active_import` | Energy drawn from the grid | uint32 | 1 | Wh | energy |
| 30583 / 0x7777 | `energy_active_export` | Energy fed into the grid | uint32 | 1 | Wh | energy |
| 30769 / 0x7831 | `current_dc_mppt1` | DC1 current | int32 | 1000 | A | fast |
| 30771 / 0x7833 | `voltage_dc_mppt1` | DC1 voltage | int32 | 100 | V | fast |
| 30773 / 0x7835 | `power_dc_mppt1` | DC1 power | int32 | 1 | W | fast |
| 30775 / 0x7837 | `power_active_total` | Active power | int32 | 1 | W | fast |
| 30777 / 0x7839 | `power_active_l1` | L1 active power | int32 | 1 | W | fast |
| 30779 / 0x783B | `power_active_l2` | L2 active power | int32 | 1 | W | fast |
| 30781 / 0x783D | `power_active_l3` | L3 active power | int32 | 1 | W | fast |
| 30783 / 0x783F | `voltage_l1_n` | L1-N voltage | uint32 | 100 | V | fast |
| 30785 / 0x7841 | `voltage_l2_n` | L2-N voltage | uint32 | 100 | V | fast |
| 30787 / 0x7843 | `voltage_l3_n` | L3-N voltage | uint32 | 100 | V | fast |
| 30789 / 0x7845 | `voltage_l1_l2` | L1-L2 voltage | uint32 | 100 | V | fast |
| 30791 / 0x7847 | `voltage_l2_l3` | L2-L3 voltage | uint32 | 100 | V | fast |
| 30793 / 0x7849 | `voltage_l3_l1` | L3-L1 voltage | uint32 | 100 | V | fast |
| 30795 / 0x784B | `current_total` | Grid current | uint32 | 1000 | A | fast |
| 30803 / 0x7853 | `frequency` | Grid frequency | uint32 | 100 | Hz | fast |
| 30807 / 0x7857 | `power_reactive_l1` | L1 reactive power | int32 | 1 | var | fast |
| 30809 / 0x7859 | `power_reactive_l2` | L2 reactive power | int32 | 1 | var | fast |
| 30811 / 0x785B | `power_reactive_l3` | L3 reactive power | int32 | 1 | var | fast |
| 30813 / 0x785D | `power_apparent_total` | Apparent power | int32 | 1 | VA | fast |
| 30843 / 0x787B | `battery_current` | Battery current | int32 | -1000 | A | fast |
| 30845 / 0x787D | `soc` | State of charge | uint32 | 1 | % | fast |
| 30847 / 0x787F | `soh` | Current battery capacity | uint32 | 1 | % | normal |
| 30849 / 0x7881 | `battery_temperature` | Battery temperature | int32 | 10 | °C | normal |
| 30851 / 0x7883 | `pack_voltage` | Battery voltage | uint32 | 100 | V | fast |
| 30865 / 0x7891 | `grid_import_power` | Power drawn from the grid | int32 | 1 | W | fast |
| 30867 / 0x7893 | `grid_export_power` | Power fed into the grid | int32 | 1 | W | fast |
| 30949 / 0x78E5 | `power_factor_total` | Displacement power factor | uint32 | 1000 | — | normal |
| 30953 / 0x78E9 | `temperature` | Internal temperature | int32 | 10 | °C | normal |
| 30955 / 0x78EB | `battery_status` | Battery status | uint32 | 1 | — | normal |
| 30957 / 0x78ED | `current_dc_mppt2` | DC2 current | int32 | 1000 | A | fast2 |
| 30959 / 0x78EF | `voltage_dc_mppt2` | DC2 voltage | int32 | 100 | V | fast2 |
| 30961 / 0x78F1 | `power_dc_mppt2` | DC2 power | int32 | 1 | W | fast2 |
| 30977 / 0x7901 | `current_l1` | L1 current | int32 | 1000 | A | fast2 |
| 30979 / 0x7903 | `current_l2` | L2 current | int32 | 1000 | A | fast2 |
| 30981 / 0x7905 | `current_l3` | L3 current | int32 | 1000 | A | fast2 |
| 31391 / 0x7A9F | `battery_health_state` | Battery condition | uint32 | 1 | — | normal |
| 31393 / 0x7AA1 | `battery_charge_power` | Battery charging power | uint32 | 1 | W | fast |
| 31395 / 0x7AA3 | `battery_discharge_power` | Battery discharging power | uint32 | 1 | W | fast |
| 31397 / 0x7AA5 | `battery_energy_charged_total` | Charged (total) | uint64 | 1 | Wh | energy2 |
| 31401 / 0x7AA9 | `battery_energy_discharged_total` | Discharged (total) | uint64 | 1 | Wh | energy2 |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `battery_power` | `battery_power` | `battery_charge_power - battery_discharge_power` | — |
| `power_grid` | `power_grid` | `grid_import_power - grid_export_power` | — |
| `power_pv` | `power_pv` | `power_dc_mppt1 + power_dc_mppt2` | — |
| `status_text` | `status/text` | `condition` | 4 states |
| `status_alarm` | `status/alarm` | `1 if (condition == 35 or condition == 455) else 0` | — |

## SMA inverter (SMA Modbus profile)

**id** `sma_modbus_inverter` · **vendor** SMA · **model** Sunny Boy and Sunny Tripower PV inverters · **version** 0.1.0 · **registers** 42

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** SMA 'SMA Modbus Interface for Sunny Boy / Sunny Tripower', SMA_Modbus-TI-en-14, version 1.4 (copy: https://googlegroups.com/group/pymodbus/attach/fd700275e6565/SMA_Modbus-TI-en-14.pdf?part=0.1); cross-read against SMA's Modbus list for STP 5000TL-20 to 12000TL-20 (copy: https://forum.iobroker.net/assets/uploads/files/1674653341904-sma_modbus-stp-nn000tl-20-pkg-2.56.pdf), StefanLSA/py-sma-modbus2 (https://github.com/StefanLSA/py-sma-modbus2) and evcc template sma-inverter-modbus (https://github.com/evcc-io/evcc). Connection: Technical information 'SMA and SunSpec Modbus interface' version 1.0 (https://files.sma.de/downloads/SMA-Modbus-general-TI-en-10.pdf). Not yet tried on a device.

> SMA Sunny Boy or Sunny Tripower PV inverter with the SMA Modbus profile, read-only: condition, grid relay, derating, AC power, voltages and currents per phase, reactive and apparent power, two DC inputs, total and daily yield, temperature, insulation. Addresses are the numbers printed by SMA, used unchanged as the protocol address (the minus-one rule applies only to SMA's separate SunSpec map). Function code 3 (4 works as well), big-endian. Connection: Modbus TCP on port 502, unit ID 3; turn it on as installer: Device Parameters, External Communication, Modbus, TCP Server, Yes. SMA asks for at least ten seconds between reads. A value that does not exist on a model answers SMA's 'not available' number and stays empty, so one map can cover many models. Sunny Boy models are single phase: L2 and L3 stay empty. Larger models have more DC inputs than the two read here. Inverters with a battery have their own templates (sma_hybrid, sma_sunny_boy_storage).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 30051 / 0x7563 | `device_class` | Device class | uint32 | 1 | — | static |
| 30053 / 0x7565 | `device_type` | Device type code | uint32 | 1 | — | static |
| 30057 / 0x7569 | `serial` | Serial number | uint32 | 1 | — | static |
| 30201 / 0x75F9 | `condition` | Condition | uint32 | 1 | — | normal |
| 30217 / 0x7609 | `grid_relay` | Grid relay | uint32 | 1 | — | normal |
| 30219 / 0x760B | `derating` | Derating | uint32 | 1 | — | normal |
| 30225 / 0x7611 | `insulation_resistance` | Insulation resistance | uint32 | 1 | Ohm | normal |
| 30231 / 0x7617 | `rated_power` | Maximum active power | uint32 | 1 | W | static |
| 30233 / 0x7619 | `max_active_power` | Set active power limit | uint32 | 1 | W | normal |
| 30247 / 0x7627 | `event_number` | Current event number | uint32 | 1 | — | normal |
| 30521 / 0x7739 | `uptime` | Operating time | uint64 | 1 | s | energy |
| 30529 / 0x7741 | `energy_active_generated` | Total yield | uint32 | 1 | Wh | energy |
| 30535 / 0x7747 | `energy_today` | Yield today | uint32 | 1 | Wh | energy |
| 30769 / 0x7831 | `current_dc_mppt1` | DC1 current | int32 | 1000 | A | fast |
| 30771 / 0x7833 | `voltage_dc_mppt1` | DC1 voltage | int32 | 100 | V | fast |
| 30773 / 0x7835 | `power_dc_mppt1` | DC1 power | int32 | 1 | W | fast |
| 30775 / 0x7837 | `power_active_total` | Active power | int32 | 1 | W | fast |
| 30777 / 0x7839 | `power_active_l1` | L1 active power | int32 | 1 | W | fast |
| 30779 / 0x783B | `power_active_l2` | L2 active power | int32 | 1 | W | fast |
| 30781 / 0x783D | `power_active_l3` | L3 active power | int32 | 1 | W | fast |
| 30783 / 0x783F | `voltage_l1_n` | L1-N voltage | uint32 | 100 | V | fast |
| 30785 / 0x7841 | `voltage_l2_n` | L2-N voltage | uint32 | 100 | V | fast |
| 30787 / 0x7843 | `voltage_l3_n` | L3-N voltage | uint32 | 100 | V | fast |
| 30789 / 0x7845 | `voltage_l1_l2` | L1-L2 voltage | uint32 | 100 | V | fast |
| 30791 / 0x7847 | `voltage_l2_l3` | L2-L3 voltage | uint32 | 100 | V | fast |
| 30793 / 0x7849 | `voltage_l3_l1` | L3-L1 voltage | uint32 | 100 | V | fast |
| 30795 / 0x784B | `current_total` | Grid current | uint32 | 1000 | A | fast |
| 30803 / 0x7853 | `frequency` | Grid frequency | uint32 | 100 | Hz | fast |
| 30805 / 0x7855 | `power_reactive_total` | Reactive power | int32 | 1 | var | fast |
| 30807 / 0x7857 | `power_reactive_l1` | L1 reactive power | int32 | 1 | var | fast |
| 30809 / 0x7859 | `power_reactive_l2` | L2 reactive power | int32 | 1 | var | fast |
| 30811 / 0x785B | `power_reactive_l3` | L3 reactive power | int32 | 1 | var | fast |
| 30813 / 0x785D | `power_apparent_total` | Apparent power | int32 | 1 | VA | fast |
| 30949 / 0x78E5 | `power_factor_total` | Displacement power factor | uint32 | 1000 | — | normal |
| 30953 / 0x78E9 | `temperature` | Internal temperature | int32 | 10 | °C | normal |
| 30957 / 0x78ED | `current_dc_mppt2` | DC2 current | int32 | 1000 | A | fast2 |
| 30959 / 0x78EF | `voltage_dc_mppt2` | DC2 voltage | int32 | 100 | V | fast2 |
| 30961 / 0x78F1 | `power_dc_mppt2` | DC2 power | int32 | 1 | W | fast2 |
| 30975 / 0x78FF | `voltage_dc` | DC link voltage | int32 | 100 | V | fast2 |
| 30977 / 0x7901 | `current_l1` | L1 current | int32 | 1000 | A | fast2 |
| 30979 / 0x7903 | `current_l2` | L2 current | int32 | 1000 | A | fast2 |
| 30981 / 0x7905 | `current_l3` | L3 current | int32 | 1000 | A | fast2 |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `condition` | 4 states |
| `status_alarm` | `status/alarm` | `1 if (condition == 35 or condition == 455) else 0` | — |

## SMA Sunny Boy Storage

**id** `sma_sunny_boy_storage` · **vendor** SMA · **model** SBS3.7-10, SBS5.0-10, SBS6.0-10 · **version** 0.1.0 · **registers** 43

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** SMA 'Modbus parameters and measured values SBS3.7-10 / SBS5.0-10 / SBS6.0-10', V13, both device generations (https://files.sma.de/downloads/MODBUS-HTML_SBS3.7-6.0-10-V13.zip and MODBUS-HTML_SBS3.7-6.0-10_GG10-V13.zip); cross-read against evcc template sma-sbs-modbus (https://github.com/evcc-io/evcc). Connection: Technical information 'SMA and SunSpec Modbus interface' version 1.0 (https://files.sma.de/downloads/SMA-Modbus-general-TI-en-10.pdf). Not yet tried on a device.

> SMA Sunny Boy Storage battery inverter with the SMA Modbus profile, read-only: condition, AC power, voltage, current and frequency, battery (state of charge, power, current, voltage, temperature, energy, cell voltages) and power and energy at the grid connection. Addresses are the numbers printed by SMA, used unchanged as the protocol address (the minus-one rule applies only to SMA's separate SunSpec map). Function code 3 (4 works as well), big-endian. Connection: Modbus TCP on port 502, unit ID 3; turn it on as installer: Device Parameters, External Communication, Modbus, TCP Server, Yes. SMA asks for at least ten seconds between reads. A value that does not exist on a model answers SMA's 'not available' number and stays empty, so one map can cover many models. Charging and discharging power, and grid import and export, are two positive numbers each; battery_power (+ charging) and power_grid (+ import) are calculated from them. power_active_total is the AC side: + when the battery supplies the house. The grid values need an SMA Energy Meter or Sunny Home Manager. Total reactive power is left out: SMA moved it between device generations.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 30051 / 0x7563 | `device_class` | Device class | uint32 | 1 | — | static |
| 30053 / 0x7565 | `device_type` | Device type code | uint32 | 1 | — | static |
| 30057 / 0x7569 | `serial` | Serial number | uint32 | 1 | — | static |
| 30201 / 0x75F9 | `condition` | Condition | uint32 | 1 | — | normal |
| 30217 / 0x7609 | `grid_relay` | Grid relay | uint32 | 1 | — | normal |
| 30581 / 0x7775 | `energy_active_import` | Energy drawn from the grid | uint32 | 1 | Wh | energy |
| 30583 / 0x7777 | `energy_active_export` | Energy fed into the grid | uint32 | 1 | Wh | energy |
| 30775 / 0x7837 | `power_active_total` | Active power | int32 | 1 | W | fast |
| 30777 / 0x7839 | `power_active_l1` | L1 active power | int32 | 1 | W | fast |
| 30779 / 0x783B | `power_active_l2` | L2 active power | int32 | 1 | W | fast |
| 30781 / 0x783D | `power_active_l3` | L3 active power | int32 | 1 | W | fast |
| 30783 / 0x783F | `voltage_l1_n` | L1-N voltage | uint32 | 100 | V | fast |
| 30785 / 0x7841 | `voltage_l2_n` | L2-N voltage | uint32 | 100 | V | fast |
| 30787 / 0x7843 | `voltage_l3_n` | L3-N voltage | uint32 | 100 | V | fast |
| 30789 / 0x7845 | `voltage_l1_l2` | L1-L2 voltage | uint32 | 100 | V | fast |
| 30791 / 0x7847 | `voltage_l2_l3` | L2-L3 voltage | uint32 | 100 | V | fast |
| 30793 / 0x7849 | `voltage_l3_l1` | L3-L1 voltage | uint32 | 100 | V | fast |
| 30795 / 0x784B | `current_total` | Grid current | uint32 | 1000 | A | fast |
| 30803 / 0x7853 | `frequency` | Grid frequency | uint32 | 100 | Hz | fast |
| 30807 / 0x7857 | `power_reactive_l1` | L1 reactive power | int32 | 1 | var | fast |
| 30809 / 0x7859 | `power_reactive_l2` | L2 reactive power | int32 | 1 | var | fast |
| 30811 / 0x785B | `power_reactive_l3` | L3 reactive power | int32 | 1 | var | fast |
| 30813 / 0x785D | `power_apparent_total` | Apparent power | int32 | 1 | VA | fast |
| 30843 / 0x787B | `battery_current` | Battery current | int32 | -1000 | A | fast |
| 30845 / 0x787D | `soc` | State of charge | uint32 | 1 | % | fast |
| 30847 / 0x787F | `soh` | Current battery capacity | uint32 | 1 | % | normal |
| 30849 / 0x7881 | `battery_temperature` | Battery temperature | int32 | 10 | °C | normal |
| 30851 / 0x7883 | `pack_voltage` | Battery voltage | uint32 | 100 | V | fast |
| 30865 / 0x7891 | `grid_import_power` | Power drawn from the grid | int32 | 1 | W | fast |
| 30867 / 0x7893 | `grid_export_power` | Power fed into the grid | int32 | 1 | W | fast |
| 30949 / 0x78E5 | `power_factor_total` | Displacement power factor | uint32 | 1000 | — | normal |
| 30953 / 0x78E9 | `temperature` | Internal temperature | int32 | 10 | °C | normal |
| 30955 / 0x78EB | `battery_status` | Battery status | uint32 | 1 | — | normal |
| 30977 / 0x7901 | `current_l1` | L1 current | int32 | 1000 | A | fast2 |
| 30979 / 0x7903 | `current_l2` | L2 current | int32 | 1000 | A | fast2 |
| 30981 / 0x7905 | `current_l3` | L3 current | int32 | 1000 | A | fast2 |
| 31391 / 0x7A9F | `battery_health_state` | Battery condition | uint32 | 1 | — | normal |
| 31393 / 0x7AA1 | `battery_charge_power` | Battery charging power | uint32 | 1 | W | fast |
| 31395 / 0x7AA3 | `battery_discharge_power` | Battery discharging power | uint32 | 1 | W | fast |
| 31397 / 0x7AA5 | `battery_energy_charged_total` | Charged (total) | uint64 | 1 | Wh | energy2 |
| 31401 / 0x7AA9 | `battery_energy_discharged_total` | Discharged (total) | uint64 | 1 | Wh | energy2 |
| 32269 / 0x7E0D | `min_cell_voltage` | Lowest cell voltage | uint32 | 1000 | V | cells |
| 32275 / 0x7E13 | `max_cell_voltage` | Highest cell voltage | uint32 | 1000 | V | cells |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `battery_power` | `battery_power` | `battery_charge_power - battery_discharge_power` | — |
| `power_grid` | `power_grid` | `grid_import_power - grid_export_power` | — |
| `status_text` | `status/text` | `condition` | 4 states |
| `status_alarm` | `status/alarm` | `1 if (condition == 35 or condition == 455) else 0` | — |

## Socomec COUNTIS E33 / E34 / E43 / E44 (3-phase)

**id** `socomec_countis_e` · **vendor** Socomec · **model** COUNTIS E33, E34, E43, E44 with RS485 Modbus · **version** 0.1.0 · **registers** 29

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Socomec, COUNTIS E44 communication table CMT201250, version 201.255, through its transcriptions at https://episensor.com/devices/socomec-countis-e44 and https://www.aggsoft.com/serial-data-logger/tutorials/modbus-data-logging/socomec-countis-e34-countis-e44.htm; cross-read, every register, against volkszaehler/mbmd meters/rs485/socomec.go (https://github.com/volkszaehler/mbmd/blob/master/meters/rs485/socomec.go) and, for the measured values, OpenEMS MeterSocomecThreephaseImpl.

> Socomec COUNTIS E three-phase energy meters with RS485 Modbus: E33 and E34, E43 and E44 (with current transformers). HOLDING registers (FC03), 32-bit integers, high word first. The register numbers of Socomec are the addresses sent on the bus: nothing is converted (50520 is 0xC558). The rows are the block behind the current transformers, so primary values, and the energy totals that cannot be reset, in whole kWh and kvarh, given in Wh and varh. Power moves in steps of 10 W. Connection: RS485; the address, baud rate, parity and stop bits are set and shown in the SETUP menu of the meter, take them from there. The COUNTIS E23, E24, E27, E28, E47, E48 and E53 have other tables and are not covered. Socomec's own table could not be opened for this template: the registers come from other published sources, two transcriptions of it and an independent open source driver. Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 50514 / 0xC552 | `voltage_l1_l2` | Voltage L1-L2 | uint32 | 100 | V | normal |
| 50516 / 0xC554 | `voltage_l2_l3` | Voltage L2-L3 | uint32 | 100 | V | normal |
| 50518 / 0xC556 | `voltage_l3_l1` | Voltage L3-L1 | uint32 | 100 | V | normal |
| 50520 / 0xC558 | `voltage_l1_n` | Voltage L1-N | uint32 | 100 | V | fast |
| 50522 / 0xC55A | `voltage_l2_n` | Voltage L2-N | uint32 | 100 | V | fast |
| 50524 / 0xC55C | `voltage_l3_n` | Voltage L3-N | uint32 | 100 | V | fast |
| 50526 / 0xC55E | `frequency` | Frequency | uint32 | 100 | Hz | fast |
| 50528 / 0xC560 | `current_l1` | Current L1 | uint32 | 1000 | A | fast |
| 50530 / 0xC562 | `current_l2` | Current L2 | uint32 | 1000 | A | fast |
| 50532 / 0xC564 | `current_l3` | Current L3 | uint32 | 1000 | A | fast |
| 50536 / 0xC568 | `power_active_total` | Active power total | int32 | 0.1 | W | fast |
| 50538 / 0xC56A | `power_reactive_total` | Reactive power total | int32 | 0.1 | var | normal |
| 50540 / 0xC56C | `power_apparent_total` | Apparent power total | uint32 | 0.1 | VA | normal |
| 50542 / 0xC56E | `power_factor_total` | Power factor total | int32 | 1000 | — | normal |
| 50544 / 0xC570 | `power_active_l1` | Active power L1 | int32 | 0.1 | W | fast |
| 50546 / 0xC572 | `power_active_l2` | Active power L2 | int32 | 0.1 | W | fast |
| 50548 / 0xC574 | `power_active_l3` | Active power L3 | int32 | 0.1 | W | fast |
| 50550 / 0xC576 | `power_reactive_l1` | Reactive power L1 | int32 | 0.1 | var | normal |
| 50552 / 0xC578 | `power_reactive_l2` | Reactive power L2 | int32 | 0.1 | var | normal |
| 50554 / 0xC57A | `power_reactive_l3` | Reactive power L3 | int32 | 0.1 | var | normal |
| 50556 / 0xC57C | `power_apparent_l1` | Apparent power L1 | uint32 | 0.1 | VA | normal |
| 50558 / 0xC57E | `power_apparent_l2` | Apparent power L2 | uint32 | 0.1 | VA | normal |
| 50560 / 0xC580 | `power_apparent_l3` | Apparent power L3 | uint32 | 0.1 | VA | normal |
| 50562 / 0xC582 | `power_factor_l1` | Power factor L1 | int32 | 1000 | — | normal |
| 50564 / 0xC584 | `power_factor_l2` | Power factor L2 | int32 | 1000 | — | normal |
| 50566 / 0xC586 | `power_factor_l3` | Power factor L3 | int32 | 1000 | — | normal |
| 50770 / 0xC652 | `energy_active_import` | Active energy import | uint32 | 0.001 | Wh | energy |
| 50772 / 0xC654 | `energy_reactive_import` | Reactive energy import | uint32 | 0.001 | varh | energy |
| 50776 / 0xC658 | `energy_active_export` | Active energy export | uint32 | 0.001 | Wh | energy |

## Socomec DIRIS A-10 (3-phase)

**id** `socomec_diris_a10` · **vendor** Socomec · **model** DIRIS A-10 with RS485 Modbus (48250401) · **version** 0.1.0 · **registers** 30

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Socomec DIRIS A Modbus tables, in the manual published by the distributor AutomationDirect (https://cdn.automationdirect.com/static/manuals/disconnects/dirisa.pdf), and Socomec communication table V202.81 through its transcription at https://episensor.com/devices/socomec-diris-a-10; cross-read against OpenEMS MeterSocomecThreephaseImpl (DIRIS A10) for voltage, current, frequency, active and reactive power and active energy.

> Socomec DIRIS A-10 multifunction meter with RS485 Modbus, reference 48250401 (48250400 has no communication), current through transformers with a 5 A secondary. HOLDING registers (FC03), 32-bit integers, high word first. The register numbers of Socomec are the addresses sent on the bus: nothing is converted (50520 is 0xC558). The rows are the block behind the current transformers, so primary values. Energy is in whole kWh and kvarh, given in Wh and varh, and comes from the partial counters, which can be reset on the meter. Power moves in steps of 10 W. Connection: RS485, terminals 15 (+) and 17 (-); the address, baud rate, parity and stop bits are set and shown in the programming menu of the meter, take them from there. Other DIRIS meters have other tables. Socomec's own table could not be opened for this template: the registers come from other published sources, the manual of a distributor, a transcription of the table and an independent open source driver. Read-only.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 50514 / 0xC552 | `voltage_l1_l2` | Voltage L1-L2 | uint32 | 100 | V | normal |
| 50516 / 0xC554 | `voltage_l2_l3` | Voltage L2-L3 | uint32 | 100 | V | normal |
| 50518 / 0xC556 | `voltage_l3_l1` | Voltage L3-L1 | uint32 | 100 | V | normal |
| 50520 / 0xC558 | `voltage_l1_n` | Voltage L1-N | uint32 | 100 | V | fast |
| 50522 / 0xC55A | `voltage_l2_n` | Voltage L2-N | uint32 | 100 | V | fast |
| 50524 / 0xC55C | `voltage_l3_n` | Voltage L3-N | uint32 | 100 | V | fast |
| 50526 / 0xC55E | `frequency` | Frequency | uint32 | 100 | Hz | fast |
| 50528 / 0xC560 | `current_l1` | Current L1 | uint32 | 1000 | A | fast |
| 50530 / 0xC562 | `current_l2` | Current L2 | uint32 | 1000 | A | fast |
| 50532 / 0xC564 | `current_l3` | Current L3 | uint32 | 1000 | A | fast |
| 50534 / 0xC566 | `current_n` | Neutral current | uint32 | 1000 | A | normal |
| 50536 / 0xC568 | `power_active_total` | Active power total | int32 | 0.1 | W | fast |
| 50538 / 0xC56A | `power_reactive_total` | Reactive power total | int32 | 0.1 | var | normal |
| 50540 / 0xC56C | `power_apparent_total` | Apparent power total | uint32 | 0.1 | VA | normal |
| 50542 / 0xC56E | `power_factor_total` | Power factor total | int32 | 1000 | — | normal |
| 50544 / 0xC570 | `power_active_l1` | Active power L1 | int32 | 0.1 | W | fast |
| 50546 / 0xC572 | `power_active_l2` | Active power L2 | int32 | 0.1 | W | fast |
| 50548 / 0xC574 | `power_active_l3` | Active power L3 | int32 | 0.1 | W | fast |
| 50550 / 0xC576 | `power_reactive_l1` | Reactive power L1 | int32 | 0.1 | var | normal |
| 50552 / 0xC578 | `power_reactive_l2` | Reactive power L2 | int32 | 0.1 | var | normal |
| 50554 / 0xC57A | `power_reactive_l3` | Reactive power L3 | int32 | 0.1 | var | normal |
| 50556 / 0xC57C | `power_apparent_l1` | Apparent power L1 | uint32 | 0.1 | VA | normal |
| 50558 / 0xC57E | `power_apparent_l2` | Apparent power L2 | uint32 | 0.1 | VA | normal |
| 50560 / 0xC580 | `power_apparent_l3` | Apparent power L3 | uint32 | 0.1 | VA | normal |
| 50562 / 0xC582 | `power_factor_l1` | Power factor L1 | int32 | 1000 | — | normal |
| 50564 / 0xC584 | `power_factor_l2` | Power factor L2 | int32 | 1000 | — | normal |
| 50566 / 0xC586 | `power_factor_l3` | Power factor L3 | int32 | 1000 | — | normal |
| 50780 / 0xC65C | `energy_active_import` | Active energy import | uint32 | 0.001 | Wh | energy |
| 50782 / 0xC65E | `energy_reactive_import` | Reactive energy import | uint32 | 0.001 | varh | energy |
| 50786 / 0xC662 | `energy_active_export` | Active energy export | uint32 | 0.001 | Wh | energy |

## SolarEdge battery 1 (via the inverter)

**id** `solaredge_battery` · **vendor** SolarEdge · **model** First DC-coupled battery behind a SolarEdge StorEdge / Home Hub inverter · **version** 0.1.0 · **registers** 18

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** No maker document for these registers. WillCodeForCats/solaredge-modbus-multi (https://github.com/WillCodeForCats/solaredge-modbus-multi); cross-read against nmakel/solaredge_modbus (https://github.com/nmakel/solaredge_modbus) and evcc template solaredge-hybrid (https://github.com/evcc-io/evcc). Connection data: SolarEdge SunSpec technical note v3.2. Not yet tried on a device.

> The first battery a SolarEdge inverter manages, served by the INVERTER in a block of its own at 57600 (0xE100), read-only: identity, rated capacity, state of charge and health, power, voltage, current, temperature, available energy, charged and discharged energy, status. IMPORTANT: SolarEdge's public technical notes do not describe these monitoring registers; the map comes from three independent open integrations that agree. Add it as a further device on the same connection and unit ID as solaredge_sunspec, only where the site has a battery. Addresses are protocol addresses. Word order differs from the SunSpec part: low word first (CDAB) for 32 and 64 bit values, which is why the battery has its own template. Sign: + charging, - discharging, already the gateway's convention. Connection: Modbus TCP is off by default; turn it on with SetApp: Site Communication, Modbus TCP, Enable. Port 1502 (inverters with a display: 502), unit ID 1. The inverter accepts ONE Modbus TCP client. RS485: 115200 8N1, protocol 'SunSpec (Non-SE Logger)'.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 57600 / 0xE100 | `manufacturer` | Manufacturer | string:16 | 1 | — | static |
| 57616 / 0xE110 | `model` | Model | string:16 | 1 | — | static |
| 57632 / 0xE120 | `firmware_rev` | Firmware version | string:16 | 1 | — | static |
| 57648 / 0xE130 | `serial` | Serial number | string:16 | 1 | — | static |
| 57666 / 0xE142 | `rated_capacity` | Rated capacity | float | 1 | Wh | static |
| 57668 / 0xE144 | `max_charge_power` | Maximum charge power | float | 1 | W | static |
| 57670 / 0xE146 | `max_discharge_power` | Maximum discharge power | float | 1 | W | static |
| 57708 / 0xE16C | `battery_temperature` | Battery temperature | float | 1 | °C | normal |
| 57712 / 0xE170 | `pack_voltage` | Battery voltage | float | 1 | V | fast |
| 57714 / 0xE172 | `battery_current` | Battery current | float | 1 | A | fast |
| 57716 / 0xE174 | `battery_power` | Battery power | float | 1 | W | fast |
| 57718 / 0xE176 | `battery_energy_discharged_total` | Discharged (total) | uint64 | 1 | Wh | energy |
| 57722 / 0xE17A | `battery_energy_charged_total` | Charged (total) | uint64 | 1 | Wh | energy |
| 57726 / 0xE17E | `max_energy` | Usable capacity now | float | 1 | Wh | normal |
| 57728 / 0xE180 | `energy_remaining` | Available energy | float | 1 | Wh | normal |
| 57730 / 0xE182 | `soh` | State of health | float | 1 | % | normal |
| 57732 / 0xE184 | `soc` | State of charge | float | 1 | % | fast |
| 57734 / 0xE186 | `battery_status` | Battery status | uint32 | 1 | — | normal |

## SolarEdge meter 1 (via the inverter)

**id** `solaredge_meter` · **vendor** SolarEdge · **model** First Modbus meter behind a SolarEdge inverter · **version** 0.1.0 · **registers** 42

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** SolarEdge 'SunSpec Logging in SolarEdge Inverters' technical note, version 3.2, June 2025 (https://knowledge-center.solaredge.com/sites/kc/files/sunspec-implementation-technical-note.pdf; read from the copy in https://github.com/WillCodeForCats/solaredge-modbus-multi/tree/main/doc); cross-read against WillCodeForCats/solaredge-modbus-multi (https://github.com/WillCodeForCats/solaredge-modbus-multi) and evcc template solaredge-hybrid for the power sign (https://github.com/evcc-io/evcc). Not yet tried on a device.

> The first energy meter connected to a SolarEdge inverter, served by the INVERTER in its SunSpec map (common block at 40121, meter model 201-204 at 40188), read-only: currents, L-N voltages, frequency, active, apparent and reactive power, imported and exported energy. Add it as a further device on the same connection and unit ID as solaredge_sunspec, only where the site has a meter. Addresses are SolarEdge's count from 0. Sign: SolarEdge counts + for export; active power is inverted here to + import, - export. Only for inverters that are not Synergy (multi-unit) models: there the meter block moves by 50 registers (two units) or 70 (three units) and this template reads the wrong registers. Connection: Modbus TCP is off by default; turn it on with SetApp: Site Communication, Modbus TCP, Enable. Port 1502 (inverters with a display: 502), unit ID 1. The inverter accepts ONE Modbus TCP client. RS485: 115200 8N1, protocol 'SunSpec (Non-SE Logger)'.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 40123 / 0x9CBB | `manufacturer` | Manufacturer | string:16 | 1 | — | static |
| 40139 / 0x9CCB | `model` | Model | string:16 | 1 | — | static |
| 40155 / 0x9CDB | `meter_function` | Meter function | string:8 | 1 | — | static |
| 40163 / 0x9CE3 | `firmware_rev` | Firmware version | string:8 | 1 | — | static |
| 40171 / 0x9CEB | `serial` | Serial number | string:16 | 1 | — | static |
| 40188 / 0x9CFC | `model_id` | SunSpec model ID | uint16 | 1 | — | static |
| 40190 / 0x9CFE | `current_total` | Total current | int16 | 1 | A | fast |
| 40191 / 0x9CFF | `current_l1` | L1 current | int16 | 1 | A | fast |
| 40192 / 0x9D00 | `current_l2` | L2 current | int16 | 1 | A | fast |
| 40193 / 0x9D01 | `current_l3` | L3 current | int16 | 1 | A | fast |
| 40194 / 0x9D02 | `a_sf` | Current scale factor | int16 | 1 | — | fast |
| 40195 / 0x9D03 | `voltage_ln_avg` | Average L-N voltage | int16 | 1 | V | fast |
| 40196 / 0x9D04 | `voltage_l1_n` | L1-N voltage | int16 | 1 | V | fast |
| 40197 / 0x9D05 | `voltage_l2_n` | L2-N voltage | int16 | 1 | V | fast |
| 40198 / 0x9D06 | `voltage_l3_n` | L3-N voltage | int16 | 1 | V | fast |
| 40203 / 0x9D0B | `v_sf` | Voltage scale factor | int16 | 1 | — | fast |
| 40204 / 0x9D0C | `frequency` | Frequency | int16 | 1 | Hz | fast |
| 40205 / 0x9D0D | `hz_sf` | Frequency scale factor | int16 | 1 | — | fast |
| 40206 / 0x9D0E | `power_active_total` | Active power | int16 | -1 | W | fast |
| 40207 / 0x9D0F | `power_active_l1` | L1 active power | int16 | -1 | W | fast |
| 40208 / 0x9D10 | `power_active_l2` | L2 active power | int16 | -1 | W | fast |
| 40209 / 0x9D11 | `power_active_l3` | L3 active power | int16 | -1 | W | fast |
| 40210 / 0x9D12 | `w_sf` | Active power scale factor | int16 | 1 | — | fast |
| 40211 / 0x9D13 | `power_apparent_total` | Apparent power | int16 | 1 | VA | fast |
| 40212 / 0x9D14 | `power_apparent_l1` | L1 apparent power | int16 | 1 | VA | fast |
| 40213 / 0x9D15 | `power_apparent_l2` | L2 apparent power | int16 | 1 | VA | fast |
| 40214 / 0x9D16 | `power_apparent_l3` | L3 apparent power | int16 | 1 | VA | fast |
| 40215 / 0x9D17 | `va_sf` | Apparent power scale factor | int16 | 1 | — | fast |
| 40216 / 0x9D18 | `power_reactive_total` | Reactive power | int16 | 1 | var | fast |
| 40217 / 0x9D19 | `power_reactive_l1` | L1 reactive power | int16 | 1 | var | fast |
| 40218 / 0x9D1A | `power_reactive_l2` | L2 reactive power | int16 | 1 | var | fast |
| 40219 / 0x9D1B | `power_reactive_l3` | L3 reactive power | int16 | 1 | var | fast |
| 40220 / 0x9D1C | `var_sf` | Reactive power scale factor | int16 | 1 | — | fast |
| 40226 / 0x9D22 | `energy_active_export` | Exported energy | uint32 | 1 | Wh | energy |
| 40228 / 0x9D24 | `energy_active_export_l1` | L1 exported energy | uint32 | 1 | Wh | energy |
| 40230 / 0x9D26 | `energy_active_export_l2` | L2 exported energy | uint32 | 1 | Wh | energy |
| 40232 / 0x9D28 | `energy_active_export_l3` | L3 exported energy | uint32 | 1 | Wh | energy |
| 40234 / 0x9D2A | `energy_active_import` | Imported energy | uint32 | 1 | Wh | energy |
| 40236 / 0x9D2C | `energy_active_import_l1` | L1 imported energy | uint32 | 1 | Wh | energy |
| 40238 / 0x9D2E | `energy_active_import_l2` | L2 imported energy | uint32 | 1 | Wh | energy |
| 40240 / 0x9D30 | `energy_active_import_l3` | L3 imported energy | uint32 | 1 | Wh | energy |
| 40242 / 0x9D32 | `wh_sf` | Energy scale factor | int16 | 1 | — | energy |

## SolarEdge inverter (SunSpec)

**id** `solaredge_sunspec` · **vendor** SolarEdge · **model** Single and three phase inverters with SetApp or display (SunSpec map) · **version** 0.1.0 · **registers** 39

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** SolarEdge 'SunSpec Logging in SolarEdge Inverters' technical note, version 3.2, June 2025 (https://knowledge-center.solaredge.com/sites/kc/files/sunspec-implementation-technical-note.pdf; read from the copy in https://github.com/WillCodeForCats/solaredge-modbus-multi/tree/main/doc); cross-read against WillCodeForCats/solaredge-modbus-multi (https://github.com/WillCodeForCats/solaredge-modbus-multi) and the SunSpec models. Not yet tried on a device.

> SolarEdge inverter over its SunSpec map (models 1 and 101/102/103, integers with scale factors), read-only: identity, AC currents, voltages, power, power factor, frequency, lifetime energy, DC current, voltage and power, heatsink temperature and status. SolarEdge gives every register twice, counted from 0 and from 1; this template uses the count from 0, which is the protocol address. Function code 3, big-endian. Connection: Modbus TCP is off by default; turn it on with SetApp: Site Communication, Modbus TCP, Enable. Port 1502 (inverters with a display: 502), unit ID 1. The inverter accepts ONE Modbus TCP client. RS485: 115200 8N1, protocol 'SunSpec (Non-SE Logger)'. The meter and the battery behind the inverter have their own templates (solaredge_meter, solaredge_battery): add them as further devices on the same connection and unit ID, only where the site has them. On a site with a DC-coupled battery the DC power is PV and battery together. Synergy units serve the same inverter block for the whole system.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 40004 / 0x9C44 | `manufacturer` | Manufacturer | string:16 | 1 | — | static |
| 40020 / 0x9C54 | `model` | Model | string:16 | 1 | — | static |
| 40044 / 0x9C6C | `firmware_rev` | Firmware version | string:8 | 1 | — | static |
| 40052 / 0x9C74 | `serial` | Serial number | string:16 | 1 | — | static |
| 40069 / 0x9C85 | `model_id` | SunSpec model ID | uint16 | 1 | — | static |
| 40071 / 0x9C87 | `current_total` | Total current | uint16 | 1 | A | fast |
| 40072 / 0x9C88 | `current_l1` | L1 current | uint16 | 1 | A | fast |
| 40073 / 0x9C89 | `current_l2` | L2 current | uint16 | 1 | A | fast |
| 40074 / 0x9C8A | `current_l3` | L3 current | uint16 | 1 | A | fast |
| 40075 / 0x9C8B | `a_sf` | AC current scale factor | int16 | 1 | — | fast |
| 40076 / 0x9C8C | `voltage_l1_l2` | L1-L2 voltage | uint16 | 1 | V | fast |
| 40077 / 0x9C8D | `voltage_l2_l3` | L2-L3 voltage | uint16 | 1 | V | fast |
| 40078 / 0x9C8E | `voltage_l3_l1` | L3-L1 voltage | uint16 | 1 | V | fast |
| 40079 / 0x9C8F | `voltage_l1_n` | L1-N voltage | uint16 | 1 | V | fast |
| 40080 / 0x9C90 | `voltage_l2_n` | L2-N voltage | uint16 | 1 | V | fast |
| 40081 / 0x9C91 | `voltage_l3_n` | L3-N voltage | uint16 | 1 | V | fast |
| 40082 / 0x9C92 | `v_sf` | AC voltage scale factor | int16 | 1 | — | fast |
| 40083 / 0x9C93 | `power_active_total` | Active power | int16 | 1 | W | fast |
| 40084 / 0x9C94 | `w_sf` | Active power scale factor | int16 | 1 | — | fast |
| 40085 / 0x9C95 | `frequency` | Grid frequency | uint16 | 1 | Hz | fast |
| 40086 / 0x9C96 | `hz_sf` | Frequency scale factor | int16 | 1 | — | fast |
| 40087 / 0x9C97 | `power_apparent_total` | Apparent power | int16 | 1 | VA | fast |
| 40088 / 0x9C98 | `va_sf` | Apparent power scale factor | int16 | 1 | — | fast |
| 40089 / 0x9C99 | `power_reactive_total` | Reactive power | int16 | 1 | var | fast |
| 40090 / 0x9C9A | `var_sf` | Reactive power scale factor | int16 | 1 | — | fast |
| 40091 / 0x9C9B | `power_factor_total` | Power factor | int16 | 100 | — | fast |
| 40092 / 0x9C9C | `pf_sf` | Power factor scale factor | int16 | 1 | — | fast |
| 40093 / 0x9C9D | `energy_active_generated` | Lifetime energy | uint32 | 1 | Wh | fast |
| 40095 / 0x9C9F | `wh_sf` | Energy scale factor | int16 | 1 | — | fast |
| 40096 / 0x9CA0 | `current_dc` | DC current | uint16 | 1 | A | fast |
| 40097 / 0x9CA1 | `dca_sf` | DC current scale factor | int16 | 1 | — | fast |
| 40098 / 0x9CA2 | `voltage_dc` | DC voltage | uint16 | 1 | V | fast |
| 40099 / 0x9CA3 | `dcv_sf` | DC voltage scale factor | int16 | 1 | — | fast |
| 40100 / 0x9CA4 | `power_dc` | DC power | int16 | 1 | W | fast |
| 40101 / 0x9CA5 | `dcw_sf` | DC power scale factor | int16 | 1 | — | fast |
| 40103 / 0x9CA7 | `temperature_heatsink` | Heatsink temperature | int16 | 1 | °C | fast |
| 40106 / 0x9CAA | `tmp_sf` | Temperature scale factor | int16 | 1 | — | fast |
| 40107 / 0x9CAB | `operating_state` | Operating state | uint16 | 1 | — | fast |
| 40119 / 0x9CB7 | `vendor_event_flags_4` | Vendor status | uint32 | 1 | — | fast |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `operating_state` | 8 states |
| `status_alarm` | `status/alarm` | `1 if operating_state == 7 else 0` | — |
| `status_active` | `status/active` | `1 if (operating_state == 4 or operating_state == 5) else 0` | — |

## Solis hybrid inverter (S5, S6)

**id** `solis_hybrid` · **vendor** Solis (Ginlong) · **model** Solis S5 and S6 hybrid inverters, single and three phase (RHI, S5-EH, S6-EH) · **version** 0.1.0 · **registers** 71

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Ginlong Solis 'Communication Protocol for Energy Storage Inverters' Ver3.5 (ESINV-33000ID), https://oss.soliscloud.com/file/RS485_MODBUS(ESINV-33000ID)%20Hybrid%20Inverter.pdf ; an older version of the same document for the fault words and the BMS limits, https://community.openenergymonitor.org/uploads/short-url/kbwIjN8pl8idrCP04UstaxtSmlC.pdf ; cross-read against Pho3niX90/solis_modbus (https://github.com/Pho3niX90/solis_modbus) and evcc (https://github.com/evcc-io/evcc). Reference only, no code copied.

> Solis (Ginlong) hybrid inverters with battery, read-only (FC04 input registers, 33000 map): RHI and S5 single phase low voltage, S5 three phase high voltage, S6 single and three phase, and the AC-coupled versions. Connect to the inverter's RS485 port at 9600 8N1, or to its LAN port over Modbus TCP, port 502, on the models that have one; that port takes one Modbus TCP connection only. The default unit ID is 1. The document gives the protocol addresses themselves: no offset. 32-bit values are high word first (word order big). The maker asks for more than 300 ms between two requests: set the endpoint minimum gap of the connection to 0.3 s. Registers a model does not have read 0. The battery registers give an amount and a separate direction; battery_power and battery_current are built from both, + charging, - discharging. power_grid comes from the meter, + import, - export (inverted, the inverter says + to the grid); power_load is house plus backup load, negative while consuming. String inverters have their own template (solis_string).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 33000 / 0x80E8 | `model_id` | Product model code | uint16 | 1 | — | static |
| 33004 / 0x80EC | `serial` | Serial number | string:16 | 1 | — | static |
| 33029 / 0x8105 | `energy_lifetime` | PV energy total | uint32 | 0.001 | Wh | energy |
| 33035 / 0x810B | `energy_today` | PV energy today | uint16 | 0.01 | Wh | energy |
| 33049 / 0x8119 | `voltage_dc_mppt1` | PV1 voltage | uint16 | 10 | V | fast |
| 33050 / 0x811A | `current_dc_mppt1` | PV1 current | uint16 | 10 | A | fast |
| 33051 / 0x811B | `voltage_dc_mppt2` | PV2 voltage | uint16 | 10 | V | fast |
| 33052 / 0x811C | `current_dc_mppt2` | PV2 current | uint16 | 10 | A | fast |
| 33053 / 0x811D | `voltage_dc_mppt3` | PV3 voltage | uint16 | 10 | V | fast |
| 33054 / 0x811E | `current_dc_mppt3` | PV3 current | uint16 | 10 | A | fast |
| 33055 / 0x811F | `voltage_dc_mppt4` | PV4 voltage | uint16 | 10 | V | fast |
| 33056 / 0x8120 | `current_dc_mppt4` | PV4 current | uint16 | 10 | A | fast |
| 33057 / 0x8121 | `power_pv` | PV power | uint32 | 1 | W | fast |
| 33073 / 0x8131 | `voltage_l1_n` | Voltage L1 | uint16 | 10 | V | fast |
| 33074 / 0x8132 | `voltage_l2_n` | Voltage L2 | uint16 | 10 | V | fast |
| 33075 / 0x8133 | `voltage_l3_n` | Voltage L3 | uint16 | 10 | V | fast |
| 33076 / 0x8134 | `current_l1` | Current L1 | uint16 | 10 | A | fast |
| 33077 / 0x8135 | `current_l2` | Current L2 | uint16 | 10 | A | fast |
| 33078 / 0x8136 | `current_l3` | Current L3 | uint16 | 10 | A | fast |
| 33079 / 0x8137 | `power_active_total` | Active power | int32 | 1 | W | fast |
| 33081 / 0x8139 | `power_reactive_total` | Reactive power | int32 | 1 | var | fast |
| 33083 / 0x813B | `power_apparent_total` | Apparent power | int32 | 1 | VA | fast |
| 33093 / 0x8145 | `temperature` | Inverter temperature | int16 | 10 | °C | normal |
| 33094 / 0x8146 | `frequency` | Grid frequency | uint16 | 100 | Hz | fast |
| 33095 / 0x8147 | `vendor_state` | Inverter status code | uint16 | 1 | — | normal |
| 33116 / 0x815C | `grid_fault` | Grid faults | uint16 | 1 | — | alarms |
| 33117 / 0x815D | `backup_fault` | Backup load faults | uint16 | 1 | — | alarms |
| 33118 / 0x815E | `battery_fault` | Battery faults | uint16 | 1 | — | alarms |
| 33119 / 0x815F | `device_fault_1` | Device faults 1 | uint16 | 1 | — | alarms |
| 33120 / 0x8160 | `device_fault_2` | Device faults 2 | uint16 | 1 | — | alarms |
| 33121 / 0x8161 | `operating_state` | Operating state | uint16 | 1 | — | normal |
| 33133 / 0x816D | `pack_voltage` | Battery voltage | uint16 | 10 | V | battery |
| 33134 / 0x816E | `battery_current_raw` | Battery current (as read) | int16 | 10 | A | battery |
| 33135 / 0x816F | `battery_direction` | Battery direction | uint16 | 1 | — | battery |
| 33137 / 0x8171 | `backup_voltage_l1` | Backup voltage L1 | uint16 | 10 | V | battery |
| 33138 / 0x8172 | `backup_current_l1` | Backup current L1 | uint16 | 10 | A | battery |
| 33139 / 0x8173 | `soc` | Battery state of charge | uint16 | 1 | % | battery |
| 33140 / 0x8174 | `soh` | Battery state of health | uint16 | 1 | % | battery |
| 33143 / 0x8177 | `charge_current_limit` | BMS charge current limit | uint16 | 10 | A | battery |
| 33144 / 0x8178 | `discharge_current_limit` | BMS discharge current limit | uint16 | 10 | A | battery |
| 33147 / 0x817B | `house_load_power` | House load power | uint16 | 1 | W | battery |
| 33148 / 0x817C | `backup_load_power` | Backup load power | int16 | 1 | W | battery |
| 33149 / 0x817D | `battery_power_raw` | Battery power (as read) | int32 | 1 | W | battery |
| 33151 / 0x817F | `ac_port_power` | AC grid port power | int32 | 1 | W | battery |
| 33153 / 0x8181 | `backup_voltage_l2` | Backup voltage L2 | uint16 | 10 | V | backup |
| 33154 / 0x8182 | `backup_current_l2` | Backup current L2 | uint16 | 10 | A | backup |
| 33155 / 0x8183 | `backup_voltage_l3` | Backup voltage L3 | uint16 | 10 | V | backup |
| 33156 / 0x8184 | `backup_current_l3` | Backup current L3 | uint16 | 10 | A | backup |
| 33161 / 0x8189 | `battery_energy_charged_total` | Battery charged total | uint32 | 0.001 | Wh | energy |
| 33163 / 0x818B | `battery_energy_charged_today` | Battery charged today | uint16 | 0.01 | Wh | energy |
| 33165 / 0x818D | `battery_energy_discharged_total` | Battery discharged total | uint32 | 0.001 | Wh | energy |
| 33167 / 0x818F | `battery_energy_discharged_today` | Battery discharged today | uint16 | 0.01 | Wh | energy |
| 33169 / 0x8191 | `energy_active_import` | Grid import total | uint32 | 0.001 | Wh | energy |
| 33171 / 0x8193 | `grid_energy_import_today` | Grid import today | uint16 | 0.01 | Wh | energy |
| 33173 / 0x8195 | `energy_active_export` | Grid export total | uint32 | 0.001 | Wh | energy |
| 33175 / 0x8197 | `grid_energy_export_today` | Grid export today | uint16 | 0.01 | Wh | energy |
| 33177 / 0x8199 | `load_energy_total` | Load energy total | uint32 | 0.001 | Wh | energy |
| 33179 / 0x819B | `load_energy_today` | Load energy today | uint16 | 0.01 | Wh | energy |
| 33251 / 0x81E3 | `meter_voltage_l1` | Meter voltage L1 | uint16 | 10 | V | meter |
| 33252 / 0x81E4 | `meter_current_l1` | Meter current L1 | uint16 | 100 | A | meter |
| 33253 / 0x81E5 | `meter_voltage_l2` | Meter voltage L2 | uint16 | 10 | V | meter |
| 33254 / 0x81E6 | `meter_current_l2` | Meter current L2 | uint16 | 100 | A | meter |
| 33255 / 0x81E7 | `meter_voltage_l3` | Meter voltage L3 | uint16 | 10 | V | meter |
| 33256 / 0x81E8 | `meter_current_l3` | Meter current L3 | uint16 | 100 | A | meter |
| 33257 / 0x81E9 | `grid_power_l1` | Grid power L1 | int32 | -1 | W | meter |
| 33259 / 0x81EB | `grid_power_l2` | Grid power L2 | int32 | -1 | W | meter |
| 33261 / 0x81ED | `grid_power_l3` | Grid power L3 | int32 | -1 | W | meter |
| 33263 / 0x81EF | `power_grid` | Grid power | int32 | -1 | W | meter |
| 33283 / 0x8203 | `meter_energy_import` | Meter import total | uint32 | 0.1 | Wh | meter_energy |
| 33285 / 0x8205 | `meter_energy_export` | Meter export total | uint32 | 0.1 | Wh | meter_energy |
| 35000 / 0x88B8 | `inverter_type` | Inverter type | uint16 | 1 | — | static |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `vendor_state` | 40 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state >= 4096) else 0` | — |
| `status_active` | `status/active` | `1 if (vendor_state == 3 or vendor_state == 4) else 0` | — |
| `battery_power` | `battery_power` | `abs(battery_power_raw) if battery_direction == 0 else 0 - abs(battery_power_raw)` | — |
| `battery_current` | `battery_current` | `abs(battery_current_raw) if battery_direction == 0 else 0 - abs(battery_current_raw)` | — |
| `battery_status` | `battery_status` | `0 if battery_power_raw == 0 else (1 if battery_direction == 0 else 2)` | 3 states |
| `power_load` | `power_load` | `0 - (house_load_power + backup_load_power)` | — |
| `power_dc_mppt1` | `power_dc_mppt1` | `voltage_dc_mppt1 * current_dc_mppt1` | — |
| `power_dc_mppt2` | `power_dc_mppt2` | `voltage_dc_mppt2 * current_dc_mppt2` | — |

## Solis string inverter

**id** `solis_string` · **vendor** Solis (Ginlong) · **model** Solis single-phase 0.7-10K and three-phase 3-136K grid-connected inverters · **version** 0.1.0 · **registers** 52

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Ginlong Solis 'RS485_MODBUS Communication Protocol' Ver18 for PV grid-connected inverters, https://www.haiercondizionatori.it/media/12153/d-1/t-file/RS485_MODBUS-PV-Grid-Connected-Inverter.pdf ; cross-read against Pho3niX90/solis_modbus (https://github.com/Pho3niX90/solis_modbus) and evcc (https://github.com/evcc-io/evcc). Reference only, no code copied.

> Solis (Ginlong) grid-connected string inverters without battery, read-only (FC04 input registers): single phase 0.7-10K, three phase 3-50K, and 50K and larger with the extra MPPT rows. Connect to the inverter's RS485 (COM) port at 9600 8N1 through a serial gateway or adapter; the default unit ID is 1. The Wi-Fi or LAN data logger on the COM port is not a plain Modbus server on every version, so RS485 is the sure way; the logger and a gateway cannot both be masters on the same port. The document needs an offset of one: every row is read at the document number minus 1, except the type code 35000, read at its own number. 32-bit values are high word first (word order big). The maker asks for more than 300 ms between two requests and at most 50 registers in one read: set the endpoint minimum gap of the connection to 0.3 s. MPPT 1-4 are in the main block; MPPT 5-10 are a separate read for the large models. The grid rows need a Solis meter wired to the inverter: power_grid is + import, - export (inverted, the inverter says + to the grid). Solis hybrids have their own template (solis_hybrid).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 2999 / 0x0BB7 | `model_id` | Product model code | uint16 | 1 | — | static |
| 3002 / 0x0BBA | `output_type` | Output type | uint16 | 1 | — | static |
| 3004 / 0x0BBC | `power_active_total` | Active power | int32 | 1 | W | fast |
| 3006 / 0x0BBE | `power_pv` | PV power | uint32 | 1 | W | fast |
| 3008 / 0x0BC0 | `energy_lifetime` | Energy total | uint32 | 0.001 | Wh | energy |
| 3010 / 0x0BC2 | `energy_month` | Energy this month | uint32 | 0.001 | Wh | energy |
| 3014 / 0x0BC6 | `energy_today` | Energy today | uint16 | 0.01 | Wh | energy |
| 3016 / 0x0BC8 | `energy_year` | Energy this year | uint32 | 0.001 | Wh | energy |
| 3021 / 0x0BCD | `voltage_dc_mppt1` | PV1 voltage | uint16 | 10 | V | fast |
| 3022 / 0x0BCE | `current_dc_mppt1` | PV1 current | uint16 | 10 | A | fast |
| 3023 / 0x0BCF | `voltage_dc_mppt2` | PV2 voltage | uint16 | 10 | V | fast |
| 3024 / 0x0BD0 | `current_dc_mppt2` | PV2 current | uint16 | 10 | A | fast |
| 3025 / 0x0BD1 | `voltage_dc_mppt3` | PV3 voltage | uint16 | 10 | V | fast |
| 3026 / 0x0BD2 | `current_dc_mppt3` | PV3 current | uint16 | 10 | A | fast |
| 3027 / 0x0BD3 | `voltage_dc_mppt4` | PV4 voltage | uint16 | 10 | V | fast |
| 3028 / 0x0BD4 | `current_dc_mppt4` | PV4 current | uint16 | 10 | A | fast |
| 3033 / 0x0BD9 | `voltage_l1_n` | Voltage L1 | uint16 | 10 | V | fast |
| 3034 / 0x0BDA | `voltage_l2_n` | Voltage L2 | uint16 | 10 | V | fast |
| 3035 / 0x0BDB | `voltage_l3_n` | Voltage L3 | uint16 | 10 | V | fast |
| 3036 / 0x0BDC | `current_l1` | Current L1 | uint16 | 10 | A | fast |
| 3037 / 0x0BDD | `current_l2` | Current L2 | uint16 | 10 | A | fast |
| 3038 / 0x0BDE | `current_l3` | Current L3 | uint16 | 10 | A | fast |
| 3041 / 0x0BE1 | `temperature` | Inverter temperature | int16 | 10 | °C | normal |
| 3042 / 0x0BE2 | `frequency` | Grid frequency | uint16 | 100 | Hz | fast |
| 3043 / 0x0BE3 | `vendor_state` | Inverter status code | uint16 | 1 | — | normal |
| 3250 / 0x0CB2 | `meter_voltage_l1` | Meter voltage L1 | uint16 | 10 | V | meter |
| 3251 / 0x0CB3 | `meter_current_l1` | Meter current L1 | uint16 | 100 | A | meter |
| 3252 / 0x0CB4 | `meter_voltage_l2` | Meter voltage L2 | uint16 | 10 | V | meter |
| 3253 / 0x0CB5 | `meter_current_l2` | Meter current L2 | uint16 | 100 | A | meter |
| 3254 / 0x0CB6 | `meter_voltage_l3` | Meter voltage L3 | uint16 | 10 | V | meter |
| 3255 / 0x0CB7 | `meter_current_l3` | Meter current L3 | uint16 | 100 | A | meter |
| 3256 / 0x0CB8 | `grid_power_l1` | Grid power L1 | int32 | -1 | W | meter |
| 3258 / 0x0CBA | `grid_power_l2` | Grid power L2 | int32 | -1 | W | meter |
| 3260 / 0x0CBC | `grid_power_l3` | Grid power L3 | int32 | -1 | W | meter |
| 3262 / 0x0CBE | `power_grid` | Grid power | int32 | -1 | W | meter |
| 3280 / 0x0CD0 | `meter_power_factor` | Meter power factor | int16 | 1000 | — | meter_energy |
| 3281 / 0x0CD1 | `meter_frequency` | Meter frequency | uint16 | 100 | Hz | meter_energy |
| 3282 / 0x0CD2 | `energy_active_import` | Grid import total | uint32 | 0.1 | Wh | meter_energy |
| 3284 / 0x0CD4 | `energy_active_export` | Grid export total | uint32 | 0.1 | Wh | meter_energy |
| 3503 / 0x0DAF | `voltage_dc_mppt5` | PV5 voltage | uint16 | 10 | V | pv_5_10 |
| 3504 / 0x0DB0 | `voltage_dc_mppt6` | PV6 voltage | uint16 | 10 | V | pv_5_10 |
| 3505 / 0x0DB1 | `voltage_dc_mppt7` | PV7 voltage | uint16 | 10 | V | pv_5_10 |
| 3506 / 0x0DB2 | `voltage_dc_mppt8` | PV8 voltage | uint16 | 10 | V | pv_5_10 |
| 3507 / 0x0DB3 | `voltage_dc_mppt9` | PV9 voltage | uint16 | 10 | V | pv_5_10 |
| 3508 / 0x0DB4 | `voltage_dc_mppt10` | PV10 voltage | uint16 | 10 | V | pv_5_10 |
| 3533 / 0x0DCD | `current_dc_mppt5` | PV5 current | int16 | 10 | A | pv_5_10 |
| 3534 / 0x0DCE | `current_dc_mppt6` | PV6 current | int16 | 10 | A | pv_5_10 |
| 3535 / 0x0DCF | `current_dc_mppt7` | PV7 current | int16 | 10 | A | pv_5_10 |
| 3536 / 0x0DD0 | `current_dc_mppt8` | PV8 current | int16 | 10 | A | pv_5_10 |
| 3537 / 0x0DD1 | `current_dc_mppt9` | PV9 current | int16 | 10 | A | pv_5_10 |
| 3538 / 0x0DD2 | `current_dc_mppt10` | PV10 current | int16 | 10 | A | pv_5_10 |
| 35000 / 0x88B8 | `inverter_type` | Inverter type code | uint16 | 1 | — | static |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `vendor_state` | 46 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state >= 4096) else 0` | — |
| `status_active` | `status/active` | `1 if (vendor_state == 3) else 0` | — |
| `power_dc_mppt1` | `power_dc_mppt1` | `voltage_dc_mppt1 * current_dc_mppt1` | — |
| `power_dc_mppt2` | `power_dc_mppt2` | `voltage_dc_mppt2 * current_dc_mppt2` | — |

## Stiebel Eltron / Tecalor heat pump with WPM (ISG)

**id** `stiebel_isg` · **vendor** Stiebel Eltron · **model** WPMsystem, WPM 3 and WPM 3i controllers behind an ISG web or ISG plus · **version** 0.1.0 · **registers** 59

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Stiebel Eltron, Modbus TCP/IP software documentation for ISG, doc-00081716 (https://www.stiebel-eltron.com/content/dam/ste/cdbassets/current/commissioning_manual/commissioning_manual_doc-00081716.pdf); cross-read with python-stiebel-eltron (https://github.com/ThyMYthOS/python-stiebel-eltron) and evcc stiebel.tpl (https://github.com/evcc-io/evcc)

> Stiebel Eltron and Tecalor heat pumps with a WPMsystem, WPM 3 or WPM 3i controller, over the Modbus TCP of the ISG internet gateway: port 502, unit id 1. The ISG web or ISG plus needs the Modbus software; do not combine it with another software interface of the ISG.

The manual counts registers from 1, so the address here is the manual's number minus one; each row names the manual's number. Values are input registers (function 4), settings holding registers (function 3). A value the heat pump does not have comes as 0x8000 and stays empty here.

Energy totals come in two registers, kWh from 0 to 999 and whole MWh; the calculated rows put them together.

The three controllers do not have the same rows; the description of a row says when it belongs to one of them. Integral ventilation units (LWZ, THZ) have another map: use stiebel_isg_lwz.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1500 / 0x05DC | `operating_mode` | Operating mode | uint16 | 1 | — | energy |
| 1501 / 0x05DD | `hc1_comfort_temp` | Heating circuit 1 comfort temperature | int16 | 10 | °C | energy |
| 1502 / 0x05DE | `hc1_eco_temp` | Heating circuit 1 eco temperature | int16 | 10 | °C | energy |
| 1509 / 0x05E5 | `dhw_comfort_temp` | Hot water comfort temperature | int16 | 10 | °C | energy |
| 1510 / 0x05E6 | `dhw_eco_temp` | Hot water eco temperature | int16 | 10 | °C | energy |
| 500 / 0x01F4 | `room_temp_fe7` | Room temperature, remote control FE7 | int16 | 10 | °C | fast |
| 501 / 0x01F5 | `room_set_temp_fe7` | Room set temperature, FE7 | int16 | 10 | °C | fast |
| 502 / 0x01F6 | `room_temp_fek` | Room temperature, remote control FEK | int16 | 10 | °C | fast |
| 503 / 0x01F7 | `room_set_temp_fek` | Room set temperature, FEK | int16 | 10 | °C | fast |
| 504 / 0x01F8 | `room_humidity` | Room humidity | int16 | 10 | % | fast |
| 505 / 0x01F9 | `dew_point` | Dew point | int16 | 10 | °C | fast |
| 506 / 0x01FA | `outdoor_temp` | Outside temperature | int16 | 10 | °C | fast |
| 507 / 0x01FB | `hc1_temp` | Heating circuit 1 temperature | int16 | 10 | °C | fast |
| 508 / 0x01FC | `hc1_set_temp_wpm3i` | Heating circuit 1 set temperature (WPM 3i) | int16 | 10 | °C | fast |
| 509 / 0x01FD | `hc1_set_temp` | Heating circuit 1 set temperature | int16 | 10 | °C | fast |
| 510 / 0x01FE | `hc2_temp` | Heating circuit 2 temperature | int16 | 10 | °C | fast |
| 511 / 0x01FF | `hc2_set_temp` | Heating circuit 2 set temperature | int16 | 10 | °C | fast |
| 512 / 0x0200 | `supply_temp` | Flow temperature, heat pump | int16 | 10 | °C | fast |
| 513 / 0x0201 | `reheating_flow_temp` | Flow temperature, electric reheating | int16 | 10 | °C | fast |
| 515 / 0x0203 | `return_temp` | Return temperature | int16 | 10 | °C | fast |
| 517 / 0x0205 | `buffer_temp` | Buffer temperature | int16 | 10 | °C | fast |
| 518 / 0x0206 | `buffer_set_temp` | Buffer set temperature | int16 | 10 | °C | fast |
| 519 / 0x0207 | `heating_pressure` | Heating circuit pressure | int16 | 100 | bar | fast |
| 520 / 0x0208 | `flow` | Water flow | int16 | 100 | l/min | fast |
| 521 / 0x0209 | `dhw_temp` | Hot water temperature | int16 | 10 | °C | fast |
| 522 / 0x020A | `dhw_set_temp` | Hot water set temperature | int16 | 10 | °C | fast |
| 535 / 0x0217 | `source_temp` | Source temperature | int16 | 10 | °C | fast |
| 536 / 0x0218 | `source_min_temp` | Lowest source temperature | int16 | 10 | °C | fast |
| 537 / 0x0219 | `source_pressure` | Source pressure | int16 | 100 | bar | fast |
| 538 / 0x021A | `hot_gas_temp_wpm3i` | Hot gas temperature (WPM 3i) | int16 | 10 | °C | fast |
| 539 / 0x021B | `high_pressure_wpm3i` | High pressure (WPM 3i) | int16 | 10 | bar | fast |
| 540 / 0x021C | `low_pressure_wpm3i` | Low pressure (WPM 3i) | int16 | 10 | bar | fast |
| 541 / 0x021D | `hp1_return_temp` | Heat pump 1 return | int16 | 10 | °C | fast |
| 542 / 0x021E | `hp1_flow_temp` | Heat pump 1 flow | int16 | 10 | °C | fast |
| 543 / 0x021F | `hp1_hot_gas_temp` | Heat pump 1 hot gas | int16 | 10 | °C | fast |
| 544 / 0x0220 | `hp1_low_pressure` | Heat pump 1 low pressure | int16 | 100 | bar | fast |
| 545 / 0x0221 | `hp1_mean_pressure` | Heat pump 1 mean pressure | int16 | 100 | bar | fast |
| 546 / 0x0222 | `hp1_high_pressure` | Heat pump 1 high pressure | int16 | 100 | bar | fast |
| 547 / 0x0223 | `hp1_flow` | Heat pump 1 water flow | int16 | 10 | l/min | fast |
| 2500 / 0x09C4 | `status_bits` | Operating status | uint16 | 1 | — | fast |
| 2503 / 0x09C7 | `fault` | Fault | uint16 | 1 | — | fast |
| 3500 / 0x0DAC | `heat_heating_today` | Heat for heating, today | uint16 | 1 | kWh | energy |
| 3501 / 0x0DAD | `heat_heating_total_kwh_part` | Heat for heating, total, kWh part | uint16 | 1 | kWh | energy |
| 3502 / 0x0DAE | `heat_heating_total_mwh_part` | Heat for heating, total, MWh part | uint16 | 1 | MWh | energy |
| 3503 / 0x0DAF | `heat_dhw_today` | Heat for hot water, today | uint16 | 1 | kWh | energy |
| 3504 / 0x0DB0 | `heat_dhw_total_kwh_part` | Heat for hot water, total, kWh part | uint16 | 1 | kWh | energy |
| 3505 / 0x0DB1 | `heat_dhw_total_mwh_part` | Heat for hot water, total, MWh part | uint16 | 1 | MWh | energy |
| 3506 / 0x0DB2 | `heat_reheating_heating_total_kwh_part` | Electric reheating for heating, total, kWh part | uint16 | 1 | kWh | energy |
| 3507 / 0x0DB3 | `heat_reheating_heating_total_mwh_part` | Electric reheating for heating, total, MWh part | uint16 | 1 | MWh | energy |
| 3508 / 0x0DB4 | `heat_reheating_dhw_total_kwh_part` | Electric reheating for hot water, total, kWh part | uint16 | 1 | kWh | energy |
| 3509 / 0x0DB5 | `heat_reheating_dhw_total_mwh_part` | Electric reheating for hot water, total, MWh part | uint16 | 1 | MWh | energy |
| 3510 / 0x0DB6 | `consumption_heating_today` | Electricity for heating, today | uint16 | 1 | kWh | energy |
| 3511 / 0x0DB7 | `consumption_heating_total_kwh_part` | Electricity for heating, total, kWh part | uint16 | 1 | kWh | energy |
| 3512 / 0x0DB8 | `consumption_heating_total_mwh_part` | Electricity for heating, total, MWh part | uint16 | 1 | MWh | energy |
| 3513 / 0x0DB9 | `consumption_dhw_today` | Electricity for hot water, today | uint16 | 1 | kWh | energy |
| 3514 / 0x0DBA | `consumption_dhw_total_kwh_part` | Electricity for hot water, total, kWh part | uint16 | 1 | kWh | energy |
| 3515 / 0x0DBB | `consumption_dhw_total_mwh_part` | Electricity for hot water, total, MWh part | uint16 | 1 | MWh | energy |
| 3679 / 0x0E5F | `power_consumption` | Inverter power used | int16 | 0.01 | W | fast |
| 5000 / 0x1388 | `sg_ready_state` | SG Ready state | uint16 | 1 | — | fast |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `heat_heating_total` | `heat_heating_total` | `(heat_heating_total_mwh_part * 1000 + heat_heating_total_kwh_part) * 1000` | — |
| `heat_dhw_total` | `heat_dhw_total` | `(heat_dhw_total_mwh_part * 1000 + heat_dhw_total_kwh_part) * 1000` | — |
| `heat_reheating_heating_total` | `heat_reheating_heating_total` | `(heat_reheating_heating_total_mwh_part * 1000 + heat_reheating_heating_total_kwh_part) * 1000` | — |
| `heat_reheating_dhw_total` | `heat_reheating_dhw_total` | `(heat_reheating_dhw_total_mwh_part * 1000 + heat_reheating_dhw_total_kwh_part) * 1000` | — |
| `consumption_heating_total` | `consumption_heating_total` | `(consumption_heating_total_mwh_part * 1000 + consumption_heating_total_kwh_part) * 1000` | — |
| `consumption_dhw_total` | `consumption_dhw_total` | `(consumption_dhw_total_mwh_part * 1000 + consumption_dhw_total_kwh_part) * 1000` | — |

## Stiebel Eltron LWZ / Tecalor THZ ventilation heat pump (ISG)

**id** `stiebel_isg_lwz` · **vendor** Stiebel Eltron · **model** LWZ and LWA integral ventilation units, Tecalor THZ, behind an ISG web or ISG plus · **version** 0.1.0 · **registers** 52

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers), FC04 (read input registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Stiebel Eltron, Modbus TCP/IP software documentation for ISG, doc-00081716 (https://www.stiebel-eltron.com/content/dam/ste/cdbassets/current/commissioning_manual/commissioning_manual_doc-00081716.pdf); cross-read with python-stiebel-eltron (https://github.com/ThyMYthOS/python-stiebel-eltron)

> Stiebel Eltron integral ventilation units with heat pump (LWZ, LWA) and Tecalor THZ, over the Modbus TCP of the ISG internet gateway: port 502, unit id 1. The ISG web or ISG plus needs the Modbus software; do not combine it with another software interface of the ISG.

The manual counts registers from 1, so the address here is the manual's number minus one; each row names the manual's number. Values are input registers (function 4), settings holding registers (function 3). A value the heat pump does not have comes as 0x8000 and stays empty here; so do -60 and -50 degrees on a temperature sensor, which the manual gives for a broken or missing sensor and for a short circuit.

Energy totals come in two registers, kWh from 0 to 999 and whole MWh; the calculated rows put them together.

For the units without refrigerant R290: the maker gives the newer R290 units (LWZ Plus with an ISG Connect) a different map, with the numbers of the WPM one. Heat pumps with a WPM controller use stiebel_isg.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1000 / 0x03E8 | `operating_mode` | Operating mode | uint16 | 1 | — | energy |
| 0 / 0x0000 | `room_temp_hc1` | Room temperature, heating circuit 1 | int16 | 10 | °C | fast |
| 1 / 0x0001 | `room_set_temp_hc1` | Room set temperature, heating circuit 1 | int16 | 10 | °C | fast |
| 2 / 0x0002 | `humidity_hc1` | Humidity, heating circuit 1 | int16 | 10 | % | fast |
| 3 / 0x0003 | `room_temp_hc2` | Room temperature, heating circuit 2 | int16 | 10 | °C | fast |
| 4 / 0x0004 | `room_set_temp_hc2` | Room set temperature, heating circuit 2 | int16 | 10 | °C | fast |
| 5 / 0x0005 | `humidity_hc2` | Humidity, heating circuit 2 | int16 | 10 | % | fast |
| 6 / 0x0006 | `outdoor_temp` | Outside temperature | int16 | 10 | °C | fast |
| 7 / 0x0007 | `hc1_temp` | Heating circuit 1 temperature | int16 | 10 | °C | fast |
| 8 / 0x0008 | `hc1_set_temp` | Heating circuit 1 set temperature | int16 | 10 | °C | fast |
| 9 / 0x0009 | `hc2_temp` | Heating circuit 2 temperature | int16 | 10 | °C | fast |
| 10 / 0x000A | `hc2_set_temp` | Heating circuit 2 set temperature | int16 | 10 | °C | fast |
| 11 / 0x000B | `supply_temp` | Flow temperature | int16 | 10 | °C | fast |
| 12 / 0x000C | `return_temp` | Return temperature | int16 | 10 | °C | fast |
| 13 / 0x000D | `heating_pressure` | Heating circuit pressure | int16 | 10 | bar | fast |
| 14 / 0x000E | `flow` | Water flow | int16 | 10 | l/min | fast |
| 15 / 0x000F | `dhw_temp` | Hot water temperature | int16 | 10 | °C | fast |
| 16 / 0x0010 | `dhw_set_temp` | Hot water set temperature | int16 | 10 | °C | fast |
| 17 / 0x0011 | `supply_fan_speed` | Ventilation air fan | uint16 | 1 | Hz | fast |
| 18 / 0x0012 | `supply_air_set_flow` | Ventilation air flow set | uint16 | 1 | m3/h | fast |
| 19 / 0x0013 | `extract_fan_speed` | Extract air fan | uint16 | 1 | Hz | fast |
| 20 / 0x0014 | `extract_air_set_flow` | Extract air flow set | uint16 | 1 | m3/h | fast |
| 21 / 0x0015 | `extract_air_humidity` | Extract air humidity | uint16 | 1 | % | fast |
| 27 / 0x001B | `hot_gas_temp` | Hot gas temperature | int16 | 10 | °C | fast |
| 28 / 0x001C | `high_pressure` | High pressure | int16 | 100 | bar | fast |
| 29 / 0x001D | `low_pressure` | Low pressure | int16 | 100 | bar | fast |
| 2000 / 0x07D0 | `status_bits` | Operating status | uint16 | 1 | — | fast |
| 2001 / 0x07D1 | `fault` | Fault | uint16 | 1 | — | fast |
| 3000 / 0x0BB8 | `heat_heating_today` | Heat for heating, today | uint16 | 1 | kWh | energy |
| 3001 / 0x0BB9 | `heat_heating_total_kwh_part` | Heat for heating, total, kWh part | uint16 | 1 | kWh | energy |
| 3002 / 0x0BBA | `heat_heating_total_mwh_part` | Heat for heating, total, MWh part | uint16 | 1 | MWh | energy |
| 3003 / 0x0BBB | `heat_dhw_today` | Heat for hot water, today | uint16 | 1 | kWh | energy |
| 3004 / 0x0BBC | `heat_dhw_total_kwh_part` | Heat for hot water, total, kWh part | uint16 | 1 | kWh | energy |
| 3005 / 0x0BBD | `heat_dhw_total_mwh_part` | Heat for hot water, total, MWh part | uint16 | 1 | MWh | energy |
| 3006 / 0x0BBE | `heat_reheating_heating_total_kwh_part` | Electric reheating for heating, total, kWh part | uint16 | 1 | kWh | energy |
| 3007 / 0x0BBF | `heat_reheating_heating_total_mwh_part` | Electric reheating for heating, total, MWh part | uint16 | 1 | MWh | energy |
| 3008 / 0x0BC0 | `heat_reheating_dhw_total_kwh_part` | Electric reheating for hot water, total, kWh part | uint16 | 1 | kWh | energy |
| 3009 / 0x0BC1 | `heat_reheating_dhw_total_mwh_part` | Electric reheating for hot water, total, MWh part | uint16 | 1 | MWh | energy |
| 3010 / 0x0BC2 | `heat_recovery_today` | Heat recovered, today | uint16 | 1 | kWh | energy |
| 3011 / 0x0BC3 | `heat_recovery_total_kwh_part` | Heat recovered, total, kWh part | uint16 | 1 | kWh | energy |
| 3012 / 0x0BC4 | `heat_recovery_total_mwh_part` | Heat recovered, total, MWh part | uint16 | 1 | MWh | energy |
| 3021 / 0x0BCD | `consumption_heating_today` | Electricity for heating, today | uint16 | 1 | kWh | energy |
| 3022 / 0x0BCE | `consumption_heating_total_kwh_part` | Electricity for heating, total, kWh part | uint16 | 1 | kWh | energy |
| 3023 / 0x0BCF | `consumption_heating_total_mwh_part` | Electricity for heating, total, MWh part | uint16 | 1 | MWh | energy |
| 3024 / 0x0BD0 | `consumption_dhw_today` | Electricity for hot water, today | uint16 | 1 | kWh | energy |
| 3025 / 0x0BD1 | `consumption_dhw_total_kwh_part` | Electricity for hot water, total, kWh part | uint16 | 1 | kWh | energy |
| 3026 / 0x0BD2 | `consumption_dhw_total_mwh_part` | Electricity for hot water, total, MWh part | uint16 | 1 | MWh | energy |
| 3027 / 0x0BD3 | `hours_heating` | Compressor hours, heating | uint16 | 1 | h | energy |
| 3028 / 0x0BD4 | `hours_cooling` | Compressor hours, cooling | uint16 | 1 | h | energy |
| 3029 / 0x0BD5 | `hours_dhw` | Compressor hours, hot water | uint16 | 1 | h | energy |
| 3030 / 0x0BD6 | `hours_reheating_heating` | Electric reheating hours, heating | uint16 | 1 | h | energy |
| 3031 / 0x0BD7 | `hours_reheating_dhw` | Electric reheating hours, hot water | uint16 | 1 | h | energy |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `heat_heating_total` | `heat_heating_total` | `(heat_heating_total_mwh_part * 1000 + heat_heating_total_kwh_part) * 1000` | — |
| `heat_dhw_total` | `heat_dhw_total` | `(heat_dhw_total_mwh_part * 1000 + heat_dhw_total_kwh_part) * 1000` | — |
| `heat_reheating_heating_total` | `heat_reheating_heating_total` | `(heat_reheating_heating_total_mwh_part * 1000 + heat_reheating_heating_total_kwh_part) * 1000` | — |
| `heat_reheating_dhw_total` | `heat_reheating_dhw_total` | `(heat_reheating_dhw_total_mwh_part * 1000 + heat_reheating_dhw_total_kwh_part) * 1000` | — |
| `heat_recovery_total` | `heat_recovery_total` | `(heat_recovery_total_mwh_part * 1000 + heat_recovery_total_kwh_part) * 1000` | — |
| `consumption_heating_total` | `consumption_heating_total` | `(consumption_heating_total_mwh_part * 1000 + consumption_heating_total_kwh_part) * 1000` | — |
| `consumption_dhw_total` | `consumption_dhw_total` | `(consumption_dhw_total_mwh_part * 1000 + consumption_dhw_total_kwh_part) * 1000` | — |

## Sungrow SG string inverter

**id** `sungrow_sg_string` · **vendor** Sungrow · **model** SG-RS, SG-RT, SG-CX, SG-KTL-M and similar string inverters · **version** 0.1.0 · **registers** 61

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC04 (read input registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** Sungrow 'Communication Protocol of PV Grid-Connected String Inverters' V1.1.37 (2021-07-12), https://raw.githubusercontent.com/bohdan-s/Sungrow-Inverter/main/Modbus%20Information/Communication%20Protocol%20of%20PV%20Grid-Connected%20String%20Inverters_V1.1.37_EN.pdf ; and its later version V1.1.53 (2023-01-13), which adds the SG RS models, https://github.com/bohdan-s/Sungrow-Inverter/tree/main/Modbus%20Information ; cross-read against mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant (string inverter map, https://github.com/mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant), SunGather (https://github.com/bohdan-s/SunGather) and evcc (https://github.com/evcc-io/evcc). Reference only, no code copied.

> Sungrow SG string inverters without battery, read-only (FC04 input registers): SG RS (single phase), SG RT and SG KTL-M (three phase), SG CX (commercial). Connect to the inverter's own LAN port or its WiNet-S dongle over Modbus TCP, port 502, or to its RS485 terminals at 9600 8N1; the default unit ID is 1. The document counts registers from 1: every row is read at the document number minus 1, and its description gives both. 32-bit values are low word first (word order little). MPPT 4 and above, apparent power, the meter block and the 0.1 kWh total are separate reads, because models differ there: a model that refuses one keeps the rest. The grid and load rows need a Sungrow meter wired to the inverter and read 0 without one. power_grid is + import, - export; power_load is negative while consuming. SH hybrid inverters have their own template (sungrow_sh_hybrid).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 4989 / 0x137D | `serial` | Serial number | string:10 | 1 | — | static |
| 4999 / 0x1387 | `model_id` | Device type code | uint16 | 1 | — | static |
| 5000 / 0x1388 | `rated_power` | Rated power | uint16 | 0.01 | W | static |
| 5001 / 0x1389 | `output_type` | Output type | uint16 | 1 | — | static |
| 5002 / 0x138A | `energy_today` | Energy today | uint16 | 0.01 | Wh | energy |
| 5003 / 0x138B | `energy_lifetime` | Energy total | uint32 | 0.001 | Wh | energy |
| 5005 / 0x138D | `running_time_total` | Running time total | uint32 | 1 | h | energy |
| 5007 / 0x138F | `temperature` | Inverter temperature | int16 | 10 | °C | normal |
| 5008 / 0x1390 | `power_apparent_total` | Apparent power | uint32 | 1 | VA | apparent |
| 5010 / 0x1392 | `voltage_dc_mppt1` | PV1 voltage | uint16 | 10 | V | fast |
| 5011 / 0x1393 | `current_dc_mppt1` | PV1 current | uint16 | 10 | A | fast |
| 5012 / 0x1394 | `voltage_dc_mppt2` | PV2 voltage | uint16 | 10 | V | fast |
| 5013 / 0x1395 | `current_dc_mppt2` | PV2 current | uint16 | 10 | A | fast |
| 5014 / 0x1396 | `voltage_dc_mppt3` | PV3 voltage | uint16 | 10 | V | fast |
| 5015 / 0x1397 | `current_dc_mppt3` | PV3 current | uint16 | 10 | A | fast |
| 5016 / 0x1398 | `power_pv` | PV power | uint32 | 1 | W | fast |
| 5018 / 0x139A | `voltage_l1_n` | Voltage L1 | uint16 | 10 | V | fast |
| 5019 / 0x139B | `voltage_l2_n` | Voltage L2 | uint16 | 10 | V | fast |
| 5020 / 0x139C | `voltage_l3_n` | Voltage L3 | uint16 | 10 | V | fast |
| 5021 / 0x139D | `current_l1` | Current L1 | uint16 | 10 | A | fast |
| 5022 / 0x139E | `current_l2` | Current L2 | uint16 | 10 | A | fast |
| 5023 / 0x139F | `current_l3` | Current L3 | uint16 | 10 | A | fast |
| 5030 / 0x13A6 | `power_active_total` | Active power | uint32 | 1 | W | fast |
| 5032 / 0x13A8 | `power_reactive_total` | Reactive power | int32 | 1 | var | fast |
| 5034 / 0x13AA | `power_factor_total` | Power factor | int16 | 1000 | — | fast |
| 5035 / 0x13AB | `frequency` | Grid frequency | uint16 | 10 | Hz | fast |
| 5037 / 0x13AD | `vendor_state` | Work state code | uint16 | 1 | — | normal |
| 5044 / 0x13B4 | `fault_code` | Fault or alarm code | uint16 | 1 | — | normal |
| 5070 / 0x13CE | `insulation_resistance` | Insulation resistance | uint16 | 1 | kΩ | normal |
| 5082 / 0x13DA | `power_grid` | Grid power | int32 | 1 | W | meter |
| 5084 / 0x13DC | `grid_power_l1` | Grid power L1 | int32 | 1 | W | meter |
| 5086 / 0x13DE | `grid_power_l2` | Grid power L2 | int32 | 1 | W | meter |
| 5088 / 0x13E0 | `grid_power_l3` | Grid power L3 | int32 | 1 | W | meter |
| 5090 / 0x13E2 | `power_load` | Load power | int32 | -1 | W | meter |
| 5092 / 0x13E4 | `grid_energy_export_today` | Grid export today | uint32 | 0.01 | Wh | meter_energy |
| 5094 / 0x13E6 | `energy_active_export` | Grid export total | uint32 | 0.01 | Wh | meter_energy |
| 5096 / 0x13E8 | `grid_energy_import_today` | Grid import today | uint32 | 0.01 | Wh | meter_energy |
| 5098 / 0x13EA | `energy_active_import` | Grid import total | uint32 | 0.01 | Wh | meter_energy |
| 5112 / 0x13F8 | `running_time_today` | Running time today | uint16 | 1 | min | normal |
| 5114 / 0x13FA | `voltage_dc_mppt4` | PV4 voltage | uint16 | 10 | V | pv_4_8 |
| 5115 / 0x13FB | `current_dc_mppt4` | PV4 current | uint16 | 10 | A | pv_4_8 |
| 5116 / 0x13FC | `voltage_dc_mppt5` | PV5 voltage | uint16 | 10 | V | pv_4_8 |
| 5117 / 0x13FD | `current_dc_mppt5` | PV5 current | uint16 | 10 | A | pv_4_8 |
| 5118 / 0x13FE | `voltage_dc_mppt6` | PV6 voltage | uint16 | 10 | V | pv_4_8 |
| 5119 / 0x13FF | `current_dc_mppt6` | PV6 current | uint16 | 10 | A | pv_4_8 |
| 5120 / 0x1400 | `voltage_dc_mppt7` | PV7 voltage | uint16 | 10 | V | pv_4_8 |
| 5121 / 0x1401 | `current_dc_mppt7` | PV7 current | uint16 | 10 | A | pv_4_8 |
| 5122 / 0x1402 | `voltage_dc_mppt8` | PV8 voltage | uint16 | 10 | V | pv_4_8 |
| 5123 / 0x1403 | `current_dc_mppt8` | PV8 current | uint16 | 10 | A | pv_4_8 |
| 5127 / 0x1407 | `energy_month` | Energy this month | uint32 | 0.01 | Wh | energy_fine |
| 5129 / 0x1409 | `voltage_dc_mppt9` | PV9 voltage | uint16 | 10 | V | pv_9_12 |
| 5130 / 0x140A | `current_dc_mppt9` | PV9 current | uint16 | 10 | A | pv_9_12 |
| 5131 / 0x140B | `voltage_dc_mppt10` | PV10 voltage | uint16 | 10 | V | pv_9_12 |
| 5132 / 0x140C | `current_dc_mppt10` | PV10 current | uint16 | 10 | A | pv_9_12 |
| 5133 / 0x140D | `voltage_dc_mppt11` | PV11 voltage | uint16 | 10 | V | pv_9_12 |
| 5134 / 0x140E | `current_dc_mppt11` | PV11 current | uint16 | 10 | A | pv_9_12 |
| 5135 / 0x140F | `voltage_dc_mppt12` | PV12 voltage | uint16 | 10 | V | pv_9_12 |
| 5136 / 0x1410 | `current_dc_mppt12` | PV12 current | uint16 | 10 | A | pv_9_12 |
| 5143 / 0x1417 | `energy_lifetime_fine` | Energy total (0.1 kWh) | uint32 | 0.01 | Wh | energy_fine |
| 5146 / 0x141A | `bus_voltage` | DC bus voltage | uint16 | 10 | V | late |
| 5147 / 0x141B | `frequency_fine` | Grid frequency (0.01 Hz) | uint16 | 100 | Hz | late |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `vendor_state` | 12 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state == 21760 or vendor_state == 37120 or vendor_state == 9472) else 0` | — |
| `status_active` | `status/active` | `1 if (vendor_state == 0 or vendor_state == 33024 or vendor_state == 33280 or vendor_state == 37120) else 0` | — |
| `power_dc_mppt1` | `power_dc_mppt1` | `voltage_dc_mppt1 * current_dc_mppt1` | — |
| `power_dc_mppt2` | `power_dc_mppt2` | `voltage_dc_mppt2 * current_dc_mppt2` | — |

## Sungrow SH hybrid inverter

**id** `sungrow_sh_hybrid` · **vendor** Sungrow · **model** SH-RS, SH-RT and SH-T residential hybrids, MG-RL · **version** 0.1.0 · **registers** 75

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC04 (read input registers) · byte order **little-endian, low word first (CDAB / word-swapped)**
- **Source / provenance:** Sungrow 'Communication Protocol of Residential Hybrid Inverter' V1.1.11 (2025-11-17), https://forum.iobroker.net/assets/uploads/files/1771841809177-ti_20251119_communication-protocol-of-residential-hybrid-inverter_v1.1.11_en.pdf ; cross-read against mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant (register map and the register dumps of real inverters published there, https://github.com/mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant) and evcc (https://github.com/evcc-io/evcc). Reference only, no code copied.

> Sungrow SH residential hybrid inverters with battery, read-only (FC04 input registers): SH3.0-6.0RS and SH8.0-10RS (single phase), SH5.0-10RT and its -20, -V112 and -V122 versions, SH5T-SH25T (three phase) and MG5-10RL. Connect to the inverter's own LAN port or its WiNet-S dongle over Modbus TCP, port 502, or to its RS485 terminals at 9600 8N1; the default unit ID is 1. The document counts registers from 1: every row is read at the document number minus 1, and its description gives both. 32-bit values are low word first (word order little). Signs: battery_power and battery_current are + charging (the inverter says + discharging, so both are inverted), power_grid is + import, - export (from the export power, inverted), power_load is negative while consuming (inverted). Models differ in MPPT count (2 to 4), in the backup output and in the newer blocks from 5214 and 5601; those are separate reads, so a model or firmware that refuses them keeps the rest. SG string inverters have their own template (sungrow_sg_string).

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 4989 / 0x137D | `serial` | Serial number | string:10 | 1 | — | static |
| 4999 / 0x1387 | `model_id` | Device type | uint16 | 1 | — | static |
| 5000 / 0x1388 | `rated_power` | Rated power | uint16 | 0.01 | W | static |
| 5001 / 0x1389 | `output_type` | Output type | uint16 | 1 | — | static |
| 5002 / 0x138A | `ac_energy_today` | AC output today | uint16 | 0.01 | Wh | energy |
| 5003 / 0x138B | `energy_active_generated` | AC output total | uint32 | 0.01 | Wh | energy |
| 5007 / 0x138F | `temperature` | Inverter temperature | int16 | 10 | °C | normal |
| 5010 / 0x1392 | `voltage_dc_mppt1` | PV1 voltage | uint16 | 10 | V | fast |
| 5011 / 0x1393 | `current_dc_mppt1` | PV1 current | uint16 | 10 | A | fast |
| 5012 / 0x1394 | `voltage_dc_mppt2` | PV2 voltage | uint16 | 10 | V | fast |
| 5013 / 0x1395 | `current_dc_mppt2` | PV2 current | uint16 | 10 | A | fast |
| 5014 / 0x1396 | `voltage_dc_mppt3` | PV3 voltage | uint16 | 10 | V | fast |
| 5015 / 0x1397 | `current_dc_mppt3` | PV3 current | uint16 | 10 | A | fast |
| 5016 / 0x1398 | `power_pv` | PV power | uint32 | 1 | W | fast |
| 5018 / 0x139A | `voltage_l1_n` | Voltage L1 | uint16 | 10 | V | fast |
| 5019 / 0x139B | `voltage_l2_n` | Voltage L2 | uint16 | 10 | V | fast |
| 5020 / 0x139C | `voltage_l3_n` | Voltage L3 | uint16 | 10 | V | fast |
| 5032 / 0x13A8 | `power_reactive_total` | Reactive power | int32 | 1 | var | fast |
| 5034 / 0x13AA | `power_factor_total` | Power factor | int16 | 1000 | — | fast |
| 5035 / 0x13AB | `frequency` | Grid frequency | uint16 | 10 | Hz | fast |
| 5114 / 0x13FA | `voltage_dc_mppt4` | PV4 voltage | uint16 | 10 | V | pv_4 |
| 5115 / 0x13FB | `current_dc_mppt4` | PV4 current | uint16 | 10 | A | pv_4 |
| 5213 / 0x145D | `battery_power` | Battery power | int32 | -1 | W | battery_power |
| 5600 / 0x15E0 | `meter_power` | Meter power | int32 | 1 | W | meter |
| 5602 / 0x15E2 | `meter_power_l1` | Meter power L1 | int32 | 1 | W | meter |
| 5604 / 0x15E4 | `meter_power_l2` | Meter power L2 | int32 | 1 | W | meter |
| 5606 / 0x15E6 | `meter_power_l3` | Meter power L3 | int32 | 1 | W | meter |
| 5627 / 0x15FB | `bdc_rated_power` | Battery converter rated power | uint16 | 0.01 | W | battery_limits |
| 5630 / 0x15FE | `battery_current` | Battery current | int16 | -10 | A | battery_limits |
| 5634 / 0x1602 | `charge_current_limit` | BMS charge current limit | uint16 | 1 | A | battery_limits |
| 5635 / 0x1603 | `discharge_current_limit` | BMS discharge current limit | uint16 | 1 | A | battery_limits |
| 5638 / 0x1606 | `battery_capacity` | Battery capacity | uint16 | 0.1 | Wh | battery_limits |
| 5719 / 0x1657 | `backup_current_l1` | Backup current L1 | int16 | 10 | A | backup |
| 5720 / 0x1658 | `backup_current_l2` | Backup current L2 | int16 | 10 | A | backup |
| 5721 / 0x1659 | `backup_current_l3` | Backup current L3 | int16 | 10 | A | backup |
| 5722 / 0x165A | `backup_power_l1` | Backup power L1 | int16 | 1 | W | backup |
| 5723 / 0x165B | `backup_power_l2` | Backup power L2 | int16 | 1 | W | backup |
| 5724 / 0x165C | `backup_power_l3` | Backup power L3 | int16 | 1 | W | backup |
| 5725 / 0x165D | `backup_power` | Backup power | int32 | 1 | W | backup |
| 5730 / 0x1662 | `backup_voltage_l1` | Backup voltage L1 | uint16 | 10 | V | backup |
| 5731 / 0x1663 | `backup_voltage_l2` | Backup voltage L2 | uint16 | 10 | V | backup |
| 5732 / 0x1664 | `backup_voltage_l3` | Backup voltage L3 | uint16 | 10 | V | backup |
| 12999 / 0x32C7 | `vendor_state` | Running state code | uint16 | 1 | — | normal |
| 13000 / 0x32C8 | `power_flow` | Power flow | uint16 | 1 | — | normal |
| 13001 / 0x32C9 | `energy_today` | PV energy today | uint16 | 0.01 | Wh | energy |
| 13002 / 0x32CA | `energy_lifetime` | PV energy total | uint32 | 0.01 | Wh | energy |
| 13007 / 0x32CF | `power_load` | Load power | int32 | -1 | W | flow |
| 13009 / 0x32D1 | `power_grid` | Grid power | int32 | -1 | W | flow |
| 13019 / 0x32DB | `pack_voltage` | Battery voltage | uint16 | 10 | V | battery |
| 13022 / 0x32DE | `soc` | Battery state of charge | uint16 | 10 | % | battery |
| 13023 / 0x32DF | `soh` | Battery state of health | uint16 | 10 | % | battery |
| 13024 / 0x32E0 | `battery_temperature` | Battery temperature | int16 | 10 | °C | battery |
| 13025 / 0x32E1 | `battery_energy_discharged_today` | Battery discharged today | uint16 | 0.01 | Wh | energy |
| 13026 / 0x32E2 | `battery_energy_discharged_total` | Battery discharged total | uint32 | 0.01 | Wh | energy |
| 13028 / 0x32E4 | `self_consumption` | Self-consumption today | uint16 | 10 | % | energy |
| 13030 / 0x32E6 | `current_l1` | Current L1 | int16 | 10 | A | ac |
| 13031 / 0x32E7 | `current_l2` | Current L2 | int16 | 10 | A | ac |
| 13032 / 0x32E8 | `current_l3` | Current L3 | int16 | 10 | A | ac |
| 13033 / 0x32E9 | `power_active_total` | Active power | int32 | 1 | W | ac |
| 13035 / 0x32EB | `grid_energy_import_today` | Grid import today | uint16 | 0.01 | Wh | energy |
| 13036 / 0x32EC | `energy_active_import` | Grid import total | uint32 | 0.01 | Wh | energy |
| 13039 / 0x32EF | `battery_energy_charged_today` | Battery charged today | uint16 | 0.01 | Wh | energy |
| 13040 / 0x32F0 | `battery_energy_charged_total` | Battery charged total | uint32 | 0.01 | Wh | energy |
| 13044 / 0x32F4 | `grid_energy_export_today` | Grid export today | uint16 | 0.01 | Wh | energy |
| 13045 / 0x32F5 | `energy_active_export` | Grid export total | uint32 | 0.01 | Wh | energy |
| 13049 / 0x32F9 | `inverter_alarm` | Inverter alarm | uint32 | 1 | — | alarms |
| 13051 / 0x32FB | `grid_side_fault` | Grid-side fault | uint32 | 1 | — | alarms |
| 13053 / 0x32FD | `system_fault_1` | System fault 1 | uint32 | 1 | — | alarms |
| 13055 / 0x32FF | `system_fault_2` | System fault 2 | uint32 | 1 | — | alarms |
| 13057 / 0x3301 | `dc_side_fault` | DC-side fault | uint32 | 1 | — | alarms |
| 13059 / 0x3303 | `permanent_fault` | Permanent fault | uint32 | 1 | — | alarms |
| 13061 / 0x3305 | `bdc_fault` | Battery converter fault | uint32 | 1 | — | alarms |
| 13063 / 0x3307 | `bdc_permanent_fault` | Battery converter permanent fault | uint32 | 1 | — | alarms |
| 13065 / 0x3309 | `battery_fault` | Battery fault | uint32 | 1 | — | alarms |
| 13067 / 0x330B | `battery_alarm` | Battery alarm | uint32 | 1 | — | alarms |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `vendor_state` | 35 states |
| `status_alarm` | `status/alarm` | `1 if (vendor_state == 21760 or vendor_state == 256 or vendor_state == 37120 or vendor_state == 9472 or vendor_state == 512) else 0` | — |
| `status_active` | `status/active` | `1 if (vendor_state == 0 or vendor_state == 64 or vendor_state == 20 or vendor_state == 1024 or vendor_state == 2048 or vendor_state == 4096 or vendor_state == 16384 or vendor_state == 16385 or vendor_state == 33024 or vendor_state == 128 or vendor_state == 33280 or vendor_state == 37120) else 0` | — |
| `power_dc_mppt1` | `power_dc_mppt1` | `voltage_dc_mppt1 * current_dc_mppt1` | — |
| `power_dc_mppt2` | `power_dc_mppt2` | `voltage_dc_mppt2 * current_dc_mppt2` | — |

## SunSpec inverter (generic, int + scale factor)

**id** `sunspec_inverter_generic` · **vendor** SunSpec · **model** Any inverter with SunSpec model 101, 102 or 103 at 40000 · **version** 0.1.0 · **registers** 47

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** SunSpec Alliance information models 1, 101 and 103 (https://github.com/sunspec/models, json/model_1.json, model_101.json, model_103.json); cross-read against the SolarEdge 'SunSpec Logging in SolarEdge Inverters' technical note v3.2, the volkszaehler/mbmd SunSpec reader (https://github.com/volkszaehler/mbmd) and the fronius_sunspec_inverter template of this project. Not yet tried on a device.

> Any PV inverter that serves the SunSpec map with integer values and scale factors: the common model at 40002 and inverter model 101 (single phase), 102 (split phase) or 103 (three phase) at 40069, read-only. Values: identity, AC currents, voltages, active, apparent and reactive power, power factor, frequency, lifetime energy, DC current, voltage and power, temperatures, operating state and events. Addressing: SunSpec offsets are counted from the base 40000 and used as they are as the protocol address; a manual that counts from 1 shows every number one higher (40072 for the total current read here at 40071). Function code 3, big-endian. The template needs the base address 40000 and a common model of length 65: on an inverter whose common model is 66 long (for example Kostal Plenticore) every address after it moves by one and this template does not fit. The float models 111-113 do not fit either: set the inverter to 'int + SF' if it lets you choose. Connection: Modbus TCP, usually port 502, or RTU; the unit ID depends on the maker (often 1; SMA uses 126 for its SunSpec map). Points an inverter does not implement answer the SunSpec 'not implemented' value and stay empty. For Fronius and SolarEdge use their own templates.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 40004 / 0x9C44 | `manufacturer` | Manufacturer | string:16 | 1 | — | static |
| 40020 / 0x9C54 | `model` | Model | string:16 | 1 | — | static |
| 40044 / 0x9C6C | `firmware_rev` | Firmware version | string:8 | 1 | — | static |
| 40052 / 0x9C74 | `serial` | Serial number | string:16 | 1 | — | static |
| 40069 / 0x9C85 | `model_id` | SunSpec model ID | uint16 | 1 | — | static |
| 40071 / 0x9C87 | `current_total` | Total current | uint16 | 1 | A | fast |
| 40072 / 0x9C88 | `current_l1` | L1 current | uint16 | 1 | A | fast |
| 40073 / 0x9C89 | `current_l2` | L2 current | uint16 | 1 | A | fast |
| 40074 / 0x9C8A | `current_l3` | L3 current | uint16 | 1 | A | fast |
| 40075 / 0x9C8B | `a_sf` | AC current scale factor | int16 | 1 | — | fast |
| 40076 / 0x9C8C | `voltage_l1_l2` | L1-L2 voltage | uint16 | 1 | V | fast |
| 40077 / 0x9C8D | `voltage_l2_l3` | L2-L3 voltage | uint16 | 1 | V | fast |
| 40078 / 0x9C8E | `voltage_l3_l1` | L3-L1 voltage | uint16 | 1 | V | fast |
| 40079 / 0x9C8F | `voltage_l1_n` | L1-N voltage | uint16 | 1 | V | fast |
| 40080 / 0x9C90 | `voltage_l2_n` | L2-N voltage | uint16 | 1 | V | fast |
| 40081 / 0x9C91 | `voltage_l3_n` | L3-N voltage | uint16 | 1 | V | fast |
| 40082 / 0x9C92 | `v_sf` | AC voltage scale factor | int16 | 1 | — | fast |
| 40083 / 0x9C93 | `power_active_total` | Active power | int16 | 1 | W | fast |
| 40084 / 0x9C94 | `w_sf` | Active power scale factor | int16 | 1 | — | fast |
| 40085 / 0x9C95 | `frequency` | Grid frequency | uint16 | 1 | Hz | fast |
| 40086 / 0x9C96 | `hz_sf` | Frequency scale factor | int16 | 1 | — | fast |
| 40087 / 0x9C97 | `power_apparent_total` | Apparent power | int16 | 1 | VA | fast |
| 40088 / 0x9C98 | `va_sf` | Apparent power scale factor | int16 | 1 | — | fast |
| 40089 / 0x9C99 | `power_reactive_total` | Reactive power | int16 | 1 | var | fast |
| 40090 / 0x9C9A | `var_sf` | Reactive power scale factor | int16 | 1 | — | fast |
| 40091 / 0x9C9B | `power_factor_total` | Power factor | int16 | 100 | — | fast |
| 40092 / 0x9C9C | `pf_sf` | Power factor scale factor | int16 | 1 | — | fast |
| 40093 / 0x9C9D | `energy_active_generated` | Lifetime energy | uint32 | 1 | Wh | fast |
| 40095 / 0x9C9F | `wh_sf` | Energy scale factor | int16 | 1 | — | fast |
| 40096 / 0x9CA0 | `current_dc` | DC current | uint16 | 1 | A | fast |
| 40097 / 0x9CA1 | `dca_sf` | DC current scale factor | int16 | 1 | — | fast |
| 40098 / 0x9CA2 | `voltage_dc` | DC voltage | uint16 | 1 | V | fast |
| 40099 / 0x9CA3 | `dcv_sf` | DC voltage scale factor | int16 | 1 | — | fast |
| 40100 / 0x9CA4 | `power_dc` | DC power | int16 | 1 | W | fast |
| 40101 / 0x9CA5 | `dcw_sf` | DC power scale factor | int16 | 1 | — | fast |
| 40102 / 0x9CA6 | `temperature_cabinet` | Cabinet temperature | int16 | 1 | °C | fast |
| 40103 / 0x9CA7 | `temperature_heatsink` | Heatsink temperature | int16 | 1 | °C | fast |
| 40104 / 0x9CA8 | `temperature_transformer` | Transformer temperature | int16 | 1 | °C | fast |
| 40105 / 0x9CA9 | `temperature_other` | Other temperature | int16 | 1 | °C | fast |
| 40106 / 0x9CAA | `tmp_sf` | Temperature scale factor | int16 | 1 | — | fast |
| 40107 / 0x9CAB | `operating_state` | Operating state | uint16 | 1 | — | fast |
| 40108 / 0x9CAC | `vendor_state` | Vendor state | uint16 | 1 | — | fast |
| 40109 / 0x9CAD | `event_flags_1` | Events 1 | uint32 | 1 | — | fast |
| 40113 / 0x9CB1 | `vendor_event_flags_1` | Vendor events 1 | uint32 | 1 | — | fast |
| 40115 / 0x9CB3 | `vendor_event_flags_2` | Vendor events 2 | uint32 | 1 | — | fast |
| 40117 / 0x9CB5 | `vendor_event_flags_3` | Vendor events 3 | uint32 | 1 | — | fast |
| 40119 / 0x9CB7 | `vendor_event_flags_4` | Vendor events 4 | uint32 | 1 | — | fast |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `status_text` | `status/text` | `operating_state` | 8 states |
| `status_alarm` | `status/alarm` | `1 if operating_state == 7 else 0` | — |
| `status_active` | `status/active` | `1 if (operating_state == 4 or operating_state == 5) else 0` | — |

## Tasmota device (relays, energy, Wi-Fi)

**id** `tasmota_generic` · **vendor** Tasmota · **model** any Tasmota device · **version** 1.0.0 · **registers** 12

- **Transport:** MQTT — values by `json_path` from the subscribed payload
- **Source / provenance:** https://tasmota.github.io/docs/MQTT/

> A device running Tasmota, read from its own MQTT topics: its relays (stat/<topic>/POWER, POWER1–4), its energy monitor if it has one (tele/<topic>/SENSOR ENERGY), Wi-Fi signal and uptime (tele/<topic>/STATE), and whether it is online (tele/<topic>/LWT). Found and adopted from Devices → Found on MQTT: the device's topics come from its discovery announcement as {stat} and {tele}. Rows the device does not have stay empty: remove them, or add its sensors (tele/<topic>/SENSOR, a JSON path per value). A relay's state arrives when it changes; set PowerRetain 1 on the device to have it at once after a restart.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `power` | Relay | uint16 | 1 | — | push |
| 2 / 0x0002 | `power1` | Relay 1 | uint16 | 1 | — | push |
| 3 / 0x0003 | `power2` | Relay 2 | uint16 | 1 | — | push |
| 4 / 0x0004 | `power3` | Relay 3 | uint16 | 1 | — | push |
| 5 / 0x0005 | `power4` | Relay 4 | uint16 | 1 | — | push |
| 10 / 0x000A | `power_active_total` | Power | float | 1 | W | push |
| 11 / 0x000B | `voltage` | Voltage | float | 1 | V | push |
| 12 / 0x000C | `current` | Current | float | 1 | A | push |
| 13 / 0x000D | `energy_active_total` | Energy | float | 0.001 | Wh | push |
| 14 / 0x000E | `energy_today` | Energy today | float | 0.001 | Wh | push |
| 20 / 0x0014 | `wifi_signal` | Wi-Fi signal | float | 1 | dBm | push |
| 21 / 0x0015 | `uptime` | Uptime | float | 1 | s | push |

## Victron EV Charging Station

**id** `victron_evcs` · **vendor** Victron Energy · **model** EV Charging Station and EV Charging Station NS (AC22, AC22E, AC22NS, 32A V2, 32A NS V2) · **version** 0.1.0 · **registers** 17

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Victron EVCS Modbus TCP register list v3.9 (https://www.victronenergy.com/upload/documents/EVCS-Modbus-TCP-register-list-v3.9.xlsx); cross-read with the maker's own GX driver, ev_charger.py (https://github.com/victronenergy/dbus-modbus-client/blob/master/ev_charger.py), and evcc charger/victron.go (https://github.com/evcc-io/evcc/blob/master/charger/victron.go)

> Victron EV Charging Station over Modbus TCP: port 502, unit id 1, function 3, the register numbers of the maker's list used as they are. This is the charger itself, at its own address; a charger seen through a GX device has other registers.

Switch Modbus TCP on in the charger's web interface and, if a list of allowed addresses is there, add the gateway to it. Firmware before 1.21 answers only for registers 5000 to 5049. The serial number and the name are left out: the charger stores their letters in swapped byte order.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 5000 / 0x1388 | `product_id` | Product | uint16 | 1 | — | identity |
| 5009 / 0x1391 | `charge_mode` | Mode | uint16 | 1 | — | fast |
| 5010 / 0x1392 | `charging_enabled` | Start / stop | uint16 | 1 | — | fast |
| 5011 / 0x1393 | `power_active_l1` | Power L1 | uint16 | 1 | W | fast |
| 5012 / 0x1394 | `power_active_l2` | Power L2 | uint16 | 1 | W | fast |
| 5013 / 0x1395 | `power_active_l3` | Power L3 | uint16 | 1 | W | fast |
| 5014 / 0x1396 | `ev_power` | Charging power | uint16 | 1 | W | fast |
| 5015 / 0x1397 | `ev_status` | Charging state | uint16 | 1 | — | fast |
| 5016 / 0x1398 | `ev_current_limit` | Charging current set | uint16 | 1 | A | fast |
| 5017 / 0x1399 | `current_max` | Highest charging current | uint16 | 1 | A | fast |
| 5018 / 0x139A | `current_actual` | Charging current | uint16 | 10 | A | fast |
| 5019 / 0x139B | `session_time` | Time of this session | uint32 | 1 | s | fast |
| 5021 / 0x139D | `ev_energy_session` | Energy of this session | uint16 | 0.1 | Wh | fast |
| 5023 / 0x139F | `ev_energy_total` | Total energy charged | uint32 | 0.1 | Wh | energy |
| 5026 / 0x13A2 | `position` | Place in the installation | uint16 | 1 | — | identity |
| 5049 / 0x13B9 | `autostart` | Start by itself | uint16 | 1 | — | identity |
| 5062 / 0x13C6 | `current_min` | Lowest charging current | uint16 | 1 | A | identity |

## Victron GX (Venus OS) over MQTT

**id** `victron_gx_mqtt` · **vendor** Victron Energy · **model** GX device (Cerbo, Ekrano, Venus GX) · **version** 1.1 · **registers** 38

- **Transport:** MQTT — values by `json_path` from the subscribed payload
- **Source / provenance:** https://github.com/victronenergy/dbus-flashmq

> A Victron system through its GX device's MQTT (Venus OS): battery, ESS state, grid, consumption, PV, the inverter/charger, and the ESS settings — with commands for them (grid setpoint, charge current and power, inverter power, feed-in, minimum SOC). Set the topic variables `portal` (the VRM portal id) and `vebus` (the inverter/charger instance). The GX needs 'MQTT on LAN' on. Commands are off until enabled on the device; the settings live in the GX's flash, so each is written at most once a minute. Batteries and temperature sensors the GX sees are added as components of this device (any number, by instance), read through the same connection.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `soc` | State of charge | float | 1 | % | normal |
| 2 / 0x0002 | `battery_power` | Battery power (+ charging) | float | 1 | W | normal |
| 3 / 0x0003 | `battery_voltage` | Battery voltage | float | 1 | V | normal |
| 4 / 0x0004 | `battery_current` | Battery current (+ charging) | float | 1 | A | normal |
| 5 / 0x0005 | `battery_temperature` | Battery temperature | float | 1 | °C | normal |
| 6 / 0x0006 | `battery_status` | Battery state | float | 1 | — | normal |
| 10 / 0x000A | `ess_state` | ESS state | float | 1 | — | normal |
| 11 / 0x000B | `active_soc_limit` | Active SOC limit (ESS) | float | 1 | % | normal |
| 12 / 0x000C | `dvcc` | DVCC | float | 1 | — | normal |
| 13 / 0x000D | `ac_input_source` | AC input source | float | 1 | — | normal |
| 21 / 0x0015 | `grid_power_l1` | Grid L1 power (+ import) | float | 1 | W | normal |
| 22 / 0x0016 | `grid_power_l2` | Grid L2 power (+ import) | float | 1 | W | normal |
| 23 / 0x0017 | `grid_power_l3` | Grid L3 power (+ import) | float | 1 | W | normal |
| 31 / 0x001F | `consumption_power_l1` | Consumption L1 | float | 1 | W | normal |
| 32 / 0x0020 | `consumption_power_l2` | Consumption L2 | float | 1 | W | normal |
| 33 / 0x0021 | `consumption_power_l3` | Consumption L3 | float | 1 | W | normal |
| 41 / 0x0029 | `pv_on_grid_power_l1` | PV on the grid side L1 | float | 1 | W | normal |
| 42 / 0x002A | `pv_on_grid_power_l2` | PV on the grid side L2 | float | 1 | W | normal |
| 43 / 0x002B | `pv_on_grid_power_l3` | PV on the grid side L3 | float | 1 | W | normal |
| 50 / 0x0032 | `vebus_dc_power` | Inverter/charger DC power (+ charging) | float | 1 | W | normal |
| 51 / 0x0033 | `dc_pv_power` | DC PV (solar chargers) | float | 1 | W | normal |
| 100 / 0x0064 | `ess_setpoint` | Grid setpoint (+ import, − export) | float | 1 | W | normal |
| 101 / 0x0065 | `max_charge_current` | Max charge current (DVCC, −1 = no limit) | float | 1 | A | normal |
| 102 / 0x0066 | `max_charge_power` | Max charge power (−1 = no limit) | float | 1 | W | normal |
| 103 / 0x0067 | `max_discharge_power` | Max inverter power (−1 = no limit) | float | 1 | W | normal |
| 104 / 0x0068 | `max_feed_in_power` | Max feed-in (−1 = no limit) | float | 1 | W | normal |
| 105 / 0x0069 | `min_soc_limit` | Minimum SOC (unless grid fails) | float | 1 | % | normal |
| 106 / 0x006A | `ess_mode` | ESS mode (Hub4Mode) | float | 1 | — | normal |
| 107 / 0x006B | `battery_life_state` | BatteryLife state | float | 1 | — | normal |
| 200 / 0x00C8 | `inverter_ac_in_power` | Inverter/charger AC-in (+ into it) | float | 1 | W | normal |
| 201 / 0x00C9 | `inverter_ac_in_power_l1` | Inverter/charger AC-in L1 | float | 1 | W | normal |
| 202 / 0x00CA | `inverter_ac_in_power_l2` | Inverter/charger AC-in L2 | float | 1 | W | normal |
| 203 / 0x00CB | `inverter_ac_in_power_l3` | Inverter/charger AC-in L3 | float | 1 | W | normal |
| 211 / 0x00D3 | `inverter_ac_out_power_l1` | Inverter/charger AC-out L1 | float | 1 | W | normal |
| 212 / 0x00D4 | `inverter_ac_out_power_l2` | Inverter/charger AC-out L2 | float | 1 | W | normal |
| 213 / 0x00D5 | `inverter_ac_out_power_l3` | Inverter/charger AC-out L3 | float | 1 | W | normal |
| 220 / 0x00DC | `grid_connected` | Grid connected (0 = island) | float | 1 | — | normal |
| 221 / 0x00DD | `bms_connection_lost` | BMS connection lost | float | 1 | — | normal |

**Derived measurements** — computed from the registers above and seeded into every device made from this template, so each unit publishes them identically.

| Name | MQTT topic | Formula | Decoded |
|---|---|---|---|
| `power_grid` | `power_grid` | `grid_power_l1 + first(grid_power_l2, 0) + first(grid_power_l3, 0)` | — |
| `grid_export` | `grid_export` | `max(0, 0 - (grid_power_l1 + first(grid_power_l2, 0) + first(grid_power_l3, 0)))` | — |
| `consumption_power` | `consumption_power` | `consumption_power_l1 + first(consumption_power_l2, 0) + first(consumption_power_l3, 0)` | — |
| `pv_on_grid_power` | `pv_on_grid_power` | `pv_on_grid_power_l1 + first(pv_on_grid_power_l2, 0) + first(pv_on_grid_power_l3, 0)` | — |
| `battery_charging` | `battery_charging` | `1 if battery_power > 0 else 0` | 2 states |

### Component `battery` — Battery

Added to a device of this template any number of times, by instance (`{instance}` in its topics), and read through that device's connection. Its own template id is `victron_gx_mqtt:battery`.

> A battery service of the GX: a battery monitor (SmartShunt, BMV) or a BMS on the GX's CAN (Seplos, Pylontech, BYD…). Fields a model does not have never arrive: a monitor has no cell data, a BMS no discharge history.

- **Battery instance:** The service's instance on the GX (Settings → Services, or the VRM device list), e.g. 288 or 512. "Find on the device" lists them.
- **Found on the device** through `N/{portal}/battery/+/ProductName`.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `soc` | State of charge | float | 1 | % | normal |
| 2 / 0x0002 | `soh` | State of health | float | 1 | % | normal |
| 3 / 0x0003 | `pack_voltage` | Voltage | float | 1 | V | normal |
| 4 / 0x0004 | `battery_current` | Current (+ charging) | float | 1 | A | normal |
| 5 / 0x0005 | `battery_power` | Power (+ charging) | float | 1 | W | normal |
| 6 / 0x0006 | `battery_temperature` | Battery temperature | float | 1 | °C | normal |
| 7 / 0x0007 | `total_capacity` | Capacity | float | 1 | Ah | normal |
| 8 / 0x0008 | `installed_capacity` | Installed capacity | float | 1 | Ah | normal |
| 9 / 0x0009 | `consumed_ah` | Consumed since full | float | 1 | Ah | normal |
| 10 / 0x000A | `time_to_go` | Time to go | float | 1 | s | normal |
| 11 / 0x000B | `connected` | Connected | float | 1 | — | normal |
| 40 / 0x0028 | `charge_current_limit` | Max charge current (BMS) | float | 1 | A | normal |
| 41 / 0x0029 | `discharge_current_limit` | Max discharge current (BMS) | float | 1 | A | normal |
| 42 / 0x002A | `charge_voltage_limit` | Max charge voltage (BMS) | float | 1 | V | normal |
| 43 / 0x002B | `discharge_voltage_limit` | Low-voltage cut-off (BMS) | float | 1 | V | normal |
| 44 / 0x002C | `min_cell_voltage` | Lowest cell voltage | float | 1 | V | normal |
| 45 / 0x002D | `max_cell_voltage` | Highest cell voltage | float | 1 | V | normal |
| 46 / 0x002E | `min_cell_temp` | Lowest cell temperature | float | 1 | °C | normal |
| 47 / 0x002F | `max_cell_temp` | Highest cell temperature | float | 1 | °C | normal |
| 52 / 0x0034 | `modules_online` | Modules online | float | 1 | — | normal |
| 53 / 0x0035 | `modules_offline` | Modules offline | float | 1 | — | normal |
| 54 / 0x0036 | `modules_blocking_charge` | Modules blocking charge | float | 1 | — | normal |
| 55 / 0x0037 | `modules_blocking_discharge` | Modules blocking discharge | float | 1 | — | normal |
| 70 / 0x0046 | `cycles` | Charge cycles | float | 1 | — | normal |
| 71 / 0x0047 | `full_discharges` | Full discharges | float | 1 | — | normal |
| 72 / 0x0048 | `charged_energy` | Energy charged (lifetime) | float | 1 | kWh | normal |
| 73 / 0x0049 | `discharged_energy` | Energy discharged (lifetime) | float | 1 | kWh | normal |
| 74 / 0x004A | `deepest_discharge` | Deepest discharge | float | 1 | Ah | normal |
| 75 / 0x004B | `last_discharge` | Last discharge | float | 1 | Ah | normal |
| 76 / 0x004C | `average_discharge` | Average discharge | float | 1 | Ah | normal |
| 77 / 0x004D | `total_ah_drawn` | Total drawn | float | 1 | Ah | normal |
| 78 / 0x004E | `time_since_full` | Since the last full charge | float | 1 | s | normal |
| 79 / 0x004F | `min_voltage_seen` | Lowest voltage seen | float | 1 | V | normal |
| 80 / 0x0050 | `max_voltage_seen` | Highest voltage seen | float | 1 | V | normal |
| 100 / 0x0064 | `alarm` | Alarm | float | 1 | — | normal |
| 101 / 0x0065 | `alarm_low_soc` | Low state of charge | float | 1 | — | normal |
| 102 / 0x0066 | `alarm_low_voltage` | Low voltage | float | 1 | — | normal |
| 103 / 0x0067 | `alarm_high_voltage` | High voltage | float | 1 | — | normal |
| 104 / 0x0068 | `alarm_low_temperature` | Low temperature | float | 1 | — | normal |
| 105 / 0x0069 | `alarm_high_temperature` | High temperature | float | 1 | — | normal |
| 106 / 0x006A | `alarm_mid_voltage` | Midpoint deviation | float | 1 | — | normal |
| 107 / 0x006B | `alarm_cell_imbalance` | Cell imbalance | float | 1 | — | normal |
| 108 / 0x006C | `alarm_high_cell_voltage` | High cell voltage | float | 1 | — | normal |
| 109 / 0x006D | `alarm_high_charge_current` | High charge current | float | 1 | — | normal |
| 110 / 0x006E | `alarm_high_discharge_current` | High discharge current | float | 1 | — | normal |
| 111 / 0x006F | `alarm_high_charge_temperature` | High charge temperature | float | 1 | — | normal |
| 112 / 0x0070 | `alarm_low_charge_temperature` | Low charge temperature | float | 1 | — | normal |
| 113 / 0x0071 | `alarm_internal_failure` | Internal failure | float | 1 | — | normal |
| 114 / 0x0072 | `alarm_charge_blocked` | Charge blocked | float | 1 | — | normal |
| 115 / 0x0073 | `alarm_discharge_blocked` | Discharge blocked | float | 1 | — | normal |
| 300 / 0x012C | `product_name` | Product | string:16 | 1 | — | normal |
| 320 / 0x0140 | `custom_name` | Name on the GX | string:16 | 1 | — | normal |
| 340 / 0x0154 | `min_voltage_cell` | Where the lowest cell is | string:16 | 1 | — | normal |
| 360 / 0x0168 | `max_voltage_cell` | Where the highest cell is | string:16 | 1 | — | normal |
| 380 / 0x017C | `min_temp_cell` | Where the coldest cell is | string:16 | 1 | — | normal |
| 400 / 0x0190 | `max_temp_cell` | Where the warmest cell is | string:16 | 1 | — | normal |

| Derived | MQTT topic | Formula |
|---|---|---|
| `cell_delta` | `cell_delta` | `(max_cell_voltage - min_cell_voltage) * 1000` |
| `energy_remaining` | `energy_remaining` | `total_capacity * soc / 100 * pack_voltage` |
| `time_to_go_h` | `time_to_go_h` | `time_to_go / 3600` |
| `battery_status` | `battery_status` | `1 if battery_power > 20 else 2 if battery_power < -20 else 0` |

### Component `temperature` — Temperature sensor

Added to a device of this template any number of times, by instance (`{instance}` in its topics), and read through that device's connection. Its own template id is `victron_gx_mqtt:temperature`.

> A temperature service of the GX: a Bluetooth sensor it hears (RuuviTag, Mopeka…) or a wired temperature input. Humidity and pressure arrive only from sensors that measure them. BLE sensors report every few seconds to a minute.

- **Sensor instance:** The sensor's instance on the GX, e.g. 22. "Find on the device" lists them.
- **Found on the device** through `N/{portal}/temperature/+/ProductName`.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `ambient_temp` | Temperature | float | 1 | °C | normal |
| 2 / 0x0002 | `humidity` | Humidity | float | 1 | % | normal |
| 3 / 0x0003 | `air_pressure` | Air pressure | float | 1 | hPa | normal |
| 4 / 0x0004 | `sensor_battery_voltage` | Sensor battery | float | 1 | V | normal |
| 5 / 0x0005 | `alarm_low_battery` | Sensor battery low | float | 1 | — | normal |
| 6 / 0x0006 | `connected` | Connected | float | 1 | — | normal |
| 7 / 0x0007 | `sensor_status` | Sensor status | float | 1 | — | normal |
| 8 / 0x0008 | `temperature_type` | Kind of place | float | 1 | — | normal |
| 300 / 0x012C | `product_name` | Product | string:16 | 1 | — | normal |
| 320 / 0x0140 | `custom_name` | Name on the GX | string:16 | 1 | — | normal |

## Waveshare Modbus relay, 8 channels

**id** `waveshare_relay_8ch` · **vendor** Waveshare · **model** Modbus RTU Relay 8-ch / Modbus POE ETH Relay · **version** 0.1.0 · **registers** 10

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC01 (read coils), FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Waveshare wiki, Modbus RTU Relay, protocol V2/V3, and Modbus POE ETH Relay (read 2026-12-25). Not checked on a board.

> Eight relays over Modbus: state (FC01), a command per relay with check after write, and all off. No command is enabled until you enable it on the device.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `relay_1` | Relay 1 | uint16 | 1 | — | fast |
| 1 / 0x0001 | `relay_2` | Relay 2 | uint16 | 1 | — | fast |
| 2 / 0x0002 | `relay_3` | Relay 3 | uint16 | 1 | — | fast |
| 3 / 0x0003 | `relay_4` | Relay 4 | uint16 | 1 | — | fast |
| 4 / 0x0004 | `relay_5` | Relay 5 | uint16 | 1 | — | fast |
| 5 / 0x0005 | `relay_6` | Relay 6 | uint16 | 1 | — | fast |
| 6 / 0x0006 | `relay_7` | Relay 7 | uint16 | 1 | — | fast |
| 7 / 0x0007 | `relay_8` | Relay 8 | uint16 | 1 | — | fast |
| 255 / 0x00FF | `all_relays` | All relays (write only) | uint16 | 1 | — | settings |
| 32768 / 0x8000 | `firmware_version` | Firmware version | uint16 | 100 | — | settings |

## Waveshare Modbus relay, 8 channels + 8 inputs

**id** `waveshare_relay_8ch_di` · **vendor** Waveshare · **model** Modbus RTU Relay (D), 8-ch · **version** 0.1.0 · **registers** 26

- **Preview, untested:** made from published register maps, not yet tried on a device
- **Transport:** FC01 (read coils), FC02 (read discrete inputs), FC03 (read holding registers) · byte order **big-endian, high word first (ABCD)**
- **Source / provenance:** Waveshare wiki, Modbus RTU Relay (D), protocol V2 (read 2026-12-25). Not checked on a board.

> Eight relays over Modbus: state (FC01), a command per relay with check after write, and all off; eight digital inputs (FC02) and how each relay is tied to its input. No command is enabled until you enable it on the device.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 0 / 0x0000 | `relay_1` | Relay 1 | uint16 | 1 | — | fast |
| 1 / 0x0001 | `relay_2` | Relay 2 | uint16 | 1 | — | fast |
| 2 / 0x0002 | `relay_3` | Relay 3 | uint16 | 1 | — | fast |
| 3 / 0x0003 | `relay_4` | Relay 4 | uint16 | 1 | — | fast |
| 4 / 0x0004 | `relay_5` | Relay 5 | uint16 | 1 | — | fast |
| 5 / 0x0005 | `relay_6` | Relay 6 | uint16 | 1 | — | fast |
| 6 / 0x0006 | `relay_7` | Relay 7 | uint16 | 1 | — | fast |
| 7 / 0x0007 | `relay_8` | Relay 8 | uint16 | 1 | — | fast |
| 255 / 0x00FF | `all_relays` | All relays (write only) | uint16 | 1 | — | settings |
| 0 / 0x0000 | `input_1` | Input 1 | uint16 | 1 | — | fast |
| 1 / 0x0001 | `input_2` | Input 2 | uint16 | 1 | — | fast |
| 2 / 0x0002 | `input_3` | Input 3 | uint16 | 1 | — | fast |
| 3 / 0x0003 | `input_4` | Input 4 | uint16 | 1 | — | fast |
| 4 / 0x0004 | `input_5` | Input 5 | uint16 | 1 | — | fast |
| 5 / 0x0005 | `input_6` | Input 6 | uint16 | 1 | — | fast |
| 6 / 0x0006 | `input_7` | Input 7 | uint16 | 1 | — | fast |
| 7 / 0x0007 | `input_8` | Input 8 | uint16 | 1 | — | fast |
| 4096 / 0x1000 | `relay_1_mode` | Relay 1 control mode | uint16 | 1 | — | settings |
| 4097 / 0x1001 | `relay_2_mode` | Relay 2 control mode | uint16 | 1 | — | settings |
| 4098 / 0x1002 | `relay_3_mode` | Relay 3 control mode | uint16 | 1 | — | settings |
| 4099 / 0x1003 | `relay_4_mode` | Relay 4 control mode | uint16 | 1 | — | settings |
| 4100 / 0x1004 | `relay_5_mode` | Relay 5 control mode | uint16 | 1 | — | settings |
| 4101 / 0x1005 | `relay_6_mode` | Relay 6 control mode | uint16 | 1 | — | settings |
| 4102 / 0x1006 | `relay_7_mode` | Relay 7 control mode | uint16 | 1 | — | settings |
| 4103 / 0x1007 | `relay_8_mode` | Relay 8 control mode | uint16 | 1 | — | settings |
| 32768 / 0x8000 | `firmware_version` | Firmware version | uint16 | 100 | — | settings |

## Zigbee sensor (zigbee2mqtt)

**id** `zigbee2mqtt_sensor` · **vendor** Zigbee2MQTT · **model** climate / battery sensor · **version** 1.0.0 · **registers** 6

- **Transport:** MQTT — values by `json_path` from the subscribed payload
- **Source / provenance:** https://www.zigbee2mqtt.io/guide/usage/exposes.html

> A Zigbee sensor bridged by zigbee2mqtt (Sonoff SNZB, Aqara, Tuya, Xiaomi…). Set the device connection topic to zigbee2mqtt/<friendly_name> — z2m publishes one JSON payload there and every row below reads a field from it (standard z2m exposes; field names per zigbee2mqtt.io). Rows are editable: remove what your sensor lacks, add plug fields (power/current/energy/state) or occupancy/contact for other device classes.

| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |
|---|---|---|---|---|---|---|
| 1 / 0x0001 | `temperature` | Temperature | float | 1 | °C | normal |
| 2 / 0x0002 | `humidity` | Humidity | float | 1 | % | normal |
| 3 / 0x0003 | `pressure` | Pressure | float | 1 | hPa | normal |
| 4 / 0x0004 | `battery` | Battery | float | 1 | % | normal |
| 5 / 0x0005 | `voltage` | Battery voltage | float | 1 | mV | normal |
| 6 / 0x0006 | `linkquality` | Link quality | float | 1 | lqi | normal |
