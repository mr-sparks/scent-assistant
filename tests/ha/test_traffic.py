"""Device traffic and discovery inside a real Home Assistant core."""
import asyncio

from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.core import HomeAssistant

from custom_components.scent_assistant.const import DOMAIN, DeviceType

from helpers import make_entry, setup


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
