"""The Scent Diffuser integration."""
from __future__ import annotations

import logging
from datetime import timedelta

import voluptuous as vol

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later, async_track_time_interval
import homeassistant.helpers.config_validation as cv
import homeassistant.helpers.entity_registry as er

from .const import (
    DOMAIN,
    CONF_BLE_ADDRESS,
    CONF_BLE_NAME,
    CONF_DEVICE_TYPE,
    CONF_CLOUD_USERNAME,
    CONF_CLOUD_PASSWORD,
    CONF_CLOUD_DEVICE_ID,
    CONF_CONNECTION_MODE,
    CONF_AFT_PIN,
    CONF_AFT_SLOT,
    CONF_AK_CY,
    CONF_OIL_ESTIMATION_ENABLED,
    CONF_OIL_BOTTLE_CAPACITY_ML,
    CONF_OIL_FULL_DUTY_MLH,
    CONF_OIL_LOW_THRESHOLD_PERCENT,
    OIL_ESTIMATE_TYPES,
    CONF_MOMENTARY_SECONDS,
    CONF_REFRESH_INTERVAL,
    refresh_interval_range,
    BLE_REFRESH_INTERVAL_MIN_SECONDS,
    BLE_INITIAL_REFRESH_RETRY_SECONDS,
    CLOUD_POLL_INTERVAL_SECONDS,
    WEEKDAY_MON, WEEKDAY_TUE, WEEKDAY_WED, WEEKDAY_THU,
    WEEKDAY_FRI, WEEKDAY_SAT, WEEKDAY_SUN,
    DeviceType,
)
from .device import BLE_IDLE_DISCONNECT_SECONDS, ScentDiffuserDevice
from .estimated_oil import OIL_ESTIMATION_INTERVAL, OilEstimator
from .protocol_ble import ScheduleSlot, ScheduleSetup, detect_device_type
from .protocol_cloud import AromaLinkCloudClient

_LOGGER = logging.getLogger(__name__)

_OIL_OPTION_KEYS = (
    CONF_OIL_ESTIMATION_ENABLED,
    CONF_OIL_BOTTLE_CAPACITY_ML,
    CONF_OIL_FULL_DUTY_MLH,
    CONF_OIL_LOW_THRESHOLD_PERCENT,
)

PLATFORMS = ["switch", "sensor", "number", "time", "button", "light", "select", "binary_sensor"]

SERVICE_SET_SCHEDULE = "set_schedule"

DAY_NAME_TO_BIT = {
    "mon": WEEKDAY_MON,
    "tue": WEEKDAY_TUE,
    "wed": WEEKDAY_WED,
    "thu": WEEKDAY_THU,
    "fri": WEEKDAY_FRI,
    "sat": WEEKDAY_SAT,
    "sun": WEEKDAY_SUN,
}

SET_SCHEDULE_SCHEMA = vol.Schema({
    vol.Required("days"): vol.All(
        cv.ensure_list,
        [vol.In(["mon", "tue", "wed", "thu", "fri", "sat", "sun", "all"])],
    ),
    vol.Optional("start_time"): cv.time,
    vol.Optional("end_time"): cv.time,
    vol.Optional("work_seconds"): vol.All(
        vol.Coerce(int), vol.Range(min=1, max=600),
    ),
    vol.Optional("pause_seconds"): vol.All(
        vol.Coerce(int), vol.Range(min=5, max=3600),
    ),
    vol.Optional("enabled"): cv.boolean,
    vol.Optional("entity_id"): cv.string,
})

# Shortest spray for units that don't report their own limits.
SET_SCHEDULE_MIN_WORK_SECONDS = 5

# Omitted set_schedule fields on Tuya, Scent Marketing and Aromely.
SET_SCHEDULE_DEFAULTS = {
    "start_time": (0, 0),
    "end_time": (23, 59),
    "work_seconds": 10,
    "pause_seconds": 120,
    "enabled": True,
}

# A Scent Marketing AK unit with CY firmware keeps what the call leaves out.
SET_SCHEDULE_KEEP = {
    "start_time": (None, None),
    "end_time": (None, None),
    "work_seconds": None,
    "pause_seconds": None,
    "enabled": None,
}

SET_SCHEDULE_UNSUPPORTED = {DeviceType.SCENT_TECH, DeviceType.SCENTIMENT, DeviceType.AROMASOUND}


def _refresh_interval(entry: ConfigEntry) -> int:
    """Return the timed BLE refresh interval saved in the entry options."""
    default, _ = refresh_interval_range(entry.data)
    interval = entry.options.get(CONF_REFRESH_INTERVAL, default)
    return max(BLE_REFRESH_INTERVAL_MIN_SECONDS, int(interval))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Scent Diffuser from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    ble_address = entry.data.get(CONF_BLE_ADDRESS)
    ble_name = entry.data.get(CONF_BLE_NAME, "")
    device_type = DeviceType(entry.data.get(CONF_DEVICE_TYPE, "aroma_link"))

    # Entries created before AFT Aroma support were (mis)assigned the
    # Aroma-Link profile, whose FFF1/FFF2 characteristics these units don't
    # have (#48). If the live advertisement identifies an AFT Aroma unit,
    # correct the stored type once; the entry keeps its id, so entities and
    # their entity_ids are preserved.
    if ble_address and device_type == DeviceType.AROMA_LINK:
        info = bluetooth.async_last_service_info(hass, ble_address, connectable=False)
        if info is not None and detect_device_type(
            info.name or ble_name, info.advertisement
        ) == DeviceType.AFT_AROMA:
            _LOGGER.info(
                "%s advertises the AFT Aroma service — switching its profile "
                "from aroma_link to aft_aroma", entry.title,
            )
            device_type = DeviceType.AFT_AROMA
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_DEVICE_TYPE: device_type.value},
            )

    connection_mode = entry.data.get(CONF_CONNECTION_MODE, "ble")

    # Set up cloud client if configured for cloud mode
    cloud_client = None
    cloud_device_id = entry.data.get(CONF_CLOUD_DEVICE_ID)
    username = entry.data.get(CONF_CLOUD_USERNAME)
    password = entry.data.get(CONF_CLOUD_PASSWORD)

    if connection_mode == "cloud" and username and password:
        session = async_get_clientsession(hass)
        cloud_client = AromaLinkCloudClient(session=session)
        if not await cloud_client.login(username, password):
            _LOGGER.error("Cloud login failed for %s", ble_name or cloud_device_id)
            return False

    # Create device manager
    device = ScentDiffuserDevice(
        hass=hass,
        ble_address=ble_address if connection_mode == "ble" else None,
        ble_name=ble_name,
        device_type=device_type,
        cloud_client=cloud_client,
        cloud_device_id=cloud_device_id,
        sm_metadata=entry.data.get("sm_metadata"),
        gw_password=entry.data.get("gw_password"),
        entry_id=entry.entry_id,
        aft_pin=entry.data.get(CONF_AFT_PIN),
        aft_slot=entry.data.get(CONF_AFT_SLOT),
        ak_cy=bool(entry.data.get(CONF_AK_CY)),
    )

    # AFT Aroma: keep the managed schedule slot fixed once chosen (#48), so
    # turning the program off never moves HA onto another slot's timings.
    if device_type == DeviceType.AFT_AROMA:
        @callback
        def _persist_aft_slot(slot: int) -> None:
            if entry.data.get(CONF_AFT_SLOT) != slot:
                hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_AFT_SLOT: slot},
                )
        device.on_aft_slot_chosen = _persist_aft_slot

    # Restore local configuration before setting up the device and platforms.
    device.momentary_seconds = entry.options.get(
        CONF_MOMENTARY_SECONDS, device.momentary_seconds
    )

    # AI-Diffuser: the oil level HA tracked before a restart (no-op otherwise).
    await device.async_load_ai_oil()

    # Initial state query (BLE: connects briefly then disconnects; Cloud: polls API)
    try:
        await device.async_setup()
    except Exception as err:
        _LOGGER.warning("Initial state query failed, will retry on first command: %s", err)

    if ble_address and device_type == DeviceType.SCENT_MARKETING_AK:
        _setup_ak_variant(hass, entry, device)
    if device.supports_periodic_refresh:
        device.refresh_interval = _refresh_interval(entry)

    hass.data[DOMAIN][entry.entry_id] = device

    # The setup-time read stays inline (platforms decide e.g. the fan
    # switch from it, #34), but a device HA couldn't reach then would
    # otherwise show "unknown" until the first command. Retry the read
    # when its advertisements arrive, and stop listening after it lands.
    # HA only calls back on *changed* advertisement data, so a device
    # whose advertisement never changes gets one replayed callback at
    # registration; the timer keeps retrying after that one (Mins95, #8).
    if device.needs_initial_refresh:
        unsubs = []

        @callback
        def _stop_retry() -> None:
            while unsubs:
                unsubs.pop()()

        @callback
        def _try_initial_refresh(*_args) -> None:
            if not device.needs_initial_refresh:
                _stop_retry()
                return
            if device.claim_initial_refresh_retry():
                entry.async_create_background_task(
                    hass,
                    device.async_retry_initial_refresh(),
                    f"{DOMAIN} initial state {ble_address}",
                )

        unsubs.append(async_track_time_interval(
            hass,
            _try_initial_refresh,
            timedelta(seconds=BLE_INITIAL_REFRESH_RETRY_SECONDS),
        ))
        unsubs.append(bluetooth.async_register_callback(
            hass,
            _try_initial_refresh,
            {"address": ble_address, "connectable": True},
            bluetooth.BluetoothScanningMode.PASSIVE,
        ))
        entry.async_on_unload(_stop_retry)

    # Cloud-mode devices have no push channel for autonomous state changes
    # (BLE devices push notifications when connected). Poll the cloud
    # periodically so HA reflects the device's real state, not just the
    # last command we sent. See CLOUD_POLL_INTERVAL_SECONDS in const.py.
    if connection_mode == "cloud" and cloud_client is not None:
        async def _periodic_cloud_poll(now=None) -> None:
            try:
                await device.refresh_state()
            except Exception as err:
                _LOGGER.debug("Cloud state poll failed (will retry): %s", err)

        device._unsub_cloud_poll = async_track_time_interval(
            hass,
            _periodic_cloud_poll,
            timedelta(seconds=CLOUD_POLL_INTERVAL_SECONDS),
        )

    # BLE devices are disconnected almost all the time (connect-on-demand),
    # so their query-only registers only ever got read at setup. Protocols
    # that carry such telemetry opt in via `periodic_refresh`; the device
    # manager decides whether a given tick is safe to act on.
    if device.supports_periodic_refresh:
        async def _periodic_ble_refresh(now=None) -> None:
            await device.async_periodic_refresh()

        device._unsub_ble_refresh = async_track_time_interval(
            hass,
            _periodic_ble_refresh,
            timedelta(seconds=device.refresh_tick),
        )

        async def _options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
            # An update during unload must not re-arm the unloaded device.
            if hass.data[DOMAIN].get(entry.entry_id) is not device:
                return
            interval = _refresh_interval(entry)
            if interval == device.refresh_interval:
                return
            device.refresh_interval = interval
            device._unsub_ble_refresh()
            device._unsub_ble_refresh = async_track_time_interval(
                hass,
                _periodic_ble_refresh,
                timedelta(seconds=device.refresh_tick),
            )

        entry.async_on_unload(entry.add_update_listener(_options_updated))
        # Applies options saved during the setup read.
        await _options_updated(hass, entry)

    # Register services (once for all entries)
    if not hass.services.has_service(DOMAIN, SERVICE_SET_SCHEDULE):
        async def handle_set_schedule(call: ServiceCall) -> None:
            """Handle the set_schedule service call."""
            days_list = call.data["days"]
            entity_id = call.data.get("entity_id")
            given = dict(call.data)
            for key in ("start_time", "end_time"):
                if key in given:
                    given[key] = (given[key].hour, given[key].minute)

            # Build weekday mask
            weekday_mask = 0
            for day in days_list:
                if day == "all":
                    weekday_mask = 0x7F
                    break
                weekday_mask |= DAY_NAME_TO_BIT.get(day, 0)

            # Find target device(s)
            entry_id = entity_id
            entity = er.async_get(hass).async_get(entity_id) if entity_id else None
            if entity is not None:
                entry_id = entity.config_entry_id
            targets = []
            for eid, dev in hass.data[DOMAIN].items():
                if isinstance(dev, ScentDiffuserDevice):
                    if entity_id is None or eid == entry_id:
                        targets.append(dev)

            if not targets:
                _LOGGER.error("No devices found for set_schedule service")
                return
            writable = [
                dev for dev in targets
                if dev.device_type not in SET_SCHEDULE_UNSUPPORTED
            ]
            if entity_id is None and len(writable) > 1:
                _LOGGER.warning(
                    "No entity_id in set_schedule call, writing %d diffusers",
                    len(writable),
                )

            errors: list[HomeAssistantError] = []
            for dev in targets:
                if dev.device_type in SET_SCHEDULE_UNSUPPORTED:
                    _LOGGER.warning(
                        "Schedule write skipped on %s: set_schedule not supported on this device",
                        dev.name,
                    )
                    continue
                # Logs in if need be: what an omitted field means depends on it.
                if await dev.is_ak_cy():
                    data = {**SET_SCHEDULE_KEEP, **given}
                elif given.get("work_seconds", SET_SCHEDULE_MIN_WORK_SECONDS) < SET_SCHEDULE_MIN_WORK_SECONDS:
                    errors.append(ServiceValidationError(
                        f"Work duration must be at least {SET_SCHEDULE_MIN_WORK_SECONDS} s on {dev.name}"
                    ))
                    continue
                elif dev.device_type != DeviceType.AROMA_LINK:
                    data = {**SET_SCHEDULE_DEFAULTS, **given}
                elif (
                    not dev.schedule_window_read
                    and not {"start_time", "end_time"} <= given.keys()
                ) or (
                    not dev.schedule_durations_read
                    and not {"work_seconds", "pause_seconds", "enabled"} <= given.keys()
                ):
                    _LOGGER.warning(
                        "Schedule write skipped on %s: schedule not read from device yet",
                        dev.name,
                    )
                    continue
                elif dev.radar_mode_active:
                    _LOGGER.warning(
                        "Schedule write skipped on %s: radar mode active, switch Mode to App first",
                        dev.name,
                    )
                    continue
                else:
                    s = dev.state
                    data = {
                        "start_time": (s.start_hour, s.start_minute),
                        "end_time": (s.end_hour, s.end_minute),
                        "work_seconds": s.work_seconds,
                        "pause_seconds": s.pause_seconds,
                        # None keeps the unit's own enabled bit.
                        "enabled": None,
                        **given,
                    }
                    if data["start_time"] > data["end_time"]:
                        _LOGGER.warning(
                            "Schedule write skipped on %s: start time is after end time",
                            dev.name,
                        )
                        continue
                try:
                    await dev.set_schedule(
                        weekday_mask=weekday_mask,
                        start_hour=data["start_time"][0],
                        start_minute=data["start_time"][1],
                        end_hour=data["end_time"][0],
                        end_minute=data["end_time"][1],
                        work_seconds=data["work_seconds"],
                        pause_seconds=data["pause_seconds"],
                        enabled=data["enabled"],
                    )
                except HomeAssistantError as err:
                    # The other diffusers still get their schedule.
                    errors.append(err)
            if len(errors) == 1:
                raise errors[0]
            if errors:
                raise HomeAssistantError("; ".join(str(err) for err in errors))

        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_SCHEDULE,
            handle_set_schedule,
            schema=SET_SCHEDULE_SCHEMA,
        )

    await _setup_oil_estimator(hass, entry, device)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


@callback
def _setup_ak_variant(
    hass: HomeAssistant, entry: ConfigEntry, device: ScentDiffuserDevice,
) -> None:
    """Remember an AK unit's CY firmware and follow whether HA hears the unit.

    The firmware decides which entities exist and is only known after a
    login, so it is kept in the config entry. If the first login comes
    after setup, the entry is set up once more with what it told.
    """
    if not device.ak_cy_variant:
        cancel_reload = None

        @callback
        def _reload_when_idle(_now) -> None:
            # A command may be the reason for this login, or follow it, and
            # the unit takes one link only: wait until it is closed.
            nonlocal cancel_reload
            if device.link_in_use:
                cancel_reload = async_call_later(hass, 5, _reload_when_idle)
            else:
                cancel_reload = None
                hass.config_entries.async_schedule_reload(entry.entry_id)

        @callback
        def _cancel_reload() -> None:
            if cancel_reload is not None:
                cancel_reload()

        @callback
        def _on_login() -> None:
            nonlocal cancel_reload
            if device.ak_cy_variant:
                unsub()
                hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_AK_CY: True},
                )
                cancel_reload = async_call_later(
                    hass, BLE_IDLE_DISCONNECT_SECONDS + 5, _reload_when_idle,
                )
                entry.async_on_unload(_cancel_reload)

        unsub = device.register_state_callback(_on_login)
        return
    if not entry.data.get(CONF_AK_CY):
        hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_AK_CY: True})

    address = entry.data[CONF_BLE_ADDRESS]

    @callback
    def _seen(*_args) -> None:
        # Make up for a timed read missed meanwhile; not more often than
        # that, as a weak signal can come and go all day.
        if device.set_ble_present(True) and device.refresh_overdue:
            entry.async_create_background_task(
                hass, device.async_periodic_refresh(), f"{DOMAIN} returned {address}",
            )

    device.set_ble_present(bluetooth.async_address_present(hass, address, connectable=True))
    entry.async_on_unload(bluetooth.async_register_callback(
        hass, _seen, {"address": address, "connectable": True},
        bluetooth.BluetoothScanningMode.PASSIVE,
    ))
    entry.async_on_unload(bluetooth.async_track_unavailable(
        hass, lambda _info: device.set_ble_present(False), address, connectable=True,
    ))


async def _setup_oil_estimator(
    hass: HomeAssistant, entry: ConfigEntry, device: ScentDiffuserDevice
) -> None:
    """Create the optional oil estimate. Nothing is set up while it is off."""
    device.oil_estimator = None
    wanted = bool(entry.options.get(CONF_OIL_ESTIMATION_ENABLED))
    oil_options = tuple(entry.options.get(key) for key in _OIL_OPTION_KEYS)

    async def _oil_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
        # The entities exist only while the estimate is on, so any change
        # to these options is applied by setting the entry up again.
        if tuple(entry.options.get(key) for key in _OIL_OPTION_KEYS) != oil_options:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(entry.add_update_listener(_oil_options_updated))
    if (
        not wanted
        or device.device_type not in OIL_ESTIMATE_TYPES
        or device.schedule_slot_count > 1
    ):
        return
    try:
        estimator = OilEstimator(hass, device, entry)
        await estimator.async_load()
    except Exception:  # the estimate must never keep a diffuser from loading
        _LOGGER.exception("Could not start the oil estimate for %s", entry.title)
        return
    device.oil_estimator = estimator

    async def _advance(now=None) -> None:
        try:
            await estimator.async_advance()
        except Exception:
            _LOGGER.exception("Oil estimate update failed for %s", entry.title)

    entry.async_on_unload(
        async_track_time_interval(hass, _advance, OIL_ESTIMATION_INTERVAL)
    )

    async def _final_save() -> None:
        try:
            await estimator.async_advance(force_save=True)
        except Exception:
            _LOGGER.exception("Could not save the oil estimate for %s", entry.title)

    entry.async_on_unload(_final_save)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    # An entity added after its platform unloads is orphaned until HA restarts.
    for unsub in hass.data[DOMAIN][entry.entry_id]._capability_unsubs:
        unsub()
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        device: ScentDiffuserDevice = hass.data[DOMAIN].pop(entry.entry_id)
        for attr in ("_unsub_cloud_poll", "_unsub_ble_refresh"):
            unsub = getattr(device, attr, None)
            if unsub is not None:
                unsub()
        await device.async_shutdown()

    return unload_ok
