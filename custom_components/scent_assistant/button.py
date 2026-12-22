"""Button entities for Scent Diffuser."""
from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .capability_entity import remove_registered
from .const import DOMAIN, DeviceType
from .device import ScentDiffuserDevice

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up button entities."""
    device: ScentDiffuserDevice = hass.data[DOMAIN][entry.entry_id]
    if device.device_type == DeviceType.SCENTIMENT:
        return

    entities: list[ButtonEntity] = []
    if device.ak_cy_variant:
        # Every login sets the clock and makes the unit report everything,
        # so one Refresh button covers both.
        remove_registered(hass, entry, {f"{device.unique_id}_time_sync"})
        entities.append(RefreshButton(device, entry))
        entities.append(ResetOilButton(device, entry))
    else:
        entities.append(TimeSyncButton(device, entry))
    # Momentary diffusion is power-on + delayed power-off, which only
    # makes sense on families where power is a plain on/off (Aroma-Link).
    # AFT Aroma: Diffuse Now is the device's own test spray (0x05).
    if device.device_type in (DeviceType.AROMA_LINK, DeviceType.AFT_AROMA):
        entities.append(MomentaryDiffuseButton(device, entry))
    if device.device_type == DeviceType.AFT_AROMA:
        entities.append(ResetOilButton(device, entry))
    # Scent Tech is not polled (every connect beeps), so schedules changed
    # in the official app only show up after a manual read.
    if device.device_type == DeviceType.SCENT_TECH:
        entities.append(RefreshSchedulesButton(device, entry))
    # AI-Diffuser polls status and oil only; Refresh re-reads everything.
    if device.device_type == DeviceType.AI_DIFFUSER:
        entities.append(RefreshButton(device, entry))
    # Multi-schedule Aromely units have no one-shot command, but the firmware
    # sprays when a schedule's enable flag is rewritten.
    if device.device_type == DeviceType.AROMELY_ARO_MAX and device.schedule_slot_count > 1:
        entities.append(SprayNowButton(device, entry))
    # Optional oil estimate (off unless enabled in the entry's options).
    estimator = getattr(device, "oil_estimator", None)
    if estimator is not None:
        entities.extend(e for e in estimator.entities() if isinstance(e, ButtonEntity))

    async_add_entities(entities)


class MomentaryDiffuseButton(ButtonEntity):
    """One-shot diffusion: power on, auto-off after a set duration.

    The Aroma-Link protocol has no native momentary command (checked
    against the decompiled official app), so the device manager emulates
    it. The run time comes from the Momentary Duration number entity.
    """

    _attr_has_entity_name = True
    _attr_name = "Diffuse Now"
    _attr_icon = "mdi:spray"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_momentary"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device.unique_id)},
        }

    @property
    def available(self) -> bool:
        return self._device.available

    async def async_press(self) -> None:
        """Start a momentary diffusion run."""
        if not await self._device.momentary_diffuse():
            _LOGGER.warning(
                "Momentary diffusion failed to start on %s", self._device.name
            )


class _FollowsPresence(ButtonEntity):
    """Unavailable while nothing hears the unit, like the other entities."""

    _device: ScentDiffuserDevice

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._device.register_state_callback(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        return self._device.connection_mode == "ble" and self._device.available


class ResetOilButton(_FollowsPresence):
    """Tell the unit the bottle was refilled (AFT Aroma, AK CY): level -> 100 %."""

    _attr_has_entity_name = True
    _attr_name = "Reset Oil Level"
    _attr_icon = "mdi:water-sync"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_reset_oil"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device.unique_id)},
        }

    async def async_press(self) -> None:
        if not await self._device.reset_oil():
            _LOGGER.warning("Oil level reset failed on %s", self._device.name)


class TimeSyncButton(ButtonEntity):
    """Button to manually sync the device clock."""

    _attr_has_entity_name = True
    _attr_name = "Sync Time"
    _attr_icon = "mdi:clock-check"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_time_sync"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device.unique_id)},
        }

    @property
    def available(self) -> bool:
        return self._device.connection_mode == "ble"

    async def async_press(self) -> None:
        """Sync the device clock to current local time."""
        success = await self._device.sync_time()
        if success:
            _LOGGER.info("Time synced to %s", self._device.name)
        else:
            _LOGGER.warning("Time sync failed for %s", self._device.name)


class RefreshSchedulesButton(ButtonEntity):
    """Re-read the timer table from a Scent Tech device."""

    _attr_has_entity_name = True
    _attr_name = "Refresh schedules"
    _attr_icon = "mdi:refresh"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_refresh_schedules"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device.unique_id)},
        }

    @property
    def available(self) -> bool:
        return self._device.connection_mode == "ble"

    async def async_press(self) -> None:
        await self._device.refresh_state()


class SprayNowButton(ButtonEntity):
    """One spray cycle on demand, for automations."""

    _attr_has_entity_name = True
    _attr_name = "Spray Now"
    _attr_icon = "mdi:spray"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_spray_now"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device.unique_id)},
        }

    @property
    def available(self) -> bool:
        return self._device.connection_mode == "ble"

    async def async_press(self) -> None:
        if not await self._device.spray_now():
            raise HomeAssistantError(
                f"{self._device.name}: the manual spray did not complete; "
                "see the log for the state the schedule was left in."
            )


class RefreshButton(_FollowsPresence, RefreshSchedulesButton):
    """Re-read everything the unit reports (AI-Diffuser, Scent Marketing AK CY)."""

    _attr_name = "Refresh"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        super().__init__(device, entry)
        self._attr_unique_id = f"{device.unique_id}_refresh"

    async def async_press(self) -> None:
        await self._device.async_full_refresh()
