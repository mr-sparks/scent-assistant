"""AK V2 units with custom durations, and power through the enabled bit (#83)."""
import unittest

from tests.offline import MODULES


protocol_ble = MODULES.protocol_ble
Protocol = protocol_ble.ScentMarketingAkProtocol
ScheduleSlot = protocol_ble.ScheduleSlot

LOGIN_V2 = bytes([0x8F]) + b"OK_V2.0"
# Slot reads of the AE103 in #83: slot 1 enabled, grade 0 (custom), four
# grades, custom flag, and 0 s / 0 s stored as durations.
SLOT_1 = bytes.fromhex("83110000173B7F00040803E803E80000000000")
SLOT_2 = bytes.fromhex("83020000000000000408 03E803E80000000000".replace(" ", ""))


def logged_in(*frames):
    proto = Protocol()
    proto.parse_notification(LOGIN_V2)
    results = [proto.parse_notification(frame) for frame in frames]
    return proto, results


class ReadTests(unittest.TestCase):
    def test_slot_one_reports_capabilities_and_mode(self):
        proto, (result,) = logged_in(SLOT_1)
        self.assertTrue(proto.v2_custom_capable)
        self.assertEqual(proto.v2_max_grade, 4)
        self.assertIs(result["schedule_custom_mode"], True)
        self.assertEqual((result["start_hour"], result["end_hour"], result["end_minute"]), (0, 23, 59))
        self.assertIs(result["power"], True)
        # 0 s / 0 s is what the broken write left behind: not surfaced.
        self.assertNotIn("work_seconds", result)

    def test_durations_are_read_from_bytes_15_to_18(self):
        frame = bytearray(SLOT_1)
        frame[15:19] = bytes([0x00, 0x3C, 0x00, 0x78])
        _, (result,) = logged_in(bytes(frame))
        self.assertEqual((result["work_seconds"], result["pause_seconds"]), (60, 120))

    def test_a_grade_means_level_mode(self):
        frame = bytearray(SLOT_1)
        frame[7] = 3
        _, (result,) = logged_in(bytes(frame))
        self.assertIs(result["schedule_custom_mode"], False)
        self.assertEqual(result["intensity"], 3)

    def test_short_reply_of_a_unit_without_custom_durations(self):
        proto, (result,) = logged_in(bytes.fromhex("8311080016007F06"))
        self.assertFalse(proto.v2_custom_capable)
        self.assertNotIn("schedule_custom_mode", result)
        self.assertEqual(result["intensity"], 6)

    def test_no_enabled_slot_reads_as_off(self):
        frame = bytearray(SLOT_1)
        frame[1] = 0x01
        _, (first, second) = logged_in(bytes(frame), SLOT_2)
        self.assertIs(first["power"], False)
        self.assertEqual(first["phase"], "off")
        self.assertEqual(first["end_hour"], 23)
        self.assertIs(second["power"], False)

    def test_another_enabled_slot_keeps_the_unit_on(self):
        off = bytearray(SLOT_1)
        off[1] = 0x01
        other = bytearray(SLOT_1)
        other[1] = 0x13
        _, results = logged_in(bytes(other), bytes(off))
        self.assertIs(results[0]["power"], True)
        self.assertNotIn("power", results[1])


class WriteTests(unittest.TestCase):
    def slot(self, **kwargs):
        values = dict(start_hour=0, start_minute=0, end_hour=23, end_minute=59,
                      enabled=True, work_seconds=60, pause_seconds=120)
        values.update(kwargs)
        return ScheduleSlot(**values)

    def test_custom_frame_carries_the_durations(self):
        proto, _ = logged_in(SLOT_1)
        frame = proto.build_schedule(self.slot(), weekday_mask=0x7F, intensity=0, custom_mode=True)
        self.assertEqual(frame.hex(), "03110000173b7f0000000000000000003c0078")

    def test_level_frame_keeps_a_grade_within_the_table(self):
        proto, _ = logged_in(SLOT_1)
        frame = proto.build_schedule(self.slot(), weekday_mask=0x7F, intensity=9, custom_mode=False)
        self.assertEqual(len(frame), 19)
        self.assertEqual(frame[7], 4)
        frame = proto.build_schedule(self.slot(), weekday_mask=0x7F, intensity=0, custom_mode=False)
        self.assertEqual(frame[7], 1)

    def test_units_without_the_flag_get_the_frame_they_always_got(self):
        proto, _ = logged_in(bytes.fromhex("8311080016007F06"))
        frame = proto.build_schedule(
            self.slot(start_hour=8, end_hour=22, end_minute=0), weekday_mask=0x7F, intensity=6,
        )
        self.assertEqual(frame.hex(), "0311080016007f060000000000000000")

    def test_slot_index_is_written(self):
        proto, _ = logged_in(SLOT_1)
        frame = proto.build_schedule(self.slot(), weekday_mask=0x7F, intensity=0, index=3)
        self.assertEqual(frame[1], 0x13)

    def test_power_off_clears_every_enabled_slot(self):
        other = bytearray(SLOT_1)
        other[1] = 0x13
        other[15:19] = bytes([0x00, 0x1E, 0x01, 0x2C])
        proto, _ = logged_in(SLOT_1, SLOT_2, bytes(other))
        frames = proto.build_v2_power_schedules(False)
        self.assertEqual([f[1] for f in frames], [0x01, 0x03])
        # Stored values go back as read; the 0/0 slot gets the defaults.
        self.assertEqual(frames[0].hex(), "03010000173b7f0000000000000000000a0078")
        self.assertEqual(frames[1][15:].hex(), "001e012c")
        self.assertEqual(proto.build_v2_power_schedules(False), [])

    def test_power_on_enables_the_managed_slot_only(self):
        off = bytearray(SLOT_1)
        off[1] = 0x01
        proto, _ = logged_in(bytes(off), SLOT_2)
        frames = proto.build_v2_power_schedules(True, 1)
        self.assertEqual([f[1] for f in frames], [0x11])

    def test_no_schedule_frames_on_v3_or_before_login(self):
        proto = Protocol()
        self.assertEqual(proto.build_v2_power_schedules(False), [])
        proto.parse_notification(bytes([0x8F]) + b"OK_V3.0")
        self.assertEqual(proto.build_v2_power_schedules(False), [])


if __name__ == "__main__":
    unittest.main()
