"""Offline regressions for the AI-Diffuser oil level HA follows."""
import unittest

from tests.offline import MODULES


Device = MODULES.device.ScentDiffuserDevice
DeviceType = MODULES.const.DeviceType


class OilGuardTests(unittest.TestCase):
    def setUp(self):
        self.device = Device(
            ble_address="02:00:00:00:00:03",
            ble_name="Synthetic AI-Diffuser",
            device_type=DeviceType.AI_DIFFUSER,
        )

    def report(self, value):
        updates = {"oil_current_ml": value}
        self.device._ai_oil_guard(updates)
        return updates["oil_current_ml"]

    def test_count_down_is_followed(self):
        self.assertEqual(self.report(100.0), 100.0)
        self.assertEqual(self.report(97.0), 97.0)
        self.assertEqual(self.device._ai_oil_tracked, 97.0)

    def test_first_rise_is_kept_out_and_teaches_the_saved_level(self):
        self.report(100.0)
        self.report(94.0)
        # The unit falls back to its saved level; HA keeps its own count.
        self.assertEqual(self.report(100.0), 94.0)
        self.assertEqual(self.device._ai_oil_saved, 100.0)
        # It keeps counting down from HA's level.
        self.assertEqual(self.report(98.0), 92.0)

    def test_app_refill_is_seen_once_the_saved_level_is_known(self):
        self.report(100.0)
        self.report(94.0)
        self.report(100.0)
        # A refill in the app to a different amount is not the saved level.
        self.assertEqual(self.report(500.0), 500.0)
        self.assertEqual(self.device._ai_oil_tracked, 500.0)
        self.assertEqual(self.device._ai_oil_saved, 500.0)

    def test_diagnostics_snapshot(self):
        data = self.device.ble_connect_diagnostics
        self.assertEqual(data, {"unreachable": False, "last_error": None})


if __name__ == "__main__":
    unittest.main()
