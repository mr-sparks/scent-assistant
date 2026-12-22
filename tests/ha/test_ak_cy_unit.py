"""A Scent Marketing AK unit with CY firmware, end to end against a fake peer.

The peer behaves as an HLS450+ did in December 2026: it pushes its whole
state after the login and the time sync and at no other time, stores every
slot frame as written (also values outside its own limits), and answers a
write with nothing but the GATT acknowledgement.
"""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.scent_assistant import device as device_module
from custom_components.scent_assistant.const import DOMAIN, DeviceType

from helpers import entity_ids, make_entry, setup

NAME = "test_scent_marketing_ak"
IN_WINDOW = datetime(2026, 12, 22, 9, 38)  # a Tuesday
SLOT_4 = "4a010201040403090016007f0101000f00d2"


class Peer:
    """The unit: what it has stored and what it got sent."""

    def __init__(self, model=b"HLS450+", limits="46040003000f002d03840100"):
        self.model, self.limits = model, limits
        self.power, self.oil_ml = True, 80
        self.takes_oil = True
        self.lost_pushes = 0
        self.slots = {
            i: bytearray.fromhex(f"4a01020100{i:02x}0400000000000001000f00d2") for i in range(1, 6)
        }
        self.slots[4] = bytearray.fromhex(SLOT_4)
        self.logins = 0
        self.writes = []
        self.reachable = True

    @property
    def slot(self):
        return bytes(self.slots[4])

    def push(self):
        yield bytes.fromhex("4012")
        yield bytes.fromhex(self.limits)
        yield b"\x42HLS450+_00000001"
        yield b"\x45" + self.model
        for frame in self.slots.values():
            out = bytearray(frame)
            out[4] = 0x04 if self.power and out[3] != 0x02 else 0x00
            yield bytes(out)
        yield b"\x43"
        yield bytes.fromhex("47000f00d2000f0064000f0041000f002d")
        yield b"\x4b\x00\x00\x64\x00" + bytes([self.oil_ml])
        yield bytes.fromhex("4456312e3030000000000000000000000056312e31000000000000000000000000")
        yield bytes([0x4D, self.power])
        yield bytes.fromhex("5001002200000064")

    def receive(self, data):
        self.writes.append(data.hex())
        if data == b"\x8f8888":
            self.logins += 1
            yield bytes.fromhex("8f43595f56332e30484c3031014542")
        elif data[0] == 0x21:
            if self.lost_pushes:
                self.lost_pushes -= 1
            else:
                yield from self.push()
        elif data[0] == 0x2D:
            self.power = bool(data[1] & 1)
        elif data[:2] == b"\x2b\x00" and self.takes_oil:
            self.oil_ml = data[5]
        elif data[0] == 0x2A and len(data) == 5:  # fan
            for frame in self.slots.values():
                frame[3] = data[3]
        elif data[0] == 0x2A and len(data) == 18:
            self.slots[data[5]] = bytearray(b"\x4a" + data[1:])

    @property
    def commands(self):
        """Everything written apart from login and time sync."""
        return [w for w in self.writes if w[:2] not in ("8f", "21")]


class Client:
    def __init__(self, peer):
        self.peer, self.is_connected, self.notify = peer, True, None
        char = SimpleNamespace(properties=["write", "notify"])
        self.services = SimpleNamespace(get_characteristic=lambda _uuid: char)

    async def start_notify(self, _uuid, callback):
        self.notify = callback

    async def stop_notify(self, _uuid):
        self.notify = None

    async def disconnect(self):
        self.is_connected = False

    async def write_gatt_char(self, _uuid, data, response=True):
        for frame in self.peer.receive(bytes(data)):
            self.notify(0, bytearray(frame))


@pytest.fixture
def peer(freezer):
    freezer.move_to(IN_WINDOW)
    the_peer = Peer()
    real_sleep = asyncio.sleep
    ble = "custom_components.scent_assistant.device.bluetooth"

    async def connect(*_args, **_kwargs):
        if not the_peer.reachable:
            raise device_module.BleakError("out of slots")
        return Client(the_peer)

    async def short_sleep(delay, *args):
        # Keep the idle disconnect away; everything else only paces frames.
        await real_sleep(delay if delay >= device_module.BLE_IDLE_DISCONNECT_SECONDS else 0)

    with (
        patch(f"{ble}.async_scanner_count", return_value=1),
        patch(f"{ble}.async_ble_device_from_address", return_value=object()),
        patch(f"{ble}.async_scanner_devices_by_address", return_value=[object()]),
        patch(f"{ble}.async_address_present", return_value=True),
        patch.object(device_module.ScentDiffuserDevice, "_check_gatt_services", return_value=None),
        patch.object(device_module, "establish_connection", connect),
        patch.object(device_module, "BLE_FAILURE_COOLDOWN_SECONDS", 0),
        patch.object(device_module.asyncio, "sleep", short_sleep),
    ):
        yield the_peer


@pytest.fixture
async def unit(hass: HomeAssistant, peer):
    await hass.config.async_set_time_zone("UTC")
    entry = make_entry(DeviceType.SCENT_MARKETING_AK, 70)
    yield await setup(hass, entry)
    await hass.config_entries.async_unload(entry.entry_id)


def state(hass, entity_id):
    return hass.states.get(entity_id.replace(".", f".{NAME}_", 1))


async def call(hass, action, entity=None, **data):
    domain, service = action.split(".")
    if entity:
        data["entity_id"] = entity.replace(".", f".{NAME}_", 1)
    await hass.services.async_call(domain, service, data, blocking=True)


async def drop_link(hass, entry):
    """What the idle timer does after ten seconds."""
    await hass.data[DOMAIN][entry.entry_id]._teardown_ble_client(reason="idle")


async def test_only_what_the_unit_has(hass: HomeAssistant, peer):
    entry = make_entry(DeviceType.SCENT_MARKETING_AK, 70)
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    uid = entry.data["ble_address"]
    for domain, key in (("switch", "fan"), ("switch", "lock"), ("switch", "lamp"), ("button", "time_sync")):
        registry.async_get_or_create(domain, DOMAIN, f"{uid}_{key}", config_entry=entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert [e.replace(f"{NAME}_", "") for e in entity_ids(hass, entry)] == [
        "button.refresh", "button.reset_oil_level",
        "number.intensity", "number.oil_level", "number.pause_duration", "number.work_duration",
        "select.schedule_mode",
        "sensor.connection", "sensor.detected_family",
        "sensor.oil_capacity", "sensor.oil_consumption", "sensor.oil_days_remaining",
        "sensor.oil_remaining", "sensor.oil_remaining_ml",
        "sensor.status",
        "switch.power", "switch.program",
        "time.end_time", "time.start_time",
    ]
    assert entry.data["ak_cy"] is True
    assert peer.logins == 1
    await hass.config_entries.async_unload(entry.entry_id)


async def test_a_cy_unit_with_a_fan_keeps_the_switch(hass: HomeAssistant, peer):
    peer.model, peer.limits = b"A305M", "4614000501f4000501f40100"
    entry = await setup(hass, make_entry(DeviceType.SCENT_MARKETING_AK, 71))
    assert state(hass, "switch.fan").state == "off"
    assert state(hass, "number.intensity").attributes["max"] == 20
    assert state(hass, "number.work_duration").attributes["max"] == 500
    await hass.config_entries.async_unload(entry.entry_id)


async def test_ranges_and_values_come_from_the_unit(hass: HomeAssistant, unit):
    for entity, value, low, high in (
        ("number.intensity", 1, 1, 4),
        ("number.work_duration", 15, 3, 15),
        ("number.pause_duration", 210, 45, 900),
    ):
        got = state(hass, entity)
        assert (float(got.state), got.attributes["min"], got.attributes["max"]) == (value, low, high)
    assert state(hass, "sensor.oil_days_remaining").state == "271"
    assert state(hass, "select.schedule_mode").state == "Custom"


async def test_an_edit_keeps_what_changed_on_the_unit(hass: HomeAssistant, peer, unit):
    """The bug this file exists for: HA's old copy used to be written back."""
    await drop_link(hass, unit)
    peer.slots[4][16:18] = (300).to_bytes(2, "big")  # pause set to 300 s in the app
    await call(hass, "number.set_value", "number.work_duration", value=10)
    assert peer.slot[14:18].hex() == "000a012c"
    assert state(hass, "number.work_duration").state == "10"
    assert state(hass, "number.pause_duration").state == "300"

    await drop_link(hass, unit)
    await call(hass, "time.set_value", "time.end_time", time="21:30:00")
    assert peer.slot[7:11].hex() == "0900151e"
    assert peer.slot[14:18].hex() == "000a012c"
    assert state(hass, "time.end_time").state == "21:30:00"


async def test_edits_at_the_same_moment_all_land(hass: HomeAssistant, peer, unit):
    await drop_link(hass, unit)
    await asyncio.gather(
        call(hass, "number.set_value", "number.work_duration", value=5),
        call(hass, "number.set_value", "number.pause_duration", value=60),
        call(hass, "time.set_value", "time.start_time", time="08:15:00"),
    )
    assert peer.slot[7:11].hex() == "080f1600"
    assert peer.slot[14:18].hex() == "0005003c"
    assert state(hass, "number.work_duration").state == "5"
    assert state(hass, "number.pause_duration").state == "60"


async def test_only_the_asked_bytes_change(hass: HomeAssistant, peer, unit):
    await call(hass, "switch.turn_off", "switch.program")
    assert peer.commands[-1] == "2a010201000401090016007f0101000f00d2"
    assert state(hass, "switch.program").state == "off"
    assert state(hass, "sensor.status").state == "idle"
    await call(hass, "switch.turn_on", "switch.program")
    assert peer.commands[-1] == "2a010201000403090016007f0101000f00d2"
    assert state(hass, "switch.program").state == "on"
    assert state(hass, "sensor.status").state == "running"


async def test_level_and_custom_mode(hass: HomeAssistant, peer, unit):
    await call(hass, "number.set_value", "number.intensity", value=2)
    assert peer.slot[12:14].hex() == "0002"
    assert state(hass, "select.schedule_mode").state == "Level"
    assert state(hass, "sensor.status").attributes["pause_seconds"] == 100  # its own table
    assert state(hass, "sensor.oil_days_remaining").state == "139"
    await call(hass, "select.select_option", "select.schedule_mode", option="Custom")
    assert peer.slot[12:18].hex() == "0102000f00d2"
    assert state(hass, "sensor.status").attributes["pause_seconds"] == 210


async def test_values_outside_the_limits(hass: HomeAssistant, peer, unit):
    with pytest.raises(ServiceValidationError):
        await call(hass, "number.set_value", "number.intensity", value=9)
    with pytest.raises(ServiceValidationError):
        await call(hass, f"{DOMAIN}.set_schedule", days=["all"], work_seconds=30)
    assert peer.commands == []
    # Left behind by an older version: brought into range once it is used.
    peer.slots[4][13] = 9
    await drop_link(hass, unit)
    await call(hass, "select.select_option", "select.schedule_mode", option="Level")
    assert peer.slot[12:14].hex() == "0004"


async def test_power(hass: HomeAssistant, peer, unit):
    await call(hass, "switch.turn_off", "switch.power")
    assert peer.power is False
    assert state(hass, "switch.power").state == "off"
    assert state(hass, "sensor.status").state == "off"
    # Off zeroes the "running now" byte of the slots; Program stays on.
    await call(hass, "button.press", "button.refresh")
    assert state(hass, "switch.power").state == "off"
    assert state(hass, "switch.program").state == "on"
    await call(hass, "switch.turn_on", "switch.power")
    assert state(hass, "sensor.status").state == "running"


@pytest.mark.parametrize("switch", ["switch.power", "switch.program"])
async def test_switching_on_undoes_a_leftover_fan_stop(hass: HomeAssistant, peer, unit, switch):
    peer.slots[4][3] = 0x02
    await call(hass, "button.press", "button.refresh")
    assert state(hass, "sensor.status").state == "idle"
    await call(hass, "switch.turn_on", switch)
    assert peer.slot[3] == 0x01
    assert state(hass, "sensor.status").state == "running"


async def test_a_fan_toggle_survives_the_next_edit(hass: HomeAssistant, peer):
    peer.model, peer.limits = b"A305M", "4614000501f4000501f40100"
    entry = await setup(hass, make_entry(DeviceType.SCENT_MARKETING_AK, 73))
    for action, fan_byte, shown in (("switch.turn_off", 0x02, "off"), ("switch.turn_on", 0x03, "on")):
        await call(hass, action, "switch.fan")
        await call(hass, "number.set_value", "number.work_duration", value=20 + fan_byte)
        assert peer.slot[3] == fan_byte
        assert state(hass, "switch.fan").state == shown
    await hass.config_entries.async_unload(entry.entry_id)


async def test_a_time_equal_to_the_old_copy_is_still_written(hass: HomeAssistant, peer, unit):
    await drop_link(hass, unit)
    peer.slots[4][7:9] = bytes([8, 0])  # moved to 08:00 in the app
    await call(hass, "time.set_value", "time.start_time", time="09:00:00")
    assert peer.slot[7:11].hex() == "09001600"


async def test_a_lost_push_costs_one_more_login(hass: HomeAssistant, peer, unit, monkeypatch):
    monkeypatch.setattr(device_module, "SM_AK_CY_SLOT_WAIT_SECONDS", 0)
    await drop_link(hass, unit)
    peer.lost_pushes = 1
    await call(hass, "number.set_value", "number.work_duration", value=9)
    assert peer.slot[14:16].hex() == "0009"
    await drop_link(hass, unit)
    peer.lost_pushes = 1
    await call(hass, "button.press", "button.reset_oil_level")
    assert peer.oil_ml == 100


async def test_power_waits_while_an_edit_has_the_link(hass: HomeAssistant, peer, unit):
    async with hass.data[DOMAIN][unit.entry_id]._cy_edit_lock:
        task = asyncio.create_task(call(hass, "switch.turn_off", "switch.power"))
        for _ in range(50):
            await asyncio.sleep(0)
        assert peer.power is True
    await task
    assert peer.power is False


async def test_status_covers_every_slot(hass: HomeAssistant, peer, unit, freezer):
    # Slot 4 on weekends, slot 5 on weekdays until 09:00.
    peer.slots[4][7:12] = bytes([10, 0, 20, 0, 0x41])
    peer.slots[5] = bytearray.fromhex("4a010201000503070009003e0101000f00d2")
    await call(hass, "button.press", "button.refresh")
    device = hass.data[DOMAIN][unit.entry_id]
    for day, hour, expected in ((22, 8, "running"), (22, 12, "idle"), (26, 12, "running"), (26, 8, "idle")):
        freezer.move_to(datetime(2026, 12, day, hour, 0))
        assert device.cy_status == expected, (day, hour)


async def test_first_login_through_set_schedule_keeps_the_rest(hass: HomeAssistant, peer):
    peer.reachable = False
    entry = await setup(hass, make_entry(DeviceType.SCENT_MARKETING_AK, 74))
    peer.reachable = True
    await call(hass, f"{DOMAIN}.set_schedule", days=["mon"])
    assert peer.slot.hex()[2:] == "010201000403" + "09001600" + "02" + "0101000f00d2"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_set_schedule_goes_on_after_a_refusal(hass: HomeAssistant, peer, unit):
    other = await setup(hass, make_entry(DeviceType.SCENT_MARKETING_GW, 75))
    done = []

    async def set_schedule(**kwargs):
        done.append(kwargs["work_seconds"])

    with patch.object(hass.data[DOMAIN][other.entry_id], "set_schedule", set_schedule):
        with pytest.raises(ServiceValidationError, match="must be 3 to 15"):
            await call(hass, f"{DOMAIN}.set_schedule", days=["all"], work_seconds=30)
        assert done == [30]
        # Below 5 s: this unit takes it, the other family doesn't.
        with pytest.raises(ServiceValidationError, match="at least 5"):
            await call(hass, f"{DOMAIN}.set_schedule", days=["all"], work_seconds=3)
    assert done == [30]
    assert peer.slot[14:16].hex() == "0003"
    await hass.config_entries.async_unload(other.entry_id)


async def test_a_lost_link_after_a_refill_is_not_a_refusal(hass: HomeAssistant, peer, unit):
    receive = peer.receive

    def drop_after_oil(data):
        yield from receive(data)
        if data[0] == 0x2B:
            peer.reachable = False

    peer.receive = drop_after_oil
    with pytest.raises(HomeAssistantError, match="reading it back failed"):
        await call(hass, "button.press", "button.reset_oil_level")
    assert peer.oil_ml == 100


async def test_refill(hass: HomeAssistant, peer, unit):
    got = state(hass, "number.oil_level")
    assert (float(got.state), got.attributes["max"]) == (80, 100)
    await call(hass, "button.press", "button.reset_oil_level")
    assert peer.commands == ["2b0000640064"]
    assert peer.logins == 2  # read back
    assert state(hass, "sensor.oil_remaining").state == "100"
    assert state(hass, "sensor.oil_days_remaining").state == "339"
    await call(hass, "number.set_value", "number.oil_level", value=60)
    assert peer.commands[-1] == "2b000064003c"
    assert state(hass, "sensor.oil_remaining_ml").state == "60"
    assert peer.slot.hex() == SLOT_4  # the schedule is left alone


async def test_a_refill_the_unit_ignores_is_an_error(hass: HomeAssistant, peer, unit):
    peer.takes_oil = False
    with pytest.raises(HomeAssistantError, match="reports 80 mL instead of 100"):
        await call(hass, "button.press", "button.reset_oil_level")
    assert state(hass, "number.oil_level").state == "80"


async def test_status_follows_the_clock(hass: HomeAssistant, peer, unit, freezer):
    for hour, minute, expected in ((8, 59, "idle"), (9, 0, "running"), (21, 59, "running"), (22, 0, "idle")):
        freezer.move_to(datetime(2026, 12, 23, hour, minute, 30))
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
        await hass.async_block_till_done()
        assert state(hass, "sensor.status").state == expected, (hour, minute)


async def test_set_schedule_days_and_kept_fields(hass: HomeAssistant, peer, unit):
    await call(hass, f"{DOMAIN}.set_schedule", days=["mon", "sun"], start_time="10:00:00")
    # Bit 0 is Sunday on these units, and nothing else was asked for.
    assert peer.slot.hex()[2:] == "010201000403" + "0a001600" + "03" + "0101000f00d2"
    assert state(hass, "sensor.status").state == "idle"  # it is Tuesday


async def test_a_failed_command_says_so(hass: HomeAssistant, peer, unit):
    await drop_link(hass, unit)
    peer.reachable = False
    for action, entity, data in (
        ("switch.turn_off", "switch.power", {}),
        ("number.set_value", "number.work_duration", {"value": 5}),
        ("button.press", "button.refresh", {}),
    ):
        with pytest.raises(HomeAssistantError, match="Could not reach"):
            await call(hass, action, entity, **data)
    assert state(hass, "switch.power").state == "on"
    assert state(hass, "number.work_duration").state == "15"


async def test_presence(hass: HomeAssistant, peer, unit):
    device = hass.data[DOMAIN][unit.entry_id]
    device.set_ble_present(False)
    await hass.async_block_till_done()
    for entity in ("switch.power", "button.refresh", "button.reset_oil_level", "number.oil_level"):
        assert state(hass, entity).state == "unavailable", entity
    assert device.set_ble_present(True) is True
    assert device.refresh_overdue is False  # read a moment ago
    assert state(hass, "switch.power").state == "on"


async def test_timed_refresh_reads_inside_the_window_only(hass: HomeAssistant, peer, unit, freezer):
    device = hass.data[DOMAIN][unit.entry_id]
    assert (device.refresh_interval, device.refresh_tick) == (3600, 300)
    await drop_link(hass, unit)
    peer.oil_ml = 79
    await device.async_periodic_refresh()
    assert peer.logins == 1  # read a moment ago
    device._ble_full_refresh_ts -= 3600
    freezer.move_to(datetime(2026, 12, 22, 23, 0))
    await device.async_periodic_refresh()
    assert peer.logins == 1  # due, but outside the window
    freezer.move_to(datetime(2026, 12, 23, 9, 1))
    await device.async_periodic_refresh()
    assert peer.logins == 2  # made up as soon as it opens
    assert state(hass, "sensor.oil_remaining_ml").state == "79"
    # Equal times mean around the clock.
    peer.slots[4][7:11] = bytes(4)
    await call(hass, "button.press", "button.refresh")
    device._ble_full_refresh_ts -= 3600
    logins = peer.logins
    freezer.move_to(datetime(2026, 12, 24, 3, 0))
    await drop_link(hass, unit)
    await device.async_periodic_refresh()
    assert peer.logins == logins + 1


async def test_a_unit_out_of_reach_at_setup(hass: HomeAssistant, peer):
    """HA starts before its proxies: the login comes later and reloads once."""
    peer.reachable = False
    entry = await setup(hass, make_entry(DeviceType.SCENT_MARKETING_AK, 72))
    assert "ak_cy" not in entry.data
    peer.reachable = True
    # The command that brings the first login completes before the reload.
    await call(hass, "number.set_value", "number.work_duration", value=5)
    assert peer.slot[14:18].hex() == "000500d2"
    assert entry.data["ak_cy"] is True
    assert peer.logins == 1
    # Not while the link is open...
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=16))
    await hass.async_block_till_done()
    assert peer.logins == 1
    # ...but soon after.
    await drop_link(hass, entry)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=32))
    await hass.async_block_till_done()
    assert state(hass, "number.work_duration").state == "5"
    assert state(hass, "switch.lamp") is None
    assert state(hass, "switch.fan") is None
    assert state(hass, "sensor.status").state == "running"
    assert peer.logins == 2
    await hass.config_entries.async_unload(entry.entry_id)
