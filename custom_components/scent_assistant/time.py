"""Time entities for Scent Diffuser."""
from __future__ import annotations

import logging
from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, DeviceType
from .device import ScentDiffuserDevice
from .timer_entity import TIMER_SLOTS, ScentTechTimerEntity, timer_slots_for

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up time entities."""
    device: ScentDiffuserDevice = hass.data[DOMAIN][entry.entry_id]
    if device.device_type in (DeviceType.SCENTIMENT, DeviceType.AROMASOUND):
        return
    # Scent Tech has five independent timers instead of one window.
    if device.device_type in (DeviceType.SCENT_TECH, DeviceType.AROMA_IOT):
        async_add_entities(
            ScentTechTimerTime(device, slot, field)
            for slot in TIMER_SLOTS
            for field in ("start_minute", "stop_minute")
        )
        return

    entities: list[TimeEntity] = [
        DiffuserStartTime(device, entry),
        DiffuserEndTime(device, entry),
    ]
    # AI-Diffuser: the window of the slot in use, plus all six slots; the
    # same for an Aromely multi-schedule unit (timer_slots_for is empty for
    # the single-schedule ones).
    if device.device_type in (DeviceType.AI_DIFFUSER, DeviceType.AROMELY_ARO_MAX):
        entities.extend(
            ScentTechTimerTime(device, slot, field)
            for slot in timer_slots_for(device)
            for field in ("start_minute", "stop_minute")
        )
    async_add_entities(entities)


class DiffuserStartTime(TimeEntity):
    """Start time for the daily spray schedule."""

    _attr_has_entity_name = True
    _attr_name = "Start Time"
    _attr_icon = "mdi:clock-start"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_start_time"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device.unique_id)},
        }
        device.register_state_callback(self._on_state_update)

    def _on_state_update(self) -> None:
        if self.hass is None:
            return
        self.async_write_ha_state()

    @property
    def native_value(self) -> time | None:
        if not self._device.schedule_window_read:
            return None
        return time(self._device.state.start_hour, self._device.state.start_minute)

    @property
    def available(self) -> bool:
        return self._device.available and not self._device.radar_mode_active

    async def async_set_value(self, value: time) -> None:
        """Set the start time and write schedule to device."""
        await self._device.set_schedule_window(
            value.hour, value.minute,
            self._device.state.end_hour, self._device.state.end_minute,
        )


class DiffuserEndTime(TimeEntity):
    """End time for the daily spray schedule."""

    _attr_has_entity_name = True
    _attr_name = "End Time"
    _attr_icon = "mdi:clock-end"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_end_time"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device.unique_id)},
        }
        device.register_state_callback(self._on_state_update)

    def _on_state_update(self) -> None:
        if self.hass is None:
            return
        self.async_write_ha_state()

    @property
    def native_value(self) -> time | None:
        if not self._device.schedule_window_read:
            return None
        return time(self._device.state.end_hour, self._device.state.end_minute)

    @property
    def available(self) -> bool:
        return self._device.available and not self._device.radar_mode_active

    async def async_set_value(self, value: time) -> None:
        """Set the end time and write schedule to device."""
        await self._device.set_schedule_window(
            self._device.state.start_hour, self._device.state.start_minute,
            value.hour, value.minute,
        )


class ScentTechTimerTime(ScentTechTimerEntity, TimeEntity):
    """Start or end time of one Scent Tech timer slot.

    The firmware rejects windows that cross midnight; split those over
    two slots.
    """

    def __init__(self, device: ScentDiffuserDevice, slot: int, field: str) -> None:
        start = field == "start_minute"
        super().__init__(device, slot, "start" if start else "end", "Start" if start else "End")
        self._field = field
        self._attr_icon = "mdi:clock-start" if start else "mdi:clock-end"

    @property
    def native_value(self) -> time | None:
        if self.timer is None:
            return None
        minute = getattr(self.timer, self._field)
        return time(minute // 60 % 24, minute % 60)

    async def async_set_value(self, value: time) -> None:
        await self._async_set_timer_fields(**{self._field: value.hour * 60 + value.minute})
