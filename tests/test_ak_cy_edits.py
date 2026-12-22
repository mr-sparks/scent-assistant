"""AK units with CY firmware: reported limits and single-field slot edits.

Frames as captured on an HLS450+ and from the A305M of #69.
"""
import unittest

from tests.offline import MODULES


protocol_ble = MODULES.protocol_ble
const = MODULES.const
Protocol = protocol_ble.ScentMarketingAkProtocol

LOGIN_CY = bytes.fromhex("8f43595f56332e30484c3031014542")
LIMITS = bytes.fromhex("46040003000f002d03840100")
SLOT_4 = bytes.fromhex("4a010201040403090016007f0101000f00d2")


def logged_in(*frames):
    proto = Protocol()
    proto.parse_notification(LOGIN_CY)
    for frame in frames:
        proto.parse_notification(frame)
    return proto


class LimitTests(unittest.TestCase):
    def test_hls450(self):
        limits = logged_in(LIMITS).limits
        self.assertEqual((limits.levels, limits.work, limits.pause), (4, (3, 15), (45, 900)))

    def test_a305m(self):
        limits = logged_in(bytes.fromhex("4614000501f4000501f40100")).limits
        self.assertEqual((limits.levels, limits.work, limits.pause), (20, (5, 500), (5, 500)))

    def test_nonsense_is_ignored(self):
        for frame in ("46000003000f002d03840100", "46040003", "46040003000f0384002d0100"):
            self.assertIsNone(logged_in(bytes.fromhex(frame)).limits, frame)


class EditTests(unittest.TestCase):
    def edit(self, _slot=SLOT_4, **changes):
        return logged_in(LIMITS, _slot).build_cy_edit(4, **changes).hex()

    def test_no_change_only_drops_the_running_flag(self):
        self.assertEqual(self.edit(), "2a010201000403090016007f0101000f00d2")

    def test_each_field_changes_its_own_bytes(self):
        for changes, expected in (
            ({"enabled": False}, "2a010201000401090016007f0101000f00d2"),
            ({"start": (8, 5)}, "2a010201000403080516007f0101000f00d2"),
            ({"end": (21, 30)}, "2a01020100040309" + "00151e7f0101000f00d2"),
            ({"weekday_mask": 0x3E}, "2a010201000403090016003e0101000f00d2"),
            ({"level": 3, "custom_mode": False}, "2a010201000403090016007f0003000f00d2"),
            ({"work_seconds": 10}, "2a010201000403090016007f0101000a00d2"),
            ({"pause_seconds": 900}, "2a010201000403090016007f0101000f0384"),
        ):
            self.assertEqual(self.edit(**changes), expected, changes)

    def test_unknown_bit_of_the_enable_byte_survives(self):
        slot = bytearray(SLOT_4)
        slot[6] = 0x07
        self.assertEqual(self.edit(bytes(slot), enabled=False)[12:14], "05")
        self.assertEqual(self.edit(bytes(slot), enabled=True)[12:14], "07")

    def test_the_fan_stop_is_only_cleared_on_request(self):
        slot = bytearray(SLOT_4)
        slot[3] = 0x02
        self.assertEqual(self.edit(bytes(slot))[6:8], "02")
        self.assertEqual(self.edit(bytes(slot), clear_stop=True)[6:8], "01")
        self.assertEqual(self.edit(clear_stop=True)[6:8], "01")

    def test_stored_values_out_of_range_are_clamped_for_the_active_mode(self):
        slot = bytearray(SLOT_4)
        slot[13:18] = bytes.fromhex("09001e0014")  # level 9, 30 s / 20 s
        self.assertEqual(self.edit(bytes(slot))[26:], "09" + "000f002d")
        self.assertEqual(self.edit(bytes(slot), custom_mode=False)[26:], "04" + "001e0014")

    def test_an_unread_slot_gives_no_frame(self):
        proto = logged_in(LIMITS, SLOT_4)
        self.assertIsNone(proto.build_cy_edit(5, enabled=True))
        proto.reset_login_state()  # new connection: read again first
        self.assertIsNone(proto.build_cy_edit(4, enabled=True))
        self.assertIsNotNone(proto.limits)


    def test_a_slot_never_programmed_gets_days_and_hours(self):
        empty = bytes.fromhex("4a01020104040400000000000001000f00d2")
        self.assertEqual(self.edit(empty, enabled=True), "2a0102010004070000173b7f0001000f00d2")
        self.assertEqual(self.edit(empty, start=(8, 0))[14:24], "0800173b7f")

    def test_the_fan_frame_does_not_depend_on_the_last_login(self):
        proto = logged_in(SLOT_4)
        proto.reset_login_state()  # login written, reply lost
        self.assertEqual(proto.build_fan(True).hex(), "2a01020300")
        self.assertEqual(proto.build_fan(False).hex(), "2a01020200")


class OilTests(unittest.TestCase):
    def test_refill_frame_matches_the_app_capture(self):
        # @Mins95's V3 capture in #18: 500 and 592 of 850 ml.
        proto = Protocol()
        self.assertEqual(proto.build_oil_level(850, 500).hex(), "2b00035201f4")
        self.assertEqual(proto.build_oil_level(850, 592).hex(), "2b0003520250")

    def test_only_the_first_pump_counts(self):
        # One block per pump would be: ours, then two others.
        proto = logged_in(*(bytes.fromhex(f"4b{i}0064{level}") for i, level in (
            ("00", "0050"), ("01", "0010"), ("00", "0020"),
        )))
        self.assertEqual(proto.cy_oil, (100, 80))

    def test_the_level_counts_per_connection(self):
        proto = logged_in(bytes.fromhex("4b0000640050"))
        self.assertEqual(proto.cy_oil, (100, 80))
        proto.reset_login_state()
        self.assertIsNone(proto.cy_oil)


class DayMaskTests(unittest.TestCase):
    def test_monday_first_to_sunday_first(self):
        for day, ak_bit in (
            (const.WEEKDAY_SUN, 0), (const.WEEKDAY_MON, 1), (const.WEEKDAY_TUE, 2),
            (const.WEEKDAY_WED, 3), (const.WEEKDAY_THU, 4), (const.WEEKDAY_FRI, 5),
            (const.WEEKDAY_SAT, 6),
        ):
            self.assertEqual(const.ak_day_mask(day), 1 << ak_bit)
        self.assertEqual(const.ak_day_mask(0x7F), 0x7F)

    def test_there_and_back(self):
        for mask in range(0x80):
            self.assertEqual(const.weekday_mask_from_ak(const.ak_day_mask(mask)), mask)


if __name__ == "__main__":
    unittest.main()
