"""Switch entities for Scent Diffuser."""
from __future__ import annotations

import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
import homeassistant.helpers.entity_registry as er

from .capability_entity import add_when_present
from .const import CONF_AK_CY, DOMAIN, DeviceType
from .device import ScentDiffuserDevice
from .timer_entity import TIMER_SLOTS, ScentTechTimerEntity, timer_slots_for

_LOGGER = logging.getLogger(__name__)

SCENT_MARKETING_TYPES = {
    DeviceType.SCENT_MARKETING_AK,
    DeviceType.SCENT_MARKETING_GW,
    DeviceType.SCENT_MARKETING_GW_XOR,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up switch entities."""
    device: ScentDiffuserDevice = hass.data[DOMAIN][entry.entry_id]

    entities: list[SwitchEntity] = []
    # Some units have no power of their own: their only on/off register is a
    # schedule's enable flag, which has its own switch below.
    if device.supports_power:
        entities.append(DiffuserPowerSwitch(device, entry))

    is_cloud = entry.data.get("connection_mode") == "cloud"
    if not is_cloud:
        add_when_present(
            hass, entry, device, async_add_entities,
            [DiffuserFanSwitch(device, entry)],
            lambda: device.fan_present,
        )

    # Scent Marketing devices expose extra controls when running on BLE.
    if device.device_type in SCENT_MARKETING_TYPES and not is_cloud:
        if device.device_type == DeviceType.SCENT_MARKETING_AK:
            # AK: the control bitmask carries a lock and a lamp bit.
            # (The fan switch is already added above via `device.fan_present`,
            # which is True for AK; appending it here too would register a
            # second entity with the same `_fan` unique_id and HA would
            # reject the duplicate.)
            _add_ak_lock_and_lamp(hass, entry, device, entities)
        else:
            entities.append(DiffuserLockSwitch(device, entry))
        if device.device_type == DeviceType.SCENT_MARKETING_GW:
            # GW: DP 11 (light). Not every GW unit has a lamp, so the
            # switch appears once the unit has reported DP 11. The
            # encrypted variant is left out until its write is confirmed
            # on hardware.
            add_when_present(
                hass, entry, device, async_add_entities,
                [DiffuserLampSwitch(device, entry)],
                lambda: True if device.state.light_on is not None else None,
            )
        if device.device_type == DeviceType.SCENT_MARKETING_AK:
            # V3 AK devices have a separate program-enabled toggle that
            # is distinct from Power. We register the entity for every
            # AK device but make it unavailable on V2 (where it would
            # just duplicate Power) — `available` checks `protocol.is_v3`
            # which only resolves after the first BLE login.
            entities.append(DiffuserScheduleSwitch(device, entry))

    if device.device_type == DeviceType.SCENT_TECH:
        entities.extend(ScentTechTimerSwitch(device, slot) for slot in TIMER_SLOTS)
    # AI-Diffuser: the app's six "Modes"; Aromely multi-schedule units: the
    # app's five settings.
    if device.device_type in (DeviceType.AI_DIFFUSER, DeviceType.AROMELY_ARO_MAX):
        entities.extend(ScentTechTimerSwitch(device, slot) for slot in timer_slots_for(device))

    async_add_entities(entities)


def _add_ak_lock_and_lamp(
    hass: HomeAssistant,
    entry: ConfigEntry,
    device: ScentDiffuserDevice,
    entities: list[SwitchEntity],
) -> None:
    """Child lock and Lamp for AK units, except the CY firmware.

    CY units report `4D <power> FF`: the mask is always FF, so neither bit
    can be read, and their app shows neither control (#69). The firmware is
    only known after the first login, so the switches are created as before
    and removed once a unit turns out to be CY; that is remembered in the
    config entry, and they are not created again.
    """
    unique_ids = {f"{device.unique_id}_lock", f"{device.unique_id}_lamp"}

    def remove_registered() -> None:
        registry = er.async_get(hass)
        for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
            if reg_entry.unique_id in unique_ids:
                _LOGGER.info(
                    "Removing %s: this firmware has no such control", reg_entry.entity_id
                )
                registry.async_remove(reg_entry.entity_id)

    if entry.data.get(CONF_AK_CY):
        remove_registered()
        return

    entities.append(DiffuserLockSwitch(device, entry))
    entities.append(DiffuserLampSwitch(device, entry))

    def on_state_update() -> None:
        if not device.ak_cy_variant:
            return
        remove()
        remove_registered()
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_AK_CY: True}
        )

    remove = device.register_state_callback(on_state_update)
    device._capability_unsubs.append(remove)


class _PendingSwitch(SwitchEntity):
    """Switch that shows the requested position while the command runs.

    A command first has to open a Bluetooth connection, which can take
    longer than the 2 s the frontend waits before it snaps a toggle back
    to the entity's state, so the switch flickered off, on, off. The
    target is reported as the state until the command has finished; then
    the device state takes over again, which also rolls the switch back
    when the command failed.
    """

    _pending: bool | None = None

    def _device_is_on(self) -> bool | None:
        raise NotImplementedError

    @property
    def is_on(self) -> bool | None:
        if self._pending is not None:
            return self._pending
        return self._device_is_on()

    async def _async_switch(self, target: bool, command) -> None:
        self._pending = target
        if self.hass is not None:
            self.async_write_ha_state()
        try:
            await command(target)
        finally:
            self._pending = None
            if self.hass is not None:
                self.async_write_ha_state()


class DiffuserPowerSwitch(_PendingSwitch):
    """Power on/off switch for the diffuser."""

    _attr_has_entity_name = True
    _attr_name = "Power"
    _attr_icon = "mdi:power"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_power"
        self._attr_device_info = device.device_info
        device.register_state_callback(self._on_state_update)

    def _on_state_update(self) -> None:
        if self.hass is None:
            return
        self.async_write_ha_state()

    def _device_is_on(self) -> bool | None:
        return self._device.state.power

    @property
    def available(self) -> bool:
        return self._device.available

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_switch(True, self._device.set_power)

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_switch(False, self._device.set_power)


class DiffuserLockSwitch(_PendingSwitch):
    """Child-lock switch (Scent Marketing devices)."""

    _attr_has_entity_name = True
    _attr_name = "Child lock"
    _attr_icon = "mdi:lock"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_lock"
        self._attr_device_info = device.device_info
        device.register_state_callback(self._on_state_update)

    def _on_state_update(self) -> None:
        if self.hass is None:
            return
        self.async_write_ha_state()

    def _device_is_on(self) -> bool | None:
        return self._device.state.lock

    @property
    def available(self) -> bool:
        return self._device.available

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_switch(True, self._device.set_lock)

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_switch(False, self._device.set_lock)


class DiffuserScheduleSwitch(_PendingSwitch):
    """Program / schedule enabled switch (Scent Marketing AK V3 only).

    On V3 devices the program-enabled flag is independent of Power and
    Fan — a diffuser can be powered on with the program disabled, in
    which case it won't spray. On V2 devices the equivalent state is
    already covered by the Power switch, so this entity stays
    unavailable on V2 hardware.
    """

    _attr_has_entity_name = True
    _attr_name = "Program"
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_schedule"
        self._attr_device_info = device.device_info
        device.register_state_callback(self._on_state_update)

    def _on_state_update(self) -> None:
        if self.hass is None:
            return
        self.async_write_ha_state()

    def _device_is_on(self) -> bool | None:
        return self._device.state.schedule_enabled

    @property
    def available(self) -> bool:
        # V3-only: V2 devices have no separate program toggle.
        return self._device.available and self._device.protocol_is_v3

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_switch(True, self._device.set_schedule_enabled)

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_switch(False, self._device.set_schedule_enabled)


class DiffuserLampSwitch(_PendingSwitch):
    """Auxiliary LED / lamp switch (Scent Marketing AK lamp-bit, GW DP-11 light)."""

    _attr_has_entity_name = True
    _attr_name = "Lamp"
    _attr_icon = "mdi:lightbulb"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_lamp"
        self._attr_device_info = device.device_info
        device.register_state_callback(self._on_state_update)

    def _on_state_update(self) -> None:
        if self.hass is None:
            return
        self.async_write_ha_state()

    def _device_is_on(self) -> bool | None:
        return self._device.state.light_on

    @property
    def available(self) -> bool:
        return self._device.available

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_switch(True, self._device.set_lamp)

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_switch(False, self._device.set_lamp)


class DiffuserFanSwitch(_PendingSwitch):
    """Fan on/off switch (Aroma-Link only, requires Bluetooth)."""

    _attr_has_entity_name = True
    _attr_name = "Fan"
    _attr_icon = "mdi:fan"

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._is_cloud_only = entry.data.get("connection_mode") == "cloud"
        self._attr_unique_id = f"{device.unique_id}_fan"
        self._attr_device_info = device.device_info
        device.register_state_callback(self._on_state_update)

    def _on_state_update(self) -> None:
        if self.hass is None:
            return
        self.async_write_ha_state()

    def _device_is_on(self) -> bool | None:
        return self._device.state.fan

    @property
    def available(self) -> bool:
        if self._is_cloud_only:
            return False
        return self._device.connection_mode == "ble"

    @property
    def extra_state_attributes(self) -> dict:
        if self._is_cloud_only:
            return {"note": "Fan control requires Bluetooth connection"}
        return {}

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_switch(True, self._device.set_fan)

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_switch(False, self._device.set_fan)


class ScentTechTimerSwitch(ScentTechTimerEntity, _PendingSwitch):
    """Enable / disable one Scent Tech timer slot."""

    _attr_icon = "mdi:calendar-clock"

    def __init__(self, device: ScentDiffuserDevice, slot: int) -> None:
        super().__init__(device, slot, "enabled", "")

    def _device_is_on(self) -> bool | None:
        return self.timer.enabled if self.timer else None

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_switch(
            True, lambda on: self._async_set_timer_fields(enabled=on)
        )

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_switch(
            False, lambda on: self._async_set_timer_fields(enabled=on)
        )
