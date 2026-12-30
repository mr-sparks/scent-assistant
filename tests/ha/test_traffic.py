"""Device traffic and discovery inside a real Home Assistant core."""
import asyncio
from unittest.mock import AsyncMock

from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.core import HomeAssistant

from custom_components.scent_assistant.const import DOMAIN, DeviceType
from custom_components.scent_assistant.diagnostics import async_get_config_entry_diagnostics

from helpers import entity_ids, make_entry, setup


def service_info(name, address, service_uuids=(), manufacturer_data=None):
    adv = AdvertisementData(
        local_name=name, manufacturer_data=manufacturer_data or {}, service_data={},
        service_uuids=list(service_uuids), tx_power=None, rssi=-60, platform_data=(),
    )
    return BluetoothServiceInfoBleak(
        name=name, address=address, rssi=-60, manufacturer_data=manufacturer_data or {},
        service_data={}, service_uuids=list(service_uuids), source="local",
        device=BLEDevice(address, name, {}), advertisement=adv, connectable=True,
        time=0, tx_power=None,
    )


async def discover(hass, info):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "bluetooth"}, data=info,
    )


async def test_cy_power_and_program_reach_the_switches(hass: HomeAssistant):
    entry = await setup(hass, make_entry(DeviceType.SCENT_MARKETING_AK, 60))
    device = hass.data[DOMAIN][entry.entry_id]
    feed = lambda hexstr: device._on_ble_notification(0, bytearray.fromhex(hexstr))
    feed("8F" + b"CY_V3.0OK01".hex())
    feed("4D00FF")
    feed("4A010201000407070016007F0007000A0078")
    await hass.async_block_till_done()
    states = {s.entity_id: s.state for s in hass.states.async_all("switch")}
    assert states["switch.test_scent_marketing_ak_power"] == "off"
    assert states["switch.test_scent_marketing_ak_program"] == "on"
    feed("4D01FF")
    await hass.async_block_till_done()
    assert hass.states.get("switch.test_scent_marketing_ak_power").state == "on"


async def test_aroma_link_cycle_runs_on_the_event_loop(hass: HomeAssistant):
    entry = await setup(hass, make_entry(DeviceType.AROMA_LINK, 61))
    device = hass.data[DOMAIN][entry.entry_id]
    state = device.state
    state.power, state.phase = True, "spraying"
    state.work_remaining, state.pause_remaining = 1, 3
    state.work_seconds, state.pause_seconds = 2, 3
    device._schedule_durations_read = True
    device._cycle_set_anchor()
    device._notify_state_changed()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.test_aroma_link_status").state == "spraying"
    await asyncio.sleep(1.8)
    assert hass.states.get("sensor.test_aroma_link_status").state == "paused"
    await asyncio.sleep(3.2)
    assert hass.states.get("sensor.test_aroma_link_status").state == "spraying"
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert device._cycle_timer is None


async def test_discovery_aft_asks_for_the_pin(hass: HomeAssistant):
    result = await discover(hass, service_info(
        "AF05S", "02:00:00:00:02:01", ["0000b717-0000-1000-8000-00805f9b34fb"],
    ))
    assert result["step_id"] == "bluetooth_confirm", result
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "aft_pin", result
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"aft_pin": "12a"})
    assert result["errors"] == {"aft_pin": "invalid_pin"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"aft_pin": "4321"})
    assert result["type"] == "create_entry"
    assert result["data"]["device_type"] == "aft_aroma"
    assert result["data"]["aft_pin"] == 4321
    await hass.async_block_till_done()


async def test_discovery_by_name(hass: HomeAssistant):
    for name, address, expected in (
        ("YGZK-XXJ-V3TJ-000000000000", "02:00:00:00:02:02", "aromely_aro_max"),
        ("Lilywood-ble", "02:00:00:00:02:03", "aromasound"),
    ):
        result = await discover(hass, service_info(name, address))
        assert result["step_id"] == "bluetooth_confirm", (name, result)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        assert result["type"] == "create_entry", (name, result)
        assert result["data"]["device_type"] == expected
        await hass.async_block_till_done()


async def test_unknown_device_is_not_offered(hass: HomeAssistant):
    result = await discover(hass, service_info("Honey", "02:00:00:00:02:04"))
    assert result["type"] == "form"  # found by its exact name on a manual or passive hit
    result = await discover(hass, service_info("Some Speaker", "02:00:00:00:02:05"))
    assert result["type"] == "abort", result


async def test_cy_units_lose_lock_and_lamp_for_good(hass: HomeAssistant):
    entry = await setup(hass, make_entry(DeviceType.SCENT_MARKETING_AK, 62))
    device = hass.data[DOMAIN][entry.entry_id]
    assert hass.states.get("switch.test_scent_marketing_ak_child_lock") is not None
    assert hass.states.get("switch.test_scent_marketing_ak_lamp") is not None
    device._on_ble_notification(0, bytearray.fromhex("8F" + b"CY_V3.0OK01".hex()))
    device._on_ble_notification(0, bytearray.fromhex("4D01FF"))
    await hass.async_block_till_done()
    assert hass.states.get("switch.test_scent_marketing_ak_child_lock") is None
    assert hass.states.get("switch.test_scent_marketing_ak_lamp") is None
    assert entry.data["ak_cy"] is True
    assert hass.states.get("switch.test_scent_marketing_ak_power").state == "on"

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("switch.test_scent_marketing_ak_child_lock") is None
    assert hass.states.get("switch.test_scent_marketing_ak_power") is not None


async def test_other_ak_units_keep_lock_and_lamp(hass: HomeAssistant):
    entry = await setup(hass, make_entry(DeviceType.SCENT_MARKETING_AK, 63))
    device = hass.data[DOMAIN][entry.entry_id]
    device._on_ble_notification(0, bytearray.fromhex("8F" + b"OK_V3.0".hex()))
    device._on_ble_notification(0, bytearray.fromhex("4D0119"))
    await hass.async_block_till_done()
    assert hass.states.get("switch.test_scent_marketing_ak_child_lock") is not None
    assert hass.states.get("switch.test_scent_marketing_ak_lamp") is not None
    assert "ak_cy" not in entry.data


async def test_ak_v2_power_and_durations_go_through_the_schedule(hass: HomeAssistant):
    """The AE103 of #83: custom durations, and off means no enabled slot."""
    entry = await setup(hass, make_entry(DeviceType.SCENT_MARKETING_AK, 64))
    device = hass.data[DOMAIN][entry.entry_id]
    sent = []

    async def execute(frame):
        sent.append(bytes(frame).hex())
        return True

    device._ble_execute = execute
    feed = lambda hexstr: device._on_ble_notification(0, bytearray.fromhex(hexstr))
    feed("8F" + b"OK_V2.0".hex())
    feed("83110000173B7F00040803E803E80000000000")
    for index in range(2, 6):
        feed(f"830{index}000000000000040803E803E80000000000")
    await hass.async_block_till_done()
    power = "switch.test_scent_marketing_ak_power"
    assert hass.states.get(power).state == "on"
    assert hass.states.get("select.test_scent_marketing_ak_schedule_mode").state != "unavailable"

    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.test_scent_marketing_ak_work_duration", "value": 60},
        blocking=True,
    )
    assert sent[-1] == "03110000173b7f0000000000000000003c0078"

    sent.clear()
    await hass.services.async_call("switch", "turn_off", {"entity_id": power}, blocking=True)
    assert sent == ["2d08", "03010000173b7f0000000000000000000a0078"], sent
    assert hass.states.get(power).state == "off"

    # An edit while off must not switch the unit back on.
    sent.clear()
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.test_scent_marketing_ak_pause_duration", "value": 90},
        blocking=True,
    )
    assert sent[-1][:4] == "0301", sent

    sent.clear()
    await hass.services.async_call("switch", "turn_on", {"entity_id": power}, blocking=True)
    assert sent[0] == "2d09" and sent[1][:4] == "0311", sent

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["device"]["ak_v2"]["custom_durations"] is True
    assert diag["device"]["ak_v2"]["max_grade"] == 4


async def test_b05p_native_fragrance_select_uses_device_readback(hass: HomeAssistant):
    entry = await setup(hass, make_entry(DeviceType.SCENT_TECH, 64, name="Scent-B05P-TEST"))
    device = hass.data[DOMAIN][entry.entry_id]
    selector, = [entity_id for entity_id in entity_ids(hass, entry)
                 if entity_id.endswith("_active_fragrance")]

    def report(flags):
        body = bytearray(39)
        body[4] = flags
        device._on_ble_notification(0, bytearray(device._protocol._frame(0x21, body)))

    async def send(frame):
        assert frame.hex() == "55aa0407170100de5a"
        report(0x41)
        return True

    device._ble_connect = AsyncMock(return_value=True)
    device._ble_send = AsyncMock(side_effect=send)
    report(0x01)
    await hass.async_block_till_done()
    assert hass.states.get(selector).state == "Left"

    await hass.services.async_call(
        "select", "select_option", {"entity_id": selector, "option": "Right"}, blocking=True,
    )
    assert hass.states.get(selector).state == "Right"
    device._ble_send.assert_awaited_once()
