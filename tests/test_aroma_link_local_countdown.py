"""Offline tests for the Aroma-Link countdown carried forward between reads."""
import unittest
from unittest import mock

from tests.offline import MODULES


device_mod = MODULES.device
Device = device_mod.ScentDiffuserDevice
DeviceType = MODULES.const.DeviceType
advance = device_mod.advance_cycle


class AdvanceCycleTests(unittest.TestCase):
    def test_counts_down_inside_the_phase(self):
        self.assertEqual(advance("paused", 100, 15, 120, 40), ("paused", 60))

    def test_alternates_once_the_phase_is_over(self):
        # 10 s of spraying left, then 120 s pause, then 15 s spraying, ...
        self.assertEqual(advance("spraying", 10, 15, 120, 10), ("paused", 120))
        self.assertEqual(advance("spraying", 10, 15, 120, 50), ("paused", 80))
        self.assertEqual(advance("spraying", 10, 15, 120, 130), ("spraying", 15))
        self.assertEqual(advance("spraying", 10, 15, 120, 140), ("spraying", 5))
        self.assertEqual(advance("spraying", 10, 15, 120, 145), ("paused", 120))
        self.assertEqual(advance("paused", 30, 15, 120, 30 + 135 * 7 + 20), ("paused", 115))

    def test_without_durations_it_stops_at_zero(self):
        self.assertEqual(advance("spraying", 10, None, None, 25), ("spraying", 0))
        self.assertEqual(advance("paused", 10, 0, 120, 25), ("paused", 0))


class LocalCountdownTests(unittest.TestCase):
    def setUp(self):
        self.device = Device(
            ble_address="02:00:00:00:00:07",
            ble_name="Synthetic Aroma-Link diffuser",
            device_type=DeviceType.AROMA_LINK,
        )
        state = self.device.state
        state.power = True
        state.phase = "spraying"
        state.work_remaining = 10
        state.pause_remaining = 120
        state.work_seconds = 15
        state.pause_seconds = 120
        self.device._schedule_durations_read = True
        self.now = 1000.0
        patcher = mock.patch.object(device_mod.time, "monotonic", lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.device._cycle_set_anchor()

    def step(self, seconds):
        self.now += seconds
        return self.device._cycle_apply()

    def test_phase_and_countdown_follow_the_clock(self):
        state = self.device.state
        self.assertEqual(self.step(4), 6.5)
        self.assertEqual((state.phase, state.work_remaining), ("spraying", 6))
        self.assertEqual(self.step(6), 30.0)
        self.assertEqual((state.phase, state.pause_remaining), ("paused", 120))
        self.step(100)
        self.assertEqual((state.phase, state.pause_remaining), ("paused", 20))

    def test_listeners_hear_about_each_step(self):
        calls = []
        self.device.register_state_callback(lambda: calls.append(1))
        self.step(4)
        self.step(0)
        self.assertEqual(len(calls), 1)

    def test_stops_when_the_unit_is_off_or_the_report_is_old(self):
        self.device.state.power = False
        self.assertIsNone(self.step(4))
        self.device.state.power = True
        self.assertIsNone(self.step(2 * self.device.refresh_interval + 61))
        self.assertEqual(self.device.state.phase, "spraying")

    def test_stops_outside_the_schedule_window(self):
        state = self.device.state
        self.device._schedule_window_read = True
        state.start_hour, state.start_minute = 8, 0
        state.end_hour, state.end_minute = 20, 0
        late = device_mod.datetime(2026, 12, 4, 21, 0)
        with mock.patch.object(device_mod, "datetime") as fake:
            fake.now.return_value = late
            self.assertIsNone(self.step(4))

    def test_other_families_get_no_anchor(self):
        other = Device(
            ble_address="02:00:00:00:00:08",
            ble_name="Synthetic AK diffuser",
            device_type=DeviceType.SCENT_MARKETING_AK,
        )
        other.state.power = True
        other.state.phase = "spraying"
        other.state.work_remaining = 10
        other._cycle_set_anchor()
        self.assertIsNone(other._cycle_anchor)


if __name__ == "__main__":
    unittest.main()
