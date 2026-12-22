"""Shared helpers for the Home Assistant integration tests."""
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.scent_assistant.const import DOMAIN


def make_entry(device_type, index, options=None, name=None):
    address = f"02:00:00:00:01:{index:02X}"
    return MockConfigEntry(
        domain=DOMAIN,
        # The first platform names the device after the entry, a later one
        # after the unit; equal names keep the entity IDs predictable.
        title=name or f"Test {device_type.value}",
        unique_id=address,
        data={
            "ble_address": address,
            "ble_name": name or f"Test {device_type.value}",
            "device_type": device_type.value,
            "connection_mode": "ble",
        },
        options=options or {},
    )


async def setup(hass, entry):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def entity_ids(hass, entry):
    registry = er.async_get(hass)
    return sorted(e.entity_id for e in er.async_entries_for_config_entry(registry, entry.entry_id))
