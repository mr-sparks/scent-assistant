"""Run the integration inside a real Home Assistant core (Bluetooth mocked)."""
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.scent_assistant.const import DOMAIN, DeviceType, OIL_ESTIMATE_TYPES
from custom_components.scent_assistant.config_flow import ScentDiffuserConfigFlow
from custom_components.scent_assistant.diagnostics import async_get_config_entry_diagnostics

from helpers import entity_ids, make_entry, setup


@pytest.mark.parametrize("device_type", list(DeviceType))
async def test_every_family_sets_up_diagnoses_and_unloads(hass: HomeAssistant, device_type):
    name = "Lilywood-ble" if device_type == DeviceType.AROMASOUND else None
    entry = await setup(hass, make_entry(device_type, 1, name=name))
    ids = entity_ids(hass, entry)
    assert any(i.startswith("switch.") for i in ids), ids
    assert not any("estimated" in i for i in ids), ids
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["device"]["oil_estimate"] is None
    assert "ble_connect" in diag["device"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_options_flow_support_per_family(hass: HomeAssistant):
    for index, device_type in enumerate(DeviceType):
        entry = make_entry(device_type, 10 + index)
        supported = ScentDiffuserConfigFlow.async_supports_options_flow(entry)
        if device_type in OIL_ESTIMATE_TYPES:
            assert supported


async def test_oil_estimate_can_be_switched_on_and_off(hass: HomeAssistant):
    entry = await setup(hass, make_entry(DeviceType.AROMA_LINK, 40))
    before = entity_ids(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"
    keys = [str(k) for k in result["data_schema"].schema]
    assert keys == [
        "refresh_interval", "oil_estimation_enabled", "oil_bottle_capacity_ml",
        "oil_full_duty_consumption_mlh", "oil_low_threshold_percent",
    ], keys
    # Saving without touching the estimate leaves the options empty.
    result = await hass.config_entries.options.async_configure(result["flow_id"], {
        "refresh_interval": 300, "oil_estimation_enabled": False,
        "oil_bottle_capacity_ml": 1000.0, "oil_full_duty_consumption_mlh": 2.25,
        "oil_low_threshold_percent": 10.0,
    })
    assert result["type"] == "create_entry"
    assert dict(entry.options) == {}

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {
        "refresh_interval": 120, "oil_estimation_enabled": True,
        "oil_bottle_capacity_ml": 500.0, "oil_full_duty_consumption_mlh": 3.0,
        "oil_low_threshold_percent": 20.0,
    })
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    added = sorted(set(entity_ids(hass, entry)) - set(before))
    assert len(added) == 4
    assert {i.split(".")[0] for i in added} == {"sensor", "number", "button", "binary_sensor"}

    sensor = next(i for i in added if i.startswith("sensor."))
    state = hass.states.get(sensor)
    assert state is not None and float(state.state) == 500.0, state
    assert state.attributes["device_class"] == "volume_storage"
    assert state.attributes["not_counting_because"] is not None
    low = next(i for i in added if i.startswith("binary_sensor."))
    assert hass.states.get(low).state == "off"

    number = next(i for i in added if i.startswith("number."))
    await hass.services.async_call(
        "number", "set_value", {"entity_id": number, "value": 40}, blocking=True
    )
    assert float(hass.states.get(sensor).state) == 40.0
    assert hass.states.get(low).state == "on"
    button = next(i for i in added if i.startswith("button.") and "estimated" in i)
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    assert float(hass.states.get(sensor).state) == 500.0

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["device"]["oil_estimate"]["capacity_ml"] == 500.0

    # The estimate survives a reload.
    await hass.services.async_call(
        "number", "set_value", {"entity_id": number, "value": 321}, blocking=True
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert float(hass.states.get(sensor).state) == 321.0

    # Switching it off removes the live entities again.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {
        "refresh_interval": 120, "oil_estimation_enabled": False,
        "oil_bottle_capacity_ml": 500.0, "oil_full_duty_consumption_mlh": 3.0,
        "oil_low_threshold_percent": 20.0,
    })
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(sensor) is None or hass.states.get(sensor).state == "unavailable"


async def test_tuya_gets_oil_options_without_refresh(hass: HomeAssistant):
    entry = await setup(hass, make_entry(DeviceType.TUYA_BLE, 50))
    result = await hass.config_entries.options.async_init(entry.entry_id)
    keys = [str(k) for k in result["data_schema"].schema]
    assert "oil_estimation_enabled" in keys and "refresh_interval" not in keys, keys
