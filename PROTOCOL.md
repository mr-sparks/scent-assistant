# BLE Protocol Documentation - Scent Diffusers

## Devices

### 1. ShinePick QT-I300 (BT-ivy034A31)
- **Amazon ASIN**: B0DR8V4T97
- **Capacity**: 240ml
- **Connectivity**: BLE only
- **App**: Aroma Buddy
- **BLE Name**: `BT-ivy034A31`
- **BLE Address (macOS)**: `119028BD-BDDD-67CA-E4C7-B97174D095E3`
- **Serial**: YKF342-202B
- **Firmware**: WB33-1.1.2.2
- **Protocol**: Tuya BLE

### 2. Aroma-Link Diffuser (Scent K.A5.WIFI)
- **Amazon ASIN**: B0CCVG2BLY
- **Capacity**: 300ml
- **Connectivity**: WiFi + BLE (we use BLE only)
- **App**: Aroma-Link
- **BLE Name**: `Scent K.A5.WIFI`
- **BLE Address (macOS)**: `A1E65CAE-4DD7-BD60-3599-6093ACFA7F24`
- **Model**: A6/Pro300_2
- **Firmware**: V1.0.20250114
- **Serial**: 20412519605109099
- **Protocol**: Custom (Aroma-Link proprietary)

---

## GATT Structure (both devices)

Both devices use the same GATT service:

| Service | UUID |
|---------|------|
| Vendor Specific | `0000FFF0-0000-1000-8000-00805f9b34fb` |

### ShinePick Characteristics
| Char | UUID | Handle | Properties | Purpose |
|------|------|--------|------------|---------|
| FFF2 | `0000FFF2-...` | 0x0012 | read, write, write-no-resp | **Send commands** |
| FFF1 | `0000FFF1-...` | 0x0014 | notify | **Receive responses** |

Additional services: Battery (0x180F), Device Information (0x180A)

### Aroma-Link Characteristics
| Char | UUID | Handle | Properties | Purpose |
|------|------|--------|------------|---------|
| FFF2 | `0000FFF2-...` | 0x0012 | write | **Send commands** |
| FFF1 | `0000FFF1-...` | 0x0017 | read, notify | **Receive responses** |
| FFF3 | `0000FFF3-...` | 0x0013 | indicate | Indications |
| FFF4 | `0000FFF4-...` | 0x0019 | write-no-resp | Alt write channel |

---

## ShinePick Protocol (Tuya BLE)

### Packet Format
```
55 AA [version] [command] [length_hi length_lo] [data...] [checksum]
```
- **Header**: `55 AA` (fixed)
- **Version**: `0x00`
- **Command types**:
  - `0x06` = DP Write (send command to device)
  - `0x07` = DP Report (device status notification)
  - `0x08` = Query all DPs
  - `0x1C` = Time Sync
- **Length**: 2 bytes big-endian, data length only
- **Checksum**: sum of ALL bytes (incl header) mod 256

### DP (Data Point) Format
```
[dp_id] [dp_type] [value_len_hi value_len_lo] [value...]
```
DP types: `0x00`=raw, `0x01`=bool, `0x02`=value, `0x03`=string, `0x04`=enum

### Known DPs

| DP ID | Type | Description | Values |
|-------|------|-------------|--------|
| 1 | bool | Power | 0=off, 1=on |
| 3 | bool | Unknown | |
| 4 | bool | Unknown (always 1) | |
| 5 | bool | Unknown (always 1) | |
| 9 | bool | Unknown | |
| 15 | bool | Unknown | |
| 17 | bool | Unknown | |
| 18 | raw | Schedule config (55 bytes) | See below |
| 20 | raw | Status/counters | |
| 22 | raw | Unknown | |
| 23 | raw | Unknown (limits?) | |

### Commands

**Power ON:**
```
55 AA 00 06 00 05 01 01 00 01 01 0E
```

**Power OFF:**
```
55 AA 00 06 00 05 01 01 00 01 00 0D
```

**Query all DPs:**
```
55 AA 00 08 00 00 07
```

**Time Sync:**
```
55 AA 00 1C 00 08 01 [year%100] [month] [day] [hour] [min] [sec] [weekday] [checksum]
```
Weekday: 1=Monday ... 7=Sunday

### Schedule Configuration (DP18)

DP18 contains ALL 5 setups in one write (55 bytes raw value).

Each setup is 11 bytes:
```
[index]       - Setup number 0-4
[weekday]     - Bitmask: bit0=Mon, bit1=Tue, bit2=Wed, bit3=Thu, bit4=Fri, bit5=Sat, bit6=Sun
[start_h]     - Start hour (0-23)
[start_m]     - Start minute (0-59)
[end_h]       - End hour (0-23)
[end_m]       - End minute (0-59)
[enabled]     - 0=disabled, 1=enabled
[work_hi]     - Work duration seconds (big-endian 16-bit)
[work_lo]
[pause_hi]    - Pause duration seconds (big-endian 16-bit)
[pause_lo]
```

Full DP18 write:
```
55 AA 00 06 00 3B 12 00 00 37 [setup0: 11 bytes] [setup1: 11 bytes] ... [setup4: 11 bytes] [checksum]
```

Example - Setup 0: Monday+Tuesday, 08:00-18:00, work=30s, pause=60s:
```
Setup 0: 00 03 08 00 12 00 01 00 1E 00 3C
         idx days strt  end   en work  pause
```

---

## Aroma-Link Protocol (Custom)

### Packet Format
```
A5 AA AC [xor_checksum] [payload...] C5 CC CA
```
- **Header**: `A5 AA AC` (fixed)
- **XOR checksum**: XOR of all payload bytes
- **Trailer**: `C5 CC CA` (fixed)

### Command Types (first byte of payload)
- `0x52` = Read/Query (app -> device)
- `0x53` = Status Report (device -> app)
- `0x57` = Write/Command (app -> device)

### Sub-Commands

| Cmd | SubCmd | Direction | Description |
|-----|--------|-----------|-------------|
| 0x57 | 0x08 | Write | Power control |
| 0x57 | 0x03 | Write | Fan control |
| 0x57 | 0x16 | Write | Schedule config |
| 0x57 | 0x17 | Write | Time sync |
| 0x52 | 0x01 | Query | Device name |
| 0x52 | 0x03 | Query | Fan status |
| 0x52 | 0x0D | Query | Device info |
| 0x52 | 0x15 | Query | All schedules |
| 0x53 | 0x08 | Report | Power state |
| 0x53 | 0x03 | Report | Fan state |
| 0x53 | 0x09 | Report | Spray cycle status |
| 0x53 | 0x0A | Report | Full status (after time sync) |

### Commands

**Power ON:**
```
A5 AA AC 5E 57 08 01 C5 CC CA
```

**Power OFF:**
```
A5 AA AC 5F 57 08 00 C5 CC CA
```

**Fan ON:**
```
A5 AA AC 44 57 03 10 C5 CC CA
```

**Fan OFF:**
```
A5 AA AC 54 57 03 00 C5 CC CA
```

**Time Sync:**
```
A5 AA AC [xor] 57 17 [year_hi year_lo] [month] [day] [hour] [min] [sec] [weekday] C5 CC CA
```
Year: full year as 16-bit big-endian (e.g., 0x07EA = 2026)
Weekday: 1=Monday ... 7=Sunday (ISO weekday)

### Schedule Configuration (57 16)

The Aroma-Link stores schedules **per day of the week**. Each day has 5 independent time slots.

Write command data (46 bytes after 57 16):
```
[weekday_mask]  (1 byte - which day(s) to write to)

5x Slot, each 9 bytes:
  [start_h]     - Start hour (0-23)
  [start_m]     - Start minute (0-59)
  [end_h]       - End hour (0-23)
  [end_m]       - End minute (0-59)
  [flags]       - 0x11 = slot enabled, 0x10 = slot disabled
  [work_hi]     - Work duration seconds (big-endian 16-bit)
  [work_lo]
  [pause_hi]    - Pause duration seconds (big-endian 16-bit)
  [pause_lo]
```

Weekday mask: bit0=Mon, bit1=Tue, bit2=Wed, bit3=Thu, bit4=Fri, bit5=Sat, bit6=Sun

Example - Thursday, Slot 1: 13:15-21:30, work=35s, pause=55s:
```
A5 AA AC [xor] 57 16
  08                          <- Thursday (bit 3)
  0D 0F 15 1E 11 00 23 00 37 <- Slot 1: 13:15-21:30, ON, work=35, pause=55
  00 00 00 00 10 00 0A 00 78  <- Slot 2: disabled, defaults
  00 00 00 00 10 00 0A 00 78  <- Slot 3: disabled, defaults
  00 00 00 00 10 00 0A 00 78  <- Slot 4: disabled, defaults
  00 00 00 00 10 00 0A 00 78  <- Slot 5: disabled, defaults
C5 CC CA
```

### Status Reports

**Spray cycle status (53 09):**
```
53 09 [phase] [work_hi work_lo] [pause_hi pause_lo] [start_h start_m] [end_h end_m] [enabled]
```
Phase: 0x00=idle, 0x01=spraying, 0x02=paused

**Power state (53 08):**
```
53 08 [state]   <- 0x01=on, 0x00=off
```

**Fan state (53 03):**
```
53 03 [state]   <- 0x10=on, 0x00=off
```

---

## AI-Diffuser Protocol (com.lm.aidiffuser)

Decoded from the Android app (AI-Diffuser 1.5.36, package `com.lm.aidiffuser`)
and verified on an **ADS644BT** (firmware `Ver:0.0.1`, Telink SoC).

### Advertisement and GATT

- Local name: whatever the user set in the app (default `dev<NNN>`).
- 16-bit service UUID `1F71` in the advertisement. The app's scanner also
  accepts `1F4A`–`1F4F`, `1F5A`, `1F5B`, `1F81`, `1F91`, `1FA1`, `1FB1`.
- Data channel: service `00010203-0405-0607-0809-0a0b0c0d1910`,
  characteristic `00010203-0405-0607-0809-0a0b0c0d2b10` (read, write, notify),
  used in **both** directions. This is Telink's SPP characteristic; the OTA
  one (`…2b12`) is not present.
- The `AE30`/`AE3A`/`AE00` services are the module's generic UART profile
  and are not used by the app (`AE03` only loops writes back on `AE05`).

### Envelope

Commands are UTF-8 JSON, no terminator:

```json
{"TYPE":4,"ID":"0","TO":"35459559661551","MSG":"order:FEEF0500000000000000000000000000000000000000EFFF"}
```

`TO` is the MAC address read as one hex number, in decimal. The device
echoes every envelope back, then replies with:

```json
{"num":1,"duan":0,"ALL":"FE EF 05 05 00 FF 02 34 01 00 00 00 00 00 00 00 00 00 00 00 05 0A EF FF"}
```

64-byte replies come in two objects (`num` 2, `duan` 0 and 1) whose `ALL`
strings are joined with a space. Notifications are cut at the ATT MTU, so
the JSON has to be reassembled before parsing. There is no login: the app
reads the password (`02`) and compares it locally.

### Frames

Every frame is 24 bytes: `FE EF <cmd> <payload…> 00… EF FF`. Reads put the
register in byte 2; writes put `00` in byte 2 and the sub-command in byte 3.

| Read | Reply | Content |
|------|-------|---------|
| `05` | 24 B | Status (heartbeat) |
| `06` | 64 B | Six schedule slots, custom (work/pause) mode |
| `07` | 64 B | Six schedule slots, gear (level) mode |
| `08` | 64 B | Model string, chip type, hardware version |
| `09` | 64 B | Per-slot day masks, gear and pump bytes |
| `0A` | 24 B | Oil volume, capacity, consumption |
| `FB` | 42 B | Device name |

| Write | Payload after `FE EF 00` | Notes |
|-------|--------------------------|-------|
| Power | `0E <00 run / 01 stop>` | Verified |
| Clock | `07 YYYY MM DD WD HH MM SS` | Year big-endian, weekday 1 = Mon … 7 = Sun. The unit beeps three times on every clock write; reads and connects are silent |
| Slot | `18 <gear 00/01> <slot 1-6> HH MM HH MM WORK PAUSE 05 0A <off-bit> <gear> 00 00 00 <pump>` | WORK/PAUSE are u16 **big-endian**; off-bit is `00` when enabled, else `1 << (slot-1)` |
| Day mask | `14 <gear 00/01> <slot> <mask>` | Sent ~1 s after the slot write; bit 0 = Monday … bit 6 = Sunday (`41` = Mon + Sun) |
| Oil | `19 RATE CUR CAP RATEDEC CURDEC` | The app's Oil Set: u16 BE each; rate and current are integer mL(/h) plus a fraction in 1/10000. The unit counts the oil down in RAM only and returns to this value after a power cycle (and after some app sessions) |
| Fan | `0B <00/01>` | From the app, not verified |

Values are read back **little-endian** although the app writes them
big-endian: writing pause `00 82` reads back as `82 00` = 130 s.

### Status (`05`)

| Byte | Meaning |
|------|---------|
| 3 | Flags: bit0 = stopped (Pump_Auto_Close), bit1 = gear mode, bit2 = fan rotate, bit4 = fan on |
| 4 | Pump spraying (1) |
| 5 | Active slot, 0-based; `FF` = outside every window |
| 6 | Pump pressure |
| 8 | Density |
| 9-10 / 11-12 | Run / pause seconds (LE) of the active slot |
| 13-14 / 15-16 | Active window start / end (HH MM) |
| 17 / 18 / 19 | Wi-Fi strength / reset flag / error code |
| 21 | Power |

### Schedule tables (`06` / `07`)

For slot *i* (0-5): start `HH = [3+i]`, `MM = [9+i]`; end `HH = [15+i]`,
`MM = [21+i]`; work = `[27+2i]` + `[28+2i]`·256; pause = `[39+2i]` +
`[40+2i]`·256; enabled when bit *i* of byte 60 is **0**. Bytes 51-58 hold the
device clock (year BE, month, day, weekday, hour, minute, second); only the
table for the mode in use carries a live clock.

### Oil (`0A`)

Little-endian: rate integer `[3-4]`, current volume `[5-6]` (`FFFF` until a
fragrance is set in the app), capacity `[7-8]`, rate fraction `[9-10]` in
1/10000 (so `03 00 … 80 25` = 3.96 mL/h), current fraction `[11-12]`, oil
type `[15-16]`.

The count-down is right (≈2.7 mL/day on a 5 % duty cycle, matching the
rate) but lives in RAM: unplugging the unit, or an app session, puts the
current volume back to the last Oil Set value. So does reading the
schedule/hardware (`08`/`09`/`06`/`07`, verified with a Refresh: 94 → 95);
the status (`05`) and oil (`0A`) reads don't. Every `00 19` write makes
the unit beep (like the clock write), so the integration never writes it
on its own: it keeps its own level, following the unit's count-downs and
ignoring a rise that lands on the saved value. Any other rise, or one from
an empty bottle, is taken as a refill made in the app; a refill in the app
back to the saved value can't be told from a reset, so refills go through
the Oil Level number (one write). A refill entered while the unit is out
of reach is kept and written on the next oil report.

The rate is written in the same frame; typing `3960` for 3.96 mL/h in the
app's Oil Set makes the unit count ~11 mL off per spray and empty the
counter within hours, so the integration flags rates above 50 mL/h.

## Aromasound Protocol (Bigben, com.sjty.drone)

Decoded from the official Android app **Aromasound** (package `com.sjty.drone`,
classes `MainDevice`, its per-model subclasses and `SendData`). Confirmed on a
Lilywood.

### Advertisement and GATT

- BLE names, matched exactly and case-insensitively like the app's scan filter:
  see the model table below. The Lilywood speaker is a separate
  classic-Bluetooth device called `Lilywood` (A2DP only).
- Service `AE00`; commands written to `AE01`, replies and state notified on `AE02`.

### Frame

```
AA <cmd> <data: 8 bytes, zero-padded> FF <crc8>
```

12 bytes. `crc8` is CRC-8/MAXIM (reflected poly `0x8C`, init `0`) over the 11
preceding bytes. Replies start with `BB`, `DD`, `CC` or `EE` followed by the
command byte.

### Commands

| Cmd | Function | Data | Reply |
|---|---|---|---|
| `F0` | Read light | — | `BB F0` |
| `F1` | Colour lamp on/off | `01` / `00` | |
| `F2` | Warm-white lamp on/off | `01` / `00` | |
| `F3` | Lamp mode | `01` colour / `00` warm | |
| `F4` | RGB | order per model, see below | |
| `F5` | Colour brightness | `0`–`100` (Kumo app: `0`–`80`) | |
| `F6` | Warm-white brightness | `20`–`255` | |
| `F7` | Mist | `intensity(0–5) on timer mode` | `BB F7` |
| `FB` | Read mist | — | `DD F7` |
| `E0` | Set clock | `year(u16 BE) month day hour minute second` | |

### Models

| Model | Names | `F4` order | `F7` intensity | Timer / mode |
|---|---|---|---|---|
| Lilywood | `Lilywood-ble`, `Lily-ble`, `iAroma_ble` | `B R G` | `0`–`5` | ✓ |
| Lampion | `Lampion-ble`, `Lampion_ble` | `B R G` | `1`/`3`/`5` | ✓ |
| Kumo | `KUMO-ble` | `R G B` | `2`/`4`/`6` | always `00 00` |
| Fuji | `FUJI-ble` | `R G B` | `2`/`4`/`6` | always `00 00` |
| Lantao | `Lantao-BLE` | `G R B` | `2`/`4`/`6` | always `00 00` |
| Symphoney | `Symphoney_ble` | `G R B` | `0`–`5` | ✓ |
| Honey | `Honey`, `Honey_BLE`, `Honey-BLE` | `G R B` | `0`–`5` | ✓ |

The `BB F0` light reply uses `B R G` on every model. On Kumo and Fuji, byte
`[2]` can also be `2`–`4` (light effects) and `[9]` is a music-sync flag.

Mist timer: `0` constant, `1` 30 min, `2` 1 h, `3` 2 h, `4` 3 h. Mode: `00`
continuous, `01` intermittent (15 s on / off). The app also has mist schedules
(`F8`–`FA`), alarms (`FC`–`FF`) and a volume command (`E3`/`E4`); these are not
used by the integration.

### Notifications

| Header | Meaning | Bytes |
|---|---|---|
| `BB F0` | Light | `[2]` colour mode, `[3]` on, `[4]` B, `[5]` R, `[6]` G, `[7]` colour brightness, `[8]` warm brightness |
| `BB FB`, `DD F7` | Mist | `[2]` intensity, `[3]` on, `[4]` timer, `[5]` intermittent |
| `DD F5` | Mist toggled on the unit | `00` off, `01` continuous, `02` intermittent |
| `DD F6` | Mist timer | `[2]` timer |

---

## Scent Marketing — AK family, CY firmware

Verified on a Home Luxury Scents HLS-450+ (login reply `8F "CY_V3.0HL01" …`).
The unit pushes its whole state once per connection, after the login and the
`21` time sync, and answers a write with the GATT acknowledgement only.

| Frame | Meaning |
|---|---|
| `46 <levels> <work min> <work max> <pause min> <pause max> 01 00` | Accepted range, u16-be seconds. HLS450+ `46 04 0003 000F 002D 0384 01 00`, A305M `46 14 0005 01F4 0005 01F4 01 00`. Values outside it are stored without complaint |
| `4A 01 02 <fan> <run> <slot> <en> <hh mm> <hh mm> <days> <mode> <level> <work> <pause>` | Schedule slot. `run` ≠ 0: running now. `en` bit 1: enabled. `days` bit 0 = Sunday. `mode` 01 custom, 00 level |
| `43` | End of the slot frames |
| `47 …` | Work/pause per level, u16-be pairs. HLS450+: 15/210, 15/100, 15/65, 15/45 |
| `4B 00 <max> <current>` | Oil in ml, u16-be. Written with `2B 00 <max> <current>` after a refill |
| `50 01 <ml/h × 100> <days> <last set>` | u16-be each. The last field is the level of the last refill, not the current one |
| `4D <power>` | Power |
| `4E <u24>` | Seconds sprayed so far (HLS450+; grew by 270 where the schedule gives 262) |

`2A` + the bytes of a `4A` frame from offset 1 on writes a slot, with `run` = 0.
On the HLS450+ `fan` = 02 stops the unit while Power and the slot stay on; 01 is
its normal value.

---

## Scent Marketing — GW family (EE01 service, framed DP protocol)

Detected by manufacturer ID `0x460C` / `0xF001` (WiFi/cellular variants lead
with `01/02/03` or `B1/B2` and wrap every payload in XOR-encrypted JSON).

Frames inside the chunked transport: `FF <dp_count>` then per DP either an
inline value (`<dp_id:u16> <value>`, power/lock) or a composite
(`<dp_id:u16> AF|BF <len:u16> <payload>`). On the wire each frame is chopped
into 18-byte chunks prefixed with `(nonce, seq)`; a short (< 20 byte) final
chunk ends the frame.

Relevant DPs: 1 power (bool), 2 fan, 3 lock, 4 mode/tasks, 8 oil,
**11 light**, 12 battery, 13 password, 15 customize gear.

**Lamp ON (DP 11, light_type 1):**
```
FF 01 00 0B AF 00 02 01 01
```
**Lamp OFF:**
```
FF 01 00 0B AF 00 02 01 00
```
Device reports carry the same DP 11 payload (`[light_type, status]`);
light_type 1 = on/off (status 1 = on), 3/7 = colour wheel (status 1 or 2 = on).

---

## Aromely Aro Max and Scent Master Pro (`YGZK-XXJ-…`)

The OEM firmware behind the Aromely Aro Max and the Scent Master Pro app
(`com.xxiot.bx.scent`, also sold as Breeze / Diffmely X-series / Aromatex /
Guangdong B500 hotel units) speaks one protocol. In the integration it is
`AromelyAroMaxProtocol`; the units that hold five schedules instead of one are
the same class with more of the same registers.

The Scent Master register map was decoded from the app (version 1.0.43 is a
WeChat mini-program shipped inside an Android wrapper: APK
`assets/SaaA_embed/…(%page_ble%).wxapkg`, standard `0xBE` wxapkg container) and
cross-checked against an iPhone HCI trace and a bench session with a `-TJ-`
unit (Nov 2026, MAC `9D:ED:F1:…`, local name `YGZK-XXJ-TJ-<MAC>`).

### Advertisement, PIN and device code

The manufacturer-specific data starts with the unit's own MAC bytes, not with a
company ID: the raw AD is `9D ED | F1 D5 B9 BD | 16-byte name | 6-byte PIN`.
Scanners that split it as company ID + payload (bleak, CoreBluetooth) report
the key `0xED9D` and the rest as payload, so the key only equals `0xED9D` on
units whose MAC starts `9D:ED` and says nothing about the family. Detection
uses the local name (`YGZK-XXJ-`) and the `AF30` service. On the unit tested
the name and PIN fields are all zeros.

**The PIN never reaches the device.** The app compares the typed PIN with the
advertised value and only then opens the control page, so any BLE client can
drive the diffuser without it. Register `0xDC` writes a *new* PIN:
`55 10 DC 05 06 <ASCII PIN ×4> 00 00 <chk>`.

### GATT

Service `FFE0`, notifications on `FFE1` (handle 0x0044, CCCD 0x0045), writes on
`FFE2` (handle 0x0042, write-without-response). MTU 185/256.

### Frame

```
55 <dir> <reg> <fn> [<len> <payload…>] <chk>
```

- `dir` — `0x10` app→device, `0x11` device→app.
- `fn` — `0x00` bare read request, `0x05` data (length + payload follow).
- `chk` — sum of every byte after `0x55`, mod 256.
- Frames have no terminator; one ATT write/notification is one frame.
- The app appends two bytes after the checksum for some model markers
  (`-DC-`/`-DCL-`: `00 00`; `-XXJV`/`-XXJ-2`: two code bytes from the
  advertisement). Not seen on the `-TJ-` unit and not implemented.

### Registers

| Reg | fn 00 (read) | fn 05 (write) payload |
|-----|--------------|------------------------|
| `00` | — | `04 <day> <HH> <MM> <SS>` clock (binary, not BCD) |
| `01`–`05` | — | `09 <mask> <sH sM> <eH eM> <work u16 BE> <pause u16 BE>` schedule 1–5 |
| `06` | fan level | `01 <00 off | 01 level 1 | 02 level 2>` — Aro Max only; silent on `-TJ-` |
| `07` | — | `01 01` session start, sent once after connect |
| `11`–`15` | — | `01 <00 | 01>` enable flag of schedule 1–5 (`11` is the Aro Max's "power") |
| `26` | battery | — (one byte, percent) |
| `B0` | lamp / RGB | `01 <code>` (0 off, 1–7 colours, 255 gradient), `02 <code> <move>` |
| `B1` | presence sensor | `06 <enabled> <work s> <pause s> …` |
| `D1` | all five schedules | — |
| `D2` | mode | `01 <01 performance | 02 balanced | 03 quiet>` |
| `DA` | device name (16 bytes) | `10 <16-byte UTF-8 name>` |
| `DB` | note (16 bytes) on `-TJ-` | `10 <16-byte UTF-8 note>` |
| `DC` | — | `06 <PIN ×4> 00 00` |
| `F1` | schedule 1 (Aro Max) | — |
| `F2` | the reply `-TJ-` gives to `D1` | — |

Clock payload: the weekday flag `Mon=1, Tue=2, Wed=4, Thu=8, Fri=16, Sat=32,
Sun=64`, then local hour, minute, second as plain binary.

A `-TJ-` unit does not answer `F1` (bench, 6 Dec 2026: no reply within 1.5 s,
while `D1`, `DA` and `DB` answered in the same session), so the five-schedule
units must be read with `D1`. Whether an Aro Max answers `D1` is not known.

### Schedule record

Ten bytes, both in `D1`/`F2` read-backs and (without the first) inside each
write:

```
[0]  enabled (00/01)
[1]  weekday mask — Mon=1, Tue=2, Wed=4, Thu=8, Fri=16, Sat=32, Sun=64
[2]  start hour    [3] start minute
[4]  end hour      [5] end minute
[6:8]  work seconds  (u16 big-endian)
[8:10] pause seconds (u16 big-endian)
```

A `D1` read (50-byte reply) is five of these back to back. On `-TJ-` firmware
the reply arrives with register byte `F2`; both are parsed the same way.

An unused schedule is not necessarily all zeros. The block read from the unit
reported schedule 1 as `01 1F 00 00 00 00 00 00 00 00`: enabled, Monday to
Friday, no window and no seconds, while the program was in schedule 2.
Anything that picks "the schedule in use" must therefore look for a window and
working seconds, not for the flag or the mask.

### Connect sequence (`-TJ-` unit, from the trace)

```
55 10 D1 00 E1                              read all schedules
55 11 F2 05 32 01 …                         50-byte schedule block
55 10 00 05 04 40 0E 1F 32 B8               clock: Sun, 14:31:50
55 11 00 05 04 40 0E 1F 32 B9               echo
55 10 DB 00 EB                              read note
55 11 DB 05 10 4E 6F 74 65 …                "Note…" (16 bytes)
55 10 D2 00 E2                              read mode
```

Confirmed on hardware (22 Nov 2026, macOS/bleak):

```
-> 55 10 07 05 01 01 1E                  session start: no reply (fine)
-> 55 10 00 05 04 40 0F 07 16 85         clock accepted, echoed as 55 11 … 86
-> 55 10 D1 00 E1                        answered as 55 11 F2 05 32 … (50 bytes)
-> 55 10 06 00 16                        no answer — this model has no level
-> 55 10 D2 00 E2                        no answer — no mode
-> 55 10 F1 00 01                        no answer — the Aro Max's schedule read
-> 55 10 DA 00 EA                        16 zero bytes: the name lives in the ad
-> 55 10 DB 00 EB                        55 11 DB 05 10 "Note" + zeros
```

Schedule writes are accepted with no PIN and without the chip-check frame:

```
-> 55 10 02 05 09 52 09 00 13 00 00 05 03 84 1A   echoed as 55 11 … 1B
-> 55 10 12 05 01 01 29                          echoed as 55 11 … 2A
-> 55 10 D1 00 E1                                identical 50-byte block back
```

The two writes 20 s apart in the original trace show a start-hour edit on
schedule 2:

```
55 10 02 05 09 52 0B 00 13 00 00 05 03 84 1C   mask 52 (Tue+Fri+Sun), 11:00–19:00, 5 s / 900 s
55 10 02 05 09 52 09 00 13 00 00 05 03 84 1A   start moved to 09:00
```

### Manual spray

Neither the app nor the register table has a one-shot spray command; `0x07`
only arms the unit. What was observed on the `-TJ-` unit, by ear:

| Action | Result |
|--------|--------|
| record + enable written for a 2–3 minute window open right now (schedule 3) | no spray during the window |
| record cleared and flag written `0` (restoring that schedule) | spray within about a second, both times it was tried |
| flag written `1` then `0` on an empty schedule (the Spray Now button) | spray straight away |

So the unit sprays when a schedule's enable flag is rewritten, with no
schedule involved. The integration's **Spray Now** button writes the opposite
of the flag of a schedule that holds no program and then the original value.
Not established: whether a single flag write is enough, and whether rewriting
the value a flag already has sprays. The probe (`tools/scent_master_probe.py
--spray`, `--pulse`) was used for the bench runs.

### Chip check (anti-clone)

After the first reads, the app sends a frame derived from the advertised code,
with `dir` replaced by `code[0] ^ code[1] | code[2]` and the register byte taken
from the server-side licence config (`CONFIG_PUNISHMENT3_CMD`, `0xDA` on the
Nov 2026 build):

```
i = code[0], s = code[1], t = code[2]
55 <i^s|t> <check_cmd> 00 <s^t> <t> <i^s|t> 55 <i> <s> <t> <i> <s> <t> <t> FF 55 <chk>
```

For code `9D ED F1` that is
`55 F1 DA 00 1C F1 F1 55 9D ED F1 9D ED F1 F1 FF 55 59`. The reply
(`55 11 DA 05 10 …`) is only used by the app to decide whether it is talking to
a genuine board — nothing in it is needed for control, so a client may skip it.

## Building Packets (Python)

```python
# Tuya (ShinePick)
def tuya_packet(cmd: int, data: bytes) -> bytes:
    pkt = bytes([0x55, 0xAA, 0x00, cmd, (len(data) >> 8) & 0xFF, len(data) & 0xFF]) + data
    return pkt + bytes([sum(pkt) & 0xFF])

def tuya_dp_bool(dp_id: int, value: bool) -> bytes:
    data = bytes([dp_id, 0x01, 0x00, 0x01, 0x01 if value else 0x00])
    return tuya_packet(0x06, data)

# Aroma-Link
def aroma_link_packet(payload: bytes) -> bytes:
    xor = 0
    for b in payload:
        xor ^= b
    return bytes([0xA5, 0xAA, 0xAC, xor]) + payload + bytes([0xC5, 0xCC, 0xCA])
```

---

## Notes
- BLE allows only ONE connection at a time - disconnect apps before connecting from HA/Mac
- Both devices use service UUID 0000FFF0 and write to characteristic FFF2
- Aroma-Link has additional WiFi capability (cloud API documented elsewhere) but BLE is preferred for local control
- Time sync should be sent on every connection to keep device clock accurate
- ShinePick minimum pause time is 15 seconds
- Aroma-Link default values: work=10s, pause=120s
