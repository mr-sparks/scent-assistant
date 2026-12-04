"""Offline regressions: reports read while connecting don't block a power command."""
import asyncio
import unittest
from unittest import mock

from tests.offline import MODULES


Device = MODULES.device.ScentDiffuserDevice
DeviceType = MODULES.const.DeviceType


class ConnectTimeReportTests(unittest.TestCase):
    def setUp(self):
        self.device = Device(
            ble_address="02:00:00:00:00:02",
            ble_name="Synthetic AK diffuser",
            device_type=DeviceType.SCENT_MARKETING_AK,
        )

    def run_power(self, on, during_connect=None, after_send=None):
        device = self.device

        async def connect():
            if during_connect:
                device._on_ble_notification(0, bytearray(during_connect))
            return True

        async def send(data):
            if after_send:
                device._on_ble_notification(0, bytearray(after_send))
            return True

        async def no_sleep(_seconds):
            return None

        with mock.patch.object(device, "_ble_connect", connect), \
                mock.patch.object(device, "_ble_send", send), \
                mock.patch.object(MODULES.device.asyncio, "sleep", no_sleep):
            return asyncio.run(device.set_power(on))

    def test_off_report_from_the_handshake_does_not_cancel_power_on(self):
        # V2 control mask 0x08: reserved bit only, unit off.
        self.assertTrue(self.run_power(True, during_connect=bytes.fromhex("4D08")))
        self.assertIs(self.device.state.power, True)
        self.assertEqual(self.device.state.phase, "idle")

    def test_report_after_the_write_still_wins(self):
        self.assertTrue(self.run_power(True, after_send=bytes.fromhex("4D08")))
        self.assertIs(self.device.state.power, False)

    def test_already_reported_phase_survives_power_on(self):
        self.device.state.power = True
        self.device.state.phase = "spraying"
        self.assertTrue(self.run_power(True))
        self.assertEqual(self.device.state.phase, "spraying")


if __name__ == "__main__":
    unittest.main()
