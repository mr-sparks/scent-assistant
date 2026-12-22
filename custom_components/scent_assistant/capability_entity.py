"""Entities created only once the unit reports the hardware they need."""
from __future__ import annotations

import logging
from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
import homeassistant.helpers.entity_registry as er

from .device import ScentDiffuserDevice

_LOGGER = logging.getLogger(__name__)


def remove_registered(hass: HomeAssistant, entry: ConfigEntry, unique_ids: set[str]) -> None:
    """Take entities this unit doesn't have out of the registry."""
    registry = er.async_get(hass)
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if reg_entry.unique_id in unique_ids:
            _LOGGER.info("Removing %s: the unit has no use for it", reg_entry.entity_id)
            registry.async_remove(reg_entry.entity_id)


def add_when_present(
    hass: HomeAssistant,
    entry: ConfigEntry,
    device: ScentDiffuserDevice,
    async_add_entities: AddEntitiesCallback,
    entities: list[Entity],
    present: Callable[[], bool | None],
) -> None:
    """Add entities once present() is True; unregister them once False."""
    def resolve() -> bool:
        found = present()
        if found is None:
            return False
        if found:
            async_add_entities(entities)
            return True
        remove_registered(hass, entry, {entity.unique_id for entity in entities})
        return True

    if resolve():
        return

    def on_state_update() -> None:
        if resolve():
            remove()

    remove = device.register_state_callback(on_state_update)
    device._capability_unsubs.append(remove)
