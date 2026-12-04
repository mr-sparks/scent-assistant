"""Offline regressions: Aromasound mist writes start from the unit's own settings."""
import asyncio
import unittest
from unittest import mock

from tests.offline import MODULES


Device = MODULES.device.ScentDiffuserDevice
DeviceType = MODULES.const.DeviceType
HomeAssistantError = MODULES.device.HomeAssistantError


class ReadBeforeMistWriteTests(unittest.TestCase):
    def setUp(self):
        self.device = Device(
            ble_address="02:00:00:00:00:04",
            ble_name="Lilywood-ble",
            device_type=DeviceType.AROMASOUND,
        )
        self.sent = []

    def run_call(self, coro_factory, reply=None):
        device = self.device
        query = device._protocol.build_query()

        async def connect():
            return True

        async def send(data):
            self.sent.append(bytes(data))
            if reply is not None and bytes(data) == query:
                device._on_ble_notification(0, bytearray(reply))
            return True

        async def no_sleep(_seconds):
            return None

        with mock.patch.object(device, "_last_seen_hint", lambda: ""), \
                mock.patch.object(device, "_ble_connect", connect), \
                mock.patch.object(device, "_ble_send", send), \
                mock.patch.object(MODULES.device.asyncio, "sleep", no_sleep):
            return asyncio.run(coro_factory())

    def mist_frames(self):
        return [f for f in self.sent if f[1] == 0xF7]

    def test_power_on_keeps_the_units_intensity_timer_and_mode(self):
        # Unit: level 4, off, 2 h timer, intermittent.
        reply = bytes.fromhex("BBFB0400030100 00".replace(" ", ""))
        self.assertTrue(self.run_call(lambda: self.device.set_power(True), reply))
        self.assertEqual(self.mist_frames()[0][:6], bytes.fromhex("AAF704010301"))

    def test_timer_change_does_not_switch_a_running_mist_off(self):
        reply = bytes.fromhex("BBFB0401000000")
        self.assertTrue(self.run_call(lambda: self.device.set_mist(timer=1), reply))
        self.assertEqual(self.mist_frames()[0][:6], bytes.fromhex("AAF704010100"))

    def test_mist_change_is_refused_while_the_state_is_unread(self):
        with self.assertRaises(HomeAssistantError):
            self.run_call(lambda: self.device.set_mist(timer=1))
        self.assertEqual(self.mist_frames(), [])


if __name__ == "__main__":
    unittest.main()
