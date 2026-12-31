"""Regressions for the Scent-B05P head selection and read-back."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from tests.offline import MODULES, BleakError, HomeAssistantError
from tests.test_scent_tech_timers import timer_table


def make_device(name="Scent-B05P-TEST"):
    return MODULES.device.ScentDiffuserDevice(
        ble_address="02:00:00:00:00:01",
        ble_name=name,
        device_type=MODULES.const.DeviceType.SCENT_TECH,
    )


def state_payload(right, power=True, size=39):
    data = bytearray(size)
    data[4] = (0x40 if right else 0) | bool(power)
    return bytes(data)


class ScentTechAtomizerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.device = make_device()
        self.protocol = self.device._protocol
        self.device._ble_connect = AsyncMock(return_value=True)
        self.device._ble_send = AsyncMock()
        self.device._teardown_ble_client = AsyncMock()
        self.enterContext(patch.object(MODULES.device, "SCENT_TECH_REPLY_TIMEOUT", 0.02))

    def notify(self, command, data):
        self.device._on_ble_notification(0, bytearray(self.protocol._frame(command, data)))

    def test_hardware_verified_commands(self):
        self.assertEqual(self.protocol.build_select_atomizer("Left").hex(), "55aa0407170000df5a")
        self.assertEqual(self.protocol.build_select_atomizer("Right").hex(), "55aa0407170100de5a")
        with self.assertRaises(ValueError):
            self.protocol.build_select_atomizer("Both")

    def test_power_and_head_decode_independently_for_verified_profile(self):
        frame = self.protocol._frame(0x21, state_payload(True, power=False))
        self.assertEqual(self.protocol.parse_notification(frame[:20]), {})
        self.assertEqual(self.protocol.parse_notification(frame[20:]), {
            "power": False, "phase": "off", "active_fragrance": "Right",
            "active_fragrance_frame_offset": 0,
        })
        self.assertEqual(self.protocol.parse_notification(
            self.protocol._frame(0x21, state_payload(False))
        )["active_fragrance"], "Left")
        for protocol, payload in (
            (self.protocol, state_payload(True, size=18)),
            (make_device("Scent-B04P-TEST")._protocol, state_payload(True)),
        ):
            values = protocol.parse_notification(protocol._frame(0x21, payload))
            self.assertTrue(values["power"])
            self.assertNotIn("active_fragrance", values)

    async def test_platform_select_requires_a_matching_report_and_preserves_schedules(self):
        device = self.device
        device.state.timer_slots = timer_table()
        before = dict(device.state.timer_slots)
        entities = []
        entry = SimpleNamespace(entry_id="test")
        hass = SimpleNamespace(data={MODULES.const.DOMAIN: {"test": device}})
        await MODULES.select.async_setup_entry(hass, entry, entities.extend)
        selector, = [e for e in entities if isinstance(e, MODULES.select.ActiveFragranceSelect)]
        self.assertIsNone(selector.current_option)

        async def send(frame):
            self.assertEqual(frame, self.protocol.build_select_atomizer("Right"))
            self.notify(0x87, b"\x00")
            self.notify(0x21, state_payload(False))
            self.notify(0x21, state_payload(True))
            return True

        device._ble_send.side_effect = send
        await selector.async_select_option("Right")
        self.assertEqual(selector.current_option, "Right")
        self.assertEqual(device.state.timer_slots, before)
        device._ble_send.assert_awaited_once()

    async def test_acknowledgement_without_fresh_status_does_not_succeed(self):
        self.notify(0x21, state_payload(True))
        async def send(frame):
            self.notify(0x87, b"\x00")
            return True
        self.device._ble_send.side_effect = send
        selector = MODULES.select.ActiveFragranceSelect(self.device)
        with self.assertRaises(HomeAssistantError):
            await selector.async_select_option("Right")
        self.device._ble_send.assert_awaited_once()
        self.assertFalse(self.device._timer_write_lock.locked())

    async def test_status_started_before_write_does_not_confirm_selection(self):
        frame = self.protocol._frame(0x21, state_payload(True))
        self.device._on_ble_notification(0, bytearray(frame[:20]))

        async def send(command):
            self.device._on_ble_notification(0, bytearray(frame[20:]))
            self.notify(0x87, b"\x00")
            return True

        self.device._ble_send.side_effect = send
        self.assertFalse(await self.device.set_active_fragrance("Right"))
        self.assertEqual(self.device.state.active_fragrance, "Right")

    async def test_fresh_status_after_stale_fragment_confirms_selection(self):
        stale_frame = self.protocol._frame(0x21, state_payload(False))
        fresh_frame = self.protocol._frame(0x21, state_payload(True))
        self.device._on_ble_notification(0, bytearray(stale_frame[:1]))

        async def send(command):
            self.device._on_ble_notification(0, bytearray(stale_frame[1:] + fresh_frame[:20]))
            self.device._on_ble_notification(0, bytearray(fresh_frame[20:]))
            return True

        self.device._ble_send.side_effect = send
        self.assertTrue(await self.device.set_active_fragrance("Right"))

    async def test_unverified_model_does_not_expose_head_selection(self):
        device = make_device("Scent-B04P-TEST")
        entry = SimpleNamespace(entry_id="test")
        hass = SimpleNamespace(data={MODULES.const.DOMAIN: {"test": device}})
        entities = []
        await MODULES.select.async_setup_entry(hass, entry, entities.extend)
        self.assertEqual(len(entities), 5)
        self.assertFalse(await device.set_active_fragrance("Right"))

    async def test_transport_error_releases_connection(self):
        self.device._ble_send.side_effect = BleakError("synthetic write failure")
        self.assertFalse(await self.device.set_active_fragrance("Right"))
        self.device._teardown_ble_client.assert_awaited_once_with(reason="write-failure")
        self.assertFalse(self.device._timer_write_lock.locked())
