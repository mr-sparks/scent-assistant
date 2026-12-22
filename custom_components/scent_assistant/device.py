"""Unified device manager for scent diffusers.

Uses connect-on-demand for BLE: connects only when sending a command,
then disconnects after a short idle period. This frees the BLE adapter
for other devices.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import datetime

from bleak import BleakClient, BleakScanner, BleakError
from bleak_retry_connector import establish_connection

from homeassistant.components import bluetooth
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import homeassistant.helpers.device_registry as dr

from .const import (
    DOMAIN,
    DeviceType,
    BLE_CONNECT_WARNING_REPEAT_SECONDS,
    AL_COUNTDOWN_TICK_SECONDS,
    AL_DURATION_LIMITS,
    AL_DURATION_LIMITS_DEFAULT,
    BLE_CONNECT_MAX_ATTEMPTS,
    BLE_PASSIVE_ONLY_RECENT_SECONDS,
    DIAG_FRAME_LOG_MAX,
    BLE_INITIAL_REFRESH_RETRY_SECONDS,
    BLE_INITIAL_SILENT_READS_MAX,
    SM_AK_CY_PUSH_SETTLE_SECONDS,
    SM_AK_CY_SLOT_WAIT_SECONDS,
    SM_AK_MODELS_WITHOUT_FAN,
    SM_AK_V3_SLOT_WEEKEND,
    ak_day_mask,
    weekday_mask_from_ak,
    CLOUD_SCHEDULE_REFRESH_EVERY,
    BLE_REFRESH_INTERVAL_SECONDS,
    AK_CY_REFRESH_TICK_SECONDS,
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_WORK_DURATION,
    DEFAULT_PAUSE_DURATION,
    AL_MANY_PUMP_DEVICE_CODES,
    AL_SUB_POWER,
    AL_SUB_TIME_SYNC,
)
from .protocol_ble import (
    BleProtocol,
    DiffuserState,
    ScheduleSlot,
    ScheduleSetup,
    AromaLinkBleProtocol,
    ScentimentProtocol,
    ScentMarketingAkProtocol,
    AkLimits,
    ScentMarketingGwProtocol,
    ScentMarketingGwXorProtocol,
    AromelyAroMaxProtocol,
    ScentTechProtocol,
    AiDiffuserProtocol,
    AromasoundProtocol,
    AftAromaProtocol,
    get_protocol,
    detect_device_type,
)
from .protocol_cloud import AromaLinkCloudClient

_LOGGER = logging.getLogger(__name__)

# How long to wait for a Scent Tech timer table / write acknowledgement.
SCENT_TECH_REPLY_TIMEOUT = 4.0

# Disconnect BLE after this many seconds of inactivity
BLE_IDLE_DISCONNECT_SECONDS = 10
# Cooldown after a failed connect / write before we try again, so a
# stuck device gets a chance to recover instead of being hammered.
BLE_FAILURE_COOLDOWN_SECONDS = 3.0
# A timed refresh running longer than this stops holding off the next tick.
BLE_REFRESH_BUSY_MAX_SECONDS = 120
# Below the default interval, timed refreshes wait this long after a failure.
BLE_REFRESH_FAILURE_BACKOFF_SECONDS = 60
# Aroma-Link 0A clock drift from local time that triggers a 57 17 on refresh.
AL_CLOCK_DRIFT_SECONDS = 120
# Refreshes that send the 52 15 week read before a unit that never
# reports its durations is taken as not reporting them. Its schedule
# edits then use the values held in HA, as before the read gate.
AL_WEEK_QUERY_MAX_ATTEMPTS = 3
# Default run time for the momentary "Diffuse Now" button. Adjustable
# per device via the Momentary Duration number entity and persisted
# locally in the config entry options.
DEFAULT_MOMENTARY_SECONDS = 30


class _NoConnectableScanner(BleakError):
    """No connectable adapter or proxy has registered yet (HA startup)."""


def advance_cycle(
    phase: str, remaining: int, work: int | None, pause: int | None, elapsed: float,
) -> tuple[str, int]:
    """Carry a spray/pause cycle forward by `elapsed` seconds.

    `phase` ("spraying" or "paused") had `remaining` seconds left when it
    was reported. With both durations known the cycle keeps alternating;
    without them the countdown runs out and stays at zero in its phase,
    since the length of what follows is unknown.
    """
    if elapsed < remaining:
        return phase, int(remaining - elapsed)
    if not work or not pause or work <= 0 or pause <= 0:
        return phase, 0
    lengths = {"spraying": work, "paused": pause}
    other = {"spraying": "paused", "paused": "spraying"}
    over = (elapsed - remaining) % (work + pause)
    phase = other[phase]
    if over >= lengths[phase]:
        over -= lengths[phase]
        phase = other[phase]
    return phase, int(lengths[phase] - over)


class ScentDiffuserDevice:
    """Manages a single scent diffuser via BLE and/or cloud."""

    def __init__(
        self,
        hass: HomeAssistant | None = None,
        ble_address: str | None = None,
        ble_name: str | None = None,
        device_type: DeviceType | None = None,
        cloud_client: AromaLinkCloudClient | None = None,
        cloud_device_id: str | None = None,
        sm_metadata: dict | None = None,
        gw_password: str | None = None,
        entry_id: str | None = None,
        aft_pin: int | None = None,
        aft_slot: int | None = None,
        ak_cy: bool = False,
    ) -> None:
        # HomeAssistant reference, used to fetch a cached BLEDevice via
        # the core bluetooth integration before opening a connection.
        # Optional so the manager can still be unit-tested without HA.
        self._hass = hass
        self._entry_id = entry_id
        # Detection metadata from the config flow — populated only for
        # Scent Marketing family devices.
        self._sm_metadata = sm_metadata or {}
        # Optional 4-char ASCII password for Scent Marketing GW devices.
        # Sent proactively after every BLE connect.
        self._gw_password = gw_password or None
        # Trace ring-buffer for the diagnostics download.
        self._recent_notifications: list[str] = []
        self._recent_commands: list[str] = []
        # Both directions in arrival order with wall-clock time, so a
        # diagnostics download shows what the device answered to which
        # write (#22's fan flicker couldn't be ordered without it).
        self._frame_log: list[tuple[str, str, str]] = []
        # BLE
        self._ble_address = ble_address
        self._ble_name = ble_name or ""
        self._ble_client: BleakClient | None = None
        self._ble_connected = False
        self._ble_notify_subscribed = False
        # Whether the write characteristic wants a GATT response —
        # resolved from the device's own GATT table on first write and
        # cached for the lifetime of the connection.
        self._ble_write_response: bool | None = None
        self._ble_lock = asyncio.Lock()
        self._ble_disconnect_task: asyncio.Task | None = None
        self._ble_has_synced_time = False
        # NACK replies by sub-command, stamped with a running count so
        # each write only sees the NACKs that arrived after it started —
        # a shared "last NACK" let concurrent writes clear each other's.
        self._ble_nack_seq = 0
        self._ble_nacks: dict[int, int] = {}
        self._ble_time_acked = False
        # Monotonic timestamp of the last failed BLE connect/write —
        # used to back off after errors instead of hammering a stuck
        # device (which can wedge a V3 diffuser's GATT stack badly
        # enough that even the official app can't reconnect until a
        # power cycle, per @Mins95's 2026-06-01 report).
        self._ble_last_failure_ts: float = 0.0
        self._device_info_query_sent = False
        self._radar_query_sent = False
        # 57 21 rewrites all five levels; interleaved writes lose a change.
        self._radar_write_lock = asyncio.Lock()

        # Device type
        if device_type:
            self._device_type = device_type
        elif ble_name:
            # No advertisement object available at this point — fall back to
            # name-only detection (config flow performs the richer
            # advertisement-aware detection up front and persists the result).
            self._device_type = detect_device_type(ble_name) or DeviceType.AROMA_LINK
        else:
            self._device_type = DeviceType.AROMA_LINK

        # Protocol handler. GW-XOR needs the MAC for its keystream; GW
        # devices with PID 98 use the Tuya-DP hex parser.
        mac = (ble_address or "").replace(":", "")
        pid = self._sm_metadata.get("pid") if self._sm_metadata else None
        self._protocol: BleProtocol = get_protocol(
            self._device_type, mac=mac, pid=pid, name=ble_name,
            aft_pin=aft_pin, aft_slot=aft_slot,
        )
        if ak_cy and isinstance(self._protocol, ScentMarketingAkProtocol):
            self._protocol.assume_cy()
        # CY schedule edits are read-modify-write on one slot.
        self._cy_edit_lock = asyncio.Lock()
        # Whether HA's Bluetooth stack currently hears the unit; None while
        # nothing tracks it (see async_setup_entry).
        self._ble_present: bool | None = None
        # AFT Aroma: called with the managed schedule slot once it is first
        # chosen, so __init__ can persist it in the config entry.
        self.on_aft_slot_chosen: callable | None = None

        # Cloud
        self._cloud: AromaLinkCloudClient | None = cloud_client
        self._cloud_device_id = cloud_device_id
        # Counts cloud refreshes so the schedule read-back can run on the
        # first one and then only every CLOUD_SCHEDULE_REFRESH_EVERY.
        self._cloud_schedule_poll_count = 0

        # State
        self._state = DiffuserState()
        self._state_callbacks: list[callable] = []
        self._capability_unsubs: list[Callable[[], None]] = []
        # Wall-clock time of the last BLE notification that changed
        # state. Lets a user tell a fresh reading from a stale one
        # without the entity flapping to unavailable (#32).
        self._ble_last_update: datetime | None = None
        # Device reports can arrive while a command awaits its acknowledgement.
        # Revisions keep command-side optimistic state from overwriting newer
        # power/phase evidence from that notification.
        self._power_revision = 0
        self._phase_revision = 0
        # Aroma-Link: the phase and its remaining time as last reported by
        # the unit, with the monotonic time of that report. The cycle is
        # carried forward from here between reads (see _cycle_apply).
        self._cycle_anchor: tuple[str, int, float] | None = None
        self._cycle_timer = None
        # The two revisions as they stood when the last command was written,
        # i.e. after the connect and its handshake reads.
        self._sent_revisions = (0, 0)
        # Whether a BLE state read has completed since setup, and when
        # the last advertisement-triggered retry of it was started.
        # Set by the first notification that carries state, not by sending
        # the query: a unit that stays silent must not count as read (#42).
        self._ble_state_read = False
        self._silent_state_reads = 0
        self._initial_retry_ts: float | None = None
        self._week_query_attempts = 0
        # The unit answered neither 52 06 nor 52 15 (see AL_WEEK_QUERY_MAX_ATTEMPTS).
        self._durations_unreported = False
        # Configured durations read from the device since the entry loaded.
        self._schedule_durations_read = False
        # Schedule window read from the device since the entry loaded.
        self._schedule_window_read = False

        # Momentary diffusion ("Diffuse Now" button): power on, then
        # auto-off after this many seconds via a background task.
        self.momentary_seconds: int = DEFAULT_MOMENTARY_SECONDS
        self._momentary_task: asyncio.Task | None = None

        # Loop time the timed refresh in flight started, or None.
        self._periodic_refresh_ts: float | None = None
        self.refresh_interval: int = BLE_REFRESH_INTERVAL_SECONDS
        # Loop time the last full read started, or None.
        self._ble_full_refresh_ts: float | None = None
        # The last full read ended with no state read since setup.
        self._ble_full_refresh_unanswered = False

        # Scent Tech timer writes are read-modify-write on one record, so
        # they must not interleave; the events let a write wait for the
        # device's 0x88 table and 0x94 acknowledgement.
        self._timer_write_lock = asyncio.Lock()
        # AI-Diffuser: whether the last connect sent the full read-back.
        self._ai_read_sent = False
        # AI-Diffuser oil tracking (see _ai_oil_guard): the level HA has
        # followed, the last level written with 00 19 (what the unit
        # returns to after a power cycle) and a write awaiting its echo.
        self._ai_oil_tracked: float | None = None
        self._ai_oil_saved: float | None = None
        self._ai_oil_expected: float | None = None
        self._ai_oil_expected_until = 0.0
        # A level entered while the unit was out of reach, written on the
        # next oil report (kept across HA restarts).
        self._ai_oil_pending: float | None = None
        self._ai_oil_rate_warned: float | None = None
        # The unit's own count at the last report, to follow its drops.
        self._ai_oil_unit_last: float | None = None
        self._ai_oil_store = None
        # Connect failures: the first of an outage is a warning, the
        # retries until it reconnects are debug.
        self._ble_unreachable = False
        self._ble_last_error: str | None = None
        self._ble_last_warned: tuple[str, float] | None = None
        self._timers_received = asyncio.Event()
        self._timer_write_acked = asyncio.Event()

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def name(self) -> str:
        return self._ble_name or f"Diffuser {self._ble_address or self._cloud_device_id}"

    @property
    def unique_id(self) -> str:
        return self._ble_address or self._cloud_device_id or "unknown"

    @property
    def device_type(self) -> DeviceType:
        return self._device_type

    @property
    def sm_metadata(self) -> dict:
        """Scent Marketing detection metadata (empty for other families)."""
        return self._sm_metadata

    @property
    def recent_notifications(self) -> list[str]:
        return list(self._recent_notifications)

    @property
    def recent_commands(self) -> list[str]:
        return list(self._recent_commands)

    @property
    def frame_log(self) -> list[str]:
        return [f"{stamp} {arrow} {hex_}" for stamp, arrow, hex_ in self._frame_log]

    def _log_frame(self, arrow: str, hex_: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self._frame_log.append((stamp, arrow, hex_))
        if len(self._frame_log) > DIAG_FRAME_LOG_MAX:
            del self._frame_log[0]

    @property
    def ble_write_response(self) -> bool | None:
        """Write mode resolved from the device's GATT table.

        `None` until the first BLE write of a connection. Surfaced in
        diagnostics because a unit that only accepts
        write-without-response looks identical to a dead one otherwise.
        """
        return self._ble_write_response

    @property
    def ble_last_update(self) -> datetime | None:
        """When the device last pushed a state-changing notification."""
        return self._ble_last_update

    @property
    def supports_periodic_refresh(self) -> bool:
        """BLE device whose protocol asked for a timed refresh."""
        return bool(self._ble_address) and self._protocol.periodic_refresh

    @property
    def model_name(self) -> str:
        """Human-readable model name for HA's device-info "model" field.

        For Scent Marketing devices this surfaces the detected family
        directly on the device page, so a reporter can verify our
        detection at a glance without digging through logs.
        """
        mapping = {
            DeviceType.TUYA_BLE: "ShinePick / Tuya BLE",
            DeviceType.AROMA_LINK: "Aroma-Link",
            DeviceType.SCENTIMENT: "Scentiment Air 2",
            DeviceType.SCENT_MARKETING_AK: "Scent Marketing (AK)",
            DeviceType.SCENT_MARKETING_GW: "Scent Marketing (GW)",
            DeviceType.SCENT_MARKETING_GW_XOR: "Scent Marketing (GW, encrypted)",
            DeviceType.AROMELY_ARO_MAX: "Aromely Aro Max",
            DeviceType.SCENT_TECH: "Scent Tech / ScentLab",
            DeviceType.AI_DIFFUSER: "AI-Diffuser",
            DeviceType.AROMASOUND: "Aromasound Lilywood",
            DeviceType.AFT_AROMA: "AFT Aroma",
        }
        base = mapping.get(self._device_type, self._device_type.value)
        if isinstance(self._protocol, AromasoundProtocol):
            return f"Aromasound {self._protocol.model.name}"
        if self._device_type == DeviceType.AROMA_LINK and self._state.model_code:
            base = f"{base} {self._state.model_code}"
        if self._ak_cy and self._state.model_code:
            base = f"{self._state.model_code} ({base})"
        # Append the PID when known — different OEMs share the same family
        # but have distinct PIDs, useful for triage.
        pid = self._sm_metadata.get("pid")
        if pid is not None:
            return f"{base} — PID {pid}"
        return base

    @property
    def device_info(self) -> dict:
        """Shared HA device_info block, consumed by every entity."""
        return {
            "identifiers": {("scent_assistant", self.unique_id)},
            "name": self.name,
            "manufacturer": "Scent Diffuser",
            "model": self.model_name,
            "sw_version": self._state.firmware_version,
        }

    @property
    def state(self) -> DiffuserState:
        return self._state

    @property
    def supports_fan(self) -> bool:
        # A device that explicitly reports "no fan" wins over the family
        # default; an unknown flag keeps the default so a failed first
        # connect never drops the switch from a device that has one.
        if self._state.has_fan is False:
            return False
        if self._ak_cy and self._state.model_code in SM_AK_MODELS_WITHOUT_FAN:
            return False
        return self._protocol.supports_fan()

    @property
    def supports_power(self) -> bool:
        """False for units whose only on/off register is a schedule's flag."""
        return self._protocol.supports_power()

    @property
    def schedule_slot_count(self) -> int:
        """Independent schedules the unit holds (1 unless it reports more)."""
        proto = self._protocol
        if isinstance(proto, AromelyAroMaxProtocol):
            return proto.slot_count
        return 1

    @property
    def supports_oil_percent(self) -> bool:
        # App oil read order (dynaGetRemainOli): low-oil 52 1D if the unit
        # has oil detection, else 52 1E if oijShowType, and only then the
        # scale. A scale doesn't stop the percentage read.
        s = self._state
        if s.has_oil_percent is False or s.has_oil_detect:
            return False
        return True

    @property
    def supports_oil_detect(self) -> bool:
        return self._state.has_oil_detect is True

    @property
    def fan_present(self) -> bool | None:
        if self._ak_cy and self._state.model_code is None:
            return None  # the model decides
        return self._once_reported(self.supports_fan)

    @property
    def oil_percent_present(self) -> bool | None:
        return self._once_reported(self.supports_oil_percent)

    @property
    def oil_detect_present(self) -> bool | None:
        return self._once_reported(self.supports_oil_detect)

    @property
    def battery_present(self) -> bool | None:
        return self._once_reported(self._state.has_battery is not False)

    def _once_reported(self, value: bool) -> bool | None:
        """Return value, or None before an Aroma-Link BLE unit's first 0A.

        A unit that stays silent through the initial reads keeps the
        entities it had before capability flags existed.
        """
        proto = self._protocol
        if (
            self._ble_address
            and isinstance(proto, AromaLinkBleProtocol)
            and not proto.status_seen
            and self._silent_state_reads < BLE_INITIAL_SILENT_READS_MAX
        ):
            return None
        return value

    @property
    def supports_radar(self) -> bool:
        return self._state.has_radar is True

    @property
    def radar_present(self) -> bool | None:
        # None until a 0A carries the radar byte, so a short 0A never removes the radar entities.
        if self._ble_address and self._state.has_radar is None:
            return None
        return self.supports_radar

    @property
    def radar_mode_active(self) -> bool:
        return self.supports_radar and self._state.radar_mode == 1

    @property
    def duration_limits(self) -> dict:
        return AL_DURATION_LIMITS.get(self._state.model_code, AL_DURATION_LIMITS_DEFAULT)

    @property
    def protocol_is_v3(self) -> bool:
        """True when the AK protocol has identified the device as V3.

        Stays False both for non-AK protocols and for AK devices whose
        login response hasn't been parsed yet (i.e. before the first
        successful BLE connect).
        """
        proto = self._protocol
        if isinstance(proto, ScentMarketingAkProtocol):
            return proto.is_v3
        return False

    @property
    def schedule_modes_supported(self) -> bool:
        """True where the unit has a Level and a Custom schedule mode.

        AK V3 always; AK V2 only when the unit reported the custom flag.
        """
        proto = self._protocol
        if isinstance(proto, ScentMarketingAkProtocol):
            return proto.is_v3 or proto.v2_custom_capable
        return False

    @property
    def ak_v2_info(self) -> dict | None:
        """What a V2 AK unit reported about itself (diagnostics)."""
        proto = self._protocol
        if not isinstance(proto, ScentMarketingAkProtocol) or proto.is_v3 or not proto.login_completed:
            return None
        return {
            "custom_durations": proto.v2_custom_capable,
            "max_grade": proto.v2_max_grade,
            "slots_enabled": {
                index: slot["enabled"] for index, slot in sorted(proto._v2_slots.items())
            },
        }

    @property
    def _ak_cy(self) -> bool:
        proto = self._protocol
        return (
            bool(self._ble_address)
            and isinstance(proto, ScentMarketingAkProtocol)
            and proto.is_cy_variant
        )

    @property
    def link_in_use(self) -> bool:
        """True while a Bluetooth link is open or something works on one."""
        return (
            self._ble_lock.locked()
            or self._cy_edit_lock.locked()
            or bool(self._ble_client and self._ble_client.is_connected)
        )

    @property
    def schedule_weekday_mask(self) -> int | None:
        """Days of the schedule with bit 0 = Monday, None if not known."""
        mask = self._state.weekday_mask
        return weekday_mask_from_ak(mask) if self._ak_cy and mask is not None else mask

    @property
    def ak_limits(self) -> AkLimits | None:
        """Levels and work/pause range an AK unit reported, None if unknown."""
        proto = self._protocol
        return proto.limits if isinstance(proto, ScentMarketingAkProtocol) else None

    @property
    def ak_cy_slots(self) -> dict[int, str] | None:
        """The slot frames as last read or written (diagnostics)."""
        if not self._ak_cy:
            return None
        return {
            index: frame.hex() for index, frame in sorted(self._protocol.cy_known_slots.items())
        }

    @property
    def ak_cy_variant(self) -> bool | None:
        """True for an AK device that logged in as "CY_V3.0" (diagnostics)."""
        proto = self._protocol
        if isinstance(proto, ScentMarketingAkProtocol):
            return proto.is_cy_variant
        return None

    @property
    def aromasound_model(self):
        """The AromasoundModel profile (None on other families)."""
        proto = self._protocol
        return proto.model if isinstance(proto, AromasoundProtocol) else None

    @property
    def ai_diffuser_schedule(self) -> dict | None:
        """Parsed AI-Diffuser tables, day masks and mode (diagnostics)."""
        proto = self._protocol
        if isinstance(proto, AiDiffuserProtocol):
            return proto.diagnostics()
        return None

    @property
    def gw_gear_limits(self) -> tuple[int, int, int, int] | None:
        """GW work/pause limits from the last DP 15 report (diagnostics)."""
        proto = self._protocol
        if isinstance(proto, ScentMarketingGwProtocol):
            return proto.gear_limits
        return None

    @property
    def schedule_window_read(self) -> bool:
        """False while a BLE Aroma-Link unit has not reported its window."""
        if self._ble_address and isinstance(self._protocol, AromaLinkBleProtocol):
            return self._schedule_window_read
        return True

    @property
    def schedule_durations_read(self) -> bool:
        """False while a BLE Aroma-Link unit has not reported its durations."""
        if self._ble_address and isinstance(self._protocol, AromaLinkBleProtocol):
            return self._schedule_durations_read or self._durations_unreported
        return True

    @property
    def durations_unreported(self) -> bool:
        """True once an Aroma-Link unit was taken as not reporting durations."""
        return self._durations_unreported

    def require_schedule_read(self) -> None:
        """Refuse a schedule edit that would overwrite values not yet read."""
        if isinstance(self._protocol, AiDiffuserProtocol) and not self._protocol.schedule_known:
            # A slot write carries the whole record (mode, window, gear,
            # pump, days): built from defaults it would wipe the slot.
            raise HomeAssistantError(
                f"{self._ble_name}: the schedule hasn't been read from the "
                "device yet, so this edit would overwrite it with defaults. "
                "Press Refresh, or try again once the device is reachable."
            )
        if not (self.schedule_window_read and self.schedule_durations_read):
            raise HomeAssistantError(
                f"{self._ble_name}: the schedule hasn't been read from the "
                "device yet, so this edit would overwrite it with guesses. "
                "Try again once the device has been reachable for a moment."
            )

    def require_app_mode(self) -> None:
        """Refuse a schedule edit while an Aroma-Link unit is in radar mode."""
        if self.radar_mode_active:
            raise HomeAssistantError(
                f"{self._ble_name}: the unit is in radar mode, which doesn't "
                "use the schedule. Switch Mode to App first."
            )

    @property
    def supports_cloud(self) -> bool:
        return self._cloud is not None and self._cloud_device_id is not None

    @property
    def connection_mode(self) -> str:
        if self._ble_address:
            return "ble"
        if self.supports_cloud and self._cloud and self._cloud.authenticated:
            return "cloud"
        return "offline"

    @property
    def available(self) -> bool:
        return self.connection_mode != "offline" and self._ble_present is not False

    def set_ble_present(self, present: bool) -> bool:
        """Take over whether HA hears the unit; True if it just came back."""
        returned = present and self._ble_present is False
        if present != self._ble_present:
            self._ble_present = present
            self._notify_state_changed()
        return returned

    def register_state_callback(self, callback: callable) -> Callable[[], None]:
        """Add a state listener; return a function that removes it."""
        self._state_callbacks.append(callback)

        def _remove() -> None:
            if callback in self._state_callbacks:
                self._state_callbacks.remove(callback)

        return _remove

    def _notify_state_changed(self) -> None:
        for cb in list(self._state_callbacks):
            # An entity disabled in the UI keeps its listener until the
            # entry reloads; HA logs an integration bug if it writes its
            # state in that time (#69).
            registry_entry = getattr(getattr(cb, "__self__", None), "registry_entry", None)
            if registry_entry is not None and registry_entry.disabled_by:
                continue
            try:
                cb()
            except Exception:
                _LOGGER.exception("Error in state callback")

    # ------------------------------------------------------------------
    # BLE connect-on-demand
    # ------------------------------------------------------------------

    async def _ble_connect(self) -> bool:
        """Connect to BLE if not already connected. Auto-disconnects after idle."""
        if not self._ble_address:
            return False

        # Cancel pending disconnect
        if self._ble_disconnect_task and not self._ble_disconnect_task.done():
            self._ble_disconnect_task.cancel()

        if self._ble_connected and self._ble_client and self._ble_client.is_connected:
            self._schedule_disconnect()
            return True

        # Cooldown after a recent failure: skip the connect attempt
        # entirely and let the next user action retry. Prevents back-
        # to-back retries from wedging a V3 firmware whose GATT stack
        # is already in a bad state.
        loop = asyncio.get_event_loop()
        since_failure = loop.time() - self._ble_last_failure_ts
        if 0 < since_failure < BLE_FAILURE_COOLDOWN_SECONDS:
            _LOGGER.debug(
                "BLE connect to %s skipped — within failure cooldown (%.1fs left)",
                self._ble_name, BLE_FAILURE_COOLDOWN_SECONDS - since_failure,
            )
            return False

        async with self._ble_lock:
            # Double-check after acquiring lock
            if self._ble_connected and self._ble_client and self._ble_client.is_connected:
                self._schedule_disconnect()
                return True
            since_failure = loop.time() - self._ble_last_failure_ts
            if 0 < since_failure < BLE_FAILURE_COOLDOWN_SECONDS:
                _LOGGER.debug(
                    "BLE connect to %s skipped after waiting for the lock: within failure cooldown",
                    self._ble_name,
                )
                return False

            if isinstance(self._protocol, ScentMarketingAkProtocol):
                self._protocol.end_session()
            try:
                _LOGGER.debug("BLE connecting to %s", self._ble_name)
                # Under HA, connect through the BLEDevice that HA's
                # bluetooth integration has cached — it carries the
                # adapter / proxy routing. There is no MAC-string
                # fallback: establish_connection needs a BLEDevice and
                # on BlueZ a string crashes with AttributeError, which
                # escaped this handler into the calling automation
                # (#43). A device HA can't see is a plain connect
                # failure, so the cooldown applies to it too.
                #
                # HA routes a connection only through a scanner that has
                # the device in its current discovered list. Checking the
                # same thing up front fails in one step instead of
                # establish_connection's ~10 backed-off attempts, which
                # held the calling automation for that long (Mins95, #8).
                target = self._ble_address
                if self._hass is not None:
                    if bluetooth.async_scanner_count(self._hass, connectable=True) == 0:
                        raise _NoConnectableScanner(
                            "no connectable Bluetooth adapter or proxy is ready yet"
                        )
                    target = self._ha_ble_device()
                    if target is None or not bluetooth.async_scanner_devices_by_address(
                        self._hass, self._ble_address, connectable=True
                    ):
                        raise BleakError(self._unseen_reason())
                # Use bleak_retry_connector for robust connection
                # establishment (handles transient failures with
                # exponential backoff and is required by HA's bluetooth
                # stack to interoperate with bluetooth-proxy / ESPHome).
                self._ble_client = await establish_connection(
                    BleakClient,
                    target,
                    self._ble_name or self._ble_address,
                    max_attempts=BLE_CONNECT_MAX_ATTEMPTS,
                )
                self._ble_connected = True
                await self._check_gatt_services()
                if isinstance(self._protocol, (AromaLinkBleProtocol, AiDiffuserProtocol)):
                    self._protocol.reset_rx()

                # Subscribe to notifications for responses. Without these
                # the AK family can't sync state back to HA, so a silent
                # failure here is worth surfacing — bump it from debug to
                # warning so it shows up in logs and diagnostics. Track
                # whether the subscription took, so the disconnect path
                # can call stop_notify before tearing the link down.
                try:
                    await self._ble_client.start_notify(
                        self._protocol.notify_char_uuid, self._on_ble_notification
                    )
                    self._ble_notify_subscribed = True
                except Exception as err:
                    self._ble_notify_subscribed = False
                    # AFT Aroma notifies on the write characteristic when
                    # the dedicated one is absent (as its app does).
                    fallback = getattr(self._protocol, "notify_char_fallback_uuid", None)
                    if fallback:
                        try:
                            await self._ble_client.start_notify(
                                fallback, self._on_ble_notification
                            )
                            self._ble_notify_subscribed = True
                        except Exception as err2:
                            err = err2
                    if not self._ble_notify_subscribed:
                        _LOGGER.warning(
                            "BLE start_notify failed on %s (%s): %s",
                            self._ble_name, self._protocol.notify_char_uuid, err,
                        )

                # Scent Marketing AK family — PIN 8888 login must precede
                # every other write, otherwise the device drops them
                # silently. The response also tells us whether to use the
                # V2 or V3 command set; we wait briefly for it before
                # sending follow-ups so `_v3_mode` is set in time. Once
                # login completes, mirror the official app and read back
                # schedule / power / firmware state so HA entities
                # reflect what the device actually has stored rather
                # than starting from a blank optimistic guess.
                if isinstance(self._protocol, ScentMarketingAkProtocol):
                    self._protocol.reset_login_state()
                    try:
                        await self._ble_send(self._protocol.build_login_primary())
                        # Give the device time to respond — the
                        # notification handler will set _v3_mode.
                        await asyncio.sleep(0.5)
                        # V3 devices need a secondary login. Some answer the
                        # primary on its own (so is_v3 is already known
                        # here); others — e.g. christiandion's Flair Tower
                        # (#8) — stay silent until they receive the
                        # secondary. Gating the secondary on is_v3 then
                        # deadlocks those: no secondary → no login response
                        # → no state read-back → device looks uncontrollable.
                        # So send the secondary whenever the device is
                        # known-V3 OR hasn't answered at all yet; only skip
                        # it once a device has positively identified as V2.
                        if self._protocol.is_v3 or not self._protocol.login_completed:
                            await self._ble_send(self._protocol.build_login_secondary_v3())
                            await asyncio.sleep(0.3)
                        # Time sync must precede the read-back queries
                        # on V3 devices — without it the firmware ACKs
                        # the writes at the GATT layer but never pushes
                        # the corresponding 4A/42/48/... responses. We
                        # send on every connect (not gated by the
                        # _ble_has_synced_time flag below) since each
                        # AK session needs the device in a known time
                        # state for reads to work.
                        ak_time = self._protocol.build_time_sync()
                        if ak_time:
                            await self._ble_send(ak_time)
                            await asyncio.sleep(0.2)
                            self._ble_has_synced_time = True
                        # The CY variant answers the time sync with its
                        # whole state and gets no queries; let that push
                        # land before the caller's command goes out.
                        if self._protocol.is_cy_variant:
                            await asyncio.sleep(SM_AK_CY_PUSH_SETTLE_SECONDS)
                        # State read-back: fire queries; responses are
                        # parsed asynchronously by parse_notification.
                        for frame in self._protocol.build_read_schedule_queries():
                            await self._ble_send(frame)
                            await asyncio.sleep(0.15)
                        # Grade table (C3 → 47): the device only returns it
                        # when asked right after the schedule read-back has
                        # finished — mirroring the official app — and before
                        # the label/oil/firmware reads. Let the 4A/43 schedule
                        # push drain first, then ask, then let the 47 land.
                        # Ordering + settle time are load-bearing here
                        # (@Mins95's #8 test: C3 after the oil reads returned
                        # no table; C3 here does).
                        grade_query = self._protocol.build_grade_table_query()
                        if grade_query:
                            await asyncio.sleep(0.5)
                            await self._ble_send(grade_query)
                            await asyncio.sleep(0.4)
                        for frame in self._protocol.build_read_state_queries():
                            await self._ble_send(frame)
                            await asyncio.sleep(0.15)
                    except (BleakError, asyncio.TimeoutError, OSError) as err:
                        # Mid-handshake BLE failure leaves the link in
                        # an unknown state — tear down rather than
                        # keeping a half-broken connection scheduled
                        # for idle disconnect, since reusing it tends
                        # to make the V3 firmware's GATT stack wedge.
                        _LOGGER.warning(
                            "Scent Marketing AK handshake failed on %s: %s",
                            self._ble_name, err,
                        )
                        await self._teardown_ble_client()
                        self._ble_last_failure_ts = loop.time()
                        return False

                # Aromely Aro Max — the app opens every session with a
                # session-start frame, then a time sync, then reads back
                # the name / label / schedule. We mirror that so HA starts
                # from the device's real stored state.
                if isinstance(self._protocol, AromelyAroMaxProtocol):
                    try:
                        await self._ble_send(self._protocol.build_session_start())
                        await asyncio.sleep(0.2)
                        ar_time = self._protocol.build_time_sync()
                        if ar_time:
                            await self._ble_send(ar_time)
                            await asyncio.sleep(0.2)
                            self._ble_has_synced_time = True
                        for frame in self._protocol.build_read_queries():
                            await self._ble_send(frame)
                            await asyncio.sleep(0.15)
                    except (BleakError, asyncio.TimeoutError, OSError) as err:
                        _LOGGER.warning(
                            "Aromely Aro Max handshake failed on %s: %s",
                            self._ble_name, err,
                        )
                        await self._teardown_ble_client()
                        self._ble_last_failure_ts = loop.time()
                        return False

                # AI-Diffuser — the app sets the clock and reads back the
                # model, day masks, both schedule tables, oil and status on
                # every connect (OrderSender.searchAll). We read once per
                # session and never set the clock on our own: the clock
                # write makes the unit beep. Replies are parsed
                # asynchronously; each 64-byte one arrives in two parts.
                if isinstance(self._protocol, AiDiffuserProtocol):
                    try:
                        frames = self._protocol.session_frames()
                        for frame in frames:
                            await self._ble_send(frame)
                            await asyncio.sleep(0.4)
                        # The protocol clears full_read_needed once the
                        # replies are decoded, not here.
                        self._ai_read_sent = bool(frames)
                        # Keeps the generic first-connect sync below from
                        # sending the clock.
                        self._ble_has_synced_time = True
                    except (BleakError, asyncio.TimeoutError, OSError) as err:
                        _LOGGER.warning(
                            "AI-Diffuser handshake failed on %s: %s",
                            self._ble_name, err,
                        )
                        await self._teardown_ble_client()
                        self._ble_last_failure_ts = loop.time()
                        return False

                # AFT Aroma — every session must open with the PIN check,
                # otherwise the firmware ignores commands. Mirror the app:
                # PIN, clock sync, then read device info + schedule slots.
                if isinstance(self._protocol, AftAromaProtocol):
                    try:
                        await self._ble_send(self._protocol.build_check_pin())
                        await asyncio.sleep(0.6)
                        await self._ble_send(self._protocol.build_time_sync())
                        await asyncio.sleep(0.3)
                        self._ble_has_synced_time = True
                        await self._ble_send(self._protocol.build_query())
                        await asyncio.sleep(0.3)
                        await self._ble_send(self._protocol.build_schedule_query())
                        await asyncio.sleep(0.3)
                    except (BleakError, asyncio.TimeoutError, OSError) as err:
                        _LOGGER.warning(
                            "AFT Aroma handshake failed on %s: %s",
                            self._ble_name, err,
                        )
                        await self._teardown_ble_client()
                        self._ble_last_failure_ts = loop.time()
                        return False

                # Scent Tech / ScentLab — both apps open every session with
                # a password-status query, the password when one is set,
                # then an enquiry and a capability query. The device
                # ignores commands that arrive before that sequence.
                if isinstance(self._protocol, ScentTechProtocol):
                    try:
                        for frame in self._protocol.build_session_frames(self._gw_password):
                            await self._ble_send(frame)
                            await asyncio.sleep(0.5 if frame[3] in (0x09, 0x51) else 0.25)
                    except (BleakError, asyncio.TimeoutError, OSError) as err:
                        _LOGGER.warning(
                            "Scent Tech handshake failed on %s: %s",
                            self._ble_name, err,
                        )
                        await self._teardown_ble_client()
                        self._ble_last_failure_ts = loop.time()
                        return False

                # Time sync on first connection of this session (skipped for
                # protocols that don't support it).
                if not self._ble_has_synced_time:
                    time_sync = self._protocol.build_time_sync()
                    if time_sync:
                        await self._ble_send(time_sync)
                        _LOGGER.info("BLE connected + time synced: %s", self._ble_name)
                    else:
                        _LOGGER.info("BLE connected: %s", self._ble_name)
                    self._ble_has_synced_time = True

                if self._ble_unreachable:
                    _LOGGER.info("BLE connection to %s restored", self._ble_name)
                    self._ble_unreachable = False
                self._ble_last_error = None

                # GW family password handshake. We send unconditionally —
                # the firmware ignores a password write on unprotected
                # devices, and there's no reliable pre-connect way to tell
                # which mode the device is in.
                if self._gw_password and isinstance(
                    self._protocol, ScentMarketingGwProtocol
                ):
                    try:
                        await self._ble_send(self._protocol.build_password(self._gw_password))
                    except Exception as err:
                        _LOGGER.debug("Scent Marketing GW: password send failed: %s", err)

                self._schedule_disconnect()
                return True

            except (BleakError, asyncio.TimeoutError, OSError) as err:
                # During startup the proxies connect after the integrations
                # load; the read is retried once one sees the device.
                quiet = (
                    isinstance(err, _NoConnectableScanner)
                    and self._hass is not None
                    and self._hass.state is not CoreState.running
                )
                self._ble_last_error = str(err) or type(err).__name__
                # One warning per outage, but again when the reason changes
                # or an hour has passed, so a different fault or a
                # days-long outage still shows at the default log level.
                warned = self._ble_last_warned
                repeat = (
                    self._ble_unreachable
                    and warned is not None
                    and warned[0] == self._ble_last_error
                    and loop.time() - warned[1] < BLE_CONNECT_WARNING_REPEAT_SECONDS
                )
                if quiet or repeat:
                    _LOGGER.debug("BLE connect failed for %s: %s", self._ble_name, err)
                else:
                    _LOGGER.warning(
                        "BLE connect failed for %s: %s (repeats of this are logged "
                        "at debug level until it reconnects)", self._ble_name, err,
                    )
                    self._ble_unreachable = True
                    self._ble_last_warned = (self._ble_last_error, loop.time())
                await self._teardown_ble_client()
                self._ble_last_failure_ts = loop.time()
                return False

    async def _check_gatt_services(self) -> None:
        """Drop a cached GATT table that lacks our characteristics.

        establish_connection reuses the services cached by BlueZ or the
        ESPHome proxy, and both caches survive an HA restart. A table
        that came back incomplete once is then served on every connect:
        ndoty's U5 Pro (#18) reported "fff1/fff2 not found" on every
        refresh for four hours, then recovered by itself. Clearing the
        cache makes the next connect discover the services again.
        """
        services = self._ble_client.services
        uuids = {self._protocol.write_char_uuid, self._protocol.notify_char_uuid}
        missing = [u for u in uuids if services.get_characteristic(u) is None]
        if not missing:
            return
        clear_cache = getattr(self._ble_client, "clear_cache", None)
        cleared = False
        if clear_cache is not None:
            try:
                cleared = await clear_cache()
            except Exception as err:
                _LOGGER.debug("BLE clear_cache on %s failed: %s", self._ble_name, err)
        msg = "services lack %s (%s)" % (
            ", ".join(sorted(missing)),
            "GATT cache cleared" if cleared else "GATT cache could not be cleared",
        )
        # Without the write characteristic nothing can work; a missing
        # notify one is still reported by start_notify and writes go on.
        if self._protocol.write_char_uuid in missing:
            raise BleakError(msg)
        _LOGGER.warning("%s: %s", self._ble_name, msg)

    def _ha_ble_device(self):
        """Return HA's connectable BLEDevice for this diffuser, or None."""
        if self._hass is None or not self._ble_address:
            return None
        return bluetooth.async_ble_device_from_address(
            self._hass, self._ble_address, connectable=True,
        )

    def _unseen_reason(self) -> str:
        """Why no connectable scanner can reach the device right now.

        Passive scanners (Shelly, or proxies without active connections)
        report advertisements but can't connect, so a device heard only
        by them looks present in HA's advertisement monitor while every
        connect fails (#47).
        """
        # Callers only get here when no connectable scanner currently
        # lists the device, so a fresh advertisement came via a passive one.
        info = bluetooth.async_last_service_info(
            self._hass, self._ble_address, connectable=False
        )
        if info is not None and time.monotonic() - info.time < BLE_PASSIVE_ONLY_RECENT_SECONDS:
            return (
                "seen only by passive Bluetooth scanners, which can't connect "
                "(e.g. Shelly); it needs an ESPHome Bluetooth proxy or an "
                "adapter in range" + self._last_seen_hint()
            )
        return "not currently seen by any Bluetooth adapter or proxy" + self._last_seen_hint()

    def _last_seen_hint(self) -> str:
        """Describe the last advertisement HA got, for connect warnings.

        A weak RSSI or a long gap tells the user it's range, not the
        integration.
        """
        info = bluetooth.async_last_service_info(
            self._hass, self._ble_address, connectable=False
        )
        if info is None:
            return " (no advertisement received since Home Assistant started)"
        age = max(0, time.monotonic() - info.time)
        return f" (last advertisement {age:.0f} s ago via {info.source}, RSSI {info.rssi} dBm)"

    def _schedule_disconnect(self) -> None:
        """Schedule BLE disconnect after idle period."""
        if self._ble_disconnect_task and not self._ble_disconnect_task.done():
            self._ble_disconnect_task.cancel()
        self._ble_disconnect_task = asyncio.ensure_future(self._delayed_disconnect())

    async def _delayed_disconnect(self) -> None:
        """Disconnect BLE after idle timeout."""
        await asyncio.sleep(BLE_IDLE_DISCONNECT_SECONDS)
        async with self._ble_lock:
            await self._teardown_ble_client(reason="idle")

    async def _teardown_ble_client(self, *, reason: str = "error") -> None:
        """Cleanly release the BLE client.

        Always stop notifications before disconnecting (some firmwares —
        notably the Scent Marketing V3 ESP32 — get into a stuck GATT
        state if a client disconnects without unsubscribing first), then
        disconnect, then drop the client reference so the next connect
        attempt starts fresh. Safe to call when the client is already
        gone; logs at debug.

        Caller must hold `_ble_lock` if called from anywhere other than
        the connect / delayed-disconnect paths (which already do).
        """
        client = self._ble_client
        if isinstance(self._protocol, ScentMarketingAkProtocol):
            self._protocol.end_session()
        if client is not None and self._ble_notify_subscribed:
            try:
                await client.stop_notify(self._protocol.notify_char_uuid)
            except Exception as err:
                _LOGGER.debug(
                    "BLE stop_notify on %s failed during teardown (%s): %s",
                    self._ble_name, reason, err,
                )
        self._ble_notify_subscribed = False
        if client is not None:
            try:
                if client.is_connected:
                    await client.disconnect()
                    _LOGGER.debug("BLE disconnected (%s): %s", reason, self._ble_name)
            except Exception as err:
                _LOGGER.debug(
                    "BLE disconnect on %s failed during teardown (%s): %s",
                    self._ble_name, reason, err,
                )
        self._ble_client = None
        self._ble_connected = False
        self._ble_write_response = None

    def _write_needs_response(self) -> bool:
        """Decide whether writes to this device need a GATT response.

        Most supported units declare `WRITE` on their write
        characteristic and answer a with-response write happily. Some
        rebadged ones don't: the YOOAI-OEM Aromely variant sold as
        "SPACE-BLE" declares *only* `write-without-response` on FFE2, so
        every with-response write is rejected with GATT error 3 and the
        handshake never completes.

        So honour whatever the characteristic actually declares, and
        fall back to with-response whenever the GATT table can't be
        resolved — that is the behaviour every currently-supported
        device was verified against.
        """
        if self._ble_write_response is not None:
            return self._ble_write_response
        with_response = True
        try:
            char = self._ble_client.services.get_characteristic(
                self._protocol.write_char_uuid
            )
            if char is not None:
                props = [str(p).lower() for p in (char.properties or [])]
                if props and "write" not in props:
                    with_response = False
                    _LOGGER.debug(
                        "BLE write char %s on %s is write-without-response "
                        "only (props=%s) — writing without response",
                        self._protocol.write_char_uuid, self._ble_name, props,
                    )
        except Exception as err:
            _LOGGER.debug(
                "Could not resolve write properties for %s on %s: %s",
                self._protocol.write_char_uuid, self._ble_name, err,
            )
        self._ble_write_response = with_response
        return with_response

    async def _ble_send(self, data: bytes) -> bool:
        """Send a command via BLE.

        Protocols may return more than one on-wire chunk per command — the
        Scent Marketing GW family for instance needs (nonce, seq)-prefixed
        18-byte chunks. We delegate the split decision to the protocol and
        write each chunk sequentially.

        Raises `BleakError`/`asyncio.TimeoutError`/`OSError` on write
        failure (GATT-133 on Android surfaces here too). Callers wrap
        this so they can decide whether to tear the BLE client down —
        leaving a half-broken handle around made V3 firmwares unable
        to be reached by *any* client until a power cycle.
        """
        if not self._ble_client or not self._ble_client.is_connected:
            return False
        chunks = self._protocol.wire_chunks(data) if data else []
        if chunks:
            self._recent_commands.append(data.hex())
            if len(self._recent_commands) > 10:
                del self._recent_commands[0]
            self._log_frame("->", data.hex())
        with_response = self._write_needs_response()
        for chunk in chunks:
            await self._ble_client.write_gatt_char(
                self._protocol.write_char_uuid, chunk, response=with_response
            )
        return True

    async def _ble_execute(self, data: bytes) -> bool:
        """Connect, send command, schedule disconnect."""
        if not await self._ble_connect():
            return False
        nack_mark = self._ble_nack_seq
        # Reports that came in while connecting describe the state before
        # this command; only what arrives from here on can contradict it.
        self._sent_revisions = (self._power_revision, self._phase_revision)
        try:
            success = await self._ble_send(data)
        except (BleakError, asyncio.TimeoutError, OSError) as err:
            _LOGGER.warning("BLE write failed on %s: %s", self._ble_name, err)
            self._ble_last_failure_ts = asyncio.get_event_loop().time()
            async with self._ble_lock:
                await self._teardown_ble_client(reason="write-failure")
            return False
        # Wait briefly for notification response
        await asyncio.sleep(1.0)
        write_sub = getattr(self._protocol, "write_sub", None)
        sub = write_sub(data) if write_sub is not None else None
        if sub is not None and self._nacked_since(sub, nack_mark):
            _LOGGER.warning("BLE write failed on %s: NACK for 57 %02X", self._ble_name, sub)
            return False
        return success

    def _nacked_since(self, sub: int, mark: int) -> bool:
        """True if a NACK for `sub` arrived after `mark` (a _ble_nack_seq value)."""
        return self._ble_nacks.get(sub, 0) > mark

    def _on_ble_notification(self, sender: int, data: bytearray) -> None:
        """Handle incoming BLE notification."""
        raw = bytes(data)
        # Keep a short ring of raw frames for diagnostics, 52 0D IMEI masked.
        ring_hex = getattr(self._protocol, "ring_hex", None)
        raw_hex = ring_hex(raw) if ring_hex else raw.hex()
        self._recent_notifications.append(raw_hex)
        if len(self._recent_notifications) > 20:
            del self._recent_notifications[0]
        self._log_frame("<-", raw_hex)
        updates = self._protocol.parse_notification(raw)
        masked = updates.get("masked_frame_hex")
        if masked:
            # The frame's chunks are the newest ring entries.
            end = len(masked)
            i = len(self._recent_notifications)
            while end > 0 and i > 0:
                i -= 1
                start = end - len(self._recent_notifications[i])
                self._recent_notifications[i] = masked[max(start, 0):end]
                end = start
            # Same for the timestamped log (incoming entries only).
            end = len(masked)
            i = len(self._frame_log)
            while end > 0 and i > 0:
                i -= 1
                stamp, arrow, hex_ = self._frame_log[i]
                if arrow != "<-":
                    continue
                start = end - len(hex_)
                self._frame_log[i] = (stamp, arrow, masked[max(start, 0):end])
                end = start
        if not updates:
            return
        if isinstance(self._protocol, AiDiffuserProtocol):
            if "oil_consumption_mlh" in updates:
                self._ai_oil_rate_check(updates["oil_consumption_mlh"])
            if "oil_current_ml" in updates:
                self._ai_oil_guard(updates)
        if "nack" in updates:
            self._ble_nack_seq += 1
            self._ble_nacks[updates["nack"]] = self._ble_nack_seq

        changed = False
        if "power" in updates:
            self._state.power = updates["power"]
            self._power_revision += 1
            changed = True
        if "fan" in updates:
            self._state.fan = updates["fan"]
            changed = True
        # Aroma-Link 53 09 status 0 reads "idle" even while the unit is off.
        if "phase" in updates and not (updates["phase"] == "idle" and self._state.power is False):
            self._state.phase = updates["phase"]
            self._phase_revision += 1
            changed = True
        if "work_seconds" in updates:
            self._state.work_seconds = updates["work_seconds"]
            changed = True
        if "pause_seconds" in updates:
            self._state.pause_seconds = updates["pause_seconds"]
            changed = True
        if "work_seconds" in updates and "pause_seconds" in updates:
            self._schedule_durations_read = True
        if "start_hour" in updates:
            self._state.start_hour = updates["start_hour"]
            self._state.start_minute = updates.get("start_minute", 0)
            self._schedule_window_read = True
            changed = True
        if "end_hour" in updates:
            self._state.end_hour = updates["end_hour"]
            self._state.end_minute = updates.get("end_minute", 59)
            changed = True
        if "level" in updates:
            self._state.level = updates["level"]
            changed = True
        if "battery" in updates:
            self._state.battery = updates["battery"]
            changed = True
        if "charge_state" in updates:
            self._state.charge_state = updates["charge_state"]
            changed = True
        if "has_fan" in updates:
            self._state.has_fan = updates["has_fan"]
            changed = True
        if "has_battery" in updates:
            self._state.has_battery = updates["has_battery"]
            changed = True
        for _flag in (
            "has_weight", "has_lamp", "has_ota",
            "has_oil_detect", "has_oil_percent", "oil_low",
            "has_radar", "radar_mode", "radar_level", "radar_settings",
        ):
            if _flag in updates:
                setattr(self._state, _flag, updates[_flag])
                changed = True
        if "rgb_on" in updates:
            self._state.rgb_on = updates["rgb_on"]
            changed = True
        if "rgb_color" in updates:
            self._state.rgb_color = updates["rgb_color"]
            changed = True
        # Scent Marketing GW family — new state fields
        if "lock" in updates:
            self._state.lock = updates["lock"]
            changed = True
        if "oil_remaining" in updates:
            self._state.oil_remaining = updates["oil_remaining"]
            changed = True
        if "work_remaining" in updates:
            self._state.work_remaining = updates["work_remaining"]
            changed = True
        if "pause_remaining" in updates:
            self._state.pause_remaining = updates["pause_remaining"]
            changed = True
        if "device_clock" in updates:
            self._state.device_clock = updates["device_clock"]
            changed = True
        for _oil_field in (
            "oil_current_ml", "oil_max_ml",
            "oil_consumption_mlh",
            "schedule_custom_mode", "grade_table",
        ):
            if _oil_field in updates:
                setattr(self._state, _oil_field, updates[_oil_field])
                changed = True
        if "light_on" in updates:
            self._state.light_on = updates["light_on"]
            changed = True
        if "device_name" in updates:
            self._state.device_name = updates["device_name"]
            changed = True
        if "password_required" in updates:
            self._state.password_required = updates["password_required"]
            changed = True
        if "firmware_version" in updates:
            self._state.firmware_version = updates["firmware_version"]
            changed = True
        # Scent Marketing AK — read-back fields
        if "intensity" in updates:
            self._state.intensity = updates["intensity"]
            changed = True
        if "weekday_mask" in updates:
            self._state.weekday_mask = updates["weekday_mask"]
            changed = True
        if "schedule_slot" in updates:
            self._state.schedule_slot = updates["schedule_slot"]
            changed = True
        if "device_label" in updates:
            self._state.device_label = updates["device_label"]
            changed = True
        if "model_code" in updates:
            self._state.model_code = updates["model_code"]
            changed = True
        # Entities copy device_info only when added.
        if "model_code" in updates or "firmware_version" in updates:
            self._update_device_entry()
        if "schedule_enabled" in updates:
            self._state.schedule_enabled = updates["schedule_enabled"]
            changed = True
        if "air_pump" in updates:
            self._state.air_pump = updates["air_pump"]
            changed = True
        if "slot_level" in updates:
            self._state.slot_level = updates["slot_level"]
            changed = True
        if "device_code" in updates:
            self._state.device_code = updates["device_code"]
            changed = True
        # Aromasound mist / light fields
        for _field in (
            "mist_timer", "mist_intermittent", "light_color_mode",
            "color_brightness", "warm_brightness",
        ):
            if _field in updates:
                setattr(self._state, _field, updates[_field])
                changed = True
        if "week_slots" in updates:
            self._state.week_slots = updates["week_slots"]
            day = updates["week_slots"][datetime.now().weekday()]
            if self._state.device_code in AL_MANY_PUMP_DEVICE_CODES:
                slot = day[0]
            else:
                slot = next((s for s in day if s["enabled"]), day[0])
                self._state.schedule_enabled = slot["enabled"]
            self._state.slot_level = slot["level"]
            if slot["work_seconds"] > 0:
                self._state.work_seconds = slot["work_seconds"]
            if slot["pause_seconds"] > 0:
                self._state.pause_seconds = slot["pause_seconds"]
            if slot["work_seconds"] > 0 and slot["pause_seconds"] > 0:
                self._schedule_durations_read = True
            changed = True
        # Scent Tech timer table / write acknowledgement
        if "aft_managed_slot" in updates and self.on_aft_slot_chosen is not None:
            self.on_aft_slot_chosen(updates["aft_managed_slot"])
        if "timer_slots" in updates:
            self._state.timer_slots = updates["timer_slots"]
            self._timers_received.set()
            changed = True
        if updates.get("timer_write_ack"):
            self._timer_write_acked.set()
        if updates.get("ack") == AL_SUB_TIME_SYNC:
            self._ble_time_acked = True

        # Derive oil days-remaining from the latest oil + schedule state.
        # The 0x50 frame's raw value doesn't match the official app, which
        # computes it, so we mirror that math here (see _recompute_oil_days).
        if self._recompute_oil_days():
            changed = True

        if changed:
            self._ble_state_read = True
            self._ble_last_update = datetime.now().astimezone()
            if "work_remaining" in updates or "pause_remaining" in updates or "phase" in updates:
                self._cycle_set_anchor()

            self._notify_state_changed()

    # ---- Aroma-Link: local countdown between reads -----------------------

    def _cycle_set_anchor(self) -> None:
        """Take the unit's report as the new start of the local countdown."""
        self._cycle_anchor = None
        state = self._state
        if (
            self._ble_address
            and isinstance(self._protocol, AromaLinkBleProtocol)
            and state.power is True
            and state.phase in ("spraying", "paused")
        ):
            remaining = (
                state.work_remaining if state.phase == "spraying" else state.pause_remaining
            )
            if remaining is not None:
                self._cycle_anchor = (state.phase, int(remaining), time.monotonic())
        self._cycle_schedule()

    def _cycle_apply(self) -> float | None:
        """Move phase and countdown to now; return the seconds to the next step.

        None ends the local countdown: the unit is off, the last report is
        too old to extrapolate from, or the schedule window is over. The
        values then stay as they are until the unit reports again.
        """
        anchor = self._cycle_anchor
        state = self._state
        if anchor is None or state.power is not True:
            return None
        if state.phase not in ("spraying", "paused"):
            return None
        phase, remaining, stamp = anchor
        elapsed = time.monotonic() - stamp
        # Two missed reads: the unit may have been switched off or changed
        # in the app, and the clocks drift apart.
        if elapsed > 2 * self.refresh_interval + 60:
            return None
        if self._schedule_window_read and not self._within_window(datetime.now()):
            return None
        durations = self._schedule_durations_read
        work = state.work_seconds if durations else None
        pause = state.pause_seconds if durations else None
        now_phase, now_remaining = advance_cycle(phase, remaining, work, pause, elapsed)
        changed = state.phase != now_phase
        state.phase = now_phase
        if now_phase == "spraying":
            changed |= state.work_remaining != now_remaining
            state.work_remaining = now_remaining
        else:
            changed |= state.pause_remaining != now_remaining
            state.pause_remaining = now_remaining
        if changed:
            self._notify_state_changed()
        if now_remaining <= 0 and not (work and pause):
            return None
        # Wake at the phase change, else at the regular tick.
        return max(1.0, min(float(AL_COUNTDOWN_TICK_SECONDS), now_remaining + 0.5))

    def _within_window(self, now: datetime) -> bool:
        state = self._state
        start = state.start_hour * 60 + state.start_minute
        end = state.end_hour * 60 + state.end_minute
        minute = now.hour * 60 + now.minute
        if start <= end:
            return start <= minute <= end
        return minute >= start or minute <= end

    def _cycle_schedule(self) -> None:
        if self._cycle_timer is not None:
            self._cycle_timer.cancel()
            self._cycle_timer = None
        if self._cycle_anchor is None or self._hass is None:
            return
        delay = self._cycle_apply()
        if delay is not None:
            self._cycle_timer = self._hass.loop.call_later(delay, self._cycle_schedule)

    def _update_device_entry(self) -> None:
        """Write model and firmware to the device registry entry."""
        if self._hass is None:
            return
        registry = dr.async_get(self._hass)
        identifiers = self.device_info["identifiers"]
        for dev_entry in dr.async_entries_for_config_entry(registry, self._entry_id):
            if dev_entry.identifiers & identifiers:
                registry.async_update_device(
                    dev_entry.id, model=self.model_name, sw_version=self._state.firmware_version,
                )

    @property
    def active_durations(self) -> tuple[int, int] | None:
        """Work and pause seconds the unit runs with, None if unknown.

        Custom mode uses the stored durations, Level mode the unit's grade
        table indexed by the level.
        """
        s = self._state
        if s.schedule_custom_mode:
            if s.work_seconds and s.pause_seconds:
                return s.work_seconds, s.pause_seconds
        elif s.schedule_custom_mode is False and s.grade_table and s.intensity:
            if 0 < s.intensity <= len(s.grade_table):
                return s.grade_table[s.intensity - 1]
        return None

    @property
    def cy_status(self) -> str | None:
        """off / idle / running for a CY unit; None before the first read.

        The unit doesn't report single sprays, but it runs its cycle
        exactly while it is on, the program is enabled and the clock HA
        sets on every connect is inside the window. That also holds
        between two reads.
        """
        s = self._state
        if s.power is None:
            return None
        if not s.power:
            return "off"
        return "running" if self._protocol.cy_running(datetime.now()) else "idle"

    def _recompute_oil_days(self) -> bool:
        """Derive estimated oil days-remaining the way the official app does.

            days = current_ml / (consumption_mlh × active_hours_per_day × duty)

        where ``duty = work / (work + pause)``. In Custom mode the work/pause
        durations are the live values, so this is exact. In Level mode the
        device runs an internal grade→work/pause table; we read it from the
        0x47 frame (C3 query) and index it by the selected intensity. If that
        table hasn't been read yet, Level-mode days stays unavailable rather
        than showing a wrong number (the raw value in the 0x50 frame disagreed
        with the app: 836 d vs 293 d, @Mins95 #8).

        Returns True when the stored value changed.
        """
        s = self._state
        prev = s.oil_days_remaining
        new: int | None = None
        cur = s.oil_current_ml
        cons = s.oil_consumption_mlh
        if cur and cur > 0 and cons and cons > 0:
            sh, sm, eh, em = (
                s.start_hour, s.start_minute, s.end_hour, s.end_minute,
            )
            if None not in (sh, sm, eh, em):
                minutes = (eh * 60 + em) - (sh * 60 + sm)
                if minutes <= 0:  # window wraps past midnight
                    minutes += 24 * 60
                hours = minutes / 60.0
                # Duty cycle: Custom mode carries the real work/pause; Level
                # mode uses the device grade table (0x47), indexed by the
                # selected intensity.
                durations = self.active_durations
                if durations and hours > 0:
                    work, pause = durations
                    duty = work / (work + pause)
                    daily = cons * hours * duty
                    if self._ak_cy and s.weekday_mask:
                        daily *= (s.weekday_mask & 0x7F).bit_count() / 7
                    if daily > 0:
                        new = round(cur / daily)
        if new != prev:
            s.oil_days_remaining = new
            return True
        return False

    # ------------------------------------------------------------------
    # Commands (BLE first, cloud fallback)
    # ------------------------------------------------------------------

    async def set_power(self, on: bool) -> bool:
        """Turn device on or off."""
        if not await self.is_ak_cy():
            return await self._set_power(on)
        # Not while an edit or a refresh has the link.
        async with self._cy_edit_lock:
            if not await self._set_power(on):
                raise self._unreachable()
        if on:
            await self._cy_clear_stop()
        return True

    async def _set_power(self, on: bool) -> bool:
        # Try BLE
        if self._ble_address:
            if isinstance(self._protocol, AromasoundProtocol):
                # Power is part of the F7 mist frame: read the other fields
                # first so switching on doesn't reset intensity and timer.
                if not await self._aromasound_read_mist():
                    _LOGGER.warning(
                        "%s didn't report its mist settings; switching %s with "
                        "default intensity and no timer",
                        self._ble_name, "on" if on else "off",
                    )
            self._sent_revisions = (self._power_revision, self._phase_revision)
            cmd = self._protocol.build_power(on)
            if await self._ble_execute(cmd) and await self._ak_v2_power(on):
                power_revision, phase_revision = self._sent_revisions
                if self._power_revision == power_revision:
                    self._state.power = on
                # A report received after the write wins over this guess,
                # and so does a phase the unit had already reported.
                if self._phase_revision == phase_revision and (
                    not on or self._state.phase in ("off", "unknown")
                ):
                    self._state.phase = "idle" if on else "off"
                self._notify_state_changed()
                return True

        # Cloud fallback
        if self.supports_cloud and self._cloud:
            success = await self._cloud.set_power(self._cloud_device_id, on)
            if success:
                self._state.power = on
                if not on or self._state.phase in ("off", "unknown"):
                    self._state.phase = "idle" if on else "off"
                self._notify_state_changed()
            return success

        return False

    # ---- Scent Marketing AK, CY firmware: read-modify-write edits --------

    async def is_ak_cy(self) -> bool:
        """True for a CY unit; logs in first if no connect has told yet."""
        proto = self._protocol
        if not self._ble_address or not isinstance(proto, ScentMarketingAkProtocol):
            return False
        if not proto.is_cy_variant and not proto.login_completed:
            await self._ble_connect()
        return proto.is_cy_variant

    def _unreachable(self) -> HomeAssistantError:
        return HomeAssistantError(
            f"Could not reach {self._ble_name} over Bluetooth; nothing was changed"
            + self._last_seen_hint()
        )

    async def _cy_edit(
        self,
        *,
        level: int | None = None,
        work_seconds: int | None = None,
        pause_seconds: int | None = None,
        **changes,
    ) -> bool:
        """Change single fields of the CY unit's schedule slot.

        The slot is written as a whole, and the unit pushes its state on
        every connect. Building the frame from HA's copy before that push
        wrote outdated values back over an earlier edit, and the push then
        put the old value back into HA. So: connect, let the push land,
        change the unit's own frame, write it, and show what was written.
        """
        proto = self._protocol
        async with self._cy_edit_lock:
            await self._cy_session(lambda: proto.cy_slots_complete)
            index = self._state.schedule_slot
            if index not in proto.cy_slots:
                index = SM_AK_V3_SLOT_WEEKEND
            limits = proto.limits
            if limits is not None:
                for label, value, (low, high) in (
                    ("Intensity", level, (1, limits.levels)),
                    ("Work duration", work_seconds, limits.work),
                    ("Pause duration", pause_seconds, limits.pause),
                ):
                    if value is not None and not low <= value <= high:
                        raise ServiceValidationError(
                            f"{label} must be {low} to {high} on {self._ble_name}, not {value}"
                        )
            frame = proto.build_cy_edit(
                index, level=level, work_seconds=work_seconds,
                pause_seconds=pause_seconds, **changes,
            )
            if frame is None:
                raise HomeAssistantError(
                    f"{self._ble_name} didn't report its schedule; nothing was changed. Try again."
                )
            if not await self._ble_execute(frame):
                raise self._unreachable()
            # The written frame has the layout of the read-back.
            for field, value in proto.parse_notification(b"\x4a" + frame[1:]).items():
                setattr(self._state, field, value)
            self._recompute_oil_days()
            self._notify_state_changed()
            return True

    async def _cy_wait(self, reported: Callable[[], bool]) -> None:
        """Give a late push some more time."""
        loop = asyncio.get_event_loop()
        deadline = loop.time() + SM_AK_CY_SLOT_WAIT_SECONDS
        while not reported() and loop.time() < deadline:
            await asyncio.sleep(0.1)

    async def _cy_session(self, reported: Callable[[], bool]) -> None:
        """Connect and have what the unit reports after a login.

        A link that is already open, or a push lost on a weak one, may lack
        it. Waiting longer doesn't help then, only a new login does.
        """
        if not await self._ble_connect():
            raise self._unreachable()
        await self._cy_wait(reported)
        if not reported():
            if not await self._cy_relogin():
                raise self._unreachable()
            await self._cy_wait(reported)

    async def _cy_relogin(self) -> bool:
        """Make the unit report everything; it does so only after a login."""
        async with self._ble_lock:
            await self._teardown_ble_client(reason="refresh")
        return await self._ble_connect()

    async def _cy_set_oil(self, level: float | None) -> None:
        """Refill: set the oil in the bottle, None for a full one.

        The unit doesn't answer the write, so the level is read back.
        """
        proto = self._protocol
        async with self._cy_edit_lock:
            await self._cy_session(lambda: proto.cy_oil is not None)
            if proto.cy_oil is None:
                raise HomeAssistantError(
                    f"{self._ble_name} didn't report its oil level; nothing was changed. Try again."
                )
            capacity = proto.cy_oil[0]
            wanted = capacity if level is None else round(level)
            if not 0 <= wanted <= capacity:
                raise ServiceValidationError(
                    f"Oil level must be 0 to {capacity} mL on {self._ble_name}, not {wanted}"
                )
            if not await self._ble_execute(proto.build_oil_level(capacity, wanted)):
                raise self._unreachable()
            await asyncio.sleep(0.5)
            read_back = await self._cy_relogin()
            if read_back:
                await self._cy_wait(lambda: proto.cy_oil is not None)
            if not read_back or proto.cy_oil is None:
                raise HomeAssistantError(
                    f"The oil level was sent to {self._ble_name}, but reading it back failed. "
                    "Press Refresh to see what the unit has."
                )
            # It may already have counted down a little.
            if not wanted - 1 <= proto.cy_oil[1] <= wanted:
                raise HomeAssistantError(
                    f"{self._ble_name} did not take over the oil level: "
                    f"it reports {proto.cy_oil[1]} mL instead of {wanted} mL"
                )

    async def _cy_clear_stop(self) -> None:
        """Let a unit run again whose fan byte was left on "stopped".

        Only on models without a fan switch: there nothing else in HA would
        show or undo it.
        """
        if not self.supports_fan and self._protocol.cy_fan_stopped(self._state.schedule_slot):
            await self._cy_edit(clear_stop=True)

    async def _ak_v2_power(self, on: bool) -> bool:
        """Switch a V2 AK unit through its schedule's enabled bit.

        V2 has no power of its own in the app: the unit runs while a slot
        is enabled, and plug-in models ignore the 0x2D power bit (#83).
        The 0x2D frame is still sent first for the units that act on it.
        True for every other device.
        """
        proto = self._protocol
        if not isinstance(proto, ScentMarketingAkProtocol) or proto.is_v3:
            return True
        if not proto.login_completed:
            return True
        frames = proto.build_v2_power_schedules(on, self._state.schedule_slot or 1)
        for frame in frames:
            if not await self._ble_execute(frame):
                return False
        if frames:
            self._state.schedule_enabled = on
        return True

    async def test_spray(self) -> bool:
        """One native test spray (AFT Aroma command 0x05)."""
        if not self._ble_address or not isinstance(self._protocol, AftAromaProtocol):
            return False
        return await self._ble_execute(self._protocol.build_test_spray())

    async def reset_oil(self) -> bool:
        """Tell an AFT Aroma unit the bottle was refilled (oil level -> 100 %).

        The level is a countdown the device keeps, not a measurement: it
        stays where it was after a refill until this is sent. The same goes
        for a Scent Marketing AK unit with CY firmware.
        """
        if await self.is_ak_cy():
            await self._cy_set_oil(None)
            return True
        if not self._ble_address or not isinstance(self._protocol, AftAromaProtocol):
            return False
        if await self._ble_execute(self._protocol.build_reset_oil()):
            await self.refresh_state()
            return True
        return False

    async def momentary_diffuse(self) -> bool:
        """Run the diffuser, optionally switching it off after a delay.

        There is no native one-shot command in the Aroma-Link protocol
        (verified against the decompiled official app), so this is
        power-on followed by an optional delayed power-off task. Pressing
        again while a run is active restarts the countdown.

        A Momentary Duration of 0 disables the delayed power-off, leaving
        the diffuser powered on so its onboard schedule can continue.
        """
        # AFT Aroma has a native one-shot spray (0x05); power and spraying
        # are separate states there, so power on/off may not spray at all.
        if isinstance(self._protocol, AftAromaProtocol):
            return await self.test_spray()

        if self._momentary_task and not self._momentary_task.done():
            self._momentary_task.cancel()
        self._momentary_task = None

        nack_mark = self._ble_nack_seq
        powered = await self.set_power(True)
        # A NACKed power-on still arms the power-off: a running unit can clog.
        if not powered and not self._nacked_since(AL_SUB_POWER, nack_mark):
            return False

        if self.momentary_seconds > 0:
            self._momentary_task = asyncio.ensure_future(
                self._momentary_off_later(self.momentary_seconds)
            )

        return powered

    async def _momentary_off_later(self, delay: int) -> None:
        await asyncio.sleep(delay)
        if not await self.set_power(False):
            _LOGGER.warning(
                "Momentary diffusion on %s: auto power-off failed — "
                "the diffuser may still be running", self.name,
            )

    async def set_fan(self, on: bool) -> bool:
        """Turn fan on or off (Aroma-Link + Scent Marketing AK)."""
        if not self._ble_address:
            return False
        proto = self._protocol
        if await self.is_ak_cy():
            async with self._cy_edit_lock:
                cmd = proto.build_fan(on)
                if not await self._ble_execute(cmd):
                    raise self._unreachable()
                proto.note_cy_fan(cmd[3])
            self._state.fan = on
            self._notify_state_changed()
            return True
        if isinstance(proto, (AromaLinkBleProtocol, ScentMarketingAkProtocol, AromelyAroMaxProtocol, AftAromaProtocol)):
            cmd = proto.build_fan(on)
            if await self._ble_execute(cmd):
                self._state.fan = on
                self._notify_state_changed()
                return True
        return False

    async def set_radar_mode(self, radar: bool) -> bool:
        """Set the app or radar work mode (Aroma-Link)."""
        if not self._ble_address:
            return False
        proto = self._protocol
        if isinstance(proto, AromaLinkBleProtocol):
            cmd = proto.build_radar_mode(radar)
            if await self._ble_execute(cmd):
                self._state.radar_mode = 1 if radar else 0
                self._notify_state_changed()
                return True
        return False

    async def set_radar_level_times(
        self, level: int, work: int | None = None, pause: int | None = None,
    ) -> bool:
        """Set the work and pause seconds of one radar level (Aroma-Link)."""
        proto = self._protocol
        if not isinstance(proto, AromaLinkBleProtocol) or not self._ble_address:
            return False
        async with self._radar_write_lock:
            settings = self._state.radar_settings
            if not settings or not 1 <= level <= len(settings):
                raise HomeAssistantError(
                    f"{self._ble_name}: the radar settings haven't been read from the "
                    "device yet. Try again once the device has been reachable for a moment."
                )
            if self._state.radar_mode != 1:
                raise HomeAssistantError(
                    f"{self._ble_name}: radar levels can be changed only in radar mode. "
                    "Switch Mode to Radar first."
                )
            minutes, people, old_work, old_pause = settings[level - 1]
            new = list(settings)
            new[level - 1] = (
                minutes, people,
                old_work if work is None else work,
                old_pause if pause is None else pause,
            )
            work_min, work_max = self.duration_limits["work"]
            pause_min, pause_max = self.duration_limits["pause"]
            if not all(
                work_min <= w <= work_max and pause_min <= p <= pause_max
                for _, _, w, p in new
            ):
                raise HomeAssistantError(
                    f"{self._ble_name}: radar work must be {work_min}-{work_max} s "
                    f"and pause {pause_min}-{pause_max} s on every level."
                )
            work_by_level = [r[2] for r in new]
            people_by_level = [r[1] for r in new]
            if not all(a < b for a, b in zip(work_by_level, work_by_level[1:])):
                raise HomeAssistantError(
                    f"{self._ble_name}: radar work seconds must rise from Min to Max."
                )
            if not all(a < b for a, b in zip([0] + people_by_level, people_by_level)):
                raise HomeAssistantError(
                    f"{self._ble_name}: the radar people thresholds read from the device "
                    "don't rise from Min to Max. Change them in the diffuser's app first."
                )
            if await self._ble_execute(proto.build_radar_settings(new)):
                self._state.radar_settings = new
                # State is optimistic until the next 52 21 read.
                self._radar_query_sent = False
                self._notify_state_changed()
                return True
            return False

    async def set_lock(self, on: bool) -> bool:
        """Toggle child-lock (Scent Marketing AK + GW + GW-XOR)."""
        if not self._ble_address:
            return False
        proto = self._protocol
        if isinstance(proto, (ScentMarketingAkProtocol, ScentMarketingGwProtocol)):
            cmd = proto.build_lock(on)
            if await self._ble_execute(cmd):
                self._state.lock = on
                self._notify_state_changed()
                return True
        return False

    async def set_lamp(self, on: bool) -> bool:
        """Toggle auxiliary lamp (Scent Marketing AK lamp-bit, GW DP-11 light)."""
        if not self._ble_address:
            return False
        proto = self._protocol
        if isinstance(proto, ScentMarketingAkProtocol):
            cmd = proto.build_lamp(on)
        elif isinstance(proto, ScentMarketingGwProtocol):
            cmd = proto.build_light(on)
        else:
            return False
        if await self._ble_execute(cmd):
            self._state.light_on = on
            self._notify_state_changed()
            return True
        return False

    async def set_level(self, level: int) -> bool:
        """Set Scentiment spray intensity (1-3)."""
        if not isinstance(self._protocol, ScentimentProtocol) or not self._ble_address:
            return False
        cmd = self._protocol.build_set_level(level)
        if await self._ble_execute(cmd):
            self._state.level = level
            self._notify_state_changed()
            return True
        return False

    async def set_schedule_enabled(self, enabled: bool) -> bool:
        """Enable or disable the active V3 schedule/program.

        On V3 devices the program-enabled flag is a separate control
        from Power: a V3 diffuser can be powered on with the program
        disabled, in which case it won't spray. We re-apply the
        currently cached schedule with the enabled bit flipped — same
        approach as `set_intensity`, since there's no standalone
        program-enable opcode in @Mins95's captures.

        On V2 this method delegates to `set_power`, because V2's
        firmware treats the schedule-enabled bit and the power
        concept as the same toggle.
        """
        if not isinstance(self._protocol, ScentMarketingAkProtocol):
            return False
        if await self.is_ak_cy():
            return await self._cy_edit(
                enabled=enabled, clear_stop=enabled and not self.supports_fan,
            )
        if not self._protocol.is_v3:
            return await self.set_power(enabled)
        self._state.schedule_enabled = enabled
        self._notify_state_changed()
        if self._ble_address:
            return await self._write_schedule_to_device(enabled=enabled)
        return True

    async def set_intensity(self, intensity: int) -> bool:
        """Set Scent Marketing AK spray intensity.

        The AK protocol bundles intensity into schedule frames (no
        dedicated opcode is known), so this stores the value locally and
        the next schedule write will pick it up. The Number entity also
        triggers a schedule re-write so the change takes effect
        immediately even when the user doesn't separately touch a Start
        Time / End Time entity.
        """
        if not isinstance(self._protocol, ScentMarketingAkProtocol):
            return False
        if await self.is_ak_cy():
            return await self._cy_edit(level=int(intensity), custom_mode=False)
        # Clamp to the firmware-accepted range. V2 caps at 10, V3 at 20.
        max_value = 20 if self._protocol.is_v3 else (self._protocol.v2_max_grade or 10)
        clamped = max(0, min(max_value, int(intensity)))
        self._state.intensity = clamped
        self._notify_state_changed()
        # Push the current schedule with the new intensity so the change
        # is observable on the device immediately. Intensity is the
        # grade in the device's *Level* mode, so a deliberate intensity
        # change selects Level mode (work/pause come from the device's
        # grade table). Adjusting Work/Pause Duration switches back to
        # Custom mode — see `_write_schedule_to_device`.
        if self._ble_address:
            return await self._write_schedule_to_device(custom_mode=False)
        return True

    async def set_rgb_color(self, r: int, g: int, b: int) -> bool:
        """Set Scentiment RGB LED color."""
        if not isinstance(self._protocol, ScentimentProtocol) or not self._ble_address:
            return False
        cmd = self._protocol.build_set_rgb_color(r, g, b)
        if await self._ble_execute(cmd):
            self._state.rgb_color = (r, g, b)
            self._notify_state_changed()
            return True
        return False

    async def set_rgb_led(self, on: bool) -> bool:
        """Turn Scentiment RGB LED on or off."""
        if not isinstance(self._protocol, ScentimentProtocol) or not self._ble_address:
            return False
        cmd = self._protocol.build_set_rgb_led(on)
        if await self._ble_execute(cmd):
            self._state.rgb_on = on
            self._notify_state_changed()
            return True
        return False

    async def _aromasound_send(self, frames: list[bytes]) -> bool:
        """Send several Aromasound frames on one link, then let replies land.

        `_ble_execute` waits a second after every write; the light needs up
        to four frames per change, so they go out back to back here.
        """
        if not await self._ble_connect():
            raise HomeAssistantError(
                f"Could not reach {self._ble_name} over Bluetooth" + self._last_seen_hint()
            )
        try:
            for frame in frames:
                if not await self._ble_send(frame):
                    return False
                await asyncio.sleep(0.15)
        except (BleakError, asyncio.TimeoutError, OSError) as err:
            _LOGGER.warning("BLE write failed on %s: %s", self._ble_name, err)
            self._ble_last_failure_ts = asyncio.get_event_loop().time()
            async with self._ble_lock:
                await self._teardown_ble_client(reason="write-failure")
            return False
        await asyncio.sleep(0.5)
        return True

    async def _aromasound_read_mist(self) -> bool:
        """Read the mist settings right before an F7 write.

        F7 carries intensity, on/off, timer and mode together. The link is
        closed when idle, so the cached values can be placeholders (nothing
        read yet) or older than a change made on the unit or in the app;
        writing them back would undo that change. Returns whether a mist
        reply has been seen.
        """
        proto = self._protocol
        if not await self._ble_connect():
            return proto.mist_seen
        try:
            await self._ble_send(proto.build_query())
        except (BleakError, asyncio.TimeoutError, OSError) as err:
            _LOGGER.debug("Mist read failed on %s: %s", self._ble_name, err)
            return proto.mist_seen
        await asyncio.sleep(0.5)
        return proto.mist_seen

    async def set_mist(
        self,
        *,
        level: int | None = None,
        timer: int | None = None,
        intermittent: bool | None = None,
    ) -> bool:
        """Change Aromasound mist intensity, shut-off timer or mode.

        F7 carries every mist field, so the others keep their last known
        values (on/off included); the state query after it reads back what
        the unit applied.
        """
        proto = self._protocol
        if not isinstance(proto, AromasoundProtocol) or not self._ble_address:
            return False
        if not await self._aromasound_read_mist():
            raise HomeAssistantError(
                f"{self._ble_name} hasn't reported its mist settings yet, so a "
                "change could switch the mist off or reset its intensity. Try "
                "again once it is in range" + self._last_seen_hint()
            )
        frame = proto.build_mist(level=level, timer=timer, intermittent=intermittent)
        if not await self._aromasound_send([frame, proto.build_query()]):
            return False
        if level is not None:
            self._state.level = proto.mist_level
        if timer is not None:
            self._state.mist_timer = proto.mist_timer
        if intermittent is not None:
            self._state.mist_intermittent = proto.mist_intermittent
        self._notify_state_changed()
        return True

    async def set_aromasound_light(
        self,
        on: bool,
        *,
        color_mode: bool | None = None,
        rgb: tuple[int, int, int] | None = None,
        brightness: int | None = None,
    ) -> bool:
        """Drive the Aromasound lamp (colour or warm white).

        `brightness` is 0-255 (HA scale): F5 takes 0-100 (Kumo 0-80) in
        colour mode, F6 takes 20-255 in warm-white mode. Off switches both lamps off,
        since which one is lit is only known after a read.
        """
        proto = self._protocol
        if not isinstance(proto, AromasoundProtocol) or not self._ble_address:
            return False
        state = self._state
        if not on:
            frames = [proto.build_color_light(False), proto.build_warm_light(False)]
        else:
            if color_mode is None:
                color_mode = state.light_color_mode if state.light_color_mode is not None else True
            frames = []
            if color_mode != state.light_color_mode:
                frames.append(proto.build_light_mode(color_mode))
            if color_mode:
                if rgb is not None:
                    frames.append(proto.build_rgb(*rgb))
                if brightness is not None:
                    top = proto.model.color_brightness_max
                    frames.append(proto.build_color_brightness(max(1, round(brightness * top / 255))))
                frames.append(proto.build_color_light(True))
            else:
                if brightness is not None:
                    frames.append(proto.build_warm_brightness(brightness))
                frames.append(proto.build_warm_light(True))
        frames.append(proto.build_light_query())
        if not await self._aromasound_send(frames):
            return False
        # Optimistic until the BB F0 read-back lands.
        state.rgb_on = on
        if on:
            state.light_color_mode = color_mode
            if rgb is not None:
                state.rgb_color = tuple(rgb)
        self._notify_state_changed()
        return True

    async def set_schedule_mode(self, custom: bool) -> bool:
        """Explicitly select the AK V3 schedule mode (Custom vs Level).

        Mirrors the official app's mode toggle. Custom honours the Work/Pause
        Duration; Level uses the device's grade table (Intensity selects the
        grade). The implicit mode-follows-control behaviour stays — this just
        lets the user pin the mode directly without nudging a duration or the
        intensity (@Mins95's UX request, #8).
        """
        if not isinstance(self._protocol, ScentMarketingAkProtocol):
            return False
        if await self.is_ak_cy():
            return await self._cy_edit(custom_mode=custom)
        if not self.schedule_modes_supported:
            return False
        self._state.schedule_custom_mode = custom
        self._notify_state_changed()
        if self._ble_address:
            return await self._write_schedule_to_device(custom_mode=custom)
        return True

    async def set_work_duration(self, seconds: int) -> bool:
        """Set the spray work duration and write to device."""
        if isinstance(self._protocol, AiDiffuserProtocol):
            return await self._set_ai_diffuser_active_slot(run_seconds=seconds)
        if self.schedule_slot_count > 1:
            return await self._set_aromely_active_slot(run_seconds=seconds)
        if await self.is_ak_cy():
            return await self._cy_edit(work_seconds=seconds, custom_mode=True)
        self.require_schedule_read()
        self.require_app_mode()
        previous = self._state.work_seconds
        self._state.work_seconds = seconds
        # Setting an explicit duration means the user wants Custom mode.
        if await self._write_schedule_to_device(custom_mode=True):
            return True
        self._state.work_seconds = previous
        self._notify_state_changed()
        return False

    async def set_pause_duration(self, seconds: int) -> bool:
        """Set the pause duration and write to device."""
        if isinstance(self._protocol, AiDiffuserProtocol):
            return await self._set_ai_diffuser_active_slot(pause_seconds=seconds)
        if self.schedule_slot_count > 1:
            return await self._set_aromely_active_slot(pause_seconds=seconds)
        if await self.is_ak_cy():
            return await self._cy_edit(pause_seconds=seconds, custom_mode=True)
        self.require_schedule_read()
        self.require_app_mode()
        previous = self._state.pause_seconds
        self._state.pause_seconds = seconds
        if await self._write_schedule_to_device(custom_mode=True):
            return True
        self._state.pause_seconds = previous
        self._notify_state_changed()
        return False

    async def set_schedule_window(
        self,
        *,
        start: tuple[int, int] | None = None,
        end: tuple[int, int] | None = None,
    ) -> bool:
        """Move the start and/or end time and keep everything else as read.

        The Start/End Time entities used to go through `set_schedule`,
        which writes every day in Custom mode: a time edit turned a
        Mon-Fri week into every day, and switched an AK unit running a
        Level from the device table to Custom.
        """
        if await self.is_ak_cy():
            return await self._cy_edit(start=start, end=end)
        start_hour, start_minute = start or (self._state.start_hour, self._state.start_minute)
        end_hour, end_minute = end or (self._state.end_hour, self._state.end_minute)
        if isinstance(self._protocol, AiDiffuserProtocol):
            return await self._set_ai_diffuser_active_slot(
                start_minute=start_hour * 60 + start_minute,
                stop_minute=end_hour * 60 + end_minute,
            )
        if self.schedule_slot_count > 1:
            return await self._set_aromely_active_slot(
                start_minute=start_hour * 60 + start_minute,
                stop_minute=end_hour * 60 + end_minute,
            )
        self.require_schedule_read()
        self.require_app_mode()
        fields = ("start_hour", "start_minute", "end_hour", "end_minute")
        previous = [getattr(self._state, f) for f in fields]
        for field, value in zip(fields, (start_hour, start_minute, end_hour, end_minute)):
            setattr(self._state, field, value)
        if await self._write_schedule_to_device():
            return True
        for field, value in zip(fields, previous):
            setattr(self._state, field, value)
        self._notify_state_changed()
        return False

    async def set_schedule(
        self,
        weekday_mask: int,
        start_hour: int | None,
        start_minute: int | None,
        end_hour: int | None,
        end_minute: int | None,
        work_seconds: int | None,
        pause_seconds: int | None,
        enabled: bool | None = None,
    ) -> bool:
        """Set a full schedule on the device.

        Only a CY unit takes None, for a field that stays as it is.
        """
        if await self.is_ak_cy():
            durations_given = work_seconds is not None or pause_seconds is not None
            return await self._cy_edit(
                weekday_mask=ak_day_mask(weekday_mask),
                start=None if start_hour is None else (start_hour, start_minute),
                end=None if end_hour is None else (end_hour, end_minute),
                work_seconds=work_seconds,
                pause_seconds=pause_seconds,
                custom_mode=True if durations_given else None,
                enabled=enabled,
            )
        if self.schedule_slot_count > 1:
            # The schedule in use: record and, if asked, its enable flag.
            changes: dict = {
                "weekdays": weekday_mask,
                "start_minute": start_hour * 60 + start_minute,
                "stop_minute": end_hour * 60 + end_minute,
                "run_seconds": work_seconds,
                "pause_seconds": pause_seconds,
            }
            if enabled is not None:
                changes["enabled"] = enabled
            return await self._set_aromely_active_slot(**changes)
        kept = {
            field: getattr(self._state, field) for field in (
                "start_hour", "start_minute", "end_hour", "end_minute",
                "work_seconds", "pause_seconds", "schedule_enabled",
            )
        }
        # Aroma-Link state is today's slot, unchanged by a mask without today.
        restore = (
            isinstance(self._protocol, AromaLinkBleProtocol)
            and not weekday_mask & (1 << datetime.now().weekday())
        )
        self._state.work_seconds = work_seconds
        self._state.pause_seconds = pause_seconds
        self._state.start_hour = start_hour
        self._state.start_minute = start_minute
        self._state.end_hour = end_hour
        self._state.end_minute = end_minute
        if (
            enabled is not None
            and self._ble_address
            and isinstance(self._protocol, AromaLinkBleProtocol)
        ):
            self._state.schedule_enabled = enabled

        # An explicit work/pause schedule means Custom mode.
        result = await self._write_schedule_to_device(
            weekday_mask=weekday_mask, enabled=enabled, custom_mode=True,
        )
        if restore or not result:
            for field, value in kept.items():
                setattr(self._state, field, value)
            self._notify_state_changed()
        return result

    async def _write_schedule_to_device(
        self,
        weekday_mask: int | None = None,
        enabled: bool | None = None,
        custom_mode: bool | None = None,
    ) -> bool:
        """Write the current schedule state to the device.

        `weekday_mask=None` (the default for callers like `set_intensity`
        or `set_schedule_enabled` that aren't changing the day pattern)
        preserves whatever mask was last read back from the device, so a
        one-axis tweak doesn't silently flatten an M-F schedule into
        every-day.

        `custom_mode=None` preserves the device's current V3 schedule mode
        (Custom vs Level); callers that change Work/Pause pass True, and
        `set_intensity` passes False. Ignored on non-AK / V2 devices.
        """
        requested_mask = weekday_mask
        if weekday_mask is None:
            weekday_mask = self._state.weekday_mask if self._state.weekday_mask is not None else 0x7F
        # Every family writes the slot to all days in the mask, so a
        # one-axis edit never inherits today's enabled bit — on a week
        # with the weekend off, an edit made on Saturday would otherwise
        # switch the whole week off.
        enabled_requested = enabled
        if enabled is None:
            enabled = True
        work = self._state.work_seconds or DEFAULT_WORK_DURATION
        pause = self._state.pause_seconds or DEFAULT_PAUSE_DURATION
        s_h = self._state.start_hour
        s_m = self._state.start_minute
        e_h = self._state.end_hour
        e_m = self._state.end_minute

        # Try BLE
        if self._ble_address:
            cmd = None
            if self._device_type == DeviceType.TUYA_BLE:
                setup = ScheduleSetup(
                    index=0, weekday_mask=weekday_mask, enabled=enabled,
                    start_hour=s_h, start_minute=s_m, end_hour=e_h, end_minute=e_m,
                    work_seconds=work, pause_seconds=pause,
                )
                cmd = self._protocol.build_schedule([setup])
            elif isinstance(self._protocol, AromaLinkBleProtocol):
                # Keep the concentration level the slot was read with
                # (app: consistenceLevel << 4 | enabled); the app never
                # writes level 0. Multi-pump units keep the fixed value.
                level = self._state.slot_level
                if (
                    level is None
                    or not 1 <= level <= 0x0F
                    or self._state.device_code in AL_MANY_PUMP_DEVICE_CODES
                ):
                    level = 1
                slot = ScheduleSlot(
                    start_hour=s_h, start_minute=s_m, end_hour=e_h, end_minute=e_m,
                    enabled=enabled, work_seconds=work, pause_seconds=pause,
                    concentration=level,
                )
                cmd = self._protocol.build_schedule(weekday_mask, [slot])
            elif isinstance(self._protocol, ScentMarketingGwProtocol):
                slot = ScheduleSlot(
                    start_hour=s_h, start_minute=s_m, end_hour=e_h, end_minute=e_m,
                    enabled=enabled, work_seconds=work, pause_seconds=pause,
                )
                # Work/Pause edits switch the task to the custom grade; any
                # other edit keeps the grade the device reported (#50).
                cmd = self._protocol.build_schedule(
                    [slot], weekday_mask=weekday_mask, custom_mode=custom_mode,
                )
            elif isinstance(self._protocol, ScentMarketingAkProtocol):
                # The frame differs between V2, V2 with custom durations
                # and V3, which only the login and the slot read tell.
                if not self._protocol.login_completed:
                    await self._ble_connect()
                index = 1
                if self._protocol.login_completed and not self._protocol.is_v3:
                    # V2: write the slot that is shown, and keep it off if
                    # the unit is off; there the enabled bit is the power.
                    index = self._state.schedule_slot or 1
                    if enabled_requested is None and self._state.power is False:
                        enabled = False
                slot = ScheduleSlot(
                    start_hour=s_h, start_minute=s_m, end_hour=e_h, end_minute=e_m,
                    enabled=enabled, work_seconds=work, pause_seconds=pause,
                )
                # Pull intensity from state. Default to mid-range for the
                # detected protocol version (V2 caps at 10, V3 at 20).
                if self._state.intensity is not None:
                    level = self._state.intensity
                elif self._protocol.is_v3:
                    level = 10
                else:
                    level = 6
                # Resolve the V3 schedule mode: preserve the device's
                # current mode when the caller didn't specify one.
                if custom_mode is None:
                    resolved_mode = (
                        self._state.schedule_custom_mode
                        if self._state.schedule_custom_mode is not None
                        else True
                    )
                else:
                    resolved_mode = custom_mode
                cmd = self._protocol.build_schedule(
                    slot, weekday_mask=weekday_mask, intensity=level,
                    custom_mode=resolved_mode, index=index,
                )
                self._state.schedule_custom_mode = resolved_mode
            elif isinstance(self._protocol, AromelyAroMaxProtocol):
                slot = ScheduleSlot(
                    start_hour=s_h, start_minute=s_m, end_hour=e_h, end_minute=e_m,
                    enabled=enabled, work_seconds=work, pause_seconds=pause,
                )
                cmd = self._protocol.build_schedule(slot, weekday_mask=weekday_mask)
            elif isinstance(self._protocol, AftAromaProtocol):
                # The slot HA manages is only fixed (and saved in the config
                # entry) from a complete read of all four slots. If that
                # hasn't happened, the connect reads them; without it the
                # edit is refused rather than aimed at slot 1 blind.
                if self._protocol.managed_slot is None:
                    if await self._ble_connect():
                        await self._ble_send(self._protocol.build_schedule_query())
                        await asyncio.sleep(0.6)
                    if self._protocol.managed_slot is None:
                        raise HomeAssistantError(
                            f"{self._ble_name}: the schedule slots haven't been read "
                            "yet, so the edit wasn't written. Try again once the "
                            "unit is in range" + self._last_seen_hint()
                        )
                slot = ScheduleSlot(
                    start_hour=s_h, start_minute=s_m, end_hour=e_h, end_minute=e_m,
                    enabled=enabled, work_seconds=work, pause_seconds=pause,
                )
                cmd = self._protocol.build_schedule(slot, weekday_mask=weekday_mask)

            elif isinstance(self._protocol, AiDiffuserProtocol):
                # The set_schedule service: every field of the slot is given
                # except gear/pump (and the days, when not passed), so take
                # those from a fresh read rather than the session's first.
                if not await self._ble_connect() or not await self._read_ai_diffuser_schedule():
                    raise HomeAssistantError(
                        f"{self._ble_name}: couldn't read the current schedule back, "
                        "so the edit wasn't written. Try again."
                    )
                self.require_schedule_read()
                slot = ScheduleSlot(
                    start_hour=s_h, start_minute=s_m, end_hour=e_h, end_minute=e_m,
                    enabled=enabled, work_seconds=work, pause_seconds=pause,
                )
                slot_frame, week_frame = self._protocol.build_schedule(
                    slot, weekday_mask=requested_mask,
                )
                # The app sends the day mask a second after the slot.
                if await self._ble_execute(slot_frame) and await self._ble_execute(week_frame):
                    # Read the table back so HA shows what the device stored.
                    await self._ble_execute(self._protocol.build_table_query())
                    self._notify_state_changed()
                    return True
                return False

            if cmd and await self._ble_execute(cmd):
                self._notify_state_changed()
                return True

        # Cloud fallback
        if self.supports_cloud and self._cloud:
            day_indices = [i + 1 for i in range(7) if weekday_mask & (1 << i)]
            success = await self._cloud.set_schedule(
                self._cloud_device_id,
                work_seconds=work, pause_seconds=pause,
                weekdays=day_indices,
                start_time=f"{s_h:02d}:{s_m:02d}",
                end_time=f"{e_h:02d}:{e_m:02d}",
            )
            if success:
                self._notify_state_changed()
            return success

        return False

    async def set_timer_slot(self, slot: int, **changes) -> bool:
        """Change fields of one Scent Tech timer record on the device.

        Reads the table fresh, changes only the given fields of that one
        record and writes the whole record back, so the serial, timer id
        and anything the official app set stay intact. Reads the table
        again afterwards so HA shows what the device actually stored.
        Success requires the full target record to match that read-back;
        an acknowledgement alone does not confirm the stored values.
        """
        if isinstance(self._protocol, AiDiffuserProtocol) and self._ble_address:
            return await self._set_ai_diffuser_slot(slot, **changes)
        if self.schedule_slot_count > 1 and self._ble_address:
            return await self._set_aromely_slot(slot, **changes)
        if not isinstance(self._protocol, ScentTechProtocol) or not self._ble_address:
            return False
        async with self._timer_write_lock:
            if not await self._ble_connect():
                return False
            try:
                timers = await self._read_scent_tech_timers()
                if timers is None or slot not in timers:
                    _LOGGER.warning(
                        "Scent Tech %s: timer %s not available for writing",
                        self._ble_name, slot,
                    )
                    return False
                updated = timers[slot].with_changes(**changes)
                if not (0 <= updated.start_minute <= 1439 and 0 <= updated.stop_minute <= 1439):
                    _LOGGER.warning("Scent Tech %s: times must be within one day", self._ble_name)
                    return False
                if not (0 <= updated.run_seconds <= 0xFFFF and 0 <= updated.pause_seconds <= 0xFFFF):
                    _LOGGER.warning("Scent Tech %s: duration out of range", self._ble_name)
                    return False
                self._timer_write_acked.clear()
                await self._ble_send(self._protocol.build_write_timer(updated))
                try:
                    await asyncio.wait_for(
                        self._timer_write_acked.wait(), SCENT_TECH_REPLY_TIMEOUT
                    )
                except asyncio.TimeoutError:
                    _LOGGER.debug("Scent Tech %s: no 0x94 for timer %s", self._ble_name, slot)
                await asyncio.sleep(0.25)
                confirmed = await self._read_scent_tech_timers()
                if confirmed is None or confirmed.get(slot) != updated:
                    _LOGGER.warning(
                        "Scent Tech %s: timer %s write not confirmed by read-back",
                        self._ble_name, slot,
                    )
                    return False
                return True
            except (BleakError, asyncio.TimeoutError, OSError) as err:
                _LOGGER.warning("Scent Tech timer write failed on %s: %s", self._ble_name, err)
                self._ble_last_failure_ts = asyncio.get_event_loop().time()
                async with self._ble_lock:
                    await self._teardown_ble_client(reason="write-failure")
                return False

    # ---- AI-Diffuser oil level -------------------------------------------

    _AI_OIL_JUMP_ML = 0.5
    _AI_OIL_EMPTY_ML = 1.0
    # Well above any real diffuser; 3960 mL/h is 3.96 typed without the
    # decimal point in the app's Oil Set, which empties the count in hours.
    _AI_OIL_RATE_MAX_MLH = 50.0

    def _ai_oil_rate_check(self, rate: float) -> None:
        """Flag a consumption rate the unit can't really have, once per value."""
        notification_id = f"{DOMAIN}_oil_rate_{self.unique_id}"
        if rate <= self._AI_OIL_RATE_MAX_MLH:
            if self._ai_oil_rate_warned is not None and self._hass is not None:
                try:
                    from homeassistant.components import persistent_notification
                    persistent_notification.async_dismiss(self._hass, notification_id)
                except Exception as err:
                    _LOGGER.debug("Oil rate notification dismiss failed: %s", err)
            self._ai_oil_rate_warned = None
            return
        if self._ai_oil_rate_warned == rate:
            return
        self._ai_oil_rate_warned = rate
        msg = (
            f"{self._ble_name} reports an oil consumption of {rate:g} mL/h, so it "
            f"counts the oil down far too fast. It was probably entered without "
            f"the decimal point in the app's Oil Set; set the real rate with the "
            f"Oil Consumption number (e.g. 3.96)."
        )
        _LOGGER.warning(msg)
        if self._hass is not None:
            try:
                from homeassistant.components import persistent_notification
                persistent_notification.async_create(
                    self._hass, msg, title="Scent Assistant",
                    notification_id=notification_id,
                )
            except Exception as err:  # notification is best-effort
                _LOGGER.debug("Oil rate notification failed: %s", err)

    def _ai_oil_guard(self, updates: dict) -> None:
        """Follow the oil level across the unit's resets, without writing.

        The unit counts the oil down only in RAM and goes back to the last
        value set with 00 19 (its "saved" level) after a power cycle and
        on the schedule/hardware reads, ours on connect or Refresh and the
        app's (verified: a Refresh took it from 94 back to 95 mL). Writing
        the level back would fix the unit's count, but every 00 19 write
        makes the unit beep, so HA keeps its own level instead: it follows
        the unit's count-downs and ignores a rise that lands on the saved
        level. Any other rise, or one from an empty bottle, is a refill
        made in the app. A refill in the app back to the saved level can't
        be told from a reset; refills go through the Oil Level number.
        """
        value = updates["oil_current_ml"]
        tracked, saved = self._ai_oil_tracked, self._ai_oil_saved
        last = self._ai_oil_unit_last
        pending = self._ai_oil_pending
        if pending is not None and self._ai_oil_expected is None:
            if abs(value - pending) <= self._AI_OIL_JUMP_ML:
                # Already there (also entered in the app): nothing to write.
                self._ai_oil_pending = None
                self._ai_oil_saved = value
                self._ai_oil_follow(value, value)
                return
            _LOGGER.info(
                "AI-Diffuser %s: writing the oil level entered while it was out "
                "of reach (%.1f mL, unit reports %.1f mL)",
                self._ble_name, pending, value,
            )
            self._ai_oil_show(updates, pending)
            if self._hass is not None:
                self._hass.async_create_task(self._ai_write_oil(pending))
            return
        if self._ai_oil_expected is not None:
            if abs(value - self._ai_oil_expected) <= self._AI_OIL_JUMP_ML:
                self._ai_oil_expected = None
                self._ai_oil_follow(value, value)
                return
            if time.monotonic() < self._ai_oil_expected_until:
                self._ai_oil_show(updates, tracked if tracked is not None else value)
                return   # our write in flight: ignore the stale report
            self._ai_oil_expected = None   # write never echoed: track again
        if tracked is None:
            self._ai_oil_follow(value, value)
            return
        ref = last if last is not None else tracked
        if value <= ref + self._AI_OIL_JUMP_ML:
            # Counting down (or noise): follow the drop. Without a previous
            # unit reading (first report since HA started) the unit's own
            # count is the newer one when it's lower.
            if last is None:
                level = min(tracked, value)
            else:
                level = max(0.0, tracked - max(0.0, last - value))
            self._ai_oil_follow(round(level, 1), value)
            self._ai_oil_show(updates, self._ai_oil_tracked)
            return
        reset = (
            tracked > self._AI_OIL_EMPTY_ML
            and (saved is None or abs(value - saved) <= self._AI_OIL_JUMP_ML)
        )
        if reset:
            _LOGGER.info(
                "AI-Diffuser %s: unit went back to its saved %.1f mL of oil "
                "(power cycle or a schedule read); keeping %.1f mL",
                self._ble_name, value, tracked,
            )
            # Whether this was a reset or a refill, the unit is now at its
            # saved level. Remember it: without that every later rise would
            # look like a reset too, and an app refill would never be seen.
            self._ai_oil_saved = value
            self._ai_oil_follow(tracked, value)
            self._ai_oil_show(updates, tracked)
            return
        # A refill entered in the app, which also became the saved level.
        self._ai_oil_saved = value
        self._ai_oil_follow(value, value)

    def _ai_oil_follow(self, level: float, unit_value: float) -> None:
        """Set HA's level and remember the unit's own count it goes with."""
        self._ai_oil_tracked = level
        self._ai_oil_unit_last = unit_value
        self._ai_oil_persist()

    def _ai_oil_show(self, updates: dict, level: float) -> None:
        """Report `level` instead of what the unit sent."""
        updates["oil_current_ml"] = level
        max_ml = updates.get("oil_max_ml") or self._state.oil_max_ml
        if max_ml:
            updates["oil_remaining"] = round(100 * level / max_ml)

    @property
    def ble_connect_diagnostics(self) -> dict:
        """Connect-failure state and the AI-Diffuser oil tracking, for diagnostics."""
        data = {
            "unreachable": self._ble_unreachable,
            "last_error": self._ble_last_error,
        }
        if self._ai_oil_store is not None:
            data["ai_oil"] = self._ai_oil_data()
        return data

    def _ai_oil_data(self) -> dict:
        return {
            "tracked": self._ai_oil_tracked,
            "saved": self._ai_oil_saved,
            "pending": self._ai_oil_pending,
            "unit_last": self._ai_oil_unit_last,
        }

    def _ai_oil_persist(self) -> None:
        if self._ai_oil_store is not None:
            self._ai_oil_store.async_delay_save(self._ai_oil_data, 60)

    async def async_load_ai_oil(self) -> None:
        """Load the tracked/saved oil levels kept across HA restarts."""
        if not isinstance(self._protocol, AiDiffuserProtocol) or self._hass is None:
            return
        from homeassistant.helpers.storage import Store
        self._ai_oil_store = Store(
            self._hass, 1, f"{DOMAIN}.ai_diffuser_oil.{self._entry_id or self.unique_id}",
        )
        data = await self._ai_oil_store.async_load() or {}
        self._ai_oil_tracked = data.get("tracked")
        self._ai_oil_saved = data.get("saved")
        self._ai_oil_pending = data.get("pending")
        self._ai_oil_unit_last = data.get("unit_last")

    async def _ai_write_oil(self, level: float, rate_mlh: float | None = None) -> bool:
        """Write the oil level with 00 19 and remember it as the saved level."""
        try:
            frame = self._protocol.build_oil_set(level, rate_mlh)
        except ValueError:
            _LOGGER.debug("AI-Diffuser %s: oil settings not read yet", self._ble_name)
            return False
        self._ai_oil_expected = level
        self._ai_oil_expected_until = time.monotonic() + 30
        if not await self._ble_execute(frame):
            self._ai_oil_expected = None
            return False
        self._ai_oil_saved = level
        self._ai_oil_tracked = level
        self._ai_oil_unit_last = level
        self._ai_oil_pending = None
        self._ai_oil_persist()
        await self._ble_execute(self._protocol.build_oil_query())
        return True

    async def async_set_oil_level(self, level: float) -> None:
        """Refill: set the oil now in the bottle (Oil Level number)."""
        if await self.is_ak_cy():
            await self._cy_set_oil(level)
            return
        if not isinstance(self._protocol, AiDiffuserProtocol):
            raise HomeAssistantError("Setting the oil level isn't supported on this device")
        written = self._protocol.oil_capacity is not None and await self._ai_write_oil(level)
        if written:
            self._ai_oil_pending = None
        else:
            # Out of reach (or the oil settings, which the write carries,
            # not read yet): keep the level and write it on the next oil
            # report, so the refill isn't lost.
            self._ai_oil_pending = level
            self._ai_oil_tracked = level
            self._ai_oil_persist()
        self._state.oil_current_ml = level
        if self._state.oil_max_ml:
            self._state.oil_remaining = round(100 * level / self._state.oil_max_ml)
        self._notify_state_changed()
        if not written:
            reason = self._ble_last_error or "no reply"
            raise HomeAssistantError(
                f"Could not reach {self._ble_name} over Bluetooth ({reason}). "
                f"{level:g} mL is kept and will be written on the next connection."
            )

    async def async_set_oil_rate(self, rate_mlh: float) -> None:
        """Set the consumption rate the unit counts the oil down with.

        00 19 carries the level too: the level HA follows goes with it, so
        changing the rate doesn't move the level.
        """
        if not isinstance(self._protocol, AiDiffuserProtocol):
            raise HomeAssistantError("Setting the oil consumption isn't supported on this device")
        level = self._ai_oil_tracked
        if level is None:
            level = self._state.oil_current_ml
        if level is None or self._protocol.oil_capacity is None:
            raise HomeAssistantError(
                f"{self._ble_name}: the oil settings haven't been read yet, press Refresh"
            )
        if not await self._ai_write_oil(level, rate_mlh):
            reason = self._ble_last_error or "no reply"
            raise HomeAssistantError(
                f"Could not set the oil consumption on {self._ble_name} ({reason})"
            )

    async def _set_aromely_active_slot(self, **changes) -> bool:
        """Edit the schedule the single Start/End/Work/Pause entities follow."""
        proto = self._protocol
        slot = proto.slot if isinstance(proto, AromelyAroMaxProtocol) else 1
        return await self._set_aromely_slot(slot, **changes)

    async def _set_aromely_slot(self, slot: int, **changes) -> bool:
        """Edit one of the five schedules of a multi-schedule unit.

        The firmware keeps each schedule as one record (day mask, window,
        work/pause) plus its own enable flag in another register, so an edit
        writes the record and, when the flag changes, the flag too. Success
        requires the read-back to match what was written.
        """
        proto = self._protocol
        if not isinstance(proto, AromelyAroMaxProtocol) or not proto.multi_slot:
            return False
        if changes.get("weekdays") is not None:
            # The unit's mask is bits 0..6; the shared entity sets bit 7 as
            # the apps' "at least one day" marker.
            changes["weekdays"] = changes["weekdays"] & 0x7F
        async with self._timer_write_lock:
            if not await self._ble_connect():
                return False
            try:
                timer = (self._state.timer_slots or {}).get(slot)
                if timer is None:
                    if not await self._ble_execute(proto.build_query()):
                        return False
                    await asyncio.sleep(0.4)
                    timer = (self._state.timer_slots or {}).get(slot)
                if timer is None:
                    _LOGGER.warning(
                        "%s: schedule %s not available for writing", self._ble_name, slot,
                    )
                    return False
                updated = timer.with_changes(**changes)
                if not (0 <= updated.start_minute <= 1439 and 0 <= updated.stop_minute <= 1439):
                    _LOGGER.warning("%s: times must be within one day", self._ble_name)
                    return False
                if not await self._ble_execute(proto.build_slot_frame(slot, updated)):
                    return False
                if updated.enabled != timer.enabled and not await self._ble_execute(
                    proto.build_slot_enable(slot, updated.enabled)
                ):
                    return False
                await asyncio.sleep(0.4)
                if not await self._ble_execute(proto.build_query()):
                    return False
                await asyncio.sleep(0.4)
                confirmed = (self._state.timer_slots or {}).get(slot)
                if confirmed != updated:
                    _LOGGER.warning(
                        "%s: schedule %s write not confirmed by read-back",
                        self._ble_name, slot,
                    )
                    return False
                return True
            except (BleakError, asyncio.TimeoutError, OSError) as err:
                _LOGGER.warning("%s: schedule write failed: %s", self._ble_name, err)
                self._ble_last_failure_ts = asyncio.get_event_loop().time()
                async with self._ble_lock:
                    await self._teardown_ble_client(reason="write-failure")
                return False

    def _spray_slot(self) -> int | None:
        """A schedule without a program that a manual spray can pulse.

        One that is off is preferred, since that is the case that was tried
        on hardware; an enabled slot that holds no program is the fallback,
        and its flag is put back afterwards.
        """
        proto = self._protocol
        if not isinstance(proto, AromelyAroMaxProtocol):
            return None
        slots = self._state.timer_slots or {}
        free = [slot for slot, timer in sorted(slots.items()) if not proto.programmed(timer)]
        off = [slot for slot in free if not slots[slot].enabled]
        return (off or free or [None])[0]

    async def spray_now(self) -> bool:
        """Run one spray cycle now on a multi-schedule unit.

        The firmware has no one-shot command, but it sprays when the enable
        flag of a schedule is rewritten. This flips the flag of a schedule
        that holds no program and puts it back, then reads the block to check
        the flag ended where it started. If either write or the check fails,
        the flag is written back once more and the failure is reported.
        """
        proto = self._protocol
        if not isinstance(proto, AromelyAroMaxProtocol) or not proto.multi_slot:
            return False
        async with self._timer_write_lock:
            if not await self._ble_connect():
                return False
            try:
                slot = self._spray_slot()
                if slot is None:
                    if not await self._ble_execute(proto.build_query()):
                        return False
                    await asyncio.sleep(0.4)
                    slot = self._spray_slot()
                if slot is None:
                    raise HomeAssistantError(
                        f"{self._ble_name}: every schedule holds a program, so there "
                        "is none to pulse for a manual spray. Clear one first."
                    )
                original = (self._state.timer_slots or {})[slot].enabled
                flipped = await self._ble_execute(proto.build_slot_enable(slot, not original))
                await asyncio.sleep(0.4)
                restored = await self._ble_execute(proto.build_slot_enable(slot, original))
                if flipped and restored:
                    await asyncio.sleep(0.4)
                    await self._ble_execute(proto.build_query())
                    await asyncio.sleep(0.4)
                    now = (self._state.timer_slots or {}).get(slot)
                    if now is not None and now.enabled == original:
                        return True
                    restored = await self._ble_execute(proto.build_slot_enable(slot, original))
                elif not restored:
                    restored = await self._ble_execute(proto.build_slot_enable(slot, original))
                _LOGGER.warning(
                    "%s: manual spray did not complete cleanly; schedule %s %s",
                    self._ble_name, slot,
                    "was put back" if restored else "may have been left toggled",
                )
                return False
            except (BleakError, asyncio.TimeoutError, OSError) as err:
                _LOGGER.warning("%s: manual spray failed: %s", self._ble_name, err)
                self._ble_last_failure_ts = asyncio.get_event_loop().time()
                async with self._ble_lock:
                    await self._teardown_ble_client(reason="spray-failure")
                return False

    async def _set_ai_diffuser_active_slot(self, **changes) -> bool:
        """Edit the slot the unit is in (the single Start/End/Work/Pause entities).

        Same read-modify-write as Schedule N, so only the edited field
        changes. The slot is resolved after the read-back, which also
        refreshes which slot is active.
        """
        return await self._set_ai_diffuser_slot(None, **changes)

    async def _read_ai_diffuser_schedule(self) -> bool:
        """Re-read the day masks and the active table, and wait for both.

        The full read-back runs once per session, so the slots in state
        may predate edits made in the app since; a slot write carries the
        whole record and must start from what the device holds now.
        Connection must be open.
        """
        proto = self._protocol
        self._timers_received.clear()
        for frame in proto.begin_schedule_read():
            await self._ble_send(frame)
            await asyncio.sleep(0.4)
        loop = asyncio.get_event_loop()
        deadline = loop.time() + SCENT_TECH_REPLY_TIMEOUT
        while not proto.schedule_fresh:
            remaining = deadline - loop.time()
            if remaining <= 0:
                _LOGGER.debug("AI-Diffuser %s: schedule read-back timed out", self._ble_name)
                return False
            self._timers_received.clear()
            try:
                await asyncio.wait_for(self._timers_received.wait(), remaining)
            except asyncio.TimeoutError:
                pass
        return True

    async def _set_ai_diffuser_slot(self, slot: int | None, **changes) -> bool:
        """Change fields of one AI-Diffuser schedule slot.

        Read-modify-write like Scent Tech: re-reads the day masks and the
        active table first, so edits made in the app since HA started are
        kept, then writes the slot and its day mask the way the app does
        and reads both back.
        """
        async with self._timer_write_lock:
            if not await self._ble_connect():
                raise HomeAssistantError(
                    f"Could not reach {self._ble_name} over Bluetooth" + self._last_seen_hint()
                )
            if not await self._read_ai_diffuser_schedule():
                raise HomeAssistantError(
                    f"{self._ble_name}: couldn't read the current schedule back, "
                    "so the edit wasn't written. Try again."
                )
            self.require_schedule_read()
            if slot is None:
                slot = self._protocol.active_slot
            timers = self._state.timer_slots or {}
            if slot not in timers:
                raise HomeAssistantError(f"{self._ble_name}: schedule {slot} wasn't reported")
            updated = timers[slot].with_changes(**changes)
            if not (0 <= updated.start_minute <= 1439 and 0 <= updated.stop_minute <= 1439):
                _LOGGER.warning("AI-Diffuser %s: times must be within one day", self._ble_name)
                return False
            for frame in self._protocol.build_timer_frames(slot, updated):
                if not await self._ble_execute(frame):
                    return False
            # Show the write right away; the read-back below replaces it.
            slots = dict(timers)
            slots[slot] = updated
            self._state.timer_slots = slots
            self._notify_state_changed()
            for frame in (
                self._protocol.build_week_query(),
                self._protocol.build_table_query(),
            ):
                await self._ble_execute(frame)
        return True

    async def _read_scent_tech_timers(self) -> dict | None:
        """Ask for the timer table and wait for it. Connection must be open."""
        self._timers_received.clear()
        await self._ble_send(self._protocol.build_query())
        try:
            await asyncio.wait_for(self._timers_received.wait(), SCENT_TECH_REPLY_TIMEOUT)
        except asyncio.TimeoutError:
            _LOGGER.debug("Scent Tech %s: no timer table received", self._ble_name)
            return None
        return self._state.timer_slots

    async def async_periodic_refresh(self) -> None:
        """Timer-driven refresh for BLE devices (see BLE_REFRESH_INTERVAL_SECONDS).

        Skipped while a momentary run is active: the run ends with a
        power-off write, and a refresh landing in the middle of it would
        connect for nothing and could reorder the writes.
        """
        if not self.supports_periodic_refresh:
            return
        if self._momentary_task is not None and not self._momentary_task.done():
            return
        # Nothing changes on a CY unit outside its windows, and a login may
        # make it beep: leave it alone at night. Its ticks come more often
        # than its reads, so one that is due waits for the window to open.
        if self._ak_cy and (
            (self._ble_full_refresh_ts is not None and not self.refresh_overdue)
            or not self._protocol.cy_in_window(datetime.now())
        ):
            return
        # A unit that is switched off or out of range is not an error
        # worth a warning every interval — skip until HA sees it again.
        # An already open link needs no advertisement to be reused.
        link_open = bool(self._ble_connected and self._ble_client and self._ble_client.is_connected)
        if self._hass is not None and not link_open and self._ha_ble_device() is None:
            _LOGGER.debug("Periodic BLE refresh skipped, %s not in range", self._ble_name)
            return
        # Waiting ticks would all send at once when a slow connect ends.
        started = asyncio.get_event_loop().time()
        busy_since = self._periodic_refresh_ts
        if busy_since is not None and started - busy_since < BLE_REFRESH_BUSY_MAX_SECONDS:
            return
        short_interval = self.refresh_interval < BLE_REFRESH_INTERVAL_SECONDS
        since_failure = started - self._ble_last_failure_ts
        if short_interval and since_failure < BLE_REFRESH_FAILURE_BACKOFF_SECONDS:
            return
        self._periodic_refresh_ts = started
        try:
            await self.refresh_state(timed=True)
        except Exception as err:
            _LOGGER.debug("Periodic BLE refresh failed on %s: %s", self._ble_name, err)
        finally:
            # Keep a newer refresh's start time if this one went stale.
            if self._periodic_refresh_ts == started:
                self._periodic_refresh_ts = None

    @property
    def refresh_tick(self) -> int:
        """Seconds between two checks whether a timed refresh is due."""
        if self._ak_cy:
            return min(self.refresh_interval, AK_CY_REFRESH_TICK_SECONDS)
        return self.refresh_interval

    @property
    def refresh_overdue(self) -> bool:
        """True if the last full read is a refresh interval old."""
        last = self._ble_full_refresh_ts
        # Half a tick of slack, or timer jitter would cost a whole tick.
        due = self.refresh_interval - self.refresh_tick / 2
        return last is not None and asyncio.get_event_loop().time() - last >= due

    @property
    def needs_initial_refresh(self) -> bool:
        """True for a BLE device whose state hasn't been read since setup."""
        return bool(self._ble_address) and not self._ble_state_read

    @property
    def silent_state_reads(self) -> int:
        """Reads that connected but got no state back (diagnostics)."""
        return self._silent_state_reads

    def claim_initial_refresh_retry(self) -> bool:
        """Decide whether an advertisement or the timer should retry the initial read.

        Synchronous so the bluetooth callback can call it per
        advertisement without piling up tasks: it stamps the attempt
        before returning True, and refuses while a connection is in use.
        It also refuses whenever the connect would be skipped anyway
        (failure cooldown, device not routable), so such a call doesn't
        use up the retry window (Mins95, #8).
        """
        if (
            not self.needs_initial_refresh
            or self._silent_state_reads >= BLE_INITIAL_SILENT_READS_MAX
            or self._ble_lock.locked()
        ):
            return False
        now = asyncio.get_event_loop().time()
        if 0 < now - self._ble_last_failure_ts < BLE_FAILURE_COOLDOWN_SECONDS:
            return False
        if self._hass is not None and not bluetooth.async_scanner_devices_by_address(
            self._hass, self._ble_address, connectable=True
        ):
            return False
        if (
            self._initial_retry_ts is not None
            and now - self._initial_retry_ts < BLE_INITIAL_REFRESH_RETRY_SECONDS
        ):
            return False
        self._initial_retry_ts = now
        return True

    async def async_retry_initial_refresh(self) -> None:
        """Retry the setup-time state read; failures wait for the next one."""
        try:
            await self.refresh_state()
        except Exception as err:
            _LOGGER.debug("Initial BLE state retry failed on %s: %s", self._ble_name, err)

    async def refresh_state(self, *, timed: bool = False) -> None:
        """Refresh device state."""
        if self._ble_address:
            started = asyncio.get_event_loop().time()
            last_full = self._ble_full_refresh_ts
            # Below the default interval, timed refreshes send only 52 0A
            # between full reads, which run no less often than at the default.
            full = (
                not timed
                or self.refresh_interval >= BLE_REFRESH_INTERVAL_SECONDS
                or last_full is None
                or self._ble_last_failure_ts > last_full
                or started - last_full > BLE_REFRESH_INTERVAL_SECONDS - self.refresh_interval
                or (self._ble_full_refresh_unanswered and self._ble_state_read)
            )
            if await self._ble_connect():
                try:
                    clock_before = self._state.device_clock
                    query = self._protocol.build_query()
                    if query:
                        await self._ble_send(query)
                        if not full:
                            return
                        await asyncio.sleep(1.0)
                    light_query = getattr(self._protocol, "build_light_query", None)
                    if light_query is not None:
                        await self._ble_send(light_query())
                        await asyncio.sleep(0.5)
                    # Replies on a link without notifications are lost.
                    if self._ble_notify_subscribed:
                        self._ble_full_refresh_ts = started
                    info_query = getattr(self._protocol, "build_device_info_query", None)
                    if (
                        info_query is not None
                        and self._state.has_ota
                        and not self._device_info_query_sent
                    ):
                        if await self._ble_send(info_query()):
                            self._device_info_query_sent = True
                            await asyncio.sleep(0.3)
                    # Some protocols expose extra read-registers that the
                    # device only reports on demand (e.g. Aroma-Link's oil
                    # level). Query them too when the protocol offers one.
                    oil_query = getattr(self._protocol, "build_oil_query", None)
                    if oil_query is not None and self.supports_oil_percent:
                        await self._ble_send(oil_query())
                        await asyncio.sleep(0.3)
                    detect_query = getattr(self._protocol, "build_oil_detect_query", None)
                    if detect_query is not None and self.supports_oil_detect:
                        await self._ble_send(detect_query())
                        await asyncio.sleep(0.3)
                    radar_query = getattr(self._protocol, "build_radar_query", None)
                    if (
                        radar_query is not None
                        and self._state.has_radar
                        and (not self._radar_query_sent or self._state.radar_settings is None)
                    ):
                        if await self._ble_send(radar_query()):
                            self._radar_query_sent = True
                            await asyncio.sleep(0.3)
                    # Configured work/pause durations live in a separate
                    # per-weekday register on Aroma-Link (the status frame
                    # only carries the *remaining* times). We write every
                    # weekday identically, so today's is representative.
                    # Device weekday numbering: 0 = Sun, 1 = Mon … 6 = Sat.
                    # AFT Aroma reports its schedule slots on request only.
                    schedule_query = getattr(self._protocol, "build_schedule_query", None)
                    if schedule_query is not None:
                        await self._ble_send(schedule_query())
                        await asyncio.sleep(0.3)
                    freq_query = getattr(self._protocol, "build_work_frequency_query", None)
                    if freq_query is not None:
                        weekday = (datetime.now().weekday() + 1) % 7
                        await self._ble_send(freq_query(weekday))
                        await asyncio.sleep(0.3)
                    # 52 15 fallback: its 324-byte reply floods notifications.
                    week_query = getattr(self._protocol, "build_week_schedule_query", None)
                    # Retried on later refreshes until a reply lands (a
                    # lost reply mustn't lock the durations for good).
                    if (
                        week_query is not None
                        and not self._schedule_durations_read
                        and not self._durations_unreported
                    ):
                        if self._week_query_attempts < AL_WEEK_QUERY_MAX_ATTEMPTS:
                            self._week_query_attempts += 1
                            if await self._ble_send(week_query()):
                                await asyncio.sleep(0.3)
                        else:
                            self._durations_unreported = True
                            _LOGGER.warning(
                                "%s doesn't report its work/pause durations; "
                                "schedule edits use the values set in Home Assistant",
                                self._ble_name,
                            )
                            self._notify_state_changed()
                    # Only a clock parsed in this refresh counts, compared by
                    # identity; an older one reads as drift.
                    clock = self._state.device_clock
                    if (
                        self._ble_time_acked
                        and clock is not None
                        and clock is not clock_before
                        and abs((datetime.now() - clock).total_seconds()) > AL_CLOCK_DRIFT_SECONDS
                    ):
                        _LOGGER.debug(
                            "Aroma-Link clock on %s reads %s, resyncing",
                            self._ble_name, clock,
                        )
                        await self._ble_send(self._protocol.build_time_sync())
                    if not self._ble_state_read:
                        self._silent_state_reads += 1
                        if self._silent_state_reads == BLE_INITIAL_SILENT_READS_MAX:
                            # Lets capability entities resolve (_once_reported).
                            self._notify_state_changed()
                    self._ble_full_refresh_unanswered = not self._ble_state_read
                except (BleakError, asyncio.TimeoutError, OSError) as err:
                    _LOGGER.debug("BLE refresh query failed on %s: %s", self._ble_name, err)
                    self._ble_last_failure_ts = asyncio.get_event_loop().time()
                    async with self._ble_lock:
                        await self._teardown_ble_client(reason="refresh-failure")
            return

        if self.supports_cloud and self._cloud:
            got_schedule_from_status = False
            status = await self._cloud.get_status(self._cloud_device_id)
            if status:
                if "power" in status and status["power"] is not None:
                    self._state.power = status["power"]
                if "phase" in status:
                    self._state.phase = status["phase"]
                # The cloud work-status payload carries the same live
                # countdown the BLE 52 0A frame does (plus oil/battery
                # on devices that report them) — feed it into the same
                # state fields so the sensors work in cloud mode too.
                if status.get("work_remain") is not None:
                    self._state.work_remaining = int(status["work_remain"])
                if status.get("pause_remain") is not None:
                    self._state.pause_remaining = int(status["pause_remain"])
                if status.get("oil_remaining") is not None:
                    self._state.oil_remaining = status["oil_remaining"]
                if status.get("battery") is not None:
                    self._state.battery = status["battery"]
                # The status payload usually carries the configured
                # window and durations too — cheaper and more direct
                # than the separate schedule endpoint (#24).
                for field in (
                    "start_hour", "start_minute", "end_hour", "end_minute",
                    "work_seconds", "pause_seconds",
                ):
                    if field in status:
                        setattr(self._state, field, status[field])
                # The fallback exists to supply the window, so only skip
                # it once we actually have one — a payload carrying just
                # the durations shouldn't suppress it.
                got_schedule_from_status = (
                    "start_hour" in status and "end_hour" in status
                )
                self._notify_state_changed()

            # Only fall back to the dedicated schedule endpoint when the
            # status payload didn't carry the window itself.
            if not got_schedule_from_status:
                await self._refresh_cloud_schedule()

    async def _refresh_cloud_schedule(self) -> None:
        """Read the schedule the device holds back from the cloud.

        `get_status` reports what the device is doing right now but not
        what it is scheduled to do, so without this the Start/End Time
        and duration entities have nothing to restore from and show
        their defaults after a restart — claiming 00:00–23:59 while the
        device happily runs 08:00–21:30.

        The schedule only changes when someone edits it, so this runs on
        the first refresh and then every `CLOUD_SCHEDULE_REFRESH_EVERY`
        polls rather than on every one.
        """
        if not (self.supports_cloud and self._cloud):
            return
        due = (
            self._cloud_schedule_poll_count % CLOUD_SCHEDULE_REFRESH_EVERY == 0
        )
        self._cloud_schedule_poll_count += 1
        if not due:
            return

        # 1=Mon … 7=Sun, matching set_schedule's numbering. We write the
        # same schedule to every weekday, so reading today's is enough.
        weekday = datetime.now().weekday() + 1
        schedule = await self._cloud.get_schedule(self._cloud_device_id, weekday)
        if not schedule:
            return

        for field in (
            "start_hour",
            "start_minute",
            "end_hour",
            "end_minute",
            "work_seconds",
            "pause_seconds",
            "schedule_enabled",
        ):
            if field in schedule:
                setattr(self._state, field, schedule[field])
        self._notify_state_changed()

    async def async_full_refresh(self) -> None:
        """Read the whole device state back (AI-Diffuser Refresh button)."""
        if await self.is_ak_cy():
            async with self._cy_edit_lock:
                if not await self._cy_relogin():
                    raise HomeAssistantError(
                        f"Could not reach {self._ble_name} over Bluetooth" + self._last_seen_hint()
                    )
            return
        if not isinstance(self._protocol, AiDiffuserProtocol):
            await self.refresh_state()
            return
        self._protocol.full_read_needed = True
        self._ai_read_sent = False
        if not await self._ble_connect():
            raise HomeAssistantError(
                f"Could not reach {self._ble_name} over Bluetooth" + self._last_seen_hint()
            )
        # A link that was still open skipped the connect-time read-back.
        if not self._ai_read_sent:
            for frame in self._protocol.build_read_queries():
                if not await self._ble_execute(frame):
                    raise HomeAssistantError(f"Lost the Bluetooth link to {self._ble_name}")
        _LOGGER.info("AI-Diffuser %s refreshed", self._ble_name)

    async def sync_time(self) -> bool:
        """Sync device clock to current local time (BLE only)."""
        if not self._ble_address:
            return False
        # AI-Diffuser never sets the clock on connect (it beeps); only here.
        if isinstance(self._protocol, AiDiffuserProtocol):
            return await self._ble_execute(self._protocol.build_time_sync())
        self._ble_has_synced_time = False
        if not await self._ble_connect():
            return False
        # Wait for a handshake in another task; it sends the time frame.
        async with self._ble_lock:
            pass
        if self._ble_has_synced_time:
            return True
        # The link was already open, so the connect sent no time frame.
        frame = self._protocol.build_time_sync()
        self._ble_has_synced_time = await self._ble_execute(frame)
        return self._ble_has_synced_time

    # ------------------------------------------------------------------
    # Startup / Shutdown
    # ------------------------------------------------------------------

    async def async_setup(self) -> None:
        """Initial setup - query state once."""
        await self.refresh_state()

    async def async_shutdown(self) -> None:
        """Clean up resources."""
        if self._ai_oil_store is not None:
            # The delayed save is only flushed when HA stops; a reload
            # within its minute would lose a refill waiting to be written.
            try:
                await self._ai_oil_store.async_save(self._ai_oil_data())
            except Exception as err:
                _LOGGER.warning("Could not save the oil level of %s: %s", self._ble_name, err)
        if self._cycle_timer is not None:
            self._cycle_timer.cancel()
            self._cycle_timer = None
        self._cycle_anchor = None
        if self._momentary_task and not self._momentary_task.done():
            self._momentary_task.cancel()
        if self._ble_disconnect_task and not self._ble_disconnect_task.done():
            self._ble_disconnect_task.cancel()
        if self._ble_client:
            try:
                if self._ble_client.is_connected:
                    await self._ble_client.disconnect()
            except Exception:
                pass
        if self._cloud and hasattr(self._cloud, "close"):
            await self._cloud.close()
