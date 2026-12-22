<p align="center">
  <img src="https://raw.githubusercontent.com/mr-sparks/scent-assistant/main/images/header.jpg" alt="Scent Assistant" width="100%">
</p>

<h1 align="center">Scent Assistant</h1>

<p align="center">
  <a href="https://www.home-assistant.io/"><img src="https://img.shields.io/badge/Home%20Assistant-Integration-41BDF5?style=for-the-badge&logo=home-assistant&logoColor=white" alt="Home Assistant"></a>
  <a href="https://github.com/mr-sparks/scent-assistant/releases"><img src="https://img.shields.io/github/v/release/mr-sparks/scent-assistant?style=for-the-badge" alt="Release"></a>
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge" alt="HACS"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge" alt="License"></a>
  <a href="https://github.com/mr-sparks/scent-assistant/stargazers"><img src="https://img.shields.io/github/stars/mr-sparks/scent-assistant?style=for-the-badge" alt="Stars"></a>
</p>

<p align="center">
  <a href="https://ko-fi.com/K3K21WUCCD"><img src="https://img.shields.io/badge/Buy%20me%20a%20coffee-FF5E5B?style=for-the-badge&logo=kofi&logoColor=white" alt="Buy me a coffee"></a>
</p>

<p align="center">
  A <a href="https://www.home-assistant.io/">Home Assistant</a> custom integration for controlling scent and aroma diffusers via Bluetooth or WiFi.<br>
  Supports devices using the <b>Aroma-Link</b>, <b>Aroma Buddy</b>, <b>Scent Marketing</b> and <b>Scentiment</b> apps.
</p>

---

## &#x2728; Features

- **Bluetooth (BLE)** - Fully local control, no cloud account needed, all features including fan control
- **WiFi / Cloud** - Control via Aroma-Link cloud API, works from anywhere, no Bluetooth required
- **Connect-on-Demand** - BLE connects only when sending commands, frees the adapter for other devices
- **Automatic Time Sync** - Device clock synced on every connection
- **Schedule Management** - Set spray schedules via dashboard or automations
- **Multiple Devices** - Add as many diffusers as you want

---

## &#x1F4E6; Supported Devices

### Confirmed Working

| Device | App | Connection | Notes |
|--------|-----|------------|-------|
| Aroma-Link WiFi+BLE Diffusers | Aroma-Link | BLE + Cloud | Full support including fan control via BLE |
| JCloud Scent Diffusers | Aroma-Link | BLE + Cloud | Same as Aroma-Link, different branding |
| Cavir Smart Scent Air Machine | Aroma-Link | BLE + Cloud | Same as Aroma-Link, different branding |
| AromaPlan Diffusers | AromaPlan | BLE + Cloud | Same as Aroma-Link, different branding |
| DAP Smart Scent Air Machine (Model 11, A5) | AromaPlan | BLE | Broadcasts as `DAP.A5.Bluetooth`; uses Aroma-Link protocol |
| Aromadd U5 Pro | Aromadd | BLE | Same as Aroma-Link, different branding; reports oil level |
| Aromadd U5 | Aromadd | BLE | Same as Aroma-Link, different branding; broadcasts as `<name>.A5.WIFI`, where `<name>` is set in the app; built-in fan, no oil sensor |
| Aromadd Rad-2 | Aromadd | BLE | Same as Aroma-Link, different branding; broadcasts as `<name>.A5.WIFI`, where `<name>` is set in the app; reports oil level; presence radar (App / Radar mode) |
| Crearoma Diffusers | Aroma-Link | BLE + Cloud | Same as Aroma-Link, different branding |
| ShinePick QT-I300 | Aroma Buddy | BLE | Tuya BLE protocol |
| Scentiment Diffuser Air 2 | Scentiment | BLE | JSON-over-BLE protocol; intensity, RGB LED, battery |
| Scentiment Mini 2 (DA37) | Scentiment | BLE | Same protocol as the Air 2; power, level 1–3, battery. Shown as "Scentiment Air 2" on the device page |
| Scent Marketing diffusers (SA_* series) | Scent Marketing | BLE | V2 + V3 variants; Power, Fan, Program switch, intensity, schedule read-back |
| Home Luxury Scents HLS-450+ | Home Luxury Scents | BLE | Rebadged Scent Marketing AK family, CY firmware |
| Aromely Aro Max | Aromely | BLE | Power, Fan, daily schedule (work/pause), HVAC scent diffuser |
| Scent Master Pro units (`YGZK-XXJ-TJ-…`) | Scent Master Pro | BLE | Same firmware as the Aro Max with five schedules: Schedule 1–5 switch, start/end, spray/pause and weekday entities, Spray Now button (rewrites the enable flag of a schedule that holds no program, which makes the unit spray once). No Power, Fan or battery: the unit has no register for them. Tested on a `-TJ-` unit only |
| ADS644BT | AI-Diffuser | BLE | Power, schedule window + work/pause of the active slot, all six slots (the app's "Modes") as Schedule 1–6 entities, time sync, oil level/capacity/consumption with Oil Level and Oil Consumption numbers (refills, and the rate the unit counts down with) (HA keeps the level when the unit falls back to its last Oil Set after a power cycle or a schedule read; a refill entered while it is out of reach is written on the next connection; enter refills with the Oil Level number, since a refill made in the app to the same amount as last time looks like such a fallback and is ignored). Oil writes make the unit beep, so they only happen when you set one of these; detected by its `1F71` service UUID. Status and oil are polled every 5 min; the Refresh button re-reads everything. The clock is only set from Sync Time, because setting it makes the unit beep three times |
| AFT Aroma diffusers (e.g. AF-05S) | AFT Aroma | BLE | Power, Fan, schedule (one of the four device slots), Diffuse Now (test spray), oil level countdown with reset; device PIN asked at setup (default 9999) |

### Likely Compatible

Most waterless cold-air nebulizing scent/aroma diffusers that use the **Aroma-Link** or **Aroma Buddy** apps should work. These are sold under various brand names on Amazon and AliExpress.

Diffusers whose Bluetooth name has the form `<name>.<code>.<suffix>`, with a code from `A0` to `A8` (for example `Kitchen.A5.WIFI`), are discovered automatically when they advertise the Aroma-Link VER data, and are marked ✓ in the Bluetooth scan otherwise.

**New in 1.2.3:** diffusers that advertise as `Scent-…` and use the **ScentLab** or **Scent Tech** app (YooAI OEM — e.g. Magnifiscent ZenPlug / Grasse Aroma GAH-04P, `Scent-B501F`, AromaDiffusing Mini Pro, unbranded `Scent-BG101W`). Power, all five schedules and time sync are implemented from protocol work by the community and confirmed on a `Scent-B501F`, a Mini Pro and a ZenPlug / GAH-04P (power); reports from other models are welcome.

**Bigben Aromasound** ultrasonic diffusers (the **Aromasound** app): mist on/off and intensity, the lamp (RGB colour or warm white, with brightness) and time sync; plus the shut-off timer and continuous/intermittent mode on the models whose app screen has them. Confirmed on a **Lilywood** (`Lilywood-ble`); the other models the app drives are matched by their BLE name and use its per-model settings, but are untested:

| Model | BLE name | Intensity | Timer / mode |
|---|---|---|---|
| Lilywood (Lily, iAroma) | `Lilywood-ble`, `Lily-ble`, `iAroma_ble` | 0–5 | ✓ |
| Lampion | `Lampion-ble`, `Lampion_ble` | 1–3 | ✓ |
| Kumo | `KUMO-ble` | 1–3 | — |
| Fuji | `FUJI-ble` | 1–3 | — |
| Lantao | `Lantao-BLE` | 1–3 | — |
| Symphoney | `Symphoney_ble` | 0–5 | ✓ |
| Honey | `Honey`, `Honey_BLE`, `Honey-BLE` | 0–5 | ✓ |

The built-in speaker is a separate classic-Bluetooth (A2DP) device and is not controlled here.

> **Have a working device not listed here?** Please [open an issue](https://github.com/mr-sparks/scent-assistant/issues) to let us know!

---

## &#x1F4E5; Installation

### HACS (Recommended)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mr-sparks&repository=scent-assistant&category=integration)

1. Click the button above, or in Home Assistant go to **HACS > Integrations > three dots > Custom repositories**
2. Add `https://github.com/mr-sparks/scent-assistant` as **Integration**
3. Search for **Scent Assistant** and click **Download**
4. Restart Home Assistant

### Manual Installation

1. Download the `custom_components/scent_assistant` folder from this repository
2. Copy it to your Home Assistant `config/custom_components/` directory
3. Restart Home Assistant

> &#x26A0;&#xFE0F; Manual installation will not provide automatic update notifications. HACS is recommended.

---

## &#x2795; Setup

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=scent_assistant)

Click the button above to start setup, or follow the steps below.

### Option 1: Bluetooth

Fully local, no account required. Supports all features including fan control.

1. Go to **Settings > Devices & Services > Add Integration**
2. Search for **Scent Assistant**
3. Select **Bluetooth**
4. Your diffuser should appear in the device list
5. Select it and you're done

> **Note:** Make sure no other device (phone, tablet) is connected to the diffuser via Bluetooth. BLE only allows one connection at a time.

### Option 2: WiFi / Cloud (Aroma-Link only)

Control your diffuser via the Aroma-Link cloud service. No Bluetooth required.

1. Go to **Settings > Devices & Services > Add Integration**
2. Search for **Scent Assistant**
3. Select **WiFi / Cloud**
4. Enter your Aroma-Link account credentials
5. Select your device from the list

> **Note:** Requires an Aroma-Link account and internet connection. Fan control is only available via Bluetooth.

### Refresh interval (Aroma-Link, Bluetooth)

Home Assistant reads an Aroma-Link diffuser added over Bluetooth every 300 seconds. To change this, select **Configure** on its entry under **Settings > Devices & Services > Scent Assistant** and set **Refresh interval** (60-3600 seconds).

- Each read is one Bluetooth connect, held for about 10 seconds. During that time the phone app cannot connect and the Bluetooth adapter or ESPHome proxy has one of its connection slots (3 by default on a proxy) in use. Reads below 300 seconds connect the same way.
- Below 300 seconds, a read may skip Oil remaining, Work Duration and Pause Duration, which are still read at least every 300 seconds.
- Below 300 seconds, reads pause for 60 seconds after a Bluetooth connect or write fails.
- Each read can add recorder rows for the remaining-time sensors and, on units that report it, Oil remaining, so short intervals add more rows.
- Cloud entries are polled every 60 seconds and have no option.

---

### Estimated oil (optional)

For diffusers that don't report an oil level, the entry's options (**Settings → Devices & Services → Scent Assistant → Configure**) offer **Estimate the remaining oil**, with the bottle capacity, the consumption while spraying (mL/h) and a low-oil threshold. Switched on, it adds:

| Entity | Type | Description |
|--------|------|-------------|
| Estimated oil remaining | Sensor | Calculated volume in mL; the attribute `not_counting_because` says why it is standing still (off, schedule disabled, schedule not read…) |
| Estimated oil volume | Number | Correct the estimate by hand |
| Reset estimated oil | Button | Set the estimate to the bottle capacity after a refill |
| Estimated oil low | Binary sensor | On below the threshold |

It is a calculation, not a measurement: time the diffuser is on inside its schedule window, times its work/pause ratio, times the consumption you entered. Changes made on the unit or in its app are only seen once Home Assistant reads them, and time while Home Assistant is not running is not counted. Offered for Aroma-Link, Aroma Buddy (Tuya), Scent Marketing and Aromely; not for Scent Tech, AI-Diffuser, AFT Aroma, Scentiment and Aromasound. Based on #75 by @rwalker777.

## &#x1F3AE; Entities

The set of entities depends on which device family is connected.

### Common to all devices

| Entity | Type | Description |
|--------|------|-------------|
| Power | Switch | Turn diffuser on/off |
| Status | Sensor | Current phase: spraying / paused / idle / off |

### Aroma-Link / Tuya BLE

| Entity | Type | Description |
|--------|------|-------------|
| Fan | Switch | Fan on/off (Aroma-Link, BLE only) |
| Start Time | Time | Daily schedule start time |
| End Time | Time | Daily schedule end time |
| Work Duration | Number | Spray duration in seconds |
| Pause Duration | Number | Pause between sprays in seconds |
| Time Sync | Button | Manually sync the device clock to current local time (BLE only) |
| Oil remaining | Sensor | Liquid level percentage (Aroma-Link models that report it) |
| Oil level | Sensor | Low-oil warning: ok / low (Aroma-Link models with an oil detector, BLE only) |
| Diffuse Now | Button | One-shot diffusion: on, then auto-off after Momentary Duration (Aroma-Link) |
| Momentary Duration | Number | Run time for Diffuse Now in seconds (Aroma-Link) |
| Diffusion time remaining | Sensor | Seconds left in the current spray phase (Aroma-Link, BLE + Cloud) |
| Pause time remaining | Sensor | Seconds left in the current pause phase (Aroma-Link, BLE + Cloud) |
| Battery | Sensor | Battery percentage (Aroma-Link models with a battery) |
| Mode | Select | Work mode: App / Radar; Start Time, End Time, Work Duration and Pause Duration unavailable in radar mode, where `set_schedule` skips the unit (Aroma-Link models with a radar, BLE only) |
| Radar level | Sensor | Active radar level: min / low / med / high / max, or disabled in app mode; every level's settings and the active level's values as attributes (Aroma-Link models with a radar, BLE only) |
| Radar 1 Min / 2 Low / 3 Med / 4 High / 5 Max Work | Number | Spray seconds in that radar level, rising from Min to Max, within the Aroma-Link app's limits for the model, e.g. 5-120 s on the Rad-2; unavailable outside radar mode (Aroma-Link models with a radar, BLE only) |
| Radar 1 Min / 2 Low / 3 Med / 4 High / 5 Max Pause | Number | Pause seconds in that radar level, within the Aroma-Link app's limits for the model, e.g. 90-900 s on the Rad-2; unavailable outside radar mode (Aroma-Link models with a radar, BLE only) |

### Scentiment Diffuser Air 2 / Mini 2

| Entity | Type | Description |
|--------|------|-------------|
| Level | Number | Spray intensity (1–3) |
| LED | Light | RGB color picker + on/off |
| Battery | Sensor | Battery percentage (100 % when full on external power) |
| Charge state | Sensor | `discharging` / `charging` / `full` (diagnostic) |

### Scent Marketing AK family

| Entity | Type | Description |
|--------|------|-------------|
| Fan | Switch | Fan on/off (V3 devices) |
| Program | Switch | Schedule / program enabled (V3 devices — independent of Power) |
| Lamp | Switch | Auxiliary LED lamp |
| Child Lock | Switch | Lock physical buttons |
| Intensity | Number | Spray intensity / grade (0–10 on V2, 0–20 on V3) |
| Work / Pause Duration | Number | Custom spray timing (V3 — switches the schedule to Custom mode) |
| Schedule mode | Select | Custom (uses Work/Pause Duration) vs Level (uses Intensity grade) — V3 |
| Start Time / End Time | Time | Daily schedule window |
| Oil remaining | Sensor | Fragrance level percentage (V3 models with an oil sensor) |
| Oil remaining (ml) / Oil capacity | Sensor | Current and total fragrance volume (V3) |
| Oil consumption / Oil days remaining | Sensor | Usage rate and estimated days left (V3; days computed in Custom mode) |

Units with CY firmware (the login reply starts with `CY_V3`, e.g. HLS-450+, A309, A305M) differ:

- No Child Lock and Lamp. The HLS-450+ has no Fan switch either: its fan bit stops the whole unit.
- Intensity, Work and Pause Duration have the range the unit reports (HLS-450+: 4 levels, 3-15 s, 45-900 s). Values outside it are refused.
- Changing one setting leaves the others as they are on the unit, including what was changed in its app. `set_schedule` keeps every field that is left out.
- Status is `off`, `idle` or `running`. It follows the schedule, so it also changes between two reads.
- Refresh reads everything and sets the clock. It replaces Sync Time.
- After a refill, press Reset Oil Level for a full bottle or enter the amount in Oil Level. The unit counts down from there; it can't measure the oil. Both read the level back, which takes a few seconds.
- Home Assistant reads the unit every hour inside its schedule window. **Configure** changes the interval (60-86400 seconds); a read that falls outside the window is made up when it opens.
- All entities are unavailable while no Bluetooth adapter or proxy hears the unit.

### Scent Marketing GW family

Detected by manufacturer data (IDs `0x460C` / `0xF001`), e.g. Jcloud JC-A311. Entities over BLE:

| Entity | Type | Description |
|--------|------|-------------|
| Lamp | Switch | Auxiliary LED lamp (DP 11 light); appears once the unit has reported a lamp, not on the encrypted variant yet |
| Child Lock | Switch | Lock physical buttons (DP 3) |
| Detection diagnostic | Sensor | Advertisement metadata (PID, WiFi flag, …) |

Schedules are written with the `scent_assistant.set_schedule` service (DP 4 tasks + DP 15 customize gear).

### Scent Tech / ScentLab (`Scent-…`)

These diffusers hold five independent schedules; each one gets its own set of entities (N = 1–5).

| Entity | Type | Description |
|--------|------|-------------|
| Schedule N | Switch | Schedule enabled |
| Schedule N Start / End | Time | Daily window (cannot cross midnight — split it over two schedules) |
| Schedule N Spray / Pause | Number | Spray and pause seconds (this duty cycle is the intensity) |
| Schedule N Days | Select | Weekdays the schedule runs on |
| Refresh schedules | Button | Re-read the schedules after changing them in the app |

Every change reads the schedule from the device first and writes back only the field you changed. If the device has a password set in the app, enter it during setup.

Schedule changes are successful only when a fresh read-back matches the entire edited record. An acknowledgement alone is not enough. If confirmation is missing or differs, the Home Assistant action reports an error and keeps the last values read from the device, without retrying the write automatically. The device may still have applied an unconfirmed change; refresh and check the schedule before making another change.

---

## &#x2699;&#xFE0F; Services

### `scent_assistant.set_schedule`

Set a complete spray schedule for specific days. Useful for automations.

```yaml
service: scent_assistant.set_schedule
data:
  entity_id: switch.scent_diffuser_power
  days:
    - mon
    - wed
    - fri
  start_time: "08:00"
  end_time: "20:00"
  work_seconds: 15
  pause_seconds: 60
```

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| `entity_id` | No | every diffuser | Any entity of the diffuser to set |
| `days` | Yes | - | List of days: `mon`, `tue`, `wed`, `thu`, `fri`, `sat`, `sun`, or `all` |
| `start_time` | No | device value (Aroma-Link), else `00:00` | Start time (HH:MM) |
| `end_time` | No | device value (Aroma-Link), else `23:59` | End time (HH:MM) |
| `work_seconds` | No | device value (Aroma-Link), else `10` | Spray duration (5-600 seconds) |
| `pause_seconds` | No | device value (Aroma-Link), else `120` | Pause between sprays (5-3600 seconds) |
| `enabled` | No | device value (Aroma-Link), else `true` | Enable or disable the schedule slot |

An Aroma-Link diffuser is skipped in radar mode, when an omitted field has not been read from it yet, or when the start time is after the end time.

Scent Tech / ScentLab and Scentiment diffusers are skipped; Scent Tech uses its Schedule N entities.

---

## &#x1F916; Automation Examples

### Turn on when arriving home

```yaml
automation:
  - alias: "Scent on when home"
    trigger:
      - platform: state
        entity_id: person.your_name
        to: "home"
    action:
      - service: switch.turn_on
        entity_id: switch.scent_diffuser_power
```

### Different schedules for weekdays and weekends

```yaml
automation:
  - alias: "Weekday scent schedule"
    trigger:
      - platform: time
        at: "00:00"
    condition:
      - condition: time
        weekday: [mon, tue, wed, thu, fri]
    action:
      - service: scent_assistant.set_schedule
        data:
          days: [mon, tue, wed, thu, fri]
          start_time: "07:00"
          end_time: "18:00"
          work_seconds: 10
          pause_seconds: 120

  - alias: "Weekend scent schedule"
    trigger:
      - platform: time
        at: "00:00"
    condition:
      - condition: time
        weekday: [sat, sun]
    action:
      - service: scent_assistant.set_schedule
        data:
          days: [sat, sun]
          start_time: "09:00"
          end_time: "22:00"
          work_seconds: 15
          pause_seconds: 60
```

### Turn off at bedtime

```yaml
automation:
  - alias: "Scent off at night"
    trigger:
      - platform: time
        at: "23:00"
    action:
      - service: switch.turn_off
        entity_id: switch.scent_diffuser_power
```

---

## &#x1F527; Troubleshooting

### Diffuser not found in BLE scan

- Make sure no other device is connected to the diffuser via Bluetooth (close the app on your phone)
- Try power-cycling the diffuser
- If your HA device is too far away, consider using an [ESPHome Bluetooth Proxy](https://esphome.io/components/bluetooth_proxy.html)

### Commands sent but diffuser doesn't respond

- Check the HA logs for BLE connection errors
- Try reloading the integration: **Settings > Devices & Services > Scent Assistant > three dots > Reload**
- Power-cycle the diffuser

### Fan switch not available

Fan control is only available via Bluetooth. If you set up the device via Cloud/WiFi, the fan switch will not appear. This is a limitation of the Aroma-Link cloud API.

### BLE range issues

The integration uses connect-on-demand: it briefly connects, sends the command, then disconnects after 10 seconds. If your HA host is too far from the diffuser, consider:

- An [ESPHome Bluetooth Proxy](https://esphome.io/components/bluetooth_proxy.html) (ESP32, ~$5)
- A USB Bluetooth dongle closer to the diffuser

---

## &#x1F4D6; Technical Details

This integration was built by reverse engineering the BLE protocols of both device types. For full protocol documentation, see [PROTOCOL.md](PROTOCOL.md).

| Protocol | Header | Checksum | Features |
|----------|--------|----------|----------|
| Aroma-Link | `A5 AA AC ... C5 CC CA` | XOR | Power, fan, per-day scheduling (5 slots), time sync |
| Tuya BLE (Aroma Buddy) | `55 AA ...` | Sum mod 256 | Power, scheduling (5 setups), time sync |
| Scent Marketing AK | `8F` login (PIN 8888) + `2A`/`4A` schedule | None (length-framed) | Power, Fan, Program, schedule read-back; V2 + V3 variants |
| Aromely Aro Max, Scent Master Pro | `55 <dir> <reg> <type> [len payload]` on FFE0/FFE1/FFE2 | Sum mod 256 | Power, fan, daily schedule (work/pause as u16 seconds); five schedules and Spray Now on `YGZK-XXJ-TJ-…` |
| Scent Tech / ScentLab | `55 AA <len> <cmd> … <chk> 5A` on FFE1 (write + notify) | Negated sum | Power, five schedules (16-byte records), time sync, optional password |
| Aromasound | `AA <cmd> <8 bytes> FF <crc>` on AE01, replies on AE02 | CRC-8/MAXIM | Mist (on, intensity, timer, mode), RGB / warm-white lamp, time sync |
| AI-Diffuser | JSON envelope carrying a 24-byte `FE EF … EF FF` frame on Telink `2B10` (write + notify) | None (fixed length) | Power, active schedule slot, time sync, oil |

---

## &#x1F91D; Contributing

Contributions are welcome! If you have a diffuser that uses the Aroma-Link or Aroma Buddy app and can help test, please [open an issue](https://github.com/mr-sparks/scent-assistant/issues).

---

## &#x1F4DC; License

[MIT](LICENSE)

The Scent Tech / ScentLab support builds on [@alexlewer](https://github.com/alexlewer)'s protocol analysis and [ScentLab BLE](https://github.com/alexlewer/scentlab-ble) integration (MIT, © 2026 Alex Lewer) and on [@marzliak](https://github.com/marzliak)'s live capture of the Scent Tech app.
