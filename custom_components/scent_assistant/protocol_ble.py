"""BLE protocol implementations for Tuya and Aroma-Link diffusers."""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from dataclasses import asdict, dataclass, field, replace

from .const import (
    DEFAULT_WORK_DURATION, DEFAULT_PAUSE_DURATION,
    DeviceType,
    SERVICE_UUID, CHAR_WRITE_UUID, CHAR_NOTIFY_UUID,
    SCENTIMENT_SERVICE_UUID, SCENTIMENT_CHAR_WRITE_UUID, SCENTIMENT_CHAR_NOTIFY_UUID,
    SCENTIMENT_CHARGE_STATES, SCENTIMENT_BATTERY_FULL_CODE,
    AROMELY_AF30_EXCLUDED_NAME_PREFIXES,
    SM_AK_SERVICE_UUID, SM_AK_CHAR_UUID,
    SM_AK_CMD_QUERY_INFO, SM_AK_CMD_PROBE, SM_AK_CMD_QUERY_DEVICE_TYPE,
    SM_AK_CMD_TIME_SYNC, SM_AK_CMD_DEVICE_NAME, SM_AK_CMD_DEVICE_LABEL,
    SM_AK_CMD_OIL_NAME, SM_AK_CMD_OIL_AMOUNT, SM_AK_CMD_CONTROL_STATE,
    SM_AK_CMD_SCHEDULE_V2, SM_AK_CMD_SCHEDULE_V3,
    SM_AK_CMD_READ_SCHEDULE_V2, SM_AK_CMD_READ_DEVICE_TYPE,
    SM_AK_CMD_READ_DEVICE_NAME, SM_AK_CMD_READ_DEVICE_LABEL,
    SM_AK_CMD_READ_FIRMWARE, SM_AK_CMD_READ_EQUIPMENT,
    SM_AK_CMD_V3_READ_NAME, SM_AK_CMD_V3_READ_SCHEDULES,
    SM_AK_CMD_V3_READ_SLOT, SM_AK_CMD_V3_READ_LABEL,
    SM_AK_CMD_V3_READ_OIL, SM_AK_CMD_V3_READ_OIL_INFO, SM_AK_CMD_V3_READ_FIRMWARE,
    SM_AK_CMD_V3_READ_CONTROL, SM_AK_CMD_V3_READ_MODEL,
    SM_AK_CMD_V3_READ_GRADE_TABLE, SM_AK_RESP_GRADE_TABLE,
    SM_AK_V3_PRIMARY_ENDPOINT,
    SM_AK_RESP_SCHEDULE_V3, SM_AK_RESP_DEVICE_NAME_V3,
    SM_AK_RESP_LABEL_V3, SM_AK_RESP_MODEL_V3,
    SM_AK_CTRL_BIT_ONOFF, SM_AK_CTRL_BIT_FAN, SM_AK_CTRL_BIT_DEMO,
    SM_AK_CTRL_BIT_RESERVED, SM_AK_CTRL_BIT_LAMP, SM_AK_CTRL_BIT_LOCK,
    SM_AK_LOGIN_PRIMARY, SM_AK_LOGIN_SECONDARY_V3,
    SM_AK_OPCODE_LOGIN_RESPONSE, SM_AK_V3_COMMIT,
    SM_AK_V3_FAN_ON, SM_AK_V3_FAN_OFF, SM_AK_V3_CY_FAN_OFF, SM_AK_LOGIN_TAG_CY,
    SM_AK_V3_SLOT_WEEKEND, SM_AK_V3_SLOT_WEEKDAY,
    SM_AK_DAY_MASK_WEEKDAYS, SM_AK_DAY_MASK_WEEKEND, SM_AK_DAY_MASK_DAILY,
    SM_GW_SERVICE_UUID, SM_GW_NOTIFY_UUID, SM_GW_WRITE_UUID,
    SM_MFR_ID_AK, SM_MFR_ID_GW, SM_MFR_ID_GW_ALT,
    SM_GW_FLAG_WIFI, SM_GW_FLAG_CELLULAR,
    SM_AK_FLAG_HEARTBEAT, SM_AK_HEARTBEAT_BYTES,
    SM_GW_FRAME_HEADER, SM_GW_TYPE_BINARY, SM_GW_TYPE_TEXT, SM_GW_CHUNK_SIZE,
    SM_GW_TYPE_BOOL, SM_GW_TYPE_LOCK,
    SM_GW_LEN_NAME, SM_GW_LEN_REMARK,
    SM_GW_MODE_INTERVAL, SM_GW_MODE_NONE, SM_GW_MODE_QUICK,
    SM_GW_DP_POWER, SM_GW_DP_FAN, SM_GW_DP_LOCK, SM_GW_DP_MODE_TASKS,
    SM_GW_DP_VERSION, SM_GW_DP_NAME, SM_GW_DP_OIL, SM_GW_DP_LIGHT,
    SM_GW_DP_BATTERY, SM_GW_DP_PASSWORD, SM_GW_DP_FIXED_GEAR,
    SM_GW_DP_CUSTOMIZE_GEAR, SM_GW_DP_REMARK,
    SM_GW_PASSWORD_MARKER, SM_GW_PASSWORD_OK_BYTE,
    SM_GW_INIT_PACKET, SM_GW_HEARTBEAT_HEX, SM_GW_XOR_DICT,
    SM_GW_TASK_LEN, SM_GW_GRADE_CUSTOM, SM_GW_TASK_TRAILER,
    SM_GW_GEAR_LEN, SM_GW_GEAR_DEFAULT_LIMITS,
    AROMELY_SERVICE_UUID, AROMELY_CHAR_WRITE_UUID, AROMELY_CHAR_NOTIFY_UUID,
    AROMELY_ADV_SERVICE_UUID,
    SCENT_TECH_SERVICE_UUID, SCENT_TECH_CHAR_UUID,
    SCENT_TECH_HEADER, SCENT_TECH_TRAILER,
    SCENT_TECH_CMD_TIME_SYNC, SCENT_TECH_CMD_CONTROL,
    SCENT_TECH_CMD_READ_TIMERS, SCENT_TECH_CMD_ENQUIRY,
    SCENT_TECH_CMD_WRITE_TIMER, SCENT_TECH_CMD_PW_QUERY,
    SCENT_TECH_CMD_PW_SUBMIT, SCENT_TECH_CMD_CAPABILITY,
    SCENT_TECH_RESP_STATE, SCENT_TECH_RESP_TIMERS,
    SCENT_TECH_RESP_WRITE_TIMER, SCENT_TECH_RESP_PW_QUERY,
    SCENT_TECH_RESP_PW_SUBMIT, SCENT_TECH_ACTION_POWER,
    SCENT_TECH_TIMER_RECORD_SIZE,
    AFT_SERVICE_UUID, AFT_CHAR_WRITE_UUID, AFT_CHAR_NOTIFY_UUID,
    AFT_ADV_SERVICE_UUIDS, AFT_HEADER_WRITE, AFT_HEADER_NOTIFY,
    AFT_CMD_TIME, AFT_CMD_WORK_MODE, AFT_CMD_FAN, AFT_CMD_POWER,
    AFT_CMD_TEST_SPRAY, AFT_CMD_RESET_OIL, AFT_CMD_DEVICE_INFO,
    AFT_CMD_WORK_MODE_INFO, AFT_CMD_CHECK_PIN, AFT_DEFAULT_PIN,
    AFT_SLOT_COUNT, AFT_DURATION_STEP,
    SCENT_TECH_WEEKDAY_ANY,
    AIOT_MFR_ID, AIOT_CMD_BIND, AIOT_CMD_LOGIN, AIOT_CMD_WRITE_TIMER,
    AIOT_RESP_HELLO, AIOT_RESP_BIND, AIOT_RESP_LOGIN, AIOT_RESP_WRITE_TIMER,
    AIOT_RESP_CONTROL, AIOT_RESP_STATE_BATTERY,
    AIOT_ACK_HELLO, AIOT_ACK_STATE_MAINS, AIOT_ACK_STATE_BATTERY,
    AIOT_ACTION_FAN, AIOT_TIMER_RECORD_SIZE, AIOT_TIMER_MODES,
    AIOT_DEFAULT_TIMER_MODE,
    AROMELY_FRAME_HEADER, AROMELY_DIR_WRITE, AROMELY_DIR_NOTIFY,
    AROMELY_TYPE_READ, AROMELY_TYPE_DATA,
    AROMELY_REG_TIME, AROMELY_REG_SCHED_WRITE, AROMELY_REG_FAN,
    AROMELY_REG_SESSION, AROMELY_REG_POWER, AROMELY_REG_NAME,
    AROMELY_REG_LABEL, AROMELY_REG_SCHED1,
    AROMELY_MULTI_SLOT_NAME_PREFIXES, AROMELY_SLOTS, AROMELY_REG_ENABLE_1,
    AROMELY_REG_SCHED_BLOCK, AROMELY_REG_SCHED_ALL, AROMELY_REG_NOTE,
    AROMELY_RECORD_SIZE, AROMELY_BLOCK_BYTES, AROMELY_DAYS,
    AI_DIFFUSER_SERVICE_UUID, AI_DIFFUSER_CHAR_UUID, AI_DIFFUSER_ADV_SERVICE_UUIDS,
    AI_DIFFUSER_CMD_STATUS, AI_DIFFUSER_CMD_GEAR, AI_DIFFUSER_CMD_CUSTOM,
    AI_DIFFUSER_CMD_HARDWARE, AI_DIFFUSER_CMD_WEEK, AI_DIFFUSER_CMD_OIL,
    AI_DIFFUSER_SUB_TIME, AI_DIFFUSER_SUB_POWER, AI_DIFFUSER_SUB_SLOT,
    AI_DIFFUSER_SUB_WEEK, AI_DIFFUSER_SUB_OIL, AI_DIFFUSER_SLOTS,
    AROMASOUND_SERVICE_UUID, AROMASOUND_CHAR_WRITE_UUID, AROMASOUND_CHAR_NOTIFY_UUID,
    AROMASOUND_FRAME_HEADER, AROMASOUND_FRAME_TRAILER,
    AROMASOUND_CMD_LIGHT_QUERY, AROMASOUND_CMD_COLOR_LIGHT, AROMASOUND_CMD_WARM_LIGHT,
    AROMASOUND_CMD_LIGHT_MODE, AROMASOUND_CMD_RGB, AROMASOUND_CMD_COLOR_BRIGHTNESS,
    AROMASOUND_CMD_WARM_BRIGHTNESS, AROMASOUND_CMD_MIST, AROMASOUND_CMD_MIST_QUERY,
    AROMASOUND_CMD_TIME, AROMASOUND_MIST_TIMERS, AROMASOUND_MODELS,
    AROMASOUND_WARM_BRIGHTNESS_MIN, AromasoundModel, aromasound_model,
    BLE_NAME_PATTERNS,
    AL_NAME_CODES,
    TUYA_HEADER, TUYA_VERSION,
    TUYA_CMD_DP_WRITE, TUYA_CMD_DP_REPORT, TUYA_CMD_QUERY, TUYA_CMD_TIME_SYNC,
    TUYA_DP_TYPE_BOOL, TUYA_DP_TYPE_RAW,
    TUYA_DP_POWER, TUYA_DP_SCHEDULE,
    AL_HEADER, AL_TRAILER,
    AL_CMD_QUERY, AL_CMD_STATUS, AL_CMD_WRITE,
    AL_SUB_POWER, AL_SUB_FAN, AL_SUB_SCHEDULE, AL_SUB_TIME_SYNC, AL_SUB_DEVICE_INFO,
    AL_SUB_QUERY_SCHEDULES, AL_SUB_OIL_LEVEL, AL_SUB_ALL_WORK_INFO,
    AL_SUB_WORK_INFO, AL_SUB_WORK_FREQUENCY, AL_RX_BUFFER_MAX,
    AL_SUB_OIL_DETECT, AL_SUB_RADAR_MODE, AL_SUB_RADAR_SETTINGS,
    AL_FAN_ON_VALUE, AL_FAN_OFF_VALUE,
    AL_SLOT_DISABLED,
    AL_PHASE_IDLE, AL_PHASE_SPRAYING, AL_PHASE_PAUSED,
)

import json
import random
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bleak.backends.scanner import AdvertisementData

_LOGGER = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Shared data structures
# ---------------------------------------------------------------------------

@dataclass
class DiffuserState:
    """Represents the current state of a diffuser."""

    power: bool | None = None
    fan: bool | None = None            # Aroma-Link only
    # Aroma-Link capability flag from the 0A frame. None = not reported
    # (yet); only an explicit False hides the fan switch.
    has_fan: bool | None = None
    # Same for the battery (0A payload[31]); False skips the sensor.
    has_battery: bool | None = None
    # Aroma-Link 52/53 0A capability flags; None = not reported.
    has_weight: bool | None = None
    has_lamp: bool | None = None
    has_ota: bool | None = None
    has_oil_detect: bool | None = None
    has_oil_percent: bool | None = None
    has_radar: bool | None = None
    # Aroma-Link 52/53 1D: True where the app shows "oil insufficient".
    oil_low: bool | None = None
    # Aroma-Link 0A radar mode (0 app, 1 radar), level (1 Min..5 Max, 0 none).
    radar_mode: int | None = None
    radar_level: int | None = None
    # Aroma-Link 52 21: (minutes, people, work_s, pause_s), index = level - 1.
    radar_settings: list | None = None
    phase: str = "unknown"             # "off", "idle", "spraying", "paused"
    work_seconds: int = 0
    pause_seconds: int = 0
    # Scentiment-only
    level: int | None = None           # spray intensity 1-3
    battery: int | None = None         # battery percent
    charge_state: str | None = None    # "discharging" / "charging" / "full"
    rgb_on: bool | None = None         # RGB LED on/off
    rgb_color: tuple[int, int, int] | None = None  # (r, g, b) 0-255
    start_hour: int = 0
    start_minute: int = 0
    end_hour: int = 23
    end_minute: int = 59
    # Aroma-Link "all work info" (52 0A) — live countdown of the current
    # spray / pause phase in seconds. While idle the firmware reports the
    # configured durations instead of a countdown.
    work_remaining: int | None = None
    pause_remaining: int | None = None
    # Aroma-Link 0A bytes 6-12: device clock.
    device_clock: datetime | None = None
    # Scent Marketing GW-only
    lock: bool | None = None           # child-lock state
    oil_remaining: int | None = None   # percent 0-100
    # AK V3 oil block (@Mins95's #18 decode)
    oil_current_ml: int | None = None
    oil_max_ml: int | None = None
    oil_consumption_mlh: float | None = None
    oil_days_remaining: int | None = None
    # AK V3 schedule mode: True = Custom (work/pause honoured), False =
    # Level (device grade table). None until first read.
    schedule_custom_mode: bool | None = None
    # AK V3 Level grade table: per-level (work_s, pause_s) the device uses in
    # Level mode, pushed as a 0x47 frame in response to C3 (@Mins95's #8
    # decode). Index = intensity - 1. None until read. Used to compute oil
    # days-remaining in Level mode (Custom mode has the live work/pause).
    grade_table: list | None = None
    light_on: bool | None = None       # auxiliary LED state
    device_name: str | None = None     # user-set device name (DP 6)
    password_required: bool | None = None  # GW / Scent Tech device demands password auth
    # Scent Tech: the device's timer records keyed by 1-based slot, as
    # last read from a 0x88 frame. None until the first read.
    timer_slots: dict[int, "ScentTechTimer"] | None = None
    # AK/GW firmware version; Aroma-Link 52 0D bleVersion.
    firmware_version: str | None = None
    # Scent Marketing AK family — spray intensity bundled into schedule
    # writes. Per @Mins95's captures the V2 firmware accepts 0-10 and the
    # V3 firmware accepts 0-20; we clamp on send and let the AK protocol
    # use this value as the LL field when (re)building schedule frames.
    intensity: int | None = None
    # Day-of-week mask for the active schedule slot. Bit layout matches
    # the AK schedule frame: bit 0 = Sun, bit 1 = Mon, ..., bit 6 = Sat.
    # Read back from the device on connect (V2: 8301-8305, V3: C5/4A);
    # used as the DD field when rebuilding schedule frames so an
    # intensity-only tweak doesn't lose the user's day pattern.
    weekday_mask: int | None = None
    # Slot index of the currently active schedule on the device (only
    # meaningful for V2 where multiple slots may exist; V3 effectively
    # has slots 04/05 keyed to weekend/weekday).
    schedule_slot: int | None = None
    # V3-only "scene label" the user assigned via the official app
    # (e.g. "Evasion"). Surfaced in the device info on read-back.
    device_label: str | None = None
    # AK V3 model code (e.g. "A305M"); Aroma-Link 52 0D hostName.
    model_code: str | None = None
    # Whether the device's active program/schedule is currently set to
    # run. Distinct from `power` on V3 — a V3 diffuser can be powered
    # on with the program disabled, in which case it won't spray even
    # though Power+Fan look active. On V2 this duplicates `power`
    # because V2 firmware only has the one toggle.
    schedule_enabled: bool | None = None
    # Aroma-Link 52 15: 7 days (Mon..Sun) x 5 slot dicts, raw flag byte kept.
    week_slots: list | None = None
    # Aroma-Link 52/53 0A [21], 53 09 [11]: air pump on/off (the app's
    # airPump switch). Not the slot level — see slot_level.
    air_pump: int | None = None
    # Aroma-Link slot flag high nibble from 52 06 / 52 15: the app's
    # consistenceLevel (1-based concentration), written back unchanged.
    slot_level: int | None = None
    # Aroma-Link 0A [47..48]: deviceCode.
    device_code: int | None = None
    # Aromasound (Lilywood): mist shut-off timer index (AROMASOUND_MIST_TIMERS)
    # and intermittent ("15 s on / off") mode; the intensity uses `level`.
    mist_timer: int | None = None
    mist_intermittent: bool | None = None
    # Aromasound light: one lamp that is either colour (RGB, uses rgb_on /
    # rgb_color) or warm white. True = colour mode.
    light_color_mode: bool | None = None
    color_brightness: int | None = None   # 0-100
    warm_brightness: int | None = None    # 20-255


@dataclass
class ScheduleSlot:
    """A single schedule time slot."""

    start_hour: int = 0
    start_minute: int = 0
    end_hour: int = 0
    end_minute: int = 0
    enabled: bool = False
    work_seconds: int = 10
    pause_seconds: int = 120
    # Aroma-Link slot flag high nibble (consistenceLevel, 1-based).
    concentration: int = 1


@dataclass
class ScheduleSetup:
    """A complete schedule setup (ShinePick: per-index, Aroma-Link: per-day)."""

    index: int = 0
    weekday_mask: int = 0x7F
    enabled: bool = False
    start_hour: int = 0
    start_minute: int = 0
    end_hour: int = 0
    end_minute: int = 0
    work_seconds: int = 10
    pause_seconds: int = 120
    slots: list[ScheduleSlot] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------

class BleProtocol(ABC):
    """Base class for diffuser BLE protocols."""

    device_type: DeviceType

    # Per-protocol BLE characteristic UUIDs (defaults to FFF0 family used by
    # Tuya BLE and Aroma-Link). Override for devices with different GATT layout.
    service_uuid: str = SERVICE_UUID
    write_char_uuid: str = CHAR_WRITE_UUID
    notify_char_uuid: str = CHAR_NOTIFY_UUID

    # Whether HA should connect and re-run refresh_state() on a timer.
    # Opt-in per family rather than global: a periodic connect is only
    # worth it when the protocol has telemetry that is *query-only*, and
    # it's actively harmful on firmwares that beep on every read query
    # (one AK V3 variant does, #8).
    periodic_refresh: bool = False

    @abstractmethod
    def build_power(self, on: bool) -> bytes:
        """Build power on/off command."""

    def build_time_sync(self, now: datetime | None = None) -> bytes | None:
        """Build time synchronisation command. Return None if not supported."""
        return None

    @abstractmethod
    def build_query(self) -> bytes:
        """Build status query command."""

    @abstractmethod
    def parse_notification(self, data: bytes) -> dict:
        """Parse a notification from the device. Returns dict of state updates."""

    def wire_chunks(self, frame: bytes) -> list[bytes]:
        """Split a command into on-wire chunks.

        Most protocols send a command as a single GATT write. The Scent
        Marketing GW family overrides this to apply 18-byte chunking with
        a per-chunk (nonce, seq) header.
        """
        return [frame]

    def supports_fan(self) -> bool:
        """Whether this device has a fan control."""
        return False

    def supports_power(self) -> bool:
        """Whether this device has a power switch of its own."""
        return True


# ---------------------------------------------------------------------------
# Tuya BLE (ShinePick QT-I300)
# ---------------------------------------------------------------------------

class TuyaBleProtocol(BleProtocol):
    """Tuya BLE protocol for ShinePick-style diffusers."""

    device_type = DeviceType.TUYA_BLE

    @staticmethod
    def _checksum(data: bytes) -> int:
        return sum(data) & 0xFF

    @staticmethod
    def _build_packet(cmd: int, payload: bytes) -> bytes:
        pkt = bytes([
            0x55, 0xAA, TUYA_VERSION, cmd,
            (len(payload) >> 8) & 0xFF,
            len(payload) & 0xFF,
        ]) + payload
        return pkt + bytes([TuyaBleProtocol._checksum(pkt)])

    @staticmethod
    def _build_dp_bool(dp_id: int, value: bool) -> bytes:
        payload = bytes([dp_id, TUYA_DP_TYPE_BOOL, 0x00, 0x01, 0x01 if value else 0x00])
        return TuyaBleProtocol._build_packet(TUYA_CMD_DP_WRITE, payload)

    def build_power(self, on: bool) -> bytes:
        return self._build_dp_bool(TUYA_DP_POWER, on)

    def build_query(self) -> bytes:
        return self._build_packet(TUYA_CMD_QUERY, b"")

    def build_time_sync(self, now: datetime | None = None) -> bytes:
        if now is None:
            now = datetime.now()
        payload = bytes([
            0x01,                   # sub-type
            now.year % 100,
            now.month,
            now.day,
            now.hour,
            now.minute,
            now.second,
            now.isoweekday(),       # 1=Mon .. 7=Sun
        ])
        return self._build_packet(TUYA_CMD_TIME_SYNC, payload)

    def build_schedule(self, setups: list[ScheduleSetup]) -> bytes:
        """Build DP18 schedule write with up to 5 setups (55 bytes raw)."""
        raw = bytearray()
        for i in range(5):
            if i < len(setups):
                s = setups[i]
                raw.append(s.index)
                raw.append(s.weekday_mask)
                raw.append(s.start_hour)
                raw.append(s.start_minute)
                raw.append(s.end_hour)
                raw.append(s.end_minute)
                raw.append(1 if s.enabled else 0)
                raw.append((s.work_seconds >> 8) & 0xFF)
                raw.append(s.work_seconds & 0xFF)
                raw.append((s.pause_seconds >> 8) & 0xFF)
                raw.append(s.pause_seconds & 0xFF)
            else:
                raw.extend([i, 0x7F, 0, 0, 0, 0, 0, 0, 15, 0, 15])

        dp_payload = bytes([TUYA_DP_SCHEDULE, TUYA_DP_TYPE_RAW, 0x00, len(raw)]) + bytes(raw)
        return self._build_packet(TUYA_CMD_DP_WRITE, dp_payload)

    def parse_notification(self, data: bytes) -> dict:
        """Parse Tuya DP report notifications."""
        result: dict = {}

        if len(data) < 7 or data[0:2] != TUYA_HEADER:
            return result

        cmd = data[3]
        payload = data[6:-1]  # skip header(2) + ver(1) + cmd(1) + len(2), trim checksum

        if cmd != TUYA_CMD_DP_REPORT or len(payload) < 4:
            return result

        dp_id = payload[0]
        dp_type = payload[1]
        value_len = (payload[2] << 8) | payload[3]
        value_data = payload[4:4 + value_len]

        if dp_id == TUYA_DP_POWER and dp_type == TUYA_DP_TYPE_BOOL and value_len == 1:
            result["power"] = value_data[0] == 1
            result["phase"] = "idle" if result["power"] else "off"

        elif dp_id == TUYA_DP_SCHEDULE and dp_type == TUYA_DP_TYPE_RAW and value_len == 55:
            setups = []
            for i in range(5):
                off = i * 11
                setups.append(ScheduleSetup(
                    index=value_data[off],
                    weekday_mask=value_data[off + 1],
                    start_hour=value_data[off + 2],
                    start_minute=value_data[off + 3],
                    end_hour=value_data[off + 4],
                    end_minute=value_data[off + 5],
                    enabled=value_data[off + 6] == 1,
                    work_seconds=(value_data[off + 7] << 8) | value_data[off + 8],
                    pause_seconds=(value_data[off + 9] << 8) | value_data[off + 10],
                ))
            result["schedules"] = setups

            # Use first enabled setup for current work/pause
            for s in setups:
                if s.enabled:
                    result["work_seconds"] = s.work_seconds
                    result["pause_seconds"] = s.pause_seconds
                    break

        return result


# ---------------------------------------------------------------------------
# Aroma-Link custom protocol
# ---------------------------------------------------------------------------

class AromaLinkBleProtocol(BleProtocol):
    """Custom BLE protocol for Aroma-Link diffusers."""

    device_type = DeviceType.AROMA_LINK
    # Oil level (52 1E) and the work-info block (52 0A) are answered only
    # on request — the device never pushes them — so without a periodic
    # refresh those sensors freeze at whatever the setup query returned.
    periodic_refresh = True

    def __init__(self) -> None:
        # Multi-notification reassembly. Frames longer than the link MTU
        # (20 bytes by default) arrive split; the header `A5 AA AC` marks
        # a new frame and the trailer `C5 CC CA` a candidate end, and the
        # XOR byte decides whether that candidate is the real end or just
        # those three bytes occurring inside the payload. The frame has
        # no length field, so the checksum is the only arbiter.
        self._rx_buffer = bytearray()
        # Set on a header; then a bare chunk on an empty buffer is a lost tail.
        self._framed = False
        self._status_seen = False

    @property
    def status_seen(self) -> bool:
        """True once a 52/53 0A frame has been parsed."""
        return self._status_seen

    @staticmethod
    def _phase_from_status(status: int, power: bool) -> str:
        """Map the device's workStatus byte (0 off/idle, 1 spraying, 2 paused)."""
        if not power:
            return "off"
        if status == AL_PHASE_SPRAYING:
            return "spraying"
        if status == AL_PHASE_PAUSED:
            return "paused"
        return "idle"

    @staticmethod
    def _xor_checksum(payload: bytes) -> int:
        result = 0
        for b in payload:
            result ^= b
        return result

    @staticmethod
    def _build_packet(payload: bytes) -> bytes:
        xor = AromaLinkBleProtocol._xor_checksum(payload)
        return AL_HEADER + bytes([xor]) + payload + AL_TRAILER

    @staticmethod
    def write_sub(frame: bytes) -> int | None:
        """Return the sub-command of a 57 write frame, else None."""
        if len(frame) >= 6 and frame[:3] == AL_HEADER and frame[4] == AL_CMD_WRITE:
            return frame[5]
        return None

    def build_power(self, on: bool) -> bytes:
        return self._build_packet(bytes([AL_CMD_WRITE, AL_SUB_POWER, 0x01 if on else 0x00]))

    def build_fan(self, on: bool) -> bytes:
        return self._build_packet(bytes([
            AL_CMD_WRITE, AL_SUB_FAN,
            AL_FAN_ON_VALUE if on else AL_FAN_OFF_VALUE,
        ]))

    def build_radar_mode(self, radar: bool) -> bytes:
        """Build the radar mode write (`57 20`, app: setRadarWorkMode)."""
        return self._build_packet(bytes([AL_CMD_WRITE, AL_SUB_RADAR_MODE, 0x01 if radar else 0x00]))

    def build_radar_settings(self, settings: list) -> bytes:
        """Build `57 21` radar settings (app: getSetRadarSettingPack)."""
        data = bytearray([AL_CMD_WRITE, AL_SUB_RADAR_SETTINGS])
        for minutes, people, work, pause in settings:
            data.extend([
                minutes & 0xFF, people & 0xFF,
                (work >> 8) & 0xFF, work & 0xFF,
                (pause >> 8) & 0xFF, pause & 0xFF,
            ])
        return self._build_packet(bytes(data))

    def build_query(self) -> bytes:
        """Status query: the "all work info" register (52 0A).

        Previously this sent READ_WEEK_WORK_TIME (52 15), whose ~320-byte
        reply arrives as 16+ notifications that were never reassembled —
        so every refresh made the device stream a response we could not
        read. 52 0A is what the official app polls every 20 s: on/off,
        phase, remaining times, window and battery in one frame.
        """
        return self._build_packet(bytes([AL_CMD_QUERY, AL_SUB_ALL_WORK_INFO]))

    def build_work_frequency_query(self, weekday: int) -> bytes:
        """READ_WORK_FREQUENCY for one weekday (0 = Sun … 6 = Sat).

        Reply: `52 06 <weekday>` then five slots of
        `<work u16> <pause u16> <level<<4 | enabled>`: the configured
        durations, as opposed to the countdowns in 53 09 / 52 0A.
        Mirrors the app's getWorkFrePack().
        """
        return self._build_packet(bytes([AL_CMD_QUERY, AL_SUB_WORK_FREQUENCY, weekday & 0xFF]))

    def build_device_info_query(self) -> bytes:
        """Build the device info query (`52 0D`, app: getDeviceInfoPack)."""
        return self._build_packet(bytes([AL_CMD_QUERY, AL_SUB_DEVICE_INFO]))

    def build_oil_query(self) -> bytes:
        """Read the liquid/oil level register (`52 1E`).

        The device only reports the level on demand, so this is sent
        alongside the status query on each full read when the 0A flags
        allow it. The reply is
        parsed below into `oil_remaining`.
        """
        return self._build_packet(bytes([AL_CMD_QUERY, AL_SUB_OIL_LEVEL]))

    def build_oil_detect_query(self) -> bytes:
        """Build the low-oil query (`52 1D`, app: getOjiDetectPackByDetection)."""
        return self._build_packet(bytes([AL_CMD_QUERY, AL_SUB_OIL_DETECT]))

    def build_week_schedule_query(self) -> bytes:
        """Build READ_WEEK_WORK_TIME (`52 15`, app: getAllWorkTimePack)."""
        return self._build_packet(bytes([AL_CMD_QUERY, AL_SUB_QUERY_SCHEDULES]))

    def build_radar_query(self) -> bytes:
        """Build the radar query (`52 21`, app: readRadarWorkSetting)."""
        return self._build_packet(bytes([AL_CMD_QUERY, AL_SUB_RADAR_SETTINGS]))

    def build_all_work_query(self) -> bytes:
        """Read the "all work info" register (`52 0A`).

        Port of the app's READ_ALL_WORK_INFO. The response carries the
        remaining work / pause seconds plus battery and capability
        flags — see the parser branch below.
        """
        return self._build_packet(bytes([AL_CMD_QUERY, AL_SUB_ALL_WORK_INFO]))

    def build_time_sync(self, now: datetime | None = None) -> bytes:
        if now is None:
            now = datetime.now()
        payload = bytes([
            AL_CMD_WRITE, AL_SUB_TIME_SYNC,
            (now.year >> 8) & 0xFF, now.year & 0xFF,
            now.month, now.day,
            now.hour, now.minute, now.second,
            now.isoweekday(),
        ])
        return self._build_packet(payload)

    def build_schedule(self, weekday_mask: int, slots: list[ScheduleSlot]) -> bytes:
        """Build schedule write for specific day(s).

        Args:
            weekday_mask: Bitmask of days to apply (bit0=Mon .. bit6=Sun).
            slots: Up to 5 time slots. Missing slots filled with disabled defaults.
        """
        data = bytearray([weekday_mask])
        pad_flags = (slots[0].concentration << 4) if slots else AL_SLOT_DISABLED

        for i in range(5):
            if i < len(slots):
                s = slots[i]
                data.extend([
                    s.start_hour, s.start_minute,
                    s.end_hour, s.end_minute,
                    (s.concentration << 4) | (1 if s.enabled else 0),
                    (s.work_seconds >> 8) & 0xFF, s.work_seconds & 0xFF,
                    (s.pause_seconds >> 8) & 0xFF, s.pause_seconds & 0xFF,
                ])
            else:
                data.extend([
                    0, 0, 0, 0,          # 00:00 - 00:00
                    pad_flags,
                    0x00, 0x0A,          # work = 10
                    0x00, 0x78,          # pause = 120
                ])

        return self._build_packet(bytes([AL_CMD_WRITE, AL_SUB_SCHEDULE]) + bytes(data))

    def supports_fan(self) -> bool:
        return True

    def ring_hex(self, data: bytes) -> str:
        """Return ring hex with a 52 0D IMEI masked; call before parsing."""
        info = bytes([AL_CMD_QUERY, AL_SUB_DEVICE_INFO])
        keep = len(data)
        if data[:3] == AL_HEADER:
            if data[4:6] == info:
                # IMEI: frame bytes 48-62.
                keep = 48
        elif self._rx_buffer and (self._rx_buffer + data)[4:6] == info:
            # Masked whole: offsets are unknown after a lost chunk.
            keep = 0
        elif self._framed and not self._rx_buffer:
            # Header lost: _feed drops this chunk, which may hold a 52 0D IMEI.
            keep = 0
        return data[:keep].hex() + "xx" * len(data[keep:])

    def _feed(self, data: bytes) -> bytes | None:
        """Accumulate one notification; return a complete, checksum-valid frame or None."""
        buf = self._rx_buffer
        if data[:3] == AL_HEADER:
            # A header always starts a new frame; whatever was buffered
            # is a stale partial (device reset mid-frame, missed packet).
            buf.clear()
            self._framed = True
        elif not buf:
            if self._framed:
                return None
            # Unframed data with nothing pending — some firmwares emit
            # bare payloads; hand it through unchanged as before.
            return bytes(data)
        buf += data
        if len(buf) > AL_RX_BUFFER_MAX:
            buf.clear()
            return None
        if len(buf) >= 8 and buf[-3:] == AL_TRAILER:
            frame = bytes(buf)
            if self._xor_checksum(frame[4:-3]) == frame[3]:
                buf.clear()
                return frame
            # Trailer bytes inside the payload — not the end yet.
        return None

    def reset_rx(self) -> None:
        """Drop a partial frame left from the previous link."""
        self._rx_buffer.clear()

    def parse_notification(self, data: bytes) -> dict:
        """Parse Aroma-Link notification packets."""
        result: dict = {}

        frame = self._feed(bytes(data))
        if frame is None:
            return result

        # Strip header/trailer if present
        if frame[:3] == AL_HEADER and frame[-3:] == AL_TRAILER:
            payload = frame[4:-3]  # skip header(3) + xor(1), trim trailer(3)
        else:
            payload = frame

        if len(payload) < 2:
            return result

        cmd = payload[0]
        sub = payload[1]

        # Before dispatch, or a 52 1E NACK reads as 78 % oil.
        if cmd in (AL_CMD_QUERY, AL_CMD_WRITE) and payload[2:] == b"NACK":
            result["nack"] = sub
            return result

        # "All work info" (0x0A) — arrives both as a reply to our 52 0A
        # query and as an unsolicited 53 0A push. Layout per the app's
        # handlerAllWorkStatus(); payload[2] is the app's offset i+6:
        #   [2..3] year  [4] month [5] day [6] hh [7] mm [8] ss [9] weekday
        #   [10] fan/lamp nibbles  [11] on/off  [12] work status
        #   [13..14] work remaining (s, u16)  [15..16] pause remaining (s)
        #   [17..18] start HH MM  [19..20] end HH MM  [21] air pump
        #   [22..27] MAC  [28..29] raw oil weight  [30] battery
        #   [31] has-battery flag  [32] has-fan flag  [33..] more flags
        #   [34] has-weight flag  [37] has-lamp flag  [39] has-OTA flag
        #   [41] has-oil-detect flag  [42] has-oil-percent flag
        #   [43] has-radar flag  [44] radar mode  [45] radar level
        #   [47..48] deviceCode (u16)
        # [10]: low nibble fan, read only when the [32] has-fan flag is set.
        # The on/off byte and work status are plain bytes the app reads
        # directly (handlerAllWorkStatus: setOnOff(i+15), setWorkStatus
        # (i+16)), so those are safe and are what keeps the phase honest
        # between pushes — see the 53 09 branch for why that matters.
        if sub == AL_SUB_ALL_WORK_INFO and cmd in (AL_CMD_STATUS, AL_CMD_QUERY):
            self._status_seen = True
            if len(payload) >= 9:
                try:
                    result["device_clock"] = datetime(
                        (payload[2] << 8) | payload[3], payload[4], payload[5],
                        payload[6], payload[7], payload[8],
                    )
                except ValueError:
                    # An impossible date counts as drift; a new object each read.
                    result["device_clock"] = datetime(1, 1, 1)
            if len(payload) >= 13:
                result["power"] = payload[11] == 0x01
                result["phase"] = self._phase_from_status(payload[12], result["power"])
            if len(payload) >= 17:
                result["work_remaining"] = (payload[13] << 8) | payload[14]
                result["pause_remaining"] = (payload[15] << 8) | payload[16]
            if len(payload) >= 21:
                result["start_hour"] = payload[17]
                result["start_minute"] = payload[18]
                result["end_hour"] = payload[19]
                result["end_minute"] = payload[20]
            if len(payload) >= 22:
                result["air_pump"] = payload[21]
            # Battery is only meaningful when the has-battery capability
            # flag is set (mains-only devices report 0 there).
            if len(payload) >= 32:
                result["has_battery"] = payload[31] == 1
                if result["has_battery"]:
                    result["battery"] = max(0, min(100, payload[30]))
            # The app hides its fan controls when this flag is 0
            # (DeviceControlActivity: hintFan(getHasFan() == 0)).
            if len(payload) >= 33:
                result["has_fan"] = payload[32] != 0
            if result.get("has_fan"):
                # Low nibble here; the app reads 53 03 the other way round.
                result["fan"] = (payload[10] & 0x0F) == 1
            if len(payload) >= 35:
                result["has_weight"] = payload[34] == 1
            if len(payload) >= 38:
                result["has_lamp"] = payload[37] == 1
            if len(payload) >= 40:
                result["has_ota"] = payload[39] == 1
            if len(payload) >= 42:
                result["has_oil_detect"] = payload[41] == 1
            if len(payload) >= 43:
                result["has_oil_percent"] = payload[42] == 1
            if len(payload) >= 44:
                result["has_radar"] = payload[43] == 1
            if result.get("has_radar") and len(payload) >= 45:
                result["radar_mode"] = payload[44]
            if result.get("has_radar") and len(payload) >= 46:
                result["radar_level"] = payload[45]
            if len(payload) >= 49:
                result["device_code"] = (payload[47] << 8) | payload[48]
            return result

        if sub == AL_SUB_OIL_DETECT and cmd in (AL_CMD_STATUS, AL_CMD_QUERY):
            # `52/53 1D <flag>` (app: lowOjiWarn)
            if len(payload) >= 3:
                result["oil_low"] = {0: False, 1: True}.get(payload[2])
            return result

        if cmd == AL_CMD_STATUS:
            if sub == AL_SUB_POWER and len(payload) >= 3:
                result["power"] = payload[2] == 0x01
                if not result["power"]:
                    result["phase"] = "off"

            elif sub == AL_SUB_FAN and len(payload) >= 3:
                result["fan"] = (payload[2] >> 4) != 0

            elif sub == AL_SUB_WORK_INFO and len(payload) >= 11:
                # Work-info push. Per the app's parseWorkInfo():
                #   [2] workStatus  [3..4] workRemainTime  [5..6] pauseRemainTime
                #   [7..8] start HH MM  [9..10] end HH MM  [11] airPump
                # Bytes 3..6 are the live *countdowns*, not the configured
                # durations — v1.0.0 through v1.2.2 stored them in
                # work_seconds/pause_seconds, which happened to look right
                # because the device pushes this frame right after a
                # schedule write, when remaining == configured. The
                # configured values come from 52 06 instead.
                result["phase"] = self._phase_from_status(payload[2], True)
                result["work_remaining"] = (payload[3] << 8) | payload[4]
                result["pause_remaining"] = (payload[5] << 8) | payload[6]
                result["start_hour"] = payload[7]
                result["start_minute"] = payload[8]
                result["end_hour"] = payload[9]
                result["end_minute"] = payload[10]
                if len(payload) >= 12:
                    result["air_pump"] = payload[11]

        elif cmd == AL_CMD_QUERY and sub == AL_SUB_DEVICE_INFO and len(payload) >= 42:
            # `52 0D <hostName 20> <bleVersion 20> <caps> <netType> <IMEI 15>`
            host = payload[2:22].replace(b"\x00", b"").decode("utf-8", errors="replace").strip()
            version = payload[22:42].replace(b"\x00", b"").decode("utf-8", errors="replace").strip()
            if host:
                result["model_code"] = host
            if version:
                result["firmware_version"] = version
            # Frame hex with the IMEI masked, for the diagnostics ring.
            masked = payload[:44].hex() + "xx" * len(payload[44:59]) + payload[59:].hex()
            if len(frame) > len(payload):
                masked = frame[:4].hex() + masked + frame[-3:].hex()
            result["masked_frame_hex"] = masked

        elif cmd == AL_CMD_QUERY and sub == AL_SUB_WORK_FREQUENCY and len(payload) >= 8:
            # `52 06 <weekday>` + 5 × `<work u16> <pause u16> <level<<4|enabled>`
            # (app: handlerWorkFre). Prefer the first enabled slot; fall
            # back to the first slot so a disabled schedule still shows
            # the durations the user last set — same policy as the cloud
            # path.
            slots = []
            for k in range(5):
                base = 3 + 5 * k
                if len(payload) < base + 5:
                    break
                work = (payload[base] << 8) | payload[base + 1]
                pause = (payload[base + 2] << 8) | payload[base + 3]
                enabled = bool(payload[base + 4] & 0x0F)
                slots.append((enabled, work, pause, payload[base + 4] >> 4))
            chosen = next((sl for sl in slots if sl[0]), slots[0] if slots else None)
            if chosen is not None:
                enabled, work, pause, level = chosen
                result["schedule_enabled"] = enabled
                result["slot_level"] = level
                if work > 0:
                    result["work_seconds"] = work
                if pause > 0:
                    result["pause_seconds"] = pause

        elif cmd == AL_CMD_QUERY and sub == AL_SUB_QUERY_SCHEDULES and len(payload) >= 317:
            # `52 15` + 7 days (Mon..Sun) x 5 slots of
            # `<sH sM eH eM> <level<<4|en> <work u16> <pause u16>`
            week = []
            for d in range(7):
                day = []
                for k in range(5):
                    base = 2 + 45 * d + 9 * k
                    flags = payload[base + 4]
                    day.append({
                        "start_hour": payload[base],
                        "start_minute": payload[base + 1],
                        "end_hour": payload[base + 2],
                        "end_minute": payload[base + 3],
                        "flags": flags,
                        "level": flags >> 4,
                        "enabled": bool(flags & 0x0F),
                        "work_seconds": (payload[base + 5] << 8) | payload[base + 6],
                        "pause_seconds": (payload[base + 7] << 8) | payload[base + 8],
                    })
                week.append(day)
            result["week_slots"] = week

        elif cmd == AL_CMD_QUERY and sub == AL_SUB_OIL_LEVEL and len(payload) >= 3:
            # Read-register reply for the liquid level: `52 1E <percent>`.
            # @ndoty's capture showed 0x50 (80) matching the app's 80%, so
            # the byte is a straight 0–100 percentage.
            result["oil_remaining"] = max(0, min(100, payload[2]))

        elif cmd == AL_CMD_QUERY and sub == AL_SUB_RADAR_SETTINGS and len(payload) >= 32:
            # `52 21` + 5 × `<minutes> <people> <work u16> <pause u16>`
            levels = []
            for base in range(2, 32, 6):
                work = (payload[base + 2] << 8) | payload[base + 3]
                pause = (payload[base + 4] << 8) | payload[base + 5]
                levels.append((payload[base], payload[base + 1], work, pause))
            result["radar_settings"] = levels

        elif cmd == AL_CMD_WRITE:
            # Any 57 reply other than NACK is an ACK, including empty data.
            result["ack"] = sub

        return result


# ---------------------------------------------------------------------------
# Aromely Aro Max — 55-framed register protocol (FFE0 service)
# ---------------------------------------------------------------------------

class AromelyAroMaxProtocol(BleProtocol):
    """Aromely Aro Max diffuser.

    Frame layout (decoded from @ahbhimani1's captures, #4):

        55 <dir> <reg> <type> [<len> <payload...>] <checksum>

    `dir` is 0x10 (app->device) or 0x11 (device->app). `type` is 0x00 for
    a bare read request (no length/payload) or 0x05 for a data write /
    response. `checksum` is the sum of every byte after the 0x55 header,
    mod 256.

    The schedule (register 0x01 write / 0xF1 read) carries a day mask,
    start/end time and the work/pause durations as big-endian u16 seconds.
    Power is register 0x11, fan is register 0x06 (the device has three fan
    modes; we expose a plain on/off switch).

    Units of the same firmware that carry five schedules (`YGZK-XXJ-TJ-…`,
    the Scent Master Pro app) are the same protocol with more of the same
    registers: the records live in 0x01..0x05 and their enable flags in
    0x11..0x15, so register 0x11 is schedule 1's flag rather than a power
    switch. Those units have no power or fan register that answers; the
    class reports that through `supports_power()` / `supports_fan()` and
    `slot_count`, decided once from the advertised name.
    """

    device_type = DeviceType.AROMELY_ARO_MAX
    service_uuid = AROMELY_SERVICE_UUID
    write_char_uuid = AROMELY_CHAR_WRITE_UUID
    notify_char_uuid = AROMELY_CHAR_NOTIFY_UUID

    def __init__(self, name: str | None = None) -> None:
        self.slot_count: int = (
            AROMELY_SLOTS
            if (name or "").upper().startswith(AROMELY_MULTI_SLOT_NAME_PREFIXES)
            else 1
        )
        # Schedule the single Start/End/Work/Pause entities follow and the
        # one edits made through them are written to (multi-schedule units).
        self.slot: int = 1

    @property
    def multi_slot(self) -> bool:
        return self.slot_count > 1

    @staticmethod
    def _frame(reg: int, payload: bytes | None) -> bytes:
        """Wrap a register write/read in the 55 envelope with checksum."""
        body = bytearray([AROMELY_DIR_WRITE, reg])
        if payload is None:
            body.append(AROMELY_TYPE_READ)
        else:
            body.append(AROMELY_TYPE_DATA)
            body.append(len(payload) & 0xFF)
            body.extend(payload)
        body.append(sum(body) & 0xFF)
        return bytes([AROMELY_FRAME_HEADER]) + bytes(body)

    # -- handshake / reads ------------------------------------------------

    def build_session_start(self) -> bytes:
        """First frame after connect — the app sends this before anything."""
        return self._frame(AROMELY_REG_SESSION, bytes([0x01]))

    def build_time_sync(self, now: datetime | None = None) -> bytes:
        """Time sync: `00 05 04 <day flag> HH MM SS`, plain binary.

        The day flag is one bit per weekday, Monday = 0x01 up to Sunday
        = 0x40. Both app captures in #4 were taken on a Saturday
        (`20 13 23 20` = 19:35:32, `20 14 14 00` = 20:20:00, matching the
        capture file times), and a Sunday trace in #79 reads
        `40 0E 1F 32` = 14:31:50. Earlier versions took the leading 0x20
        for a constant and the rest for BCD, which set the unit's clock
        to Saturday and to the wrong time of day.
        """
        if now is None:
            now = datetime.now()
        return self._frame(
            AROMELY_REG_TIME,
            bytes([1 << now.weekday(), now.hour, now.minute, now.second]),
        )

    def build_read_queries(self) -> list[bytes]:
        """Read name, label and the slot-1 schedule (incl. enabled flag)."""
        if self.multi_slot:
            # All five schedules in one read, then the note the app shows.
            return [
                self._frame(AROMELY_REG_SCHED_BLOCK, None),
                self._frame(AROMELY_REG_NAME, None),
                self._frame(AROMELY_REG_NOTE, None),
            ]
        return [
            self._frame(AROMELY_REG_NAME, None),
            self._frame(AROMELY_REG_LABEL, None),
            self._frame(AROMELY_REG_SCHED1, None),
        ]

    def build_query(self) -> bytes:
        if self.multi_slot:
            return self._frame(AROMELY_REG_SCHED_BLOCK, None)
        return self._frame(AROMELY_REG_SCHED1, None)

    # -- controls ---------------------------------------------------------

    def build_power(self, on: bool) -> bytes:
        return self._frame(AROMELY_REG_POWER, bytes([0x01 if on else 0x00]))

    def build_fan(self, on: bool) -> bytes:
        # Three device modes (0=off, 1=low, 2=full). The HA switch maps to
        # low/off; "full" is only reachable from the official app for now.
        return self._frame(AROMELY_REG_FAN, bytes([0x01 if on else 0x00]))

    def supports_fan(self) -> bool:
        # Register 0x06 never answers on the multi-schedule units.
        return not self.multi_slot

    def supports_power(self) -> bool:
        # There, 0x11 is schedule 1's enable flag, and writing it runs a
        # spray cycle: a "power" switch on it would fire the diffuser.
        return not self.multi_slot

    def build_schedule(
        self,
        slot: ScheduleSlot,
        weekday_mask: int = 0x7F,
        intensity: int = 0,
    ) -> bytes:
        """Schedule slot-1 write: day mask, window, work/pause (u16 s)."""
        work = max(0, min(0xFFFF, int(slot.work_seconds)))
        pause = max(0, min(0xFFFF, int(slot.pause_seconds)))
        payload = bytes([
            weekday_mask & 0x7F,
            slot.start_hour & 0xFF, slot.start_minute & 0xFF,
            slot.end_hour & 0xFF, slot.end_minute & 0xFF,
            (work >> 8) & 0xFF, work & 0xFF,
            (pause >> 8) & 0xFF, pause & 0xFF,
        ])
        return self._frame(AROMELY_REG_SCHED_WRITE, payload)

    # -- multi-schedule units ---------------------------------------------

    def build_slot_frame(self, slot: int, timer: "ScentTechTimer") -> bytes:
        """Write one schedule record (registers 0x01..0x05).

        The record carries no enable flag; that is `build_slot_enable`.
        """
        work = max(0, min(0xFFFF, int(timer.run_seconds)))
        pause = max(0, min(0xFFFF, int(timer.pause_seconds)))
        start, stop = timer.start_minute, timer.stop_minute
        payload = bytes([
            timer.weekdays & 0x7F,
            (start // 60) & 0xFF, (start % 60) & 0xFF,
            (stop // 60) & 0xFF, (stop % 60) & 0xFF,
            (work >> 8) & 0xFF, work & 0xFF,
            (pause >> 8) & 0xFF, pause & 0xFF,
        ])
        index = max(1, min(AROMELY_SLOTS, int(slot)))
        return self._frame(AROMELY_REG_SCHED_WRITE + index - 1, payload)

    def build_slot_enable(self, slot: int, on: bool) -> bytes:
        """Set the enable flag of one schedule (registers 0x11..0x15)."""
        index = max(1, min(AROMELY_SLOTS, int(slot)))
        return self._frame(AROMELY_REG_ENABLE_1 + index - 1, bytes([0x01 if on else 0x00]))

    @staticmethod
    def programmed(timer: "ScentTechTimer") -> bool:
        """A schedule that holds a program: working seconds and a window.

        Not the day mask: an unused slot can carry one (`01 1F 00 …`).
        """
        return bool(timer.run_seconds) and bool(timer.start_minute or timer.stop_minute)

    # -- parsing ----------------------------------------------------------

    def parse_notification(self, data: bytes) -> dict:
        result: dict = {}
        if (
            len(data) < 6
            or data[0] != AROMELY_FRAME_HEADER
            or data[1] != AROMELY_DIR_NOTIFY
            or data[3] != AROMELY_TYPE_DATA
        ):
            return result
        reg = data[2]
        length = data[4]
        payload = data[5:5 + length]

        if self.multi_slot:
            return self._parse_multi(reg, payload)

        if reg == AROMELY_REG_NAME:
            name = payload.lstrip(b"\x00").decode("utf-8", "replace").strip()
            if name:
                result["device_name"] = name
        elif reg == AROMELY_REG_LABEL:
            label = payload.lstrip(b"\x00").decode("utf-8", "replace").strip()
            if label:
                result["device_label"] = label
        elif reg == AROMELY_REG_POWER and payload:
            result["power"] = payload[0] == 0x01
            result["phase"] = "idle" if result["power"] else "off"
        elif reg == AROMELY_REG_FAN and payload:
            result["fan"] = payload[0] != 0x00
        elif reg in (AROMELY_REG_SCHED1, AROMELY_REG_SCHED_WRITE):
            self._parse_schedule(reg, payload, result)
        return result

    def _parse_multi(self, reg: int, payload: bytes) -> dict:
        """Replies of a multi-schedule unit.

        Only the five-record block and the text registers carry state here.
        The write echoes (registers 0x01..0x05 and 0x11..0x15) say nothing
        about what was stored, so they are ignored: a write is confirmed by
        reading the block back.
        """
        result: dict = {}
        if reg in (AROMELY_REG_SCHED_BLOCK, AROMELY_REG_SCHED_ALL):
            if len(payload) >= AROMELY_BLOCK_BYTES:
                self._parse_block(payload, result)
        elif reg == AROMELY_REG_NAME:
            name = payload.strip(b"\x00 ").decode("utf-8", "replace").strip()
            if name:
                result["device_name"] = name
        elif reg == AROMELY_REG_NOTE:
            note = payload.strip(b"\x00 ").decode("utf-8", "replace").strip()
            if note:
                result["device_label"] = note
        return result

    def _parse_block(self, payload: bytes, result: dict) -> None:
        """50 bytes: five `enabled + 9-byte record` groups.

        The single Start/End/Work/Pause entities follow the first schedule
        that is enabled and holds a program, else the first one that holds a
        program, else schedule 1. A unit reports an unused schedule as
        enabled with an empty record and sometimes a day mask, so neither the
        flag nor the mask says a schedule is in use.
        """
        slots: dict[int, ScentTechTimer] = {}
        for position in range(1, AROMELY_SLOTS + 1):
            group = payload[(position - 1) * AROMELY_RECORD_SIZE:position * AROMELY_RECORD_SIZE]
            if len(group) != AROMELY_RECORD_SIZE:
                continue
            slots[position] = ScentTechTimer(
                enabled=group[0] == 0x01,
                serial=position,
                weekdays=group[1] & 0x7F,
                start_minute=min(group[2] * 60 + group[3], 1439),
                stop_minute=min(group[4] * 60 + group[5], 1439),
                run_seconds=(group[6] << 8) | group[7],
                pause_seconds=(group[8] << 8) | group[9],
                timer_id=position,
            )
        result["timer_slots"] = slots
        active = (
            next((t for t in slots.values() if t.enabled and self.programmed(t)), None)
            or next((t for t in slots.values() if self.programmed(t)), None)
            or slots.get(1)
        )
        if active is None:
            return
        self.slot = active.serial
        result["schedule_enabled"] = active.enabled
        # No power register on these units: whether the schedule in use is
        # enabled is the closest thing to a status the firmware reports.
        result["phase"] = "idle" if active.enabled else "off"
        result["weekday_mask"] = active.weekdays
        result["start_hour"], result["start_minute"] = divmod(active.start_minute, 60)
        result["end_hour"], result["end_minute"] = divmod(active.stop_minute, 60)
        if 0 < active.run_seconds <= 0xFFFF:
            result["work_seconds"] = active.run_seconds
        if 0 < active.pause_seconds <= 0xFFFF:
            result["pause_seconds"] = active.pause_seconds

    @staticmethod
    def _parse_schedule(reg: int, payload: bytes, result: dict) -> None:
        # F1 read:        <enabled> <mask> <sH sM eH eM> <work_u16> <pause_u16> ...
        # 01 write echo:           <mask> <sH sM eH eM> <work_u16> <pause_u16>
        if reg == AROMELY_REG_SCHED1 and len(payload) >= 10:
            result["schedule_enabled"] = payload[0] == 0x01
            base = 1
        elif reg == AROMELY_REG_SCHED_WRITE and len(payload) >= 9:
            base = 0
        else:
            return
        result["weekday_mask"] = payload[base]
        result["start_hour"] = payload[base + 1]
        result["start_minute"] = payload[base + 2]
        result["end_hour"] = payload[base + 3]
        result["end_minute"] = payload[base + 4]
        work = (payload[base + 5] << 8) | payload[base + 6]
        pause = (payload[base + 7] << 8) | payload[base + 8]
        if 0 < work <= 0xFFFF:
            result["work_seconds"] = work
        if 0 < pause <= 0xFFFF:
            result["pause_seconds"] = pause


# ---------------------------------------------------------------------------
# Scentiment Diffuser Air 2 — JSON-over-BLE
# ---------------------------------------------------------------------------

class ScentimentProtocol(BleProtocol):
    """Scentiment Diffuser Air 2 — JSON commands on 0xDEAD, text status on 0xFEF3."""

    device_type = DeviceType.SCENTIMENT
    service_uuid = SCENTIMENT_SERVICE_UUID
    write_char_uuid = SCENTIMENT_CHAR_WRITE_UUID
    notify_char_uuid = SCENTIMENT_CHAR_NOTIFY_UUID

    # The device requires every command to be terminated with these two bytes.
    _TERMINATOR = b"-|"

    @classmethod
    def _encode(cls, action: str, payload: dict | None = None) -> bytes:
        obj: dict = {"action": action}
        if payload is not None:
            obj["payload"] = payload
        return json.dumps(obj, separators=(",", ":")).encode("utf-8") + cls._TERMINATOR

    def build_power(self, on: bool) -> bytes:
        return self._encode("TURN_ON", {"on": 1 if on else 0})

    def build_set_level(self, level: int) -> bytes:
        return self._encode("SET_LEVEL", {"intensity": int(level)})

    def build_set_rgb_color(self, r: int, g: int, b: int) -> bytes:
        return self._encode("SET_RGB_LEVEL", {"red": int(r), "green": int(g), "blue": int(b)})

    def build_set_rgb_led(self, on: bool) -> bytes:
        return self._encode("SET_RGB_LED", {"on": 1 if on else 0})

    def build_ping(self) -> bytes:
        return self._encode("PING")

    def build_query(self) -> bytes:
        # The device pushes state via notifications; no explicit query needed.
        return b""

    @staticmethod
    def _battery(value: int) -> int:
        # Bat:200 / byte 6 = 200 means "full on external power" (#42).
        if value == SCENTIMENT_BATTERY_FULL_CODE:
            return 100
        return max(0, min(100, value))

    @classmethod
    def _parse_status_frame(cls, frame) -> dict:
        """Charge state and battery from the binary {"data": [...]} frame.

        16 bytes `55 AA 0B FF …`. Byte 5 = `C:` and byte 6 = `Bat:` of the
        text status, matched on every text line in holmzee's Mini 2 log
        (#42). The binary frame comes with every state change, the text
        line only every ~4 min, so this keeps the battery current. Byte 7
        (oil?) stays unmapped: 50 → 100 with no refill on the Air 2.
        """
        if (
            not isinstance(frame, list)
            or len(frame) < 16
            or frame[0] != 0x55
            or frame[1] != 0xAA
            or not all(isinstance(b, int) for b in frame)
        ):
            return {}
        result: dict = {"battery": cls._battery(frame[6])}
        if frame[5] in SCENTIMENT_CHARGE_STATES:
            result["charge_state"] = SCENTIMENT_CHARGE_STATES[frame[5]]
        return result

    def parse_notification(self, data: bytes) -> dict:
        try:
            text = data.decode("utf-8", errors="replace").strip()
        except Exception:
            return {}

        # Strip the trailing "-|" terminator if the device echoes it back.
        if text.endswith("-|"):
            text = text[:-2].strip()

        result: dict = {}

        if text.startswith("{"):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    frame = parsed.pop("data", None)
                    result.update(parsed)
                    result.update(self._parse_status_frame(frame))
            except Exception:
                _LOGGER.debug("Scentiment: unparseable JSON notification: %r", text)
            return result

        # Comma-separated status: "S:1,L:3,C:1,Bat:100"
        if "," in text and ":" in text:
            for part in text.split(","):
                key, _, value = part.partition(":")
                key = key.strip().lower()
                value = value.strip()
                if not value:
                    continue
                try:
                    n = int(value)
                except ValueError:
                    continue
                if key == "s":
                    result["power"] = n > 0
                    result["phase"] = "spraying" if n > 0 else "off"
                elif key == "l":
                    result["level"] = n
                elif key == "bat":
                    result["battery"] = self._battery(n)
                elif key == "c" and n in SCENTIMENT_CHARGE_STATES:
                    result["charge_state"] = SCENTIMENT_CHARGE_STATES[n]
            return result

        # Single key:value notification
        if ":" in text:
            key, _, value = text.partition(":")
            key = key.strip().lower()
            value = value.strip()
            if key == "level":
                try:
                    lvl = int(value)
                    result["level"] = lvl
                    if lvl > 0:
                        result["phase"] = "spraying"
                except ValueError:
                    pass
            elif key == "enable":
                try:
                    en = int(value)
                    result["power"] = en > 0
                    result["phase"] = "spraying" if en > 0 else "off"
                except ValueError:
                    pass
            else:
                result[key] = value
        else:
            _LOGGER.debug("Scentiment: unrecognised notification: %r", text)

        return result


# ---------------------------------------------------------------------------
# Scent Marketing app — three protocol families
# ---------------------------------------------------------------------------
#
# The Scent Marketing Android app supports three protocol families. They are
# distinguished primarily by manufacturer-specific data in BLE advertisement
# packets, not by device name (the app routes purely on manufacturer IDs):
#
#   * AK family   — 0x5943 (22851). Service FFF0 / Char FFF6. Simple bytes,
#                   optionally with a periodic E0AA55 heartbeat.
#   * GW family   — 0x460C (17932) or 0xF001 (61441). Service EE01 / Notify
#                   EE02 / Write EE03. A length-prefixed data-point frame
#                   wrapped in 18-byte chunks with a (nonce, seq) header per
#                   chunk. The first byte of manufacturer data determines
#                   whether the inner payload is plain binary or wrapped in
#                   an additional XOR stream-cipher layer (01/02/03 = WiFi
#                   variant with XOR encryption; B1/B2 = cellular with XOR;
#                   anything else = plain binary).
#
# All three implementations live in this module. Until @angeldero or another
# reporter validates against real hardware, treat them as beta-quality.


class ScentMarketingAkProtocol(BleProtocol):
    """Scent Marketing — AK family (FFF0 service).

    Commands and responses share `FFF6`. A response's first byte is the
    opcode of the corresponding read/write. Many of the writes here are
    portable copies of `BtDataModel.writeXxx()` and `TotalControlModel`
    from the decompiled app.
    """

    device_type = DeviceType.SCENT_MARKETING_AK
    service_uuid = SM_AK_SERVICE_UUID
    write_char_uuid = SM_AK_CHAR_UUID
    notify_char_uuid = SM_AK_CHAR_UUID

    def __init__(self) -> None:
        # We track the on-device control bitmask locally so a "set only the
        # power bit" command doesn't clobber lamp/fan/lock state. Updated
        # whenever the device pushes a 0x4D control-state notification.
        self._ctrl_bits = {
            SM_AK_CTRL_BIT_ONOFF: False,
            SM_AK_CTRL_BIT_FAN: False,
            SM_AK_CTRL_BIT_DEMO: False,
            SM_AK_CTRL_BIT_LAMP: False,
            SM_AK_CTRL_BIT_LOCK: False,
        }
        # Set by `parse_notification` from the device's reply to the primary
        # login frame. None = login not yet completed; True/False selects the
        # V3 vs V2 command set (different fan & schedule encodings).
        self._v3_mode: bool | None = None
        # Set from the login reply's "CY_" tag (see SM_AK_LOGIN_TAG_CY).
        # Kept across connects: it describes the firmware, not a session.
        self._cy_variant = False
        # V2 firmware (#83). Slot 1's read-back says whether the unit takes
        # custom work/pause durations (then schedule frames are 19 bytes and
        # carry them) and how many grades it has. None = not read yet.
        self._v2_custom: bool | None = None
        self._v2_max_grade: int | None = None
        # Every slot as last read: index -> dict(enabled, start_hour,
        # start_minute, end_hour, end_minute, mask, grade, work, pause).
        self._v2_slots: dict[int, dict] = {}

    # ------------------------------------------------------------------
    # Login handshake (must complete before any other write)
    # ------------------------------------------------------------------

    @property
    def is_v3(self) -> bool:
        """True once the device has identified itself as a V3 model."""
        return self._v3_mode is True

    @property
    def is_cy_variant(self) -> bool:
        """True for the "CY_V3.0" firmware that pushes its state unasked."""
        return self._cy_variant

    @property
    def v2_custom_capable(self) -> bool:
        """True for a V2 unit that reported the custom work/pause flag."""
        return self._v3_mode is False and self._v2_custom is True

    @property
    def v2_max_grade(self) -> int | None:
        return self._v2_max_grade

    @property
    def login_completed(self) -> bool:
        """True once we've parsed any 0x8F login response."""
        return self._v3_mode is not None

    def reset_login_state(self) -> None:
        """Called by the device manager before each fresh BLE connect."""
        self._v3_mode = None

    def build_login_primary(self) -> bytes:
        """0x8F + ASCII '8888' — the default app PIN, required before any
        other write."""
        return SM_AK_LOGIN_PRIMARY

    def build_login_secondary_v3(self) -> bytes:
        """0x8F + ASCII '8888OK01' — the V3-only follow-up login. Only send
        this after the primary response identified the device as V3."""
        return SM_AK_LOGIN_SECONDARY_V3

    # ------------------------------------------------------------------
    # Control-state helpers
    # ------------------------------------------------------------------

    def _build_control(self, override_bit: int | None = None,
                       override_value: bool = False) -> bytes:
        """Build a 0x2D control-write with at most one bit overridden.

        Mirrors `TotalControlModel.writeTotalControl()`: 6-bit mask where
        bit 3 is reserved-always-1 and bits 5..0 are
        lock|lamp|1|demo|fan|onOff. The override is persisted into
        `_ctrl_bits` so consecutive HA toggles accumulate correctly —
        without this, toggling lamp while power is on would emit a mask
        with the power bit cleared, turning the diffuser off entirely.
        Real device pushes (0x4D notifications) overwrite the cache when
        they arrive.
        """
        if override_bit is not None:
            self._ctrl_bits[override_bit] = override_value
        mask = (1 << SM_AK_CTRL_BIT_RESERVED)
        for bit in (SM_AK_CTRL_BIT_ONOFF, SM_AK_CTRL_BIT_FAN,
                    SM_AK_CTRL_BIT_DEMO, SM_AK_CTRL_BIT_LAMP,
                    SM_AK_CTRL_BIT_LOCK):
            # The CY app sends `2D 09` while the fan runs: its fan lives
            # only in the 2A frame (A309 capture, #22).
            if bit == SM_AK_CTRL_BIT_FAN and self._cy_variant:
                continue
            if self._ctrl_bits.get(bit):
                mask |= 1 << bit
        return bytes([SM_AK_CMD_CONTROL_STATE, mask & 0xFF])

    def build_power(self, on: bool) -> bytes:
        return self._build_control(SM_AK_CTRL_BIT_ONOFF, on)

    def build_v2_power_schedules(self, on: bool, slot_index: int = 1) -> list[bytes]:
        """Schedule frames that switch a V2 unit on or off.

        The app shows no power button for V2: a unit runs while a slot is
        enabled, and plug-in models ignore the 0x2D power bit (#83). Off
        clears the enabled bit of every slot that has it; on sets it for
        `slot_index`. Every other field is written back as it was read.
        Empty until the slots have been read.
        """
        if self._v3_mode is not False:
            return []
        if on:
            targets = [slot_index] if slot_index in self._v2_slots else []
        else:
            targets = [i for i, s in sorted(self._v2_slots.items()) if s["enabled"]]
        frames = []
        for index in targets:
            stored = self._v2_slots[index]
            if stored["enabled"] == on:
                continue
            slot = ScheduleSlot(
                start_hour=stored["start_hour"], start_minute=stored["start_minute"],
                end_hour=stored["end_hour"], end_minute=stored["end_minute"],
                enabled=on,
                work_seconds=stored["work"] or DEFAULT_WORK_DURATION,
                pause_seconds=stored["pause"] or DEFAULT_PAUSE_DURATION,
            )
            frames.append(self._build_schedule_v2(
                slot, stored["mask"], index, stored["grade"],
                custom_capable=self._v2_custom is True,
                custom_mode=stored["grade"] == 0,
                max_grade=self._v2_max_grade,
            ))
            stored["enabled"] = on
        return frames

    def build_lock(self, on: bool) -> bytes:
        return self._build_control(SM_AK_CTRL_BIT_LOCK, on)

    def build_lamp(self, on: bool) -> bytes:
        return self._build_control(SM_AK_CTRL_BIT_LAMP, on)

    def build_fan(self, on: bool) -> bytes:
        # V3 devices don't use the 0x2D control bitmask for fan — they
        # have a dedicated 0x2A short frame. V2 devices keep using the
        # bitmask path.
        if self.is_v3:
            # Optimistically cache the fan state so the next V3
            # schedule write (Program toggle, intensity change, …)
            # carries the correct fan byte at offset 3 instead of
            # defaulting back to 0x01 and switching the fan off.
            self._ctrl_bits[SM_AK_CTRL_BIT_FAN] = on
            if on:
                return SM_AK_V3_FAN_ON
            return SM_AK_V3_CY_FAN_OFF if self._cy_variant else SM_AK_V3_FAN_OFF
        return self._build_control(SM_AK_CTRL_BIT_FAN, on)

    def supports_fan(self) -> bool:
        # The AK control bitmask carries a fan bit. We don't yet know
        # which models actually wire it up, but exposing the switch lets
        # users discover that empirically.
        return True

    # ------------------------------------------------------------------
    # Misc writes
    # ------------------------------------------------------------------

    def build_query(self) -> bytes:
        # Empty for the CY variant: a query only makes it beep.
        if self._cy_variant:
            return b""
        return bytes([SM_AK_CMD_QUERY_INFO])

    def build_heartbeat(self) -> bytes:
        return SM_AK_HEARTBEAT_BYTES

    def build_time_sync(self, now: datetime | None = None) -> bytes | None:
        """Time sync command for the detected protocol version.

        V2: `0x80 + YY MM DD HH MM SS WD` — port of `writeTime()` from
        the decompiled Android app. @Mins95 confirmed this works on V2
        devices.

        V3: `0x21 WD + YY MM DD HH MM SS`, WD 0=Sun .. 6=Sat like V2.
        Mins95's salon_v3 capture sent `21 03` on a Wednesday
        (`21031A05140F351C` → 2026-05-20 15:53:28), the A309 app capture
        in #22 `21 00` on a Sunday (2026-07-05 11:53:59); a fixed 03
        told every V3 device it was Wednesday.
        Empirically required *before* the V3 read opcodes (C5/C6/C7/...)
        produce responses, otherwise the device silently ignores them.
        """
        if now is None:
            now = datetime.now()
        if self.is_v3:
            return bytes([
                0x21, now.isoweekday() % 7,
                now.year % 100, now.month, now.day,
                now.hour, now.minute, now.second,
            ])
        return bytes([
            SM_AK_CMD_TIME_SYNC,
            now.year % 100, now.month, now.day,
            now.hour, now.minute, now.second,
            now.isoweekday() % 7,  # 0=Sun .. 6=Sat per the AK firmware
        ])

    def build_device_name(self, name: str) -> bytes:
        """Port of `BtDataModel.writeDeviceName()` — UTF-8, max 16 bytes."""
        payload = name.encode("utf-8")[:16]
        return bytes([SM_AK_CMD_DEVICE_NAME, len(payload)]) + payload

    def build_oil_amount(self, remaining: int, battery_pct: int) -> bytes:
        """Port of `BtDataModel.writeOilAmount()`."""
        return bytes([
            SM_AK_CMD_OIL_AMOUNT,
            (remaining >> 8) & 0xFF, remaining & 0xFF,
            battery_pct & 0xFF,
        ])

    def build_schedule(
        self,
        slot: ScheduleSlot,
        weekday_mask: int = SM_AK_DAY_MASK_DAILY,
        index: int = 1,
        intensity: int = 6,
        custom_mode: bool = True,
    ) -> bytes:
        """Build a schedule write in the dialect this device speaks.

        V2 vs V3 selection follows the login-response. V2 is the simple
        16-byte 0x03 frame; V3 is the longer 18-byte 0x2A frame with a
        slot tied to weekday/weekend in the official app.

        `custom_mode` (V3 only) selects the schedule mode: True = Custom
        (the device honours our Work/Pause Duration), False = Level (the
        device uses its own grade→work/pause table and ignores ours).
        """
        if self.is_v3:
            return self._build_schedule_v3(
                slot, weekday_mask, intensity,
                fan=self._ctrl_bits.get(SM_AK_CTRL_BIT_FAN, False),
                custom_mode=custom_mode,
                cy_variant=self._cy_variant,
            )
        return self._build_schedule_v2(
            slot, weekday_mask, index, intensity,
            custom_capable=self._v2_custom is True,
            custom_mode=custom_mode,
            max_grade=self._v2_max_grade,
        )

    @staticmethod
    def _build_schedule_v2(
        slot: ScheduleSlot,
        weekday_mask: int,
        index: int,
        intensity: int,
        custom_capable: bool = False,
        custom_mode: bool = True,
        max_grade: int | None = None,
    ) -> bytes:
        """V2 schedule frame, matching @Mins95's captures:

            03 SS HH MM HH MM DD LL 00 00 00 00 00 00 00 00

        where SS = index low-nibble + 0x10 if enabled, DD = day mask,
        LL = intensity level. Trailing bytes are zero-padded.

        Units that report the custom flag take a 19-byte frame with the
        work and pause seconds as big-endian u16 at offsets 15 and 17
        (app: `DeviceTimeModel.writeData`, `isCustom()` branch). LL = 0
        selects those durations, any other value a grade of the unit's
        table. Without the durations such a unit stores 0 s / 0 s and
        mists without a pause (#83).
        """
        status = (index & 0x0F)
        if slot.enabled:
            status |= 0x10
        if custom_capable:
            out = bytearray(19)
            work = max(0, min(0xFFFF, int(slot.work_seconds)))
            pause = max(0, min(0xFFFF, int(slot.pause_seconds)))
            out[15], out[16] = (work >> 8) & 0xFF, work & 0xFF
            out[17], out[18] = (pause >> 8) & 0xFF, pause & 0xFF
            if custom_mode:
                intensity = 0
            else:
                intensity = max(1, min(max_grade or 10, int(intensity)))
        else:
            out = bytearray(16)
        out[0] = SM_AK_CMD_SCHEDULE_V2
        out[1] = status & 0xFF
        out[2] = slot.start_hour & 0xFF
        out[3] = slot.start_minute & 0xFF
        out[4] = slot.end_hour & 0xFF
        out[5] = slot.end_minute & 0xFF
        out[6] = weekday_mask & 0xFF
        out[7] = max(0, min(10, int(intensity))) & 0xFF
        return bytes(out)

    @staticmethod
    def _build_schedule_v3(
        slot: ScheduleSlot,
        weekday_mask: int,
        intensity: int,
        fan: bool = False,
        custom_mode: bool = True,
        cy_variant: bool = False,
    ) -> bytes:
        """V3 schedule frame (18 bytes), matching @Mins95's captures:

            2A 01 02 FF 00 SS EE HH MM HH MM DD 00 LL 00 0F 01 2C

        Where FF (offset 3) carries the fan state — 0x03 if the fan is
        currently on, 0x01 otherwise. The schedule frame shares its
        prefix with the V3 fan-only commands (`2A 01 02 01/03 00`), so
        firmware reads offset 3 as the fan bit whether or not the rest
        of a schedule follows. Embedding the current fan state here
        stops `set_schedule_enabled` / `set_intensity` from accidentally
        toggling the Fan switch off as a side effect.

        SS = slot ID (04=weekend, 05=weekday in the official app).
        EE on write = 03 enable / 01 disable — confirmed by @Mins95's
        2026-05-23 fresh capture of the official app toggling Program
        ON from a clean disabled state. Earlier captures showing the
        opposite were of a different action ("set as weekend pattern"
        vs. "make this slot live"), not the Program switch toggle.

        The trailing four bytes are the work and pause durations, each a
        big-endian u16: `<work_hi work_lo pause_hi pause_lo>`.
        @christiandion's app capture showed `00 05 00 F0` = (5 s work,
        240 s pause), matching an entry in his device's intensity table.
        The old hardcoded `00 0F 01 2C` was simply one such pair (15 s /
        300 s) — writing it verbatim meant the user's Work / Pause
        Duration never actually reached the device (#20, A323).
        """
        # Pick the slot that matches the typical weekend/weekday day-mask
        # pattern; default to the weekend slot for custom masks, since
        # we've only seen DD=0x41 used with it.
        if (weekday_mask & 0x7F) == SM_AK_DAY_MASK_WEEKDAYS:
            slot_id = SM_AK_V3_SLOT_WEEKDAY
        else:
            slot_id = SM_AK_V3_SLOT_WEEKEND
        # The CY variant's app writes EE 07/05 (#8, #22). Its fan-off is
        # 02 only in the short fan frame; christiandion's schedule writes
        # carry 01 there like everyone else's.
        if cy_variant:
            state = 0x07 if slot.enabled else 0x05
        else:
            state = 0x03 if slot.enabled else 0x01
        fan_byte = 0x03 if fan else 0x01
        # Offset 12 is the Custom/Level mode selector: 0x01 = Custom
        # (device honours the work/pause trailer), 0x00 = Level (device
        # uses its grade→work/pause table and ignores the trailer).
        # @Mins95's #8 differential nailed this: his Custom frame is
        # `…7F 01 01 0018 0128`, his Level-3 frame `…7F 00 03 0018 0128`.
        # We previously hardcoded 0x00 here, so the device stayed in
        # Level mode and silently ignored every Work/Pause Duration the
        # user set (#20). Default to Custom so those values take effect.
        mode_byte = 0x01 if custom_mode else 0x00
        head = bytes([
            SM_AK_CMD_SCHEDULE_V3, 0x01, 0x02, fan_byte,
            0x00, slot_id,
            state,
            slot.start_hour & 0xFF,
            slot.start_minute & 0xFF,
            slot.end_hour & 0xFF,
            slot.end_minute & 0xFF,
            weekday_mask & 0xFF,
            mode_byte,
            max(0, min(20, int(intensity))) & 0xFF,
        ])
        work = max(0, min(0xFFFF, int(slot.work_seconds)))
        pause = max(0, min(0xFFFF, int(slot.pause_seconds)))
        trailer = bytes([
            (work >> 8) & 0xFF, work & 0xFF,
            (pause >> 8) & 0xFF, pause & 0xFF,
        ])
        return head + trailer

    # Backwards-compatible alias kept for external callers that still
    # invoke `build_schedule_v2` directly. New code should use
    # `build_schedule` which dispatches to the correct version.
    def build_schedule_v2(self, slot: ScheduleSlot, index: int = 1) -> bytes:
        return self.build_schedule(slot, index=index)

    # ------------------------------------------------------------------
    # State read-back queries
    #
    # Mirrors what the official Scent Marketing app does on every BLE
    # connect (per @Mins95's V2 + V3 captures), so the integration can
    # populate HA entities from the device's actual stored state after
    # an HA restart instead of starting from a blank optimistic guess.
    # ------------------------------------------------------------------

    def build_read_schedule_queries(self) -> list[bytes]:
        """Frames to send after login to read the device's schedule state.

        V2: poll slots 1..5 individually with `83 SS`. V3: a single `C5`
        triggers the device to push one `4A...` per slot asynchronously.
        None for the CY variant, which pushes its state unasked and beeps
        at every query (christiandion, #8; its app sends none, #22).
        """
        if self._cy_variant:
            return []
        if self.is_v3:
            return [bytes([SM_AK_CMD_V3_READ_SCHEDULES])]
        return [bytes([SM_AK_CMD_READ_SCHEDULE_V2, i]) for i in range(1, 6)]

    def build_read_state_queries(self) -> list[bytes]:
        """Frames to read non-schedule device state (power/fan, label,
        firmware, model). Different opcodes per protocol version.

        These are useful but non-essential — schedule state is the
        priority for state restoration on restart. The returned frames
        can be fired without blocking; responses are parsed
        asynchronously by `parse_notification`. None for the CY variant
        (see `build_read_schedule_queries`).
        """
        if self._cy_variant:
            return []
        if self.is_v3:
            return [
                bytes([SM_AK_CMD_V3_READ_NAME]),
                bytes([SM_AK_CMD_V3_READ_LABEL]),
                bytes([SM_AK_CMD_V3_READ_FIRMWARE]),
                bytes([SM_AK_CMD_V3_READ_CONTROL]),
                bytes([SM_AK_CMD_V3_READ_MODEL]),
                # Oil block (@Mins95's #18 decode): C8 → 4B max/current ml,
                # CE → 50 enabled/consumption/days/current. Without these
                # the oil sensors stay null.
                bytes([SM_AK_CMD_V3_READ_OIL]),
                bytes([SM_AK_CMD_V3_READ_OIL_INFO]),
            ]
        return [
            bytes([SM_AK_CMD_READ_DEVICE_NAME]),
            bytes([SM_AK_CMD_READ_DEVICE_LABEL]),
            bytes([SM_AK_CMD_READ_FIRMWARE]),
            bytes([SM_AK_CMD_READ_EQUIPMENT]),
        ]

    def build_grade_table_query(self) -> bytes:
        """C3 query for the V3 Level grade table (→ 0x47).

        Sent on its own, *immediately after* the schedule read-back and
        *before* the label / oil / firmware reads — this mirrors the official
        app's order. @Mins95's #8 test showed the ordering is load-bearing:
        with C3 at the tail of the state queries (after the oil reads) his
        A305M sent C3 but never returned the 47 table; sent right after the
        schedule read (once the 4A/43 push has drained) it comes back and
        parses. Empty for V2 / pre-login (no grade table there) and for the
        CY variant, which pushes its 47 table unasked.
        """
        if self.is_v3 and not self._cy_variant:
            return bytes([SM_AK_CMD_V3_READ_GRADE_TABLE])
        return b""

    # ------------------------------------------------------------------
    # On-wire framing
    # ------------------------------------------------------------------

    def wire_chunks(self, frame: bytes) -> list[bytes]:
        """Append the V3 'commit' frame after state-changing writes.

        On V3 devices, the official app follows certain writes with a
        separate `E0AA55` frame; without it, the device acknowledges the
        command at the GATT layer but doesn't actually apply it. Per the
        captures from @Mins95 the commit is sent after power-on, fan, and
        schedule writes — but not after power-off.
        """
        if not frame or not self.is_v3 or self._cy_variant:
            # The CY app never sends the commit frame (#8, #22).
            return [frame]

        op = frame[0] & 0xFF
        needs_commit = False
        if op == SM_AK_CMD_CONTROL_STATE and len(frame) >= 2:
            # Only commit on writes that turn ONOFF *on*. Mirrors the
            # captured pattern: 2D1B (power-on) → commit, 2D1A (off) → no
            # commit.
            needs_commit = bool(frame[1] & (1 << SM_AK_CTRL_BIT_ONOFF))
        elif op == SM_AK_CMD_SCHEDULE_V3:
            needs_commit = True

        if needs_commit:
            return [frame, SM_AK_V3_COMMIT]
        return [frame]

    # ------------------------------------------------------------------
    # Notification parsing
    # ------------------------------------------------------------------

    def parse_notification(self, data: bytes) -> dict:
        """Parse an AK status notification by opcode (first byte).

        Mirrors `BtDataModel.readBluetoothData(byte[])` — the response
        opcode picks the layout.
        """
        if not data:
            return {}
        result: dict = {}
        op = data[0] & 0xFF

        if op == SM_AK_OPCODE_LOGIN_RESPONSE and len(data) >= 7:
            # Reply format: 0x8F + "OK_VX.0" where X is 2 or 3. Pin the
            # device's command-set version for subsequent build_* calls.
            payload = bytes(data[1:])
            self._cy_variant = payload.startswith(SM_AK_LOGIN_TAG_CY)
            if b"V3" in payload:
                self._v3_mode = True
            elif b"V2" in payload:
                self._v3_mode = False
            return result

        if op == 0x4D and len(data) >= 2:  # control state
            # V2: `4D <mask>` (2 bytes). V3: `4D 01 <mask>` (3 bytes,
            # the 0x01 being a leading count/mode byte per @Mins95's V3
            # init capture where the app issues `C4` and receives
            # `4D 01 FF`). On V3 the mask is unreliable for fan/lamp —
            # @Mins95 confirmed via differential capture that V3
            # `4D 01 FF` reports all bits set regardless of actual
            # state. So on V3 we only trust the ONOFF + LOCK bits and
            # leave fan/lamp to the authoritative 4A schedule frame.
            is_v3_frame = len(data) >= 3
            if is_v3_frame and self._cy_variant:
                # CY firmware: `4D <power> FF`. The mask byte is always
                # FF, the byte before it is the power state (A305M, #69:
                # `2D 28` -> `4D 00 FF`, `2D 29` -> `4D 01 FF`). Nothing
                # in this frame says anything about the lock, so leave it
                # alone; a lock bit taken from FF also ended up in every
                # power command as `2D 29` instead of the app's `2D 09`.
                power = data[1] != 0
                self._ctrl_bits[SM_AK_CTRL_BIT_ONOFF] = power
                result["power"] = power
                result["phase"] = "idle" if power else "off"
                return result
            mask = data[2] & 0xFF if is_v3_frame else data[1] & 0xFF
            self._ctrl_bits[SM_AK_CTRL_BIT_ONOFF] = bool(mask & (1 << SM_AK_CTRL_BIT_ONOFF))
            self._ctrl_bits[SM_AK_CTRL_BIT_LOCK] = bool(mask & (1 << SM_AK_CTRL_BIT_LOCK))
            result["power"] = self._ctrl_bits[SM_AK_CTRL_BIT_ONOFF]
            result["phase"] = "idle" if result["power"] else "off"
            result["lock"] = self._ctrl_bits[SM_AK_CTRL_BIT_LOCK]
            if not is_v3_frame and not self.is_v3:
                # Legacy V2 path — bitmask is the source of truth. The CY
                # V3 variant also pushes 2 bytes (`4D 08`), but its fan
                # bit stays 0 with the fan running (A309, #22).
                self._ctrl_bits[SM_AK_CTRL_BIT_FAN] = bool(mask & (1 << SM_AK_CTRL_BIT_FAN))
                self._ctrl_bits[SM_AK_CTRL_BIT_DEMO] = bool(mask & (1 << SM_AK_CTRL_BIT_DEMO))
                self._ctrl_bits[SM_AK_CTRL_BIT_LAMP] = bool(mask & (1 << SM_AK_CTRL_BIT_LAMP))
                result["fan"] = self._ctrl_bits[SM_AK_CTRL_BIT_FAN]
                result["light_on"] = self._ctrl_bits[SM_AK_CTRL_BIT_LAMP]

        elif op == 0x4B and len(data) >= 6:  # oil block (C8 response)
            # @Mins95's #18 decode: `4B 00 <max_ml u16> <current_ml u16>`.
            # e.g. 4B0003520258 = 850 ml capacity, 600 ml current → 71%.
            max_ml = (data[2] << 8) | data[3]
            current_ml = (data[4] << 8) | data[5]
            if max_ml > 0:
                result["oil_max_ml"] = max_ml
                result["oil_current_ml"] = current_ml
                result["oil_remaining"] = max(0, min(100, round(100 * current_ml / max_ml)))

        elif op == 0x50 and len(data) >= 8:  # oil info (CE response)
            # @Mins95's #18 decode:
            #   `50 <enabled> <consumption×100 u16> <field u16> <field u16>`
            # Only the consumption rate is trustworthy here. The 4B frame is
            # the single source of truth for current_ml / max_ml / percentage
            # — @Mins95's beta.7 test (#8) showed 4B reporting 584 ml (and the
            # % matched it) while this 50 frame's last u16 read 595 ml, so we
            # no longer let it overwrite oil_current_ml. The other u16 ("days")
            # is also unreliable: the official app *computes* days-remaining
            # from oil / consumption / schedule / duty-cycle rather than
            # reading a raw field (his device reported 836 vs the app's 293),
            # so we derive it ourselves in device.py and ignore this value.
            consumption = (data[2] << 8) | data[3]
            if consumption > 0:
                result["oil_consumption_mlh"] = consumption / 100.0

        elif op == SM_AK_RESP_GRADE_TABLE and len(data) >= 5:
            # V3 Level grade table, response to C3 (@Mins95's #8 decode):
            #     47 + N×(work_u16-be pause_u16-be)
            # His SA_Salon (20 levels) returns 20 pairs:
            #     47 000F012C 000F0096 00140078 … = L1 15/300, L2 15/150,
            #     L3 20/120, … matching his app's Level 1-20.
            # N = (len - 1) / 4. The selected intensity indexes this table to
            # recover the real work/pause the device uses in Level mode, which
            # lets us compute oil days-remaining there (Custom mode has the
            # live durations directly).
            table = []
            n = (len(data) - 1) // 4
            for i in range(n):
                base = 1 + i * 4
                work = (data[base] << 8) | data[base + 1]
                pause = (data[base + 2] << 8) | data[base + 3]
                # Skip implausible entries (uninitialised / junk) but keep the
                # index aligned to the level by storing None placeholders.
                if 0 < work <= 0xFFFF and 0 < pause <= 0xFFFF:
                    table.append((work, pause))
                else:
                    table.append(None)
            if any(t is not None for t in table):
                result["grade_table"] = table

        elif op == 0x83 and len(data) >= 8:
            # V2 schedule slot read-back. Layout matches the write but
            # echoes whatever the device has stored:
            #     83 SS HH MM HH MM DD LL [extra...]
            # SS lower nibble = slot index, 0x10 bit = enabled. Trailing
            # bytes carry work/pause and other slot config that we
            # currently don't surface as separate state.
            index = data[1] & 0x0F
            enabled = bool(data[1] & 0x10)
            work = pause = None
            if len(data) >= 19:
                # app: customWork = bytes 15..16, customStop = bytes 17..18
                work = (data[15] << 8) | data[16]
                pause = (data[17] << 8) | data[18]
            if index == 1 and len(data) >= 10:
                # Slot 1 also carries the unit's capabilities (app:
                # setMaxGrade(b[8]); byte 9 bit 3 = custom durations).
                self._v2_max_grade = data[8] or None
                self._v2_custom = bool(data[9] & 0x08)
            self._v2_slots[index] = {
                "enabled": enabled,
                "start_hour": data[2], "start_minute": data[3],
                "end_hour": data[4], "end_minute": data[5],
                "mask": data[6], "grade": data[7],
                "work": work, "pause": pause,
            }
            if enabled:
                # Only absorb the slot the device says is enabled.
                self._absorb_schedule(
                    slot_index=index,
                    start_hour=data[2], start_minute=data[3],
                    end_hour=data[4], end_minute=data[5],
                    weekday_mask=data[6],
                    intensity=data[7],
                    result=result,
                    work_seconds=work, pause_seconds=pause,
                )
                if self._v2_custom:
                    # Grade 0 = the unit runs the custom durations.
                    result["schedule_custom_mode"] = data[7] == 0
                # V2 firmware has no dedicated power-state read opcode —
                # the only readable signal that the device is "on" is
                # the enabled-slot bit. Mirror it into `state.power` so
                # the HA Power switch reflects reality after restart.
                # On V2 the schedule-enabled flag and power are the same
                # concept, so populate both.
                result["power"] = True
                result["phase"] = "idle"
                result["schedule_enabled"] = True
            elif not any(s["enabled"] for s in self._v2_slots.values()):
                # No slot is enabled: on V2 that is "off". Keep showing the
                # times of slot 1 so they can be edited before switching on.
                if index == 1:
                    self._absorb_schedule(
                        slot_index=index,
                        start_hour=data[2], start_minute=data[3],
                        end_hour=data[4], end_minute=data[5],
                        weekday_mask=data[6],
                        intensity=data[7],
                        result=result,
                        work_seconds=work, pause_seconds=pause,
                    )
                    if self._v2_custom:
                        result["schedule_custom_mode"] = data[7] == 0
                result["power"] = False
                result["phase"] = "off"
                result["schedule_enabled"] = False

        elif op == SM_AK_RESP_SCHEDULE_V3 and len(data) >= 14:
            # Offset 1 is the diffuser endpoint. Single-pump units report
            # a constant 01 here, but multi-pump models like the A309
            # carry three independently programmable diffusers and push
            # one set of slots per endpoint — 15 frames in total
            # (@danieledwardgeorgehitchcock, #22). Absorbing all of them
            # into one state means endpoint 2 and 3 overwrite endpoint
            # 1's schedule, so HA displays the last endpoint that
            # happened to push while our writes (2A 01 …) still go to the
            # first one: the user edits something other than what they
            # see.
            #
            # Until each endpoint gets its own entities, keep to the one
            # we actually write to. Skip only endpoints above the first,
            # so a variant that numbers its sole pump 00 still works.
            if data[1] > SM_AK_V3_PRIMARY_ENDPOINT:
                return result

            # V3 schedule slot read-back, response to C5 / CA01XX:
            #     4A 01 02 FF FE SS EE HH MM HH MM DD 00 LL 00 0F 01 2C
            # where FF (offset 3) carries the fan state and FE (offset
            # 4) tracks whether the schedule is currently enabled.
            # @Mins95's enabled/disabled comparison captures pinned this
            # down: on-the-wire fan and program state are mirrored in
            # the read-back, with read/write semantics for EE inverted
            # (write: 01=enable / 03=disable; read: 03=enabled / 01=
            # disabled).
            # Trailer (offsets 14..17) = work / pause durations, each a
            # big-endian u16 — the same encoding we now write. Surface
            # them so the Work / Pause Duration entities reflect what the
            # device actually has stored instead of snapping back to a
            # stale optimistic value (#20).
            work_seconds = pause_seconds = None
            if len(data) >= 18:
                work_seconds = (data[14] << 8) | data[15]
                pause_seconds = (data[16] << 8) | data[17]
            self._absorb_schedule(
                slot_index=data[5],
                start_hour=data[7], start_minute=data[8],
                end_hour=data[9], end_minute=data[10],
                weekday_mask=data[11],
                intensity=data[13],
                result=result,
                work_seconds=work_seconds,
                pause_seconds=pause_seconds,
            )
            # The V3 device pushes one 4A per slot, and most are empty
            # placeholders (all-zero times + mask). Only derive live
            # device state (fan, program-enabled, mode) from a slot that
            # actually carries a schedule — otherwise a trailing empty
            # slot clobbers the real one's values back to off/false
            # (@Mins95 saw schedule_enabled flip to false this way, #8).
            slot_empty = (
                data[7] == 0 and data[8] == 0 and data[9] == 0
                and data[10] == 0 and data[11] == 0
            )
            if not slot_empty:
                # V3 fan state is authoritative on read-back; it overrides
                # the 4D bitmask (V3's 4D 01 FF reports all bits set).
                if data[3] in (0x01, 0x02, 0x03):  # 02 = CY fan off
                    fan_now = data[3] == 0x03
                    result["fan"] = fan_now
                    self._ctrl_bits[SM_AK_CTRL_BIT_FAN] = fan_now
                # Offset 12 = Custom/Level mode selector (01 = Custom,
                # 00 = Level), NOT the enabled flag — @Mins95's #8
                # Level↔Custom differential confirmed this. Surface it so
                # HA can keep writing in Custom mode (and so the schedule
                # switch stops mistaking Level mode for "disabled").
                result["schedule_custom_mode"] = data[12] == 0x01
                # Program-enabled: data[4] = "active slot" indicator (slot
                # ID when genuinely live, 0 otherwise); data[6] = EE, whose
                # bit1 (0x02) carries enabled. @Mins95's V3 uses 0x03/0x01,
                # christiandion's Flair 0x07/0x05 — same bit1 meaning.
                # CY firmware fills data[4] only while the slot is
                # running right now (unit on and inside its window), so
                # there the enable bit alone decides; otherwise Program
                # reads "off" whenever the unit is off or idle (#69).
                active_slot = data[4] != 0
                ee_enabled = bool(data[6] & 0x02)
                result["schedule_enabled"] = ee_enabled and (
                    active_slot or self._cy_variant
                )

        elif op == SM_AK_RESP_DEVICE_NAME_V3 and len(data) >= 2:
            # V3 reply to C6: `42 <utf8 name bytes…>`. Name is variable
            # length, no explicit length prefix.
            try:
                name = bytes(data[1:]).decode("utf-8", errors="replace").rstrip("\x00").strip()
                if name:
                    result["device_name"] = name
            except Exception:
                pass

        elif op == 0x81 and len(data) >= 3:
            # V2 reply to 0x81: `81 <len> <utf8 name>`.
            length = data[1] & 0xFF
            name_bytes = bytes(data[2:2 + length])
            try:
                name = name_bytes.decode("utf-8", errors="replace").rstrip("\x00").strip()
                if name:
                    result["device_name"] = name
            except Exception:
                pass

        elif op == SM_AK_RESP_LABEL_V3 and len(data) >= 2:
            # V3 reply to C7: `48 <16 utf8 bytes, zero-padded>`. We
            # surface it as the device_name fallback when no name has
            # come through yet — it's the user-visible "scene name" in
            # the official app (e.g. "Evasion"). Multi-pump units (A309,
            # #22) send one 16-byte block per endpoint; only the first
            # belongs to the endpoint this entry controls.
            label = bytes(data[1:17]).split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
            if label:
                result.setdefault("device_label", label)

        elif op == SM_AK_RESP_MODEL_V3 and len(data) >= 2:
            # V3 reply to D0: `45 <utf8 model code>` (e.g. "A305M").
            model = bytes(data[1:]).rstrip(b"\x00").decode("utf-8", errors="replace").strip()
            if model:
                result["model_code"] = model

        elif op == 0x44 and len(data) >= 17:  # PCB + Equipment firmware version
            pcb = data[1:17].rstrip(b"\x00").decode("utf-8", errors="replace").strip()
            eqv = data[17:].rstrip(b"\x00").decode("utf-8", errors="replace").strip()
            result["firmware_version"] = f"{pcb} / {eqv}".strip(" /")

        elif op == 0x82 and len(data) >= 2:  # PCB version (BLE v2)
            result["firmware_version"] = data[1:].rstrip(b"\x00").decode("utf-8", errors="replace").strip()

        elif op == 0x86 and len(data) >= 2:
            # V2 reply to 0x86: `86 <utf8 firmware version>` (e.g. "V2.00").
            version = bytes(data[1:]).rstrip(b"\x00").decode("utf-8", errors="replace").strip()
            if version:
                result["firmware_version"] = version

        elif op == 0x88 and len(data) >= 2:  # equipment version
            version = data[1:].rstrip(b"\x00").decode("utf-8", errors="replace").strip()
            if version:
                # Don't clobber a richer V2/V3 firmware string if one was
                # already parsed from 0x44 / 0x86; only fill in if empty.
                result.setdefault("firmware_version", version)

        return result

    def _absorb_schedule(
        self,
        slot_index: int,
        start_hour: int,
        start_minute: int,
        end_hour: int,
        end_minute: int,
        weekday_mask: int,
        intensity: int,
        result: dict,
        work_seconds: int | None = None,
        pause_seconds: int | None = None,
    ) -> None:
        """Populate `result` with schedule fields from a parsed slot.

        Skip slots that are clearly empty (all-zero times AND zero day
        mask) — the V3 reads in particular return five slots per query
        and most will be uninitialised junk with a wide range of values
        in the intensity / trailer bytes. We only want to surface the
        first slot that actually carries a real schedule.
        """
        if start_hour == 0 and start_minute == 0 and end_hour == 0 and end_minute == 0 and weekday_mask == 0:
            return
        result["start_hour"] = start_hour & 0xFF
        result["start_minute"] = start_minute & 0xFF
        result["end_hour"] = end_hour & 0xFF
        result["end_minute"] = end_minute & 0xFF
        result["weekday_mask"] = weekday_mask & 0xFF
        result["schedule_slot"] = slot_index & 0xFF
        # Intensity clamp to firmware ceiling (defensive — should already
        # be in range from the device, but read-back bytes can have junk
        # values in uninitialised slots).
        ceiling = 20 if self.is_v3 else 10
        result["intensity"] = max(0, min(ceiling, intensity & 0xFF))
        # Work / pause durations (V3 trailer). Only surface plausible
        # values — uninitialised read-back slots can carry junk here.
        if work_seconds is not None and 0 < work_seconds <= 0xFFFF:
            result["work_seconds"] = work_seconds
        if pause_seconds is not None and 0 < pause_seconds <= 0xFFFF:
            result["pause_seconds"] = pause_seconds


class ScentMarketingGwProtocol(BleProtocol):
    """Scent Marketing — GW family (EE01 service), plain binary DP protocol.

    Frame layout (inside the multi-packet envelope):

        FF <dp_count>
            <dp_id:u16-be> <type=AF> <len:u16-be> <payload...>     # composite
            <dp_id:u16-be> <inline-value>                          # inline DPs
            ...

    Composite DPs use type tag 0xAF (binary) or 0xBF (UTF-8 text). Inline
    DPs (POWER, LOCK) have no length prefix; their payload size is implied
    by the DP-ID.

    On the wire every frame is chopped into 18-byte chunks, each prefixed
    with a (nonce_byte, sequence_byte) header. If the last chunk happens to
    be exactly 18 bytes, an extra terminator chunk of just (nonce, count+1)
    must be appended.
    """

    device_type = DeviceType.SCENT_MARKETING_GW
    service_uuid = SM_GW_SERVICE_UUID
    write_char_uuid = SM_GW_WRITE_UUID
    notify_char_uuid = SM_GW_NOTIFY_UUID

    # The chunk reassembly state lives on the protocol instance because
    # GW notifications arrive as a stream of small fragments — we cannot
    # parse a single chunk in isolation.
    def __init__(self, tuya_dp_mode: bool = False) -> None:
        self._notify_buffer: list[bytes] = []
        # Some GW firmwares (those advertising PID 98) push their state
        # in Tuya-DP hex-string format instead of the regular binary
        # frame. The wire layout is the same; only the type-tag-driven
        # length decoding differs.
        self._tuya_dp_mode = tuya_dp_mode
        # Last DP 4 / DP 15 read-back. A schedule write replaces the whole
        # task list, so the tasks HA doesn't manage are written back as
        # read, and the gear limits are echoed.
        self._tasks: list[bytes] = []
        self._task_trailer: bytes | None = None
        self._gear_limits: tuple[int, int, int, int] | None = None

    # ------------------------------------------------------------------
    # Frame builders
    # ------------------------------------------------------------------

    @staticmethod
    def _u16_be(v: int) -> bytes:
        return bytes([(v >> 8) & 0xFF, v & 0xFF])

    @classmethod
    def _build_bool_dp(cls, dp_id: int, on: bool, type_tag: int = SM_GW_TYPE_BOOL) -> bytes:
        """Build an inline boolean DP `[DP-ID:2][type][value:1]`.

        `type_tag` defaults to 0x01 (generic bool) — pass 0x11 for the
        lock DP, since the firmware encodes it as `CMD_GEN_CIPHER`.
        """
        return cls._u16_be(dp_id) + bytes([type_tag, 0x01 if on else 0x00])

    @staticmethod
    def _padded_utf8(s: str, length: int) -> bytes:
        """Pad a string to exactly `length` bytes (zero-fill, truncate)."""
        data = s.encode("utf-8")[:length]
        return data + b"\x00" * (length - len(data))

    @classmethod
    def _build_composite_dp(
        cls, dp_id: int, payload: bytes, type_tag: int = SM_GW_TYPE_BINARY
    ) -> bytes:
        return cls._u16_be(dp_id) + bytes([type_tag]) + cls._u16_be(len(payload)) + payload

    @classmethod
    def _build_frame(cls, dp_packets: list[bytes]) -> bytes:
        """Wrap a list of encoded DPs into an FF-prefixed frame."""
        return bytes([SM_GW_FRAME_HEADER, len(dp_packets)]) + b"".join(dp_packets)

    @staticmethod
    def chunk_for_transport(frame: bytes, nonce: int | None = None) -> list[bytes]:
        """Split a frame into (nonce, seq)-prefixed 18-byte transport chunks."""
        if nonce is None:
            nonce = random.randint(0, 0xFF)
        chunks: list[bytes] = []
        for i in range(0, len(frame), SM_GW_CHUNK_SIZE):
            seq = (i // SM_GW_CHUNK_SIZE) + 1
            chunks.append(bytes([nonce, seq]) + frame[i:i + SM_GW_CHUNK_SIZE])
        # The app appends a terminator chunk if the last payload chunk is
        # exactly the full chunk size (the receiver uses sub-chunk-size
        # packets as an end-of-frame marker).
        if chunks and len(chunks[-1]) - 2 == SM_GW_CHUNK_SIZE:
            chunks.append(bytes([nonce, len(chunks) + 1]))
        return chunks

    def wire_chunks(self, frame: bytes) -> list[bytes]:
        return self.chunk_for_transport(frame)

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    def build_power(self, on: bool) -> bytes:
        return self._build_frame([self._build_bool_dp(SM_GW_DP_POWER, on)])

    def build_lock(self, on: bool) -> bytes:
        return self._build_frame([
            self._build_bool_dp(SM_GW_DP_LOCK, on, type_tag=SM_GW_TYPE_LOCK),
        ])

    def build_light(self, on: bool, light_type: int = 1) -> bytes:
        """Build a DP-11 light command. `light_type` mirrors the firmware
        Light.getType() field (1 = simple on/off, 3/7 = colour wheel)."""
        if light_type == 1:
            payload = bytes([1, 0x01 if on else 0x00])
        else:
            payload = bytes([light_type & 0xFF, 0x01 if on else 0x00])
        return self._build_frame([self._build_composite_dp(SM_GW_DP_LIGHT, payload)])

    def build_device_name(self, name: str) -> bytes:
        """Build a DP-6 device-name write. Always 19 bytes zero-padded."""
        return self._build_frame([
            self._build_composite_dp(
                SM_GW_DP_NAME, self._padded_utf8(name, SM_GW_LEN_NAME),
                type_tag=SM_GW_TYPE_TEXT,
            ),
        ])

    def build_remark(self, remark: str) -> bytes:
        """Build a DP-20 remark write. Always 16 bytes zero-padded."""
        return self._build_frame([
            self._build_composite_dp(
                SM_GW_DP_REMARK, self._padded_utf8(remark, SM_GW_LEN_REMARK),
            ),
        ])

    def build_wind_sensing(self, on: bool, pairing_status: int = 0,
                           wind_status: int = 0, battery_pct: int = 0) -> bytes:
        """Build a DP-28 wind-sensing command. Port of `writeWind()`."""
        payload = bytes([
            1,                              # presence flag
            0x01 if on else 0x00,
            pairing_status & 0xFF,
            wind_status & 0xFF,
            battery_pct & 0xFF,
        ])
        return self._build_frame([self._build_composite_dp(0x1C, payload)])

    def build_time_sync(self, now: datetime | None = None) -> bytes:
        """Build a DP-10 clock-sync command (7 bytes BCD-ish)."""
        if now is None:
            now = datetime.now()
        weekday = (now.isoweekday() % 7)  # 0=Sun .. 6=Sat
        payload = bytes([
            now.year % 100, now.month, now.day,
            weekday,
            now.hour, now.minute, now.second,
        ])
        return self._build_frame([self._build_composite_dp(0x0A, payload)])

    def build_query(self) -> bytes:
        # The GW firmware autonomously pushes its full DP state after the
        # init handshake, so an explicit query is rarely needed. We send
        # the init packet here, which causes the device to re-emit state.
        return SM_GW_INIT_PACKET

    def build_init_ack(self) -> bytes:
        """Build the init/ACK packet that follows successful password auth."""
        return SM_GW_INIT_PACKET

    def build_password(self, password: str) -> bytes:
        """Build a DP-13 password-check write.

        Mirrors `BluetoothDataParser.encodePassword()`: a composite DP-13
        with a fixed declared length of 5 bytes, leading with the
        `0xC0` marker byte followed by a 4-byte ASCII password.
        """
        pwd_bytes = password.encode("ascii")[:4].ljust(4, b"\x00")
        payload = bytes([SM_GW_PASSWORD_MARKER]) + pwd_bytes
        # We hand-build the DP because the declared length (5) is fixed
        # by the protocol, not derived from the actual payload length.
        dp = self._u16_be(SM_GW_DP_PASSWORD) + bytes([
            SM_GW_TYPE_BINARY, 0x00, 0x05,
        ]) + payload
        return self._build_frame([dp])

    # ------------------------------------------------------------------
    # Schedule (DP 4) — interval tasks + customize-gear
    # ------------------------------------------------------------------

    def build_schedule(self, slots: list["ScheduleSlot"],
                       weekday_mask: int = 0x7F,
                       custom_mode: bool | None = True) -> bytes:
        """Port of `GwBleCtrl.handleTasksAndPower()` for single-nozzle
        devices (modelNode != 23).

        Layout (everything in big-endian):

            FF NN                            frame header + DP count
            00 04 AF <len:u16>               DP 4 header
            01 00                            sub-version / reserved
            00 <task_count>                  task count u16
            for each task: 7 bytes
                [enabled<<7 | weekday_mask:7] [start_h] [start_m]
                [end_h] [end_m] [spray=1] [grade]
            01 64 00 <countdown_power>       reserved + countdown sentinel
            02 01 2C <quick_power>           quick-fragrance sentinel
            00 0F AF 00 0C <run> <pause>     DP 15 customize gear, present
               <min/max run> <min/max pause> whenever a task has grade 0

        `slots` replace the device's first tasks; any further tasks it
        reported are written back unchanged. `custom_mode=True` writes
        grade 0 so the device runs the slot's work/pause; None keeps the
        grade the task was read with (0 when unknown).
        """
        tasks = list(self._tasks)
        for i, slot in enumerate(slots):
            if custom_mode or i >= len(tasks):
                grade = SM_GW_GRADE_CUSTOM
            else:
                grade = tasks[i][6]
            flags = (weekday_mask & 0x7F) | (0x80 if slot.enabled else 0x00)
            task = bytes([
                flags,
                slot.start_hour & 0xFF, slot.start_minute & 0xFF,
                slot.end_hour & 0xFF, slot.end_minute & 0xFF,
                0x01,                       # spray = 1
                grade,
            ])
            if i < len(tasks):
                tasks[i] = task
            else:
                tasks.append(task)
        payload = bytearray()
        payload += bytes([0x01, 0x00])                # sub-version
        payload += self._u16_be(len(tasks))           # task count u16
        for task in tasks:
            payload += task
        payload += self._task_trailer or SM_GW_TASK_TRAILER
        dps = [self._build_composite_dp(SM_GW_DP_MODE_TASKS, bytes(payload))]
        if slots and any(task[6] == SM_GW_GRADE_CUSTOM for task in tasks):
            dps.append(self._build_composite_dp(
                SM_GW_DP_CUSTOMIZE_GEAR,
                self._gear_payload(slots[0].work_seconds, slots[0].pause_seconds),
            ))
        return self._build_frame(dps)

    def _gear_payload(self, work: int, pause: int) -> bytes:
        """DP 15 body: run + pause, then the limits the device reported.

        Clamped to those limits only once the device has sent them; the
        defaults stand in for the wire format, not for the device's range.
        """
        limits = self._gear_limits
        if limits is not None:
            work = max(limits[0], min(limits[1], work))
            pause = max(limits[2], min(limits[3], pause))
        values = (work, pause) + (limits or SM_GW_GEAR_DEFAULT_LIMITS)
        return b"".join(self._u16_be(max(0, min(0xFFFF, int(v)))) for v in values)

    def _absorb_tasks(self, payload: bytes, result: dict) -> None:
        """Read DP 4 back: keep the task list, report the first task."""
        if len(payload) < 4:
            return
        count = (payload[2] << 8) | payload[3]
        end = 4 + count * SM_GW_TASK_LEN
        # Only the single-nozzle layout we write is understood; anything
        # else (multi-nozzle units) is left alone rather than misread.
        if len(payload) != end + len(SM_GW_TASK_TRAILER):
            _LOGGER.debug("Scent Marketing GW: unexpected DP 4 layout %s", payload.hex())
            return
        self._tasks = [
            bytes(payload[i:i + SM_GW_TASK_LEN])
            for i in range(4, end, SM_GW_TASK_LEN)
        ]
        self._task_trailer = bytes(payload[end:])
        if not self._tasks:
            return
        flags, s_h, s_m, e_h, e_m, _spray, grade = self._tasks[0]
        result["schedule_enabled"] = bool(flags & 0x80)
        result["weekday_mask"] = flags & 0x7F
        result["start_hour"], result["start_minute"] = s_h, s_m
        result["end_hour"], result["end_minute"] = e_h, e_m
        result["schedule_custom_mode"] = grade == SM_GW_GRADE_CUSTOM
        if grade != SM_GW_GRADE_CUSTOM:
            result["intensity"] = grade

    def _absorb_gear(self, payload: bytes, result: dict) -> None:
        """Read DP 15 back: customize-gear run/pause and their limits."""
        if len(payload) < SM_GW_GEAR_LEN:
            return
        run, pause, min_run, max_run, min_pause, max_pause = (
            (payload[i] << 8) | payload[i + 1] for i in range(0, SM_GW_GEAR_LEN, 2)
        )
        if 0 < min_run <= max_run and 0 < min_pause <= max_pause:
            self._gear_limits = (min_run, max_run, min_pause, max_pause)
        if run:
            result["work_seconds"] = run
        if pause:
            result["pause_seconds"] = pause

    @property
    def gear_limits(self) -> tuple[int, int, int, int] | None:
        """(min run, max run, min pause, max pause) as the device reported."""
        return self._gear_limits

    # ------------------------------------------------------------------
    # Notification parsing
    # ------------------------------------------------------------------

    def handle_transport_chunk(self, chunk: bytes) -> bytes | None:
        """Feed an on-wire 20-byte chunk into the reassembly buffer.

        Returns the reassembled inner frame once a short (< 20-byte) chunk
        is received signalling end-of-frame, otherwise None.
        """
        if len(chunk) < 2:
            return None
        # Strip the (nonce, seq) header.
        self._notify_buffer.append(chunk[2:])
        if len(chunk) < 20:
            frame = b"".join(self._notify_buffer)
            self._notify_buffer.clear()
            # Some firmwares periodically send a noise pulse rather than a
            # data frame; the app discards them.
            if frame.hex() == SM_GW_HEARTBEAT_HEX:
                return None
            return frame
        return None

    def parse_notification(self, data: bytes) -> dict:
        """Parse a single on-wire chunk. Returns updates only on full frames."""
        frame = self.handle_transport_chunk(data)
        if frame is None:
            return {}
        return self.parse_frame(frame)

    def parse_frame(self, frame: bytes) -> dict:
        """Parse a reassembled DP frame."""
        if self._tuya_dp_mode:
            return self._parse_frame_tuya(frame)
        result: dict = {}
        # The frame begins with two bytes that the app reads as a 16-bit
        # DP-ID, before any framing header. The original parser starts at
        # index 2 and treats those leading bytes as throw-away count info.
        idx = 2
        while idx < len(frame):
            if idx + 1 >= len(frame):
                break
            dp_id = (frame[idx] << 8) | frame[idx + 1]
            idx += 2
            try:
                idx = self._parse_dp(frame, idx, dp_id, result)
            except (IndexError, ValueError) as err:
                _LOGGER.debug("Scent Marketing GW: DP parse failed at idx=%d dp=%d: %s",
                              idx, dp_id, err)
                break
        return result

    def _parse_frame_tuya(self, frame: bytes) -> dict:
        """Parse a PID-98 frame using Tuya-style type-driven length decoding.

        Mirrors `HexConver.dpStringToJson`. The wire layout is identical to
        the regular frame but the parser interprets the type-tag byte as
        a hint for the value length (low-nibble = byte-count, 0xAF / 0xBF
        = length-prefixed).
        """
        result: dict = {}
        if len(frame) < 2:
            return result
        dp_count = frame[1] & 0xFF
        idx = 2
        for _ in range(dp_count):
            if idx + 3 > len(frame):
                break
            dp_id = (frame[idx] << 8) | frame[idx + 1]
            type_tag = frame[idx + 2]
            idx += 3
            if type_tag in (SM_GW_TYPE_BINARY, SM_GW_TYPE_TEXT):
                if idx + 2 > len(frame):
                    break
                length = (frame[idx] << 8) | frame[idx + 1]
                idx += 2
                payload = frame[idx:idx + length]
                idx += length
                # Reuse the regular DP handler by faking it received a
                # composite payload.
                self._dispatch_composite(dp_id, type_tag, payload, result)
            else:
                size = type_tag & 0x0F
                payload = frame[idx:idx + size]
                idx += size
                if dp_id == SM_GW_DP_POWER and len(payload) >= 1:
                    result["power"] = payload[0] == 1
                    result["phase"] = "idle" if result["power"] else "off"
                elif dp_id == SM_GW_DP_LOCK and len(payload) >= 1:
                    result["lock"] = payload[0] == 1
        return result

    def _dispatch_composite(self, dp_id: int, type_tag: int, payload: bytes, result: dict) -> None:
        """Composite-DP dispatcher shared by binary + Tuya parsers."""
        if dp_id == SM_GW_DP_VERSION:
            result["firmware_version"] = payload.split(b"\x00", 1)[0].decode("ascii", errors="replace")
        elif dp_id == SM_GW_DP_NAME:
            text = payload.rstrip(b"\x00").decode("utf-8", errors="replace").strip()
            if text:
                result["device_name"] = text
        elif dp_id == SM_GW_DP_REMARK:
            text = payload.rstrip(b"\x00").decode("utf-8", errors="replace").strip()
            if text:
                result["remark"] = text
        elif dp_id == SM_GW_DP_BATTERY and len(payload) >= 3:
            result["battery"] = payload[1] & 0xFF
        elif dp_id == SM_GW_DP_OIL and len(payload) >= 1:
            first = payload[0] & 0xFF
            if 113 <= first <= 127 and len(payload) >= 7:
                result["oil_remaining"] = (payload[5] << 8) | payload[6]
            elif len(payload) >= 2:
                pct_byte = payload[1] & 0xFF
                if pct_byte not in (0xE0,):
                    result["oil_remaining"] = int(pct_byte / 2.55)
        elif dp_id == SM_GW_DP_LIGHT and len(payload) >= 2:
            light_type = payload[0] & 0xFF
            light_status = payload[1] & 0xFF
            if light_type == 1:
                result["light_on"] = light_status == 1
            elif light_type in (3, 7):
                result["light_on"] = light_status in (1, 2)
            else:
                result["light_on"] = False
        elif dp_id == SM_GW_DP_PASSWORD and len(payload) >= 1:
            result["password_required"] = payload[0] != SM_GW_PASSWORD_OK_BYTE
        elif dp_id == SM_GW_DP_FAN and len(payload) >= 3:
            # [size, max_level, current_level] — surface current_level only.
            result["fan"] = (payload[2] & 0xFF) > 0
        elif dp_id == SM_GW_DP_MODE_TASKS:
            self._absorb_tasks(payload, result)
        elif dp_id == SM_GW_DP_CUSTOMIZE_GEAR:
            self._absorb_gear(payload, result)

    def _parse_dp(self, frame: bytes, idx: int, dp_id: int, result: dict) -> int:
        """Parse a single DP starting at `idx`. Returns the new index."""
        if dp_id == SM_GW_DP_POWER:
            result["power"] = (frame[idx + 1] & 0xFF) == 1
            result["phase"] = "idle" if result["power"] else "off"
            return idx + 2

        if dp_id == SM_GW_DP_LOCK:
            result["lock"] = frame[idx + 1] == 1
            return idx + 2

        # All remaining DPs we care about are composite (AF/BF-tagged)
        # with a 2-byte big-endian length prefix.
        type_tag = frame[idx]
        if type_tag not in (SM_GW_TYPE_BINARY, SM_GW_TYPE_TEXT):
            # Unknown / inline DP — bail out, the rest of the frame is
            # likely misaligned anyway.
            return len(frame)

        length = (frame[idx + 1] << 8) | frame[idx + 2]
        payload_start = idx + 3
        payload = frame[payload_start:payload_start + length]
        self._dispatch_composite(dp_id, type_tag, payload, result)
        return payload_start + length


class ScentMarketingGwXorProtocol(ScentMarketingGwProtocol):
    """Scent Marketing — GW family with XOR-encrypted JSON payloads.

    Used by WiFi (mfr-data leading byte 01/02/03) and Cellular (B1/B2)
    variants. The transport layer is identical to plain GW (multi-packet
    chunking on EE01/EE02/EE03), but the inner payload is JSON encrypted
    with a 256-byte lookup-table stream cipher keyed by the MAC address.
    """

    device_type = DeviceType.SCENT_MARKETING_GW_XOR

    def __init__(self, mac: str = "", tuya_dp_mode: bool = False) -> None:
        super().__init__(tuya_dp_mode=tuya_dp_mode)
        # MAC is needed for the encryption key. Some flows learn it only
        # after the first advertisement is observed, so we allow updates.
        self._mac = mac.upper().replace(":", "")

    def set_mac(self, mac: str) -> None:
        self._mac = mac.upper().replace(":", "")

    # ------------------------------------------------------------------
    # XOR stream cipher (HexConver.dataEncrypt / dataDecrypt)
    # ------------------------------------------------------------------

    def _xor_keystream_start(self, nonce: int) -> int:
        if len(self._mac) < 10:
            raise ValueError("XOR protocol requires a 12-hex-char MAC")
        return int(self._mac[8:10], 16) ^ (nonce & 0xFF)

    def encrypt(self, plaintext: bytes) -> bytes:
        """Encrypt a JSON payload. The first byte of the result is the nonce."""
        nonce = random.randint(0, len(SM_GW_XOR_DICT) - 1)
        out = bytearray(len(plaintext) + 1)
        out[0] = nonce
        idx = self._xor_keystream_start(nonce)
        for i, b in enumerate(plaintext):
            out[i + 1] = SM_GW_XOR_DICT[idx & 0xFF] ^ b
            idx += 1
        return bytes(out)

    def decrypt(self, ciphertext: bytes) -> bytes:
        if len(ciphertext) < 2:
            return b""
        nonce = ciphertext[0]
        idx = self._xor_keystream_start(nonce)
        out = bytearray(len(ciphertext) - 1)
        for i in range(1, len(ciphertext)):
            out[i - 1] = SM_GW_XOR_DICT[idx & 0xFF] ^ ciphertext[i]
            idx += 1
        return bytes(out)

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------
    # WiFi-flagged GW devices receive the same DP frame as plain BLE
    # devices, just wrapped in an outer `{"time": <unix>, "data": {<dps>}}`
    # JSON and then run through the XOR stream cipher. We reuse the parent
    # class's binary frame builders and translate them into the JSON
    # representation Mirrors of `IOTDataParse.writeDeviceProperty()` use.

    @staticmethod
    def _wrap_for_wire(dp_json: dict) -> bytes:
        wrapped = {"time": int(time.time()), "data": dp_json}
        return json.dumps(wrapped, separators=(",", ":")).encode("utf-8")

    @staticmethod
    def _dp_to_json(dp_id: int, value: int | str, type_int: int) -> dict:
        return {str(dp_id): {"type": type_int, "value": value}}

    def build_power(self, on: bool) -> bytes:
        dp_json = self._dp_to_json(SM_GW_DP_POWER, 1 if on else 0, SM_GW_TYPE_BOOL)
        return self.encrypt(self._wrap_for_wire(dp_json))

    def build_lock(self, on: bool) -> bytes:
        dp_json = self._dp_to_json(SM_GW_DP_LOCK, 1 if on else 0, SM_GW_TYPE_LOCK)
        return self.encrypt(self._wrap_for_wire(dp_json))

    def build_light(self, on: bool, light_type: int = 1) -> bytes:
        # DP-11 light, same 2-byte payload as the plain GW binary frame
        # ([light_type, on/off]) — in the app's JSON write path a composite
        # (0xAF) value travels as a hex string (mirrors writeDeviceProperty();
        # not yet verified on XOR hardware).
        payload = bytes([light_type & 0xFF, 0x01 if on else 0x00])
        dp_json = self._dp_to_json(SM_GW_DP_LIGHT, payload.hex(), SM_GW_TYPE_BINARY)
        return self.encrypt(self._wrap_for_wire(dp_json))

    def build_query(self) -> bytes:
        # The device emits state automatically; an explicit query is not
        # part of the WiFi-XOR protocol. We still send something to nudge
        # the firmware (the plaintext init packet) — encrypted, so the
        # device's input pipeline accepts it.
        return self.encrypt(b'{"query":1}')

    # ------------------------------------------------------------------
    # Notification parsing
    # ------------------------------------------------------------------

    def parse_notification(self, data: bytes) -> dict:
        frame = self.handle_transport_chunk(data)
        if frame is None:
            return {}
        try:
            plaintext = self.decrypt(frame)
            obj = json.loads(plaintext.decode("utf-8", errors="replace"))
        except Exception as err:
            _LOGGER.debug("Scent Marketing GW-XOR: decrypt/parse failed: %s", err)
            return {}
        return self._map_json_state(obj)

    @staticmethod
    def _map_json_state(obj: dict) -> dict:
        """Translate the device's JSON state into our DiffuserState fields.

        Accepts both the `{<dp_id>: {"type": ..., "value": ...}}` flat form
        and the `{"time": ..., "data": {...}}` wrapped form the Android
        app uses on the write path.
        """
        if not isinstance(obj, dict):
            return {}
        if "data" in obj and isinstance(obj["data"], dict):
            obj = obj["data"]
        result: dict = {}
        for raw_key, raw_val in obj.items():
            try:
                dp_id = int(raw_key)
            except (TypeError, ValueError):
                continue
            value = raw_val
            if isinstance(raw_val, dict):
                value = raw_val.get("value", raw_val)
            if dp_id == SM_GW_DP_POWER:
                result["power"] = bool(int(value)) if value not in (None, "") else False
                result["phase"] = "idle" if result["power"] else "off"
            elif dp_id == SM_GW_DP_LOCK:
                result["lock"] = bool(int(value)) if value not in (None, "") else False
            elif dp_id == SM_GW_DP_LIGHT:
                raw = value
                if isinstance(raw, str):
                    try:
                        raw = bytes.fromhex(raw)
                    except ValueError:
                        raw = b""
                if isinstance(raw, (list, tuple)):
                    raw = bytes(raw)
                if isinstance(raw, (bytes, bytearray)) and len(raw) >= 2:
                    light_type, light_status = raw[0] & 0xFF, raw[1] & 0xFF
                    if light_type == 1:
                        result["light_on"] = light_status == 1
                    elif light_type in (3, 7):
                        result["light_on"] = light_status in (1, 2)
                    else:
                        result["light_on"] = False
            elif dp_id == SM_GW_DP_BATTERY:
                try:
                    result["battery"] = int(value, 16) if isinstance(value, str) else int(value)
                except (TypeError, ValueError):
                    pass
            elif dp_id == SM_GW_DP_NAME and isinstance(value, str):
                # Tuya-style BF values arrive as hex strings; try to decode.
                try:
                    decoded = bytes.fromhex(value).rstrip(b"\x00").decode("utf-8", errors="replace")
                    if decoded:
                        result["device_name"] = decoded.strip()
                except ValueError:
                    result["device_name"] = value
        return result


# ---------------------------------------------------------------------------
# Scent Tech / ScentLab (YooAI OEM)
# ---------------------------------------------------------------------------
# The timer record, frame builder and frame assembler follow @alexlewer's
# ScentLab BLE integration (github.com/alexlewer/scentlab-ble):
#
#   Copyright (c) 2026 Alex Lewer. MIT License. Permission is hereby
#   granted, free of charge, to any person obtaining a copy of this
#   software and associated documentation files, to deal in the Software
#   without restriction, subject to including this notice. THE SOFTWARE
#   IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.
#
# The 0x21 state push is from @marzliak's live Scent Tech capture (#36).

@dataclass(frozen=True)
class ScentTechTimer:
    """One 16-byte Scent Tech timer record.

    Writes send back the whole record with one field changed, so the
    serial and the server-assigned timer id survive untouched.
    """

    enabled: bool
    serial: int
    weekdays: int          # bit0 Mon … bit6 Sun, bit7 = any day set
    start_minute: int      # minute of day, 0..1439
    stop_minute: int
    run_seconds: int
    pause_seconds: int
    timer_id: int

    @classmethod
    def from_bytes(cls, data: bytes) -> "ScentTechTimer":
        if len(data) != SCENT_TECH_TIMER_RECORD_SIZE:
            raise ValueError(f"expected 16 timer bytes, got {len(data)}")
        return cls(
            enabled=data[0] != 0,
            serial=data[1],
            weekdays=int.from_bytes(data[2:4], "little"),
            start_minute=int.from_bytes(data[4:6], "little"),
            stop_minute=int.from_bytes(data[6:8], "little"),
            run_seconds=int.from_bytes(data[8:10], "little"),
            pause_seconds=int.from_bytes(data[10:12], "little"),
            timer_id=int.from_bytes(data[12:16], "little"),
        )

    def to_bytes(self) -> bytes:
        return b"".join((
            bytes((int(self.enabled), self.serial & 0xFF)),
            self.weekdays.to_bytes(2, "little"),
            self.start_minute.to_bytes(2, "little"),
            self.stop_minute.to_bytes(2, "little"),
            self.run_seconds.to_bytes(2, "little"),
            self.pause_seconds.to_bytes(2, "little"),
            self.timer_id.to_bytes(4, "little"),
        ))

    def with_changes(self, **changes) -> "ScentTechTimer":
        return replace(self, **changes)


class ScentTechProtocol(BleProtocol):
    """Scent Tech / ScentLab diffusers ("Scent-<serial>", YooAI OEM).

    Session (mirrors both apps): password-status query 0x47, the
    password 0x48 if one is configured, enquiry 0x09 01 00, capability
    query 0x51. Timers are read with 0x08 (-> 0x88, five 16-byte
    records) and written one record at a time with 0x14 (-> 0x94).
    """

    device_type = DeviceType.SCENT_TECH
    service_uuid = SCENT_TECH_SERVICE_UUID
    write_char_uuid = SCENT_TECH_CHAR_UUID
    notify_char_uuid = SCENT_TECH_CHAR_UUID

    def __init__(self) -> None:
        self._rx_buffer = bytearray()

    # -- framing -----------------------------------------------------------

    @staticmethod
    def _frame(command: int, data: bytes = b"") -> bytes:
        body = SCENT_TECH_HEADER + bytes((len(data) + 1, command)) + data
        return body + bytes(((-sum(body)) & 0xFF, SCENT_TECH_TRAILER))

    def _feed(self, data: bytes) -> list[bytes]:
        """Append a notification and return every complete, valid frame.

        LEN gives the frame size up front, so a reply split across
        notifications (the 0x88 timer table is 88 bytes) is held until
        the rest arrives.
        """
        self._rx_buffer.extend(data)
        frames: list[bytes] = []
        while True:
            start = self._rx_buffer.find(SCENT_TECH_HEADER)
            if start < 0:
                # Keep a lone 0x55 that may be the first header byte.
                if self._rx_buffer.endswith(SCENT_TECH_HEADER[:1]):
                    self._rx_buffer[:] = SCENT_TECH_HEADER[:1]
                else:
                    self._rx_buffer.clear()
                return frames
            del self._rx_buffer[:start]
            if len(self._rx_buffer) < 3:
                return frames
            size = self._rx_buffer[2] + 5
            if len(self._rx_buffer) < size:
                return frames
            frame = bytes(self._rx_buffer[:size])
            del self._rx_buffer[:size]
            if frame[-1] != SCENT_TECH_TRAILER or sum(frame[:-1]) & 0xFF:
                _LOGGER.debug("Scent Tech: dropping invalid frame %s", frame.hex())
                continue
            frames.append(frame)

    # -- TX ----------------------------------------------------------------

    def build_power(self, on: bool) -> bytes:
        return self._frame(
            SCENT_TECH_CMD_CONTROL,
            bytes((SCENT_TECH_ACTION_POWER, 0x01 if on else 0x00, 0x00)),
        )

    def build_query(self) -> bytes:
        return self._frame(SCENT_TECH_CMD_READ_TIMERS)

    def build_session_frames(self, password: str | None) -> list[bytes]:
        """Frames that open a session, in the apps' order."""
        frames = [self._frame(SCENT_TECH_CMD_PW_QUERY)]
        if password:
            encoded = password.encode("ascii", errors="replace")[:4]
            frames.append(self._frame(
                SCENT_TECH_CMD_PW_SUBMIT, bytes((len(encoded),)) + encoded,
            ))
        frames.append(self._frame(SCENT_TECH_CMD_ENQUIRY, b"\x01\x00"))
        frames.append(self._frame(SCENT_TECH_CMD_CAPABILITY))
        return frames

    def build_write_timer(self, timer: ScentTechTimer) -> bytes:
        return self._frame(SCENT_TECH_CMD_WRITE_TIMER, timer.to_bytes())

    def build_time_sync(self, now: datetime | None = None) -> bytes:
        """Local wall-clock time, encoded as if it were a UTC epoch.

        That is what both apps send, and the firmware compares its timer
        windows against it. Sending real UTC shifts every window by the
        UTC offset (@marzliak saw 3 h in São Paulo, #36).
        """
        if now is None:
            try:
                from homeassistant.util import dt as dt_util
                now = dt_util.now()
            except ImportError:
                now = datetime.now().astimezone()
        wall = now.replace(tzinfo=timezone.utc)
        ts = int(wall.timestamp()) & 0xFFFFFFFF
        return self._frame(SCENT_TECH_CMD_TIME_SYNC, ts.to_bytes(4, "little"))

    # -- RX ----------------------------------------------------------------

    def parse_notification(self, data: bytes) -> dict:
        result: dict = {}
        for frame in self._feed(bytes(data)):
            command = frame[3]
            payload = frame[4:-2]
            if command == SCENT_TECH_RESP_TIMERS:
                timers = self._parse_timers(payload)
                if timers is not None:
                    result["timer_slots"] = timers
            elif command == SCENT_TECH_RESP_STATE and len(payload) > 4:
                power = bool(payload[4] & 0x01)
                result["power"] = power
                result["phase"] = "idle" if power else "off"
            elif command == SCENT_TECH_RESP_PW_QUERY and payload:
                result["password_required"] = payload[0] != 0
            elif command == SCENT_TECH_RESP_PW_SUBMIT and payload:
                if payload[0] == 0:
                    _LOGGER.warning("Scent Tech: device rejected the password")
            elif command == SCENT_TECH_RESP_WRITE_TIMER:
                result["timer_write_ack"] = True
        return result

    @staticmethod
    def _parse_timers(payload: bytes) -> dict[int, ScentTechTimer] | None:
        """0x88 payload: u16 LE record count, then that many records."""
        if len(payload) < 2:
            return None
        count = int.from_bytes(payload[0:2], "little")
        size = SCENT_TECH_TIMER_RECORD_SIZE
        if len(payload) < 2 + count * size:
            _LOGGER.debug(
                "Scent Tech: timer frame declares %d records but has %d bytes",
                count, len(payload),
            )
            return None
        return {
            index + 1: ScentTechTimer.from_bytes(
                payload[2 + index * size:2 + (index + 1) * size]
            )
            for index in range(count)
        }


# ---------------------------------------------------------------------------
# AI-Diffuser app (com.lm.aidiffuser) — JSON-wrapped FE EF frames
# ---------------------------------------------------------------------------

@dataclass
class AiDiffuserSlot:
    """One of the six schedule slots, as read from a 06/07 table frame."""

    start_hour: int = 0
    start_minute: int = 0
    end_hour: int = 0
    end_minute: int = 0
    work_seconds: int = 0
    pause_seconds: int = 0
    enabled: bool = False


class AiDiffuserProtocol(BleProtocol):
    """AI-Diffuser app devices (e.g. ADS644BT), decoded from the Android app.

    Transport: one Telink characteristic (2b10) carries both directions.
    Commands are JSON envelopes ``{"TYPE":4,"ID":"0","TO":"<mac as
    decimal>","MSG":"order:FEEF…EFFF"}`` holding a 24-byte frame. Replies
    are JSON objects whose ``ALL`` holds the frame as space-separated hex;
    64-byte frames arrive as two parts (``num``/``duan``). The device also
    echoes each command envelope back, which is ignored here. BLE
    notifications are split at the ATT MTU, so objects are reassembled
    from a text buffer before decoding.

    No login: the app only *reads* the device password (02) and compares
    it locally.
    """

    device_type = DeviceType.AI_DIFFUSER
    service_uuid = AI_DIFFUSER_SERVICE_UUID
    write_char_uuid = AI_DIFFUSER_CHAR_UUID
    notify_char_uuid = AI_DIFFUSER_CHAR_UUID
    # Polled: connecting and reading are silent. Only the clock write
    # (00 07) makes the unit beep three times, so the clock is never set
    # automatically — the Sync Time button does it on demand.
    periodic_refresh = True

    _RX_MAX = 4096
    _FRAME_LEN = 24

    def __init__(self, mac: str = "") -> None:
        mac = (mac or "").replace(":", "")
        try:
            self._to_id = str(int(mac, 16)) if mac else "0"
        except ValueError:
            self._to_id = "0"
        if self._to_id == "0":
            # macOS (CoreBluetooth) hands out UUIDs instead of MACs. The
            # ADS644BT ignores TO, so "0" still works there.
            _LOGGER.debug("AI-Diffuser: address %r is not a MAC, sending TO \"0\"", mac)
        self.reset_rx()
        # Last-read device data, kept so writes can reuse what the device
        # reported (gear/pump bytes, day masks) and so derived fields can
        # be recomputed whichever frame arrives last.
        self._tables: dict[int, list[AiDiffuserSlot]] = {}
        self._day_masks: list[int] | None = None
        self._gears: list[int] | None = None
        self._pumps: list[int] | None = None
        self._gear_mode: bool | None = None
        self._active_index: int | None = None   # 0-based slot the device is in
        self._edit_index: int | None = None     # 0-based slot schedule edits target
        self.model: str | None = None
        self.hardware_version: str | None = None
        # The full read-back runs once per HA session; later connects (the
        # 5-minute refresh, commands) only send what they need, which also
        # leaves fewer frames to lose on a weak link.
        self.full_read_needed = True
        self.oil_speed: tuple[int, int] | None = None
        self.oil_capacity: int | None = None
        # Set when a week (09) / schedule table (06, 07) reply is decoded;
        # cleared by begin_schedule_read() before a read-modify-write.
        self._week_fresh = False
        self._status_fresh = False
        self._tables_fresh: set[int] = set()

    def begin_schedule_read(self) -> list[bytes]:
        """Start a fresh read of the day masks and the active table.

        Returns the frames to send; schedule_fresh turns True once the
        status, the day masks and the live table have been decoded. The
        status is always re-read: the mode may have been switched in the
        app since the last poll, and a slot write carries the mode byte.
        Which table is live is only known from that reply, so both are read.
        """
        self._week_fresh = False
        self._status_fresh = False
        self._tables_fresh = set()
        return [
            self._read(AI_DIFFUSER_CMD_STATUS), self.build_week_query(),
            self._read(AI_DIFFUSER_CMD_CUSTOM), self._read(AI_DIFFUSER_CMD_GEAR),
        ]

    @property
    def schedule_fresh(self) -> bool:
        """True once the reads from begin_schedule_read() have come back."""
        if not self._week_fresh or not self._status_fresh or self._gear_mode is None:
            return False
        active = AI_DIFFUSER_CMD_GEAR if self._gear_mode else AI_DIFFUSER_CMD_CUSTOM
        return active in self._tables_fresh

    @property
    def schedule_known(self) -> bool:
        """True once the mode, the day masks and the active table were read.

        Slot writes rebuild the whole slot record from these; writing
        before they're known would overwrite the slot with defaults.
        """
        if self._gear_mode is None or self._day_masks is None:
            return False
        active = AI_DIFFUSER_CMD_GEAR if self._gear_mode else AI_DIFFUSER_CMD_CUSTOM
        return active in self._tables

    def diagnostics(self) -> dict:
        """Parsed schedule state for the diagnostics download."""
        return {
            "gear_mode": self._gear_mode,
            "active_slot": self._active_index + 1 if self._active_index is not None else None,
            "edit_slot": self.active_slot,
            "full_read_needed": self.full_read_needed,
            "day_masks": [f"{m:02X}" for m in self._day_masks] if self._day_masks else None,
            "gears": self._gears,
            "pumps": [f"{p:02X}" for p in self._pumps] if self._pumps else None,
            "tables": {
                f"{kind:02X}": [asdict(slot) for slot in slots]
                for kind, slots in self._tables.items()
            },
            "model": self.model,
            "hardware_version": self.hardware_version,
        }

    def session_frames(self) -> list[bytes]:
        """Frames to send right after connecting (never the clock: it beeps)."""
        return self.build_read_queries() if self.full_read_needed else []

    def reset_rx(self) -> None:
        self._rx = ""
        self._parts: list[str] = []

    # ---- encoding -------------------------------------------------------

    @classmethod
    def _frame(cls, *payload: int) -> str:
        body = bytes([0xFE, 0xEF, *payload])
        body += bytes(cls._FRAME_LEN - 2 - len(body)) + b"\xEF\xFF"
        return body.hex().upper()

    def _envelope(self, frame_hex: str) -> bytes:
        msg = {"TYPE": 4, "ID": "0", "TO": self._to_id, "MSG": "order:" + frame_hex}
        return json.dumps(msg, separators=(",", ":")).encode("utf-8")

    def _read(self, cmd: int) -> bytes:
        return self._envelope(self._frame(cmd))

    def build_query(self) -> bytes:
        return self._read(AI_DIFFUSER_CMD_STATUS)

    def build_oil_query(self) -> bytes:
        return self._read(AI_DIFFUSER_CMD_OIL)

    def build_week_query(self) -> bytes:
        return self._read(AI_DIFFUSER_CMD_WEEK)

    def build_table_query(self) -> bytes:
        """Read the schedule table of the mode the device is in."""
        return self._read(AI_DIFFUSER_CMD_GEAR if self._gear_mode else AI_DIFFUSER_CMD_CUSTOM)

    def build_read_queries(self) -> list[bytes]:
        """Read-back sent after every connect (mirrors OrderSender.searchAll)."""
        return [
            self._read(AI_DIFFUSER_CMD_HARDWARE),
            self._read(AI_DIFFUSER_CMD_WEEK),
            self._read(AI_DIFFUSER_CMD_CUSTOM),
            self._read(AI_DIFFUSER_CMD_GEAR),
            self._read(AI_DIFFUSER_CMD_OIL),
            self._read(AI_DIFFUSER_CMD_STATUS),
        ]

    def build_oil_set(self, current_ml: float, rate_mlh: float | None = None) -> bytes:
        """Set the oil left in the bottle (00 19, the app's Oil Set "save").

        Carries the consumption rate and capacity too: the rate as last
        read unless `rate_mlh` is given, the capacity as last read.
        Values go out big-endian like the app's (read back LE).
        The unit returns to the last value set this way after a power
        cycle, which is why device.py restores the tracked level.
        """
        if self.oil_speed is None or self.oil_capacity is None:
            raise ValueError("oil settings not read yet")
        if rate_mlh is None:
            speed, speed_dec = self.oil_speed
        else:
            speed = int(rate_mlh)
            speed_dec = int(round((rate_mlh - speed) * 10000))
            if speed_dec >= 10000:
                speed, speed_dec = speed + 1, 0
        current_ml = max(0.0, min(float(self.oil_capacity), float(current_ml)))
        whole = int(current_ml)
        frac = int(round((current_ml - whole) * 10000))
        if frac >= 10000:
            whole, frac = whole + 1, 0
        values = (speed, whole, self.oil_capacity, speed_dec, frac)
        payload = [b for v in values for b in ((v >> 8) & 0xFF, v & 0xFF)]
        return self._envelope(self._frame(0x00, AI_DIFFUSER_SUB_OIL, *payload))

    def build_power(self, on: bool) -> bytes:
        # Verified on an ADS644BT: 00 starts the program, 01 stops it.
        return self._envelope(self._frame(0x00, AI_DIFFUSER_SUB_POWER, 0x00 if on else 0x01))

    def build_time_sync(self, now: datetime | None = None) -> bytes:
        if now is None:
            # Local wall-clock time, which the schedule windows run on.
            # The HA process zone is often UTC in containers, so use HA's
            # configured zone (same as Scent Tech).
            try:
                from homeassistant.util import dt as dt_util
                now = dt_util.now()
            except ImportError:
                now = datetime.now().astimezone()
        return self._envelope(self._frame(
            0x00, AI_DIFFUSER_SUB_TIME,
            (now.year >> 8) & 0xFF, now.year & 0xFF, now.month, now.day,
            now.isoweekday(), now.hour, now.minute, now.second,
        ))

    @property
    def active_slot(self) -> int:
        """1-based slot that schedule edits apply to."""
        return (self._edit_index if self._edit_index is not None else 0) + 1

    def build_schedule(self, slot: ScheduleSlot, weekday_mask: int | None = None) -> list[bytes]:
        """Write the slot the device is in (the single-schedule entities)."""
        return self.build_slot_frames(
            self.active_slot,
            slot.start_hour, slot.start_minute, slot.end_hour, slot.end_minute,
            slot.work_seconds, slot.pause_seconds, slot.enabled, weekday_mask,
        )

    def build_slot_frames(
        self, n: int,
        start_hour: int, start_minute: int, end_hour: int, end_minute: int,
        work_seconds: int, pause_seconds: int, enabled: bool,
        weekday_mask: int | None = None,
    ) -> list[bytes]:
        """Slot write (00 18) followed by its day-mask write (00 14).

        Layout from TimerSetFragment.SendRunnable. Times and durations go
        out big-endian although the device reports them little-endian —
        that is what the app does. Gear and pump bytes are written back as
        read so an edit doesn't change them. Day mask: bit 0 = Monday …
        bit 6 = Sunday (TimeUtils.getWeekData).
        """
        i = n - 1
        gear_mode = bool(self._gear_mode)
        gear = self._gears[i] if self._gears else 0
        if gear == 0xFF:
            gear = 0
        # The app only ever writes 00 or a 10/11/12 pump selection; an
        # unused slot reads back FF, which must not be echoed.
        pump = self._pumps[i] if self._pumps else 0
        if pump not in (0x10, 0x11, 0x12):
            pump = 0x00
        work = 0 if gear_mode else max(0, min(0xFFFF, int(work_seconds)))
        pause = 0 if gear_mode else max(0, min(0xFFFF, int(pause_seconds)))
        if weekday_mask is None:
            weekday_mask = self._day_masks[i] if self._day_masks else 0x7F
        slot_frame = self._frame(
            0x00, AI_DIFFUSER_SUB_SLOT, 0x01 if gear_mode else 0x00, n,
            start_hour, start_minute, end_hour, end_minute,
            work >> 8, work & 0xFF, pause >> 8, pause & 0xFF,
            0x05, 0x0A,
            0x00 if enabled else (1 << i),
            gear & 0xFF, 0x00, 0x00, 0x00, pump & 0xFF,
        )
        week_frame = self._frame(
            0x00, AI_DIFFUSER_SUB_WEEK, 0x01 if gear_mode else 0x00, n,
            weekday_mask & 0x7F,
        )
        return [self._envelope(slot_frame), self._envelope(week_frame)]

    def build_timer_frames(self, n: int, timer: "ScentTechTimer") -> list[bytes]:
        """Write one slot from the shared per-slot record (Schedule N entities)."""
        return self.build_slot_frames(
            n,
            timer.start_minute // 60, timer.start_minute % 60,
            timer.stop_minute // 60, timer.stop_minute % 60,
            timer.run_seconds, timer.pause_seconds, timer.enabled,
            timer.weekdays & 0x7F,
        )

    # ---- decoding -------------------------------------------------------

    def parse_notification(self, data: bytes) -> dict:
        self._rx += data.decode("utf-8", errors="replace")
        if len(self._rx) > self._RX_MAX:
            _LOGGER.debug("AI-Diffuser: RX buffer overflow, dropping %d chars", len(self._rx))
            self.reset_rx()
            return {}
        result: dict = {}
        # Every object the device sends is flat JSON whose strings hold no
        # braces, so an object ends at the first "}" after its "{". A "{"
        # before that "}" means the previous object lost its tail (a
        # dropped notification): skip to the new one instead of waiting
        # on an object that will never complete.
        while True:
            start = self._rx.find("{")
            if start < 0:
                self._rx = ""
                break
            close = self._rx.find("}", start)
            following = self._rx.find("{", start + 1)
            if following >= 0 and (close < 0 or following < close):
                _LOGGER.debug("AI-Diffuser: dropping truncated object %r", self._rx[start:following])
                self._rx = self._rx[following:]
                continue
            if close < 0:
                self._rx = self._rx[start:]   # rest arrives in the next notification
                break
            chunk = self._rx[start:close + 1]
            self._rx = self._rx[close + 1:]
            try:
                obj = json.loads(chunk)
            except ValueError:
                _LOGGER.debug("AI-Diffuser: dropping malformed object %r", chunk)
                continue
            if isinstance(obj, dict):
                result.update(self._handle_object(obj))
        if self.full_read_needed and self.schedule_known:
            # Cleared on the replies, not on sending: a read-back lost on a
            # weak link is resent on the next connect (the 5-minute poll).
            self.full_read_needed = False
        return result

    def _handle_object(self, obj: dict) -> dict:
        if "ALL" not in obj:
            return {}   # echo of our own command envelope
        text = str(obj["ALL"])
        num = obj.get("num")
        duan = obj.get("duan")
        if isinstance(num, int) and num > 1 and isinstance(duan, int):
            if duan == 0:
                self._parts = []
            self._parts.append(text)
            if duan != num - 1:
                return {}
            text = " ".join(self._parts)
            self._parts = []
        tokens = text.replace("|", " ").split()
        try:
            frame = [int(t, 16) for t in tokens]
        except ValueError:
            _LOGGER.debug("AI-Diffuser: non-hex ALL payload: %r", text)
            return {}
        if len(frame) < 4 or frame[0] != 0xFE or frame[1] != 0xEF:
            return {}
        return self._decode(frame)

    @staticmethod
    def _le16(lo: int, hi: int) -> int:
        return lo | (hi << 8)

    @staticmethod
    def _ascii(values: list[int]) -> str:
        return "".join(chr(v) for v in values if 27 <= v <= 126).strip()

    def _decode(self, f: list[int]) -> dict:
        kind = f[2]
        if len(f) == 24 and kind == AI_DIFFUSER_CMD_STATUS:
            return self._decode_status(f)
        if len(f) == 24 and kind == AI_DIFFUSER_CMD_OIL:
            return self._decode_oil(f)
        if len(f) == 64 and kind == AI_DIFFUSER_CMD_HARDWARE:
            self.model = self._ascii(f[3:35]) or None
            self.hardware_version = self._ascii(f[40:49]) or None
            out: dict = {}
            if self.model:
                out["model_code"] = self.model
            if self.hardware_version:
                out["firmware_version"] = self.hardware_version
            return out
        if len(f) == 64 and kind == AI_DIFFUSER_CMD_WEEK:
            self._day_masks = [f[3 + i] for i in range(AI_DIFFUSER_SLOTS)]
            self._week_fresh = True
            self._gears = [f[19 + i] for i in range(AI_DIFFUSER_SLOTS)]
            self._pumps = [f[27 + i] for i in range(AI_DIFFUSER_SLOTS)]
            return self._derived()
        if len(f) == 64 and kind in (AI_DIFFUSER_CMD_CUSTOM, AI_DIFFUSER_CMD_GEAR):
            disabled = f[60]
            slots = []
            for i in range(AI_DIFFUSER_SLOTS):
                slots.append(AiDiffuserSlot(
                    start_hour=f[3 + i], start_minute=f[9 + i],
                    end_hour=f[15 + i], end_minute=f[21 + i],
                    work_seconds=self._le16(f[27 + 2 * i], f[28 + 2 * i]),
                    pause_seconds=self._le16(f[39 + 2 * i], f[40 + 2 * i]),
                    enabled=not (disabled >> i) & 1,
                ))
            self._tables[kind] = slots
            self._tables_fresh.add(kind)
            out = self._derived()
            # Both tables end with a clock, but only the one for the
            # mode in use is live: the other repeats a stale time (seen
            # on an ADS644BT: 07 stuck at 16:00:12 while 06 tracked).
            active_kind = None if self._gear_mode is None else (
                AI_DIFFUSER_CMD_GEAR if self._gear_mode else AI_DIFFUSER_CMD_CUSTOM
            )
            if active_kind not in (None, kind):
                return out
            try:
                out["device_clock"] = datetime(
                    (f[51] << 8) | f[52], f[53], f[54], f[56], f[57], f[58],
                )
            except ValueError:
                pass
            return out
        _LOGGER.debug("AI-Diffuser: unhandled frame %02X (%d bytes)", kind, len(f))
        return {}

    def _decode_status(self, f: list[int]) -> dict:
        flags = f[3]
        power = not (flags & 0x01)            # Pump_Auto_Close
        self._gear_mode = bool(flags & 0x02)  # ModelType: 1 = gear (level) mode
        self._status_fresh = True
        pump_running = f[4] == 1
        self._active_index = f[5] if f[5] < AI_DIFFUSER_SLOTS else None
        if not power:
            phase = "off"
        elif self._active_index is None:
            phase = "idle"
        else:
            phase = "spraying" if pump_running else "paused"
        out: dict = {
            "power": power,
            "phase": phase,
            "fan": bool(flags & 0x10),        # Fan_Work_State
            "schedule_slot": self._active_index + 1 if self._active_index is not None else None,
        }
        out.update(self._derived())
        return out

    def _decode_oil(self, f: list[int]) -> dict:
        out: dict = {}
        current = self._le16(f[5], f[6])
        current_dec = self._le16(f[11], f[12])
        capacity = self._le16(f[7], f[8])
        speed = self._le16(f[3], f[4])
        decimal = self._le16(f[9], f[10])
        # Kept for the oil write (00 19), which carries all of them.
        self.oil_speed = (speed, decimal) if speed != 0xFFFF and decimal != 0xFFFF else None
        self.oil_capacity = capacity if capacity not in (0, 0xFFFF) else None
        if current != 0xFFFF:
            # Same as the app: integer mL plus a fraction in 1/10000 mL.
            frac = current_dec / 10000 if current_dec != 0xFFFF else 0.0
            out["oil_current_ml"] = round(current + frac, 1)
        if self.oil_capacity is not None:
            out["oil_max_ml"] = capacity
        if self.oil_speed is not None:
            out["oil_consumption_mlh"] = round(speed + decimal / 10000, 2)
        if "oil_current_ml" in out and "oil_max_ml" in out:
            out["oil_remaining"] = round(100 * out["oil_current_ml"] / out["oil_max_ml"])
        return out

    def _derived(self) -> dict:
        """Schedule fields for the slot the device is in (or the first enabled one)."""
        table = None
        if self._gear_mode is not None:
            table = self._tables.get(AI_DIFFUSER_CMD_GEAR if self._gear_mode else AI_DIFFUSER_CMD_CUSTOM)
        if table is None:
            return {}
        index = self._active_index
        if index is None:
            index = next((i for i, s in enumerate(table) if s.enabled), 0)
        self._edit_index = index
        slot = table[index]
        out = {
            "start_hour": slot.start_hour, "start_minute": slot.start_minute,
            "end_hour": slot.end_hour, "end_minute": slot.end_minute,
            "schedule_enabled": slot.enabled,
            "schedule_custom_mode": not self._gear_mode,
        }
        if not self._gear_mode and slot.work_seconds and slot.pause_seconds:
            out["work_seconds"] = slot.work_seconds
            out["pause_seconds"] = slot.pause_seconds
        if self._day_masks is not None:
            out["weekday_mask"] = self._day_masks[index]
            # All six slots in the record shape the per-slot (Schedule N)
            # entities share with Scent Tech: minutes of day, weekday bit
            # 0 = Monday … 6 = Sunday, bit 7 = "some day set".
            timers = {}
            for i, t in enumerate(table):
                mask = self._day_masks[i] & 0x7F if self._day_masks[i] != 0xFF else 0
                timers[i + 1] = ScentTechTimer(
                    enabled=t.enabled, serial=0,
                    weekdays=mask | (0x80 if mask else 0),
                    start_minute=t.start_hour * 60 + t.start_minute,
                    stop_minute=t.end_hour * 60 + t.end_minute,
                    run_seconds=t.work_seconds, pause_seconds=t.pause_seconds,
                    timer_id=0,
                )
            out["timer_slots"] = timers
        return out


# ---------------------------------------------------------------------------
# Bigben Aromasound (Lilywood / Lily / iAroma)
# ---------------------------------------------------------------------------

def aromasound_crc8(data: bytes) -> int:
    """Reflected CRC-8 Dallas/Maxim (poly 0x8C, init 0), as in SendData.CRC8."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8C if crc & 1 else crc >> 1
    return crc


class AromasoundProtocol(BleProtocol):
    """Bigben Aromasound app (com.sjty.drone) — Lilywood, Kumo, Fuji, ….

    Decoded from the official Android app (MainDevice and its per-model
    subclasses, SendData); see PROTOCOL.md. Confirmed on a Lilywood; the
    other models follow the app's per-model overrides (AromasoundModel).

    The mist command (F7) carries intensity, on/off, timer and mode in one
    frame, so the protocol keeps the last known values and rebuilds the
    whole frame when only one of them changes (power included).
    """

    device_type = DeviceType.AROMASOUND
    service_uuid = AROMASOUND_SERVICE_UUID
    write_char_uuid = AROMASOUND_CHAR_WRITE_UUID
    notify_char_uuid = AROMASOUND_CHAR_NOTIFY_UUID
    # Physical-button changes are only pushed while connected and HA drops
    # the link when idle, so poll the mist and light state.
    periodic_refresh = True

    def __init__(self, model: AromasoundModel | None = None) -> None:
        # Unknown names (e.g. a renamed unit) get the Lilywood profile, the
        # only one confirmed on hardware.
        self.model = model or AROMASOUND_MODELS[0]
        self.mist_level = 2  # in the model's scale (level_min..level_max)
        self.mist_on = False
        self.mist_timer = 0
        self.mist_intermittent = False
        # False until a mist reply arrived; the values above are placeholders
        # till then, and F7 would write them over the unit's real settings.
        self.mist_seen = False

    @staticmethod
    def frame(cmd: int, data: bytes | list[int] = b"") -> bytes:
        """AA <cmd> <8 data bytes> FF <crc8>."""
        payload = bytes(data)
        if len(payload) > 8:
            raise ValueError("Aromasound frames carry at most 8 data bytes")
        body = bytes([AROMASOUND_FRAME_HEADER, cmd]) + payload.ljust(8, b"\x00") + bytes(
            [AROMASOUND_FRAME_TRAILER]
        )
        return body + bytes([aromasound_crc8(body)])

    # -- mist -------------------------------------------------------------

    def build_mist(
        self,
        on: bool | None = None,
        level: int | None = None,
        timer: int | None = None,
        intermittent: bool | None = None,
    ) -> bytes:
        """F7 with the given fields changed and the others kept."""
        if on is not None:
            self.mist_on = bool(on)
        if level is not None:
            self.mist_level = max(self.model.level_min, min(self.model.level_max, int(level)))
        if timer is not None:
            if timer not in AROMASOUND_MIST_TIMERS:
                raise ValueError(f"Unknown Aromasound mist timer {timer}")
            self.mist_timer = timer
        if intermittent is not None:
            self.mist_intermittent = bool(intermittent)
        # Models without the timer screen always send constant/continuous.
        has_timer = self.model.has_timer
        return self.frame(AROMASOUND_CMD_MIST, [
            self.model.level_to_wire(self.mist_level),
            1 if self.mist_on else 0,
            self.mist_timer if has_timer else 0,
            1 if self.mist_intermittent and has_timer else 0,
        ])

    def build_power(self, on: bool) -> bytes:
        return self.build_mist(on=on)

    def build_query(self) -> bytes:
        return self.frame(AROMASOUND_CMD_MIST_QUERY)

    def build_light_query(self) -> bytes:
        return self.frame(AROMASOUND_CMD_LIGHT_QUERY)

    # -- light ------------------------------------------------------------

    def build_light_mode(self, color: bool) -> bytes:
        return self.frame(AROMASOUND_CMD_LIGHT_MODE, [1 if color else 0])

    def build_color_light(self, on: bool) -> bytes:
        return self.frame(AROMASOUND_CMD_COLOR_LIGHT, [1 if on else 0])

    def build_warm_light(self, on: bool) -> bytes:
        return self.frame(AROMASOUND_CMD_WARM_LIGHT, [1 if on else 0])

    def build_rgb(self, r: int, g: int, b: int) -> bytes:
        # Base MainDevice sends G R B; Lilywood/Lampion B R G; Kumo/Fuji R G B.
        channels = {"r": r & 0xFF, "g": g & 0xFF, "b": b & 0xFF}
        return self.frame(AROMASOUND_CMD_RGB, [channels[c] for c in self.model.rgb_order])

    def build_color_brightness(self, value: int) -> bytes:
        top = self.model.color_brightness_max
        return self.frame(AROMASOUND_CMD_COLOR_BRIGHTNESS, [max(0, min(top, int(value)))])

    def build_warm_brightness(self, value: int) -> bytes:
        return self.frame(
            AROMASOUND_CMD_WARM_BRIGHTNESS,
            [max(AROMASOUND_WARM_BRIGHTNESS_MIN, min(255, int(value)))],
        )

    # -- clock ------------------------------------------------------------

    def build_time_sync(self, now: datetime | None = None) -> bytes:
        now = now or datetime.now()
        return self.frame(AROMASOUND_CMD_TIME, [
            now.year >> 8, now.year & 0xFF,
            now.month, now.day, now.hour, now.minute, now.second,
        ])

    # -- notifications ----------------------------------------------------

    def _mist_updates(self, on: bool, intermittent: bool | None = None) -> dict:
        self.mist_on = on
        result: dict = {"power": on, "phase": "spraying" if on else "off"}
        if intermittent is not None:
            self.mist_intermittent = intermittent
            result["mist_intermittent"] = intermittent
        return result

    def parse_notification(self, data: bytes) -> dict:
        if len(data) < 2:
            return {}
        head, cmd = data[0], data[1]
        result: dict = {}
        if head == 0xBB and cmd == AROMASOUND_CMD_LIGHT_QUERY and len(data) >= 9:
            # [2] colour mode (Kumo/Fuji: 2-4 = effects), [3] on,
            # [4] B, [5] R, [6] G — same order on every model,
            # [7] colour brightness, [8] warm brightness.
            result["light_color_mode"] = data[2] != 0
            result["rgb_on"] = data[3] != 0
            result["rgb_color"] = (data[5], data[6], data[4])
            result["color_brightness"] = data[7]
            result["warm_brightness"] = data[8]
        elif (
            (head == 0xBB and cmd == AROMASOUND_CMD_MIST_QUERY)
            or (head == 0xDD and cmd == AROMASOUND_CMD_MIST)
        ) and len(data) >= 6:
            # [2] intensity, [3] on, [4] timer, [5] intermittent.
            self.mist_level = self.model.level_from_wire(data[2])
            self.mist_seen = True
            result.update(self._mist_updates(data[3] != 0, data[5] != 0))
            result["level"] = self.mist_level
            if data[4] in AROMASOUND_MIST_TIMERS:
                self.mist_timer = data[4]
                result["mist_timer"] = data[4]
        elif head == 0xDD and cmd == 0xF5 and len(data) >= 3:
            # Mist toggled on the unit: 00 off, 01 continuous, 02 intermittent.
            if data[2] == 0:
                result.update(self._mist_updates(False))
            elif data[2] in (1, 2):
                result.update(self._mist_updates(True, data[2] == 2))
        elif head == 0xDD and cmd == 0xF6 and len(data) >= 3:
            if data[2] in AROMASOUND_MIST_TIMERS:
                self.mist_timer = data[2]
                result["mist_timer"] = data[2]
        else:
            _LOGGER.debug("Aromasound: unhandled notification %s", data.hex())
        return result


def _detect_ai_diffuser(advertisement_data) -> bool:
    """Match an AI-Diffuser device by the 16-bit service UUID it advertises."""
    if advertisement_data is None:
        return False
    uuids = getattr(advertisement_data, "service_uuids", None) or []
    return any(str(u).lower() in AI_DIFFUSER_ADV_SERVICE_UUIDS for u in uuids)


# ---------------------------------------------------------------------------
# AFT Aroma (AF-05S and siblings) — BC/CC framed byte protocol
# ---------------------------------------------------------------------------

class AftAromaProtocol(BleProtocol):
    """AFT Aroma app diffusers (e.g. AF-05S), #48.

    Decoded from the decompiled official Android app and confirmed on an
    AF-05S. Frames are

        <hdr> <cmd> <len> <payload...> <checksum>

    with hdr 0xBC (app->device) / 0xCC (device->app) and checksum = sum of
    every preceding byte, mod 256. A session must start with a PIN check
    (default 9999); the app then syncs the clock and reads the device
    info (0xAA) and the schedule slots (0xBB -> one 0x02 frame per slot).

    The device holds four schedule slots. HA manages one of them (Start/End
    Time, Work/Pause Duration) and leaves the others alone. The managed slot
    is chosen once — the first enabled slot after a full read, slot 1 when
    none is enabled — and then stays fixed (it is persisted in the config
    entry), so disabling the program never moves HA onto another slot's
    timings. Work/pause go over the wire in 5-second units in one byte.
    """

    device_type = DeviceType.AFT_AROMA
    service_uuid = AFT_SERVICE_UUID
    write_char_uuid = AFT_CHAR_WRITE_UUID
    notify_char_uuid = AFT_CHAR_NOTIFY_UUID
    # The app subscribes on the write characteristic when FFF4 is absent.
    notify_char_fallback_uuid = AFT_CHAR_WRITE_UUID

    def __init__(self, pin: int | None = None, managed_slot: int | None = None) -> None:
        self._pin = AFT_DEFAULT_PIN if pin is None else int(pin)
        self._managed_slot = managed_slot if managed_slot in range(1, AFT_SLOT_COUNT + 1) else None
        # Slot index -> parsed 0x02 payload, as last read from the device.
        self._slots: dict[int, dict] = {}

    @property
    def managed_slot(self) -> int | None:
        return self._managed_slot

    def choose_managed_slot(self) -> int | None:
        """Fix the managed slot from a complete read: first enabled, else 1.

        Stays None until all slots have been read. Picking slot 1 blind
        would switch it on next to a slot the unit is already running.
        """
        if self._managed_slot is None and len(self._slots) >= AFT_SLOT_COUNT:
            enabled = sorted(i for i, sl in self._slots.items() if sl["enabled"])
            self._managed_slot = enabled[0] if enabled else 1
        return self._managed_slot

    @staticmethod
    def _frame(cmd: int, payload: bytes) -> bytes:
        body = bytes([AFT_HEADER_WRITE, cmd, len(payload) & 0xFF]) + payload
        return body + bytes([sum(body) & 0xFF])

    # -- handshake / reads ------------------------------------------------

    def build_check_pin(self) -> bytes:
        pin = self._pin & 0xFFFFFF
        return self._frame(
            AFT_CMD_CHECK_PIN,
            bytes([(pin >> 16) & 0xFF, (pin >> 8) & 0xFF, pin & 0xFF]),
        )

    def build_time_sync(self, now: datetime | None = None) -> bytes:
        if now is None:
            now = datetime.now()
        return self._frame(AFT_CMD_TIME, bytes([
            (now.year >> 8) & 0xFF, now.year & 0xFF,
            now.month, now.day, now.hour, now.minute, now.second,
            now.isoweekday(),  # 1=Mon .. 7=Sun, as the app sends it
        ]))

    def build_query(self) -> bytes:
        return self._frame(AFT_CMD_DEVICE_INFO, bytes([0x01]))

    def build_schedule_query(self) -> bytes:
        return self._frame(AFT_CMD_WORK_MODE_INFO, bytes([0x01]))

    # -- controls ---------------------------------------------------------

    def build_power(self, on: bool) -> bytes:
        return self._frame(AFT_CMD_POWER, bytes([0x01 if on else 0x00]))

    def build_fan(self, on: bool) -> bytes:
        return self._frame(AFT_CMD_FAN, bytes([0x01 if on else 0x00]))

    def build_test_spray(self) -> bytes:
        return self._frame(AFT_CMD_TEST_SPRAY, bytes([0x01]))

    def build_reset_oil(self) -> bytes:
        return self._frame(AFT_CMD_RESET_OIL, bytes([0x01]))

    def supports_fan(self) -> bool:
        return True

    def build_schedule(self, slot: ScheduleSlot, weekday_mask: int = 0x7F) -> bytes:
        """Write the managed slot. Mask bit0=Mon .. bit6=Sun (same as the app).

        The manual says a slot may not start at 00:00 (the machine then
        never runs), so a 00:00 start is nudged to 00:01.
        """
        s_h, s_m = slot.start_hour, slot.start_minute
        if s_h == 0 and s_m == 0:
            s_m = 1
        if self.choose_managed_slot() is None:
            raise ValueError("AFT Aroma: schedule slots not read yet")
        step = AFT_DURATION_STEP
        work = max(1, min(255, round(int(slot.work_seconds) / step)))
        pause = max(1, min(255, round(int(slot.pause_seconds) / step)))
        return self._frame(AFT_CMD_WORK_MODE, bytes([
            self.choose_managed_slot(),
            s_h & 0xFF, s_m & 0xFF,
            slot.end_hour & 0xFF, slot.end_minute & 0xFF,
            work, pause,
            weekday_mask & 0x7F,
            0x01 if slot.enabled else 0x00,
        ]))

    # -- parsing ----------------------------------------------------------

    def parse_notification(self, data: bytes) -> dict:
        result: dict = {}
        if len(data) < 5 or data[0] != AFT_HEADER_NOTIFY:
            return result
        if data[-1] != (sum(data[:-1]) & 0xFF):
            _LOGGER.debug("AFT Aroma: bad checksum on %s", data.hex())
            return result
        cmd = data[1]

        if cmd == AFT_CMD_CHECK_PIN:
            ok = data[3] == 0x01
            result["password_required"] = not ok
            if not ok:
                _LOGGER.warning(
                    "AFT Aroma: device rejected the PIN — commands will be ignored. "
                    "Re-add the device with the PIN set in the AFT Aroma app."
                )
        elif cmd == AFT_CMD_DEVICE_INFO and len(data) > 17:
            power = data[5] == 0x01
            result["oil_remaining"] = max(0, min(100, data[3]))
            result["power"] = power
            result["fan"] = data[6] == 0x01
            window_active = any(data[9:13])
            if not power:
                result["phase"] = "off"
            elif data[4] == 0x01:
                result["phase"] = "spraying"
            elif window_active:
                result["phase"] = "paused"
            else:
                result["phase"] = "idle"
        elif cmd == AFT_CMD_RESET_OIL and len(data) >= 5:
            # Reply carries the new level (100 after a refill reset).
            result["oil_remaining"] = max(0, min(100, data[3]))
        elif cmd == AFT_CMD_WORK_MODE and len(data) >= 13:
            self._slots[data[3]] = {
                "start": (data[4], data[5]), "end": (data[6], data[7]),
                "work": data[8], "pause": data[9],
                "mask": data[10] & 0x7F, "enabled": data[11] == 0x01,
            }
            # Slots arrive one frame at a time; choose only once all four
            # have been seen, so "first enabled" looks at the whole table.
            if self._managed_slot is None:
                if len(self._slots) < AFT_SLOT_COUNT:
                    return result
                result["aft_managed_slot"] = self.choose_managed_slot()
            sl = self._slots.get(self._managed_slot)
            if sl is None:
                return result
            result["start_hour"], result["start_minute"] = sl["start"]
            result["end_hour"], result["end_minute"] = sl["end"]
            if sl["work"]:
                result["work_seconds"] = sl["work"] * AFT_DURATION_STEP
            if sl["pause"]:
                result["pause_seconds"] = sl["pause"] * AFT_DURATION_STEP
            result["weekday_mask"] = sl["mask"]
            result["schedule_enabled"] = sl["enabled"]
            result["schedule_slot"] = self._managed_slot
        return result


# Aroma IOT (Tonemy "TMSJ-…") — a Scent Tech firmware variant (#49)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AromaIotTimer:
    """One 14-byte Aroma IOT timer record.

    Field names match ScentTechTimer so the per-slot Scent Tech entities
    work unchanged. The record has no enabled flag (a timer exists or it
    doesn't) and stores the days as a pattern index, not a free mask.
    """

    weekdays: int          # bit0 Mon … bit6 Sun, bit7 = any day set
    start_minute: int
    stop_minute: int
    run_seconds: int
    pause_seconds: int
    timer_id: int
    enabled: bool = True
    serial: int = 0

    @classmethod
    def from_bytes(cls, data: bytes) -> "AromaIotTimer":
        if len(data) != AIOT_TIMER_RECORD_SIZE:
            raise ValueError(f"expected 14 timer bytes, got {len(data)}")
        mode = int.from_bytes(data[0:2], "little")
        mask = AIOT_TIMER_MODES[mode] if mode < len(AIOT_TIMER_MODES) else 0
        return cls(
            weekdays=mask | (SCENT_TECH_WEEKDAY_ANY if mask else 0),
            start_minute=int.from_bytes(data[2:4], "little"),
            stop_minute=int.from_bytes(data[4:6], "little"),
            run_seconds=int.from_bytes(data[6:8], "little"),
            pause_seconds=int.from_bytes(data[8:10], "little"),
            timer_id=int.from_bytes(data[10:14], "little"),
        )

    @staticmethod
    def mode_for(weekdays: int) -> int:
        mask = weekdays & 0x7F
        if mask in AIOT_TIMER_MODES:
            return AIOT_TIMER_MODES.index(mask)
        _LOGGER.warning(
            "Aroma IOT: day pattern 0x%02X can't be stored on the device — using every day",
            mask,
        )
        return AIOT_DEFAULT_TIMER_MODE

    def to_bytes(self) -> bytes:
        return b"".join((
            self.mode_for(self.weekdays).to_bytes(2, "little"),
            self.start_minute.to_bytes(2, "little"),
            self.stop_minute.to_bytes(2, "little"),
            self.run_seconds.to_bytes(2, "little"),
            self.pause_seconds.to_bytes(2, "little"),
            self.timer_id.to_bytes(4, "little"),
        ))

    def with_changes(self, **changes) -> "AromaIotTimer":
        return replace(self, **changes)


class AromaIotProtocol(ScentTechProtocol):
    """Aroma IOT app diffusers (Tonemy, e.g. battery wall units "TMSJ-…").

    Reuses the Scent Tech framing, reassembly, power, time sync and timer
    read. Differs in:

    * Session: control needs a LOGIN (0x02 with id + code). The unit pushes
      a 0x20 greeting on connect, acked with 0xA0. Until logged in it acks
      operations but ignores them. Binding (0x01) is never done here — only
      by the config flow, when the user explicitly opts in.
    * Timers: 14-byte records (see AromaIotTimer), written one at a time
      with 0x04 -> 0x84.
    * State: battery models push 0x22 (power/charging flags, fan, lock,
      battery %, oil % when valid, run/pause), mains models 0x21; both
      are acked (0xA2 / 0xA1).

    Replies the device expects are returned under "reply_frames".
    """

    device_type = DeviceType.AROMA_IOT

    def __init__(self, nid: str | None = None, code: str | None = None) -> None:
        super().__init__()
        self._nid = nid
        self._code = code
        self.logged_in = False
        self._login_result: int | None = None

    # -- session -----------------------------------------------------------

    def _credentials(self) -> bytes | None:
        if not (self._nid and self._code):
            return None
        nid = str(self._nid).encode()
        code = str(self._code).encode()
        return (
            len(nid).to_bytes(2, "little") + nid
            + len(code).to_bytes(2, "little") + code
        )

    def build_login(self) -> bytes | None:
        payload = self._credentials()
        return self._frame(AIOT_CMD_LOGIN, payload) if payload else None

    def build_bind(self) -> bytes | None:
        """Bind an unbound unit to these credentials (config flow only)."""
        payload = self._credentials()
        return self._frame(AIOT_CMD_BIND, payload) if payload else None

    def command_hex(self, data: bytes) -> str:
        """Hex of a sent frame for diagnostics, credentials masked."""
        if len(data) > 4 and data[3] in (AIOT_CMD_BIND, AIOT_CMD_LOGIN):
            return data[:4].hex() + "xx" * (len(data) - 4)
        return data.hex()

    def reset_session(self) -> None:
        self.logged_in = False
        self._login_result = None
        self._rx_buffer.clear()

    @property
    def session_answered(self) -> bool:
        """True once the unit has replied to a login, accepted or not."""
        return self._login_result is not None

    def build_session_frames(self, password: str | None) -> list[bytes]:
        """Log in straight away; the 0x20 greeting may never come after a
        quick reconnect, and the login works without it."""
        self.reset_session()
        login = self.build_login()
        return [login] if login else []

    # -- TX ----------------------------------------------------------------

    def build_fan(self, on: bool) -> bytes:
        return self._frame(
            SCENT_TECH_CMD_CONTROL, bytes((AIOT_ACTION_FAN, 0x01 if on else 0x00, 0x00)),
        )

    def supports_fan(self) -> bool:
        return True

    def build_write_timer(self, timer: AromaIotTimer) -> bytes:
        return self._frame(AIOT_CMD_WRITE_TIMER, timer.to_bytes())

    # -- RX ----------------------------------------------------------------

    def parse_notification(self, data: bytes) -> dict:
        result: dict = {}
        replies: list[bytes] = []
        for frame in self._feed(bytes(data)):
            command = frame[3]
            payload = frame[4:-2]
            if command == AIOT_RESP_HELLO:
                replies.append(self._frame(AIOT_ACK_HELLO))
                if not self.logged_in and (login := self.build_login()):
                    replies.append(login)
            elif command == AIOT_RESP_BIND and payload:
                result["bind_result"] = payload[0]
            elif command == AIOT_RESP_LOGIN and payload:
                result["login_result"] = payload[0]
                repeated = payload[0] == self._login_result
                self._login_result = payload[0]
                self.logged_in = payload[0] == 0
                result["password_required"] = not self.logged_in
                if not self.logged_in and not repeated:
                    _LOGGER.warning(
                        "Aroma IOT: login refused (code %d) — the unit isn't bound to "
                        "Home Assistant's credentials; re-add it to bind it", payload[0],
                    )
            elif command == SCENT_TECH_RESP_TIMERS:
                timers = self._parse_timers(payload)
                if timers is not None:
                    result["timer_slots"] = timers
            elif command == AIOT_RESP_WRITE_TIMER:
                result["timer_write_ack"] = True
                if payload and payload[0] != 0:
                    _LOGGER.warning("Aroma IOT: device rejected the timer write (code %d)", payload[0])
            elif command == AIOT_RESP_CONTROL and payload and payload[0] != 0:
                _LOGGER.warning("Aroma IOT: device rejected the last operation (code %d)", payload[0])
            elif command == AIOT_RESP_STATE_BATTERY and len(payload) >= 21:
                # DeviceVo.parseDeviceStatus22 in the official app.
                power = bool(payload[0] & 0x01)
                result["power"] = power
                result["phase"] = "idle" if power else "off"
                result["fan"] = payload[1] > 0
                result["lock"] = payload[2] > 0
                result["battery"] = max(0, min(100, payload[4]))
                if payload[8] == 0x80:
                    result["oil_remaining"] = max(0, min(100, payload[7]))
                replies.append(self._frame(AIOT_ACK_STATE_BATTERY))
            elif command == SCENT_TECH_RESP_STATE and len(payload) >= 5:
                # DeviceVo.parseDeviceStatus21 (mains models).
                power = payload[0] > 0
                result["power"] = power
                result["phase"] = "idle" if power else "off"
                result["fan"] = payload[1] > 0
                result["lock"] = payload[2] > 0
                if payload[4] == 0x80:
                    result["oil_remaining"] = max(0, min(100, payload[3]))
                replies.append(self._frame(AIOT_ACK_STATE_MAINS))
        if replies:
            result["reply_frames"] = replies
        return result

    @staticmethod
    def _parse_timers(payload: bytes) -> dict[int, AromaIotTimer] | None:
        """0x88 payload: u16 LE record count, then that many 14-byte records."""
        if len(payload) < 2:
            return None
        count = int.from_bytes(payload[0:2], "little")
        size = AIOT_TIMER_RECORD_SIZE
        if len(payload) < 2 + count * size:
            return None
        return {
            index + 1: AromaIotTimer.from_bytes(payload[2 + index * size:2 + (index + 1) * size])
            for index in range(count)
        }


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def get_protocol(
    device_type: DeviceType,
    mac: str = "",
    pid: int | None = None,
    name: str | None = None,
    aft_pin: int | None = None,
    aft_slot: int | None = None,
    aiot_nid: str | None = None,
    aiot_code: str | None = None,
) -> BleProtocol:
    """Get the appropriate protocol handler for a device type.

    For Scent Marketing GW devices a PID of 98 selects the Tuya-DP hex
    parser instead of the regular binary one.
    """
    tuya = (pid == 98)
    if device_type == DeviceType.TUYA_BLE:
        return TuyaBleProtocol()
    elif device_type == DeviceType.AROMA_LINK:
        return AromaLinkBleProtocol()
    elif device_type == DeviceType.SCENTIMENT:
        return ScentimentProtocol()
    elif device_type == DeviceType.SCENT_MARKETING_AK:
        return ScentMarketingAkProtocol()
    elif device_type == DeviceType.SCENT_MARKETING_GW:
        return ScentMarketingGwProtocol(tuya_dp_mode=tuya)
    elif device_type == DeviceType.SCENT_MARKETING_GW_XOR:
        return ScentMarketingGwXorProtocol(mac=mac, tuya_dp_mode=tuya)
    elif device_type == DeviceType.AROMELY_ARO_MAX:
        return AromelyAroMaxProtocol(name)
    elif device_type == DeviceType.SCENT_TECH:
        return ScentTechProtocol()
    elif device_type == DeviceType.AI_DIFFUSER:
        return AiDiffuserProtocol(mac=mac)
    elif device_type == DeviceType.AROMASOUND:
        return AromasoundProtocol(aromasound_model(name))
    elif device_type == DeviceType.AFT_AROMA:
        return AftAromaProtocol(pin=aft_pin, managed_slot=aft_slot)
    elif device_type == DeviceType.AROMA_IOT:
        return AromaIotProtocol(nid=aiot_nid, code=aiot_code)
    raise ValueError(f"Unknown device type: {device_type}")


def _detect_scent_marketing(advertisement_data) -> DeviceType | None:
    """Match Scent Marketing manufacturer-specific data.

    Mirrors `DeviceModel.deviceFiltration` in the decompiled app: the
    manufacturer ID picks the family, and (for GW devices) the first byte
    of the manufacturer payload distinguishes plain BLE from the WiFi /
    Cellular XOR-encrypted variants.
    """
    if advertisement_data is None:
        return None
    mfr_data = getattr(advertisement_data, "manufacturer_data", None)
    if not mfr_data:
        return None

    if SM_MFR_ID_AK in mfr_data:
        return DeviceType.SCENT_MARKETING_AK

    gw_payload = mfr_data.get(SM_MFR_ID_GW) or mfr_data.get(SM_MFR_ID_GW_ALT)
    if gw_payload is None:
        return None

    lead = gw_payload[:1].hex().upper() if gw_payload else ""
    if lead in SM_GW_FLAG_WIFI or lead in SM_GW_FLAG_CELLULAR:
        return DeviceType.SCENT_MARKETING_GW_XOR
    return DeviceType.SCENT_MARKETING_GW


def extract_scent_marketing_metadata(advertisement_data) -> dict:
    """Return diagnostic fields from a Scent Marketing advertisement.

    Used by the config flow + diagnostics exporter so the reporter's logs
    contain everything we need to validate/debug detection without having
    to ask for raw advertisement dumps separately.
    """
    out: dict = {"mfr_id": None, "raw_hex": "", "pid": None, "wifi_flag": None,
                 "heartbeat": False, "mac_from_adv": None}
    if advertisement_data is None:
        return out
    mfr_data = getattr(advertisement_data, "manufacturer_data", None) or {}
    for mfr_id in (SM_MFR_ID_AK, SM_MFR_ID_GW, SM_MFR_ID_GW_ALT):
        if mfr_id in mfr_data:
            payload = mfr_data[mfr_id]
            out["mfr_id"] = mfr_id
            out["raw_hex"] = payload.hex().upper()
            hex_str = out["raw_hex"]
            if mfr_id == SM_MFR_ID_AK:
                if hex_str[:2] == SM_AK_FLAG_HEARTBEAT:
                    out["heartbeat"] = True
                if len(hex_str) > 22:
                    out["mac_from_adv"] = hex_str[10:22]
            else:  # GW
                lead = hex_str[:2]
                if lead in SM_GW_FLAG_WIFI:
                    out["wifi_flag"] = "wifi"
                elif lead in SM_GW_FLAG_CELLULAR:
                    out["wifi_flag"] = "cellular"
                else:
                    out["wifi_flag"] = "ble"
                if len(hex_str) > 5:
                    try:
                        out["pid"] = int(hex_str[2:6], 16)
                    except ValueError:
                        pass
                if len(hex_str) > 33:
                    out["mac_from_adv"] = hex_str[22:34]
            break
    return out


def detect_device_type(
    ble_name: str,
    advertisement_data=None,
) -> DeviceType | None:
    """Detect device type from advertisement.

    Detection priority:
      1. Manufacturer-specific data for Scent Marketing families (most
         reliable — the Android app uses this exclusively).
      2. Advertised service / manufacturer data for Aromely Aro Max
         (its local name is a per-unit serial).
      3. Aroma-Link name code A0..A8 in "<name>.<code>.<suffix>". After
         the advertisement checks because <name> is set by the owner,
         before the prefixes so a name like "Scent-Hall.A5.WIFI" can't
         fall into another family.
      4. BLE local-name prefix patterns for the other families.
    """
    sm_type = _detect_scent_marketing(advertisement_data)
    if sm_type is not None:
        return sm_type

    if _detect_aft_aroma(advertisement_data):
        return DeviceType.AFT_AROMA
    mfr_data = getattr(advertisement_data, "manufacturer_data", None) or {}
    if AIOT_MFR_ID in mfr_data:
        return DeviceType.AROMA_IOT

    if _detect_aromely(advertisement_data):
        return DeviceType.AROMELY_ARO_MAX

    if _detect_ai_diffuser(advertisement_data):
        return DeviceType.AI_DIFFUSER

    parts = ble_name.split(".") if ble_name else []
    if len(parts) > 1 and parts[1] in AL_NAME_CODES:
        return DeviceType.AROMA_LINK

    if not ble_name:
        return None
    if aromasound_model(ble_name) is not None:
        return DeviceType.AROMASOUND
    lowered = ble_name.lower()
    for dtype, patterns in BLE_NAME_PATTERNS.items():
        for pattern in patterns:
            if lowered.startswith(pattern.lower()):
                return dtype
    return None


def _detect_aft_aroma(advertisement_data) -> bool:
    """Match an AFT Aroma unit by its advertised 0xB717..0xBA17 service.

    The local name is user-renamable (6 bytes), so the service UUID is the
    only reliable key — exactly what the official app filters on.
    """
    if advertisement_data is None:
        return False
    uuids = getattr(advertisement_data, "service_uuids", None) or []
    return any(str(u).lower() in AFT_ADV_SERVICE_UUIDS for u in uuids)


def _detect_aromely(advertisement_data) -> bool:
    """Match an Aromely Aro Max from its advertisement.

    The unit advertises the AF30 service UUID and carries the ASCII
    "AroMax" / "Diffuser" in its manufacturer data, while the local name
    is a per-unit serial — so neither name prefix nor a Scent-Marketing
    style manufacturer-ID match works here.
    """
    if advertisement_data is None:
        return False
    mfr_data = getattr(advertisement_data, "manufacturer_data", None) or {}
    for payload in mfr_data.values():
        if b"AroMax" in payload or b"DiffuserAro" in payload:
            return True
    name = (getattr(advertisement_data, "local_name", None) or "").upper()
    if name.startswith(AROMELY_AF30_EXCLUDED_NAME_PREFIXES):
        return False
    uuids = getattr(advertisement_data, "service_uuids", None) or []
    for u in uuids:
        if str(u).lower() == AROMELY_ADV_SERVICE_UUID or str(u).lower().startswith("0000af30"):
            return True
    return False


_WRITABLE = frozenset({"write", "write-without-response"})


def classify_gatt(characteristics: dict[str, set[str]]) -> DeviceType | None:
    """Pick a family from a connected device's GATT table.

    `characteristics` maps each lowercase characteristic UUID to its
    properties. Used by the config flow for devices the advertisement
    doesn't identify — those were set up as Aroma-Link unseen, and four
    of them turned out to be something else (#29, #30, #48, #50).

    Only layouts that belong to exactly one family we can drive are
    matched. FFE0/FFE1 is shared by Aromely, Scent Tech and other YooAI
    firmwares with different protocols, so it stays unmatched; those
    are identified by their advertisement. Aroma-Link is tested first so
    a unit that also exposes FFF6 keeps the family it got before.
    """
    def has(uuid: str, props: frozenset[str] | set[str]) -> bool:
        return bool(characteristics.get(uuid, set()) & props)

    if has(CHAR_NOTIFY_UUID, {"notify"}) and has(CHAR_WRITE_UUID, _WRITABLE):
        return DeviceType.AROMA_LINK
    if has(SM_AK_CHAR_UUID, {"notify"}) and has(SM_AK_CHAR_UUID, _WRITABLE):
        return DeviceType.SCENT_MARKETING_AK
    if has(SM_GW_NOTIFY_UUID, {"notify"}) and has(SM_GW_WRITE_UUID, _WRITABLE):
        return DeviceType.SCENT_MARKETING_GW
    if has(SCENTIMENT_CHAR_NOTIFY_UUID, {"notify"}) and has(SCENTIMENT_CHAR_WRITE_UUID, _WRITABLE):
        return DeviceType.SCENTIMENT
    # AFT Aroma (FFF3 write / FFF4 notify) is left out on purpose: that is
    # the stock TI SimpleBLEPeripheral layout many unrelated modules ship,
    # and a match would send them PIN frames. Real units are recognised by
    # their B717..BA17 advertisement.
    return None
