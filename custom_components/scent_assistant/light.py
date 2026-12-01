"""Light entities for Scent Diffuser (Scentiment RGB LED, Aromasound lamp)."""
from __future__ import annotations

import logging

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_RGB_COLOR,
    ATTR_WHITE,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, DeviceType
from .device import ScentDiffuserDevice

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up light entities."""
    device: ScentDiffuserDevice = hass.data[DOMAIN][entry.entry_id]
    if device.device_type == DeviceType.SCENTIMENT:
        async_add_entities([ScentimentRgbLight(device, entry)])
    elif device.device_type == DeviceType.AROMASOUND:
        async_add_entities([AromasoundLight(device, entry)])


class ScentimentRgbLight(LightEntity):
    """RGB LED on the Scentiment Diffuser Air 2."""

    _attr_has_entity_name = True
    _attr_name = "LED"
    _attr_icon = "mdi:led-on"
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_led"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device.unique_id)},
        }
        device.register_state_callback(self._on_state_update)

    def _on_state_update(self) -> None:
        if self.hass is None:
            return
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool | None:
        return self._device.state.rgb_on

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        return self._device.state.rgb_color

    @property
    def available(self) -> bool:
        return self._device.available

    async def async_turn_on(self, **kwargs) -> None:
        rgb = kwargs.get(ATTR_RGB_COLOR)
        if rgb is not None:
            await self._device.set_rgb_color(rgb[0], rgb[1], rgb[2])
        # Always make sure the LED itself is on after a color change.
        await self._device.set_rgb_led(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._device.set_rgb_led(False)


class AromasoundLight(LightEntity):
    """Aromasound lamp: RGB colour or warm white, one at a time.

    HA's WHITE colour mode maps to the warm-white LED; its brightness is
    sent as F6 (20-255). In RGB mode the brightness is F5 (0-100, Kumo 0-80).
    """

    _attr_has_entity_name = True
    _attr_name = "Light"
    _attr_icon = "mdi:lamp"
    _attr_supported_color_modes = {ColorMode.RGB, ColorMode.WHITE}

    def __init__(self, device: ScentDiffuserDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_unique_id = f"{device.unique_id}_light"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device.unique_id)},
        }
        device.register_state_callback(self._on_state_update)

    def _on_state_update(self) -> None:
        if self.hass is None:
            return
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self._device.available

    @property
    def is_on(self) -> bool | None:
        return self._device.state.rgb_on

    @property
    def color_mode(self) -> ColorMode:
        return ColorMode.WHITE if self._device.state.light_color_mode is False else ColorMode.RGB

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        return self._device.state.rgb_color

    @property
    def brightness(self) -> int | None:
        state = self._device.state
        if state.light_color_mode is False:
            return state.warm_brightness
        if state.color_brightness is None:
            return None
        top = self._device.aromasound_model.color_brightness_max
        return round(min(state.color_brightness, top) * 255 / top)

    async def async_turn_on(self, **kwargs) -> None:
        color_mode = None
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if ATTR_WHITE in kwargs:
            color_mode = False
            brightness = kwargs[ATTR_WHITE]
        elif ATTR_RGB_COLOR in kwargs:
            color_mode = True
        if not await self._device.set_aromasound_light(
            True,
            color_mode=color_mode,
            rgb=kwargs.get(ATTR_RGB_COLOR),
            brightness=brightness,
        ):
            raise HomeAssistantError(f"Couldn't turn on the light of {self._device.name}")

    async def async_turn_off(self, **kwargs) -> None:
        if not await self._device.set_aromasound_light(False):
            raise HomeAssistantError(f"Couldn't turn off the light of {self._device.name}")
