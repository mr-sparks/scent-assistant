"""Offline tests for the optional oil estimate."""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
import unittest

from tests.offline import MODULES


oil = MODULES.estimated_oil
const = MODULES.const
Device = MODULES.device.ScentDiffuserDevice
DeviceType = const.DeviceType

MONDAY_NOON = datetime(2026, 12, 7, 12, 0).astimezone()


class ScheduleMathTests(unittest.TestCase):
    def test_only_time_inside_the_window_counts(self):
        seconds = oil.scheduled_seconds_between(
            MONDAY_NOON.replace(hour=7), MONDAY_NOON.replace(hour=10), 8 * 60, 20 * 60,
        )
        self.assertEqual(seconds, 2 * 3600)

    def test_window_across_midnight(self):
        start = MONDAY_NOON.replace(hour=21)
        seconds = oil.scheduled_seconds_between(start, start + timedelta(hours=6), 22 * 60, 2 * 60)
        self.assertEqual(seconds, 4 * 3600)

    def test_weekday_mask(self):
        # Mask bit 0 = Monday. A Tuesday-only schedule uses nothing on Monday.
        seconds = oil.scheduled_seconds_between(
            MONDAY_NOON, MONDAY_NOON + timedelta(hours=1), 0, 23 * 60 + 59, weekday_mask=0b10,
        )
        self.assertEqual(seconds, 0)

    def test_duty_cycle_scales_the_rate(self):
        left = oil.estimate_consumption_ml(
            remaining_ml=100.0, start=MONDAY_NOON, end=MONDAY_NOON + timedelta(hours=2),
            is_on=True, schedule_enabled=True, start_minute=0, end_minute=1439,
            work_seconds=30, pause_seconds=90, full_duty_consumption_mlh=4.0,
        )
        # 2 h at 4 mL/h and a quarter of the time spraying = 2 mL.
        self.assertAlmostEqual(left, 98.0)


class EstimatorStateTests(unittest.TestCase):
    def make(self, device_type=DeviceType.TUYA_BLE):
        device = Device(
            ble_address="02:00:00:00:00:09", ble_name="Synthetic diffuser",
            device_type=device_type,
        )
        state = device.state
        state.power = True
        state.start_hour, state.start_minute = 0, 0
        state.end_hour, state.end_minute = 23, 59
        state.work_seconds, state.pause_seconds = 30, 90
        entry = SimpleNamespace(entry_id="entry-1", options={
            const.CONF_OIL_ESTIMATION_ENABLED: True,
            const.CONF_OIL_BOTTLE_CAPACITY_ML: 500.0,
            const.CONF_OIL_FULL_DUTY_MLH: 4.0,
            const.CONF_OIL_LOW_THRESHOLD_PERCENT: 10.0,
        })
        estimator = oil.OilEstimator(None, device, entry)
        asyncio.run(estimator.async_load())
        estimator.last_update = MONDAY_NOON
        return device, estimator

    def advance(self, estimator, hours=2):
        asyncio.run(estimator.async_advance(MONDAY_NOON + timedelta(hours=hours)))
        return round(estimator.remaining_ml, 3)

    def test_counts_while_on(self):
        _, estimator = self.make()
        self.assertEqual(self.advance(estimator), 498.0)
        self.assertIsNone(estimator.idle_reason)

    def test_a_missing_program_flag_counts_as_running(self):
        device, estimator = self.make()
        self.assertIsNone(device.state.schedule_enabled)
        self.assertEqual(self.advance(estimator), 498.0)

    def test_nothing_is_counted_while_off_disabled_or_unknown(self):
        for change, reason in (
            (lambda s: setattr(s, "power", False), "off"),
            (lambda s: setattr(s, "power", None), "power state unknown"),
            (lambda s: setattr(s, "schedule_enabled", False), "schedule disabled"),
            (lambda s: setattr(s, "work_seconds", 0), "work/pause durations not known"),
        ):
            with self.subTest(reason=reason):
                device, estimator = self.make()
                change(device.state)
                self.assertEqual(self.advance(estimator), 500.0)
                self.assertEqual(estimator.idle_reason, reason)

    def test_level_mode_uses_the_grade_table(self):
        device, estimator = self.make(DeviceType.SCENT_MARKETING_AK)
        state = device.state
        state.schedule_custom_mode = False
        state.intensity = 2
        state.grade_table = [(15, 300), (60, 60)]
        # Grade 2 sprays half the time: 2 h at 4 mL/h = 4 mL.
        self.assertEqual(self.advance(estimator), 496.0)
        state.grade_table = []
        estimator.last_update = MONDAY_NOON
        self.assertEqual(self.advance(estimator), 496.0)
        self.assertEqual(estimator.idle_reason, "work/pause durations not known")

    def test_refill_and_low_sensor(self):
        _, estimator = self.make()
        asyncio.run(estimator.async_set_remaining(40.0))
        by_type = {type(e).__name__: e for e in estimator.entities()}
        self.assertTrue(by_type["EstimatedLowOilBinarySensor"].is_on)
        self.assertEqual(by_type["EstimatedOilSensor"].native_value, 40.0)
        asyncio.run(estimator.async_refill())
        self.assertEqual(estimator.remaining_ml, 500.0)
        self.assertFalse(by_type["EstimatedLowOilBinarySensor"].is_on)

    def test_no_entities_while_disabled(self):
        _, estimator = self.make()
        estimator.enabled = False
        self.assertEqual(estimator.entities(), [])


if __name__ == "__main__":
    unittest.main()
