"""Offline Aroma-Link week verification using synthetic protocol reports."""
import unittest

from tests.offline import MODULES


Protocol = MODULES.protocol_ble.AromaLinkBleProtocol
QUERY = bytes((MODULES.const.AL_CMD_QUERY, MODULES.const.AL_SUB_QUERY_SCHEDULES))


def synthetic_week():
    """Seven distinct days of five 9-byte slots, including disabled raw values."""
    return b"".join(
        bytes((8 + slot, day, 15 + slot, day, 0x32 if slot < 2 else 0x70,
               0, 10 + day + slot, 0, 130 + day + slot))
        for day in range(7) for slot in range(5)
    )


def read_packet(protocol, packet):
    """Deliver fragmented reports through the real parser."""
    outputs = [protocol.parse_notification(packet[i:i + 20])
               for i in range(0, len(packet), 20)]
    return outputs[-1]


class AromaLinkWeekTests(unittest.TestCase):
    def setUp(self):
        self.protocol = Protocol()
        self.expected = synthetic_week()

    def fresh_report(self, week):
        return read_packet(self.protocol, self.protocol._build_packet(QUERY + week))

    def test_complete_fragmented_report_preserves_all_35_slots(self):
        report = self.fresh_report(self.expected)
        self.assertEqual(report["week_schedule_bytes"], self.expected)
        self.assertTrue(Protocol.week_schedule_matches(report, self.expected))
        self.assertEqual([len(day) for day in report["week_slots"]], [5] * 7)

    def test_changed_target_and_untouched_records_cannot_confirm(self):
        for offset in (0, 5, 9 + 7, 45 * 6 + 8):
            with self.subTest(offset=offset):
                actual = bytearray(self.expected)
                actual[offset] ^= 1
                self.assertFalse(Protocol.week_schedule_matches(
                    self.fresh_report(bytes(actual)), self.expected,
                ))

    def test_flag_bits_are_compared_without_normalization(self):
        for offset, bit in ((4, 0x01), (4, 0x10), (9 * 3 + 4, 0x08)):
            with self.subTest(offset=offset, bit=bit):
                actual = bytearray(self.expected)
                actual[offset] ^= bit
                self.assertFalse(Protocol.week_schedule_matches(
                    self.fresh_report(bytes(actual)), self.expected,
                ))

    def test_length_must_be_exact(self):
        for week in (self.expected[:-1], self.expected + b"|"):
            with self.subTest(length=len(week)):
                self.assertFalse(Protocol.week_schedule_matches(
                    self.fresh_report(week), self.expected,
                ))
        good = self.fresh_report(self.expected)
        self.assertFalse(Protocol.week_schedule_matches(good, self.expected[:-1]))
        self.assertFalse(Protocol.week_schedule_matches(good, self.expected + b"|"))

    def test_bad_checksum_truncated_frame_and_other_register_never_confirm(self):
        good = self.protocol._build_packet(QUERY + self.expected)
        bad_checksum = good[:3] + bytes((good[3] ^ 1,)) + good[4:]
        other = self.protocol._build_packet(
            bytes((MODULES.const.AL_CMD_QUERY, MODULES.const.AL_SUB_WORK_FREQUENCY,
                   0, 0, 10, 0, 120, 0x31)))
        for bad in (bad_checksum, good[:-20], other):
            with self.subTest(length=len(bad)):
                self.assertFalse(Protocol.week_schedule_matches(
                    read_packet(self.protocol, bad), self.expected,
                ))

    def test_legacy_bare_report_remains_visible_but_unverified(self):
        report = self.protocol.parse_notification(QUERY + self.expected)
        self.assertIn("week_slots", report)
        self.assertNotIn("week_schedule_bytes", report)
        self.assertFalse(Protocol.week_schedule_matches(report, self.expected))


class AromaLinkVerifiedWriteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        self.device = MODULES.device.ScentDiffuserDevice(
            ble_address="02:00:00:00:00:07", ble_name="Synthetic Aroma-Link",
            device_type=MODULES.const.DeviceType.AROMA_LINK,
        )
        self.protocol = self.device._protocol
        self.device._ble_client = SimpleNamespace(is_connected=True)
        self.device._ble_notify_subscribed = True
        self.device._ble_connect = AsyncMock(return_value=True)
        self.device._ble_send = AsyncMock(side_effect=self.send)
        self.device._ble_execute = AsyncMock(side_effect=self.write)
        self.original = synthetic_week()
        self.week = bytearray(self.original)
        self.reads = 0
        self.writes = []
        self.missing_read = None
        self.corrupt_read = None
        self.reject_write = False
        self.damage_untouched = False
        timeout = patch.object(MODULES.device, "AL_WEEK_REPLY_TIMEOUT", 0.03)
        timeout.start()
        self.addCleanup(timeout.stop)

    def deliver(self, week, *, bad_checksum=False):
        frame = self.protocol._build_packet(QUERY + week)
        if bad_checksum:
            frame = frame[:3] + bytes([frame[3] ^ 1]) + frame[4:]
        for offset in range(0, len(frame), 20):
            self.device._on_ble_notification(0, bytearray(frame[offset:offset + 20]))

    async def send(self, frame):
        self.assertEqual(frame, self.protocol.build_week_schedule_query())
        self.reads += 1
        if self.reads != self.missing_read:
            self.deliver(bytes(self.week), bad_checksum=self.reads == self.corrupt_read)
        return True

    async def write(self, frame):
        self.assertEqual(frame[4:6], bytes((
            MODULES.const.AL_CMD_WRITE, MODULES.const.AL_SUB_SCHEDULE,
        )))
        mask, records = frame[6], frame[7:-3]
        self.assertEqual(len(records), 45)
        self.writes.append((mask, records))
        if self.reject_write:
            return False
        for day in range(7):
            if mask & (1 << day):
                self.week[day * 45:day * 45 + 45] = records
        if self.damage_untouched:
            self.week[315 - 1] ^= 1
        return True

    async def test_partial_edit_preserves_every_other_byte(self):
        self.assertTrue(await self.device.save_verified_aroma_week(0b101, work_seconds=258))
        expected = bytearray(self.original)
        for day in (0, 2):
            expected[day * 45 + 5:day * 45 + 7] = b"\x01\x02"
        self.assertEqual(self.week, expected)
        self.assertEqual([mask for mask, _ in self.writes], [1, 4])
        self.assertEqual(self.reads, 2)

    async def test_no_fresh_baseline_does_not_write_even_with_cached_week(self):
        self.deliver(self.original)
        self.missing_read = 1
        self.assertFalse(await self.device.save_verified_aroma_week(1, work_seconds=41))
        self.assertEqual(self.writes, [])

    async def test_bad_baseline_does_not_write(self):
        self.corrupt_read = 1
        self.assertFalse(await self.device.save_verified_aroma_week(1, work_seconds=41))
        self.assertEqual(self.writes, [])

    async def test_no_fresh_readback_does_not_claim_success(self):
        self.missing_read = 2
        with self.assertRaisesRegex(MODULES.device.HomeAssistantError, "verification failed"):
            await self.device.save_verified_aroma_week(1, work_seconds=41)
        self.assertEqual(len(self.writes), 1)

    async def test_damage_to_untouched_slot_does_not_claim_success(self):
        self.damage_untouched = True
        with self.assertRaisesRegex(MODULES.device.HomeAssistantError, "verification failed"):
            await self.device.save_verified_aroma_week(1, work_seconds=41)

    async def test_rejection_stops_later_days_without_retry(self):
        self.reject_write = True
        with self.assertRaisesRegex(MODULES.device.HomeAssistantError, "verification failed"):
            await self.device.save_verified_aroma_week(0b101, work_seconds=41)
        self.assertEqual(self.reads, 1)
        self.assertEqual(len(self.writes), 1)

    async def test_invalid_time_for_any_day_stops_before_writing(self):
        with self.assertRaisesRegex(MODULES.device.HomeAssistantError, "after end time"):
            await self.device.save_verified_aroma_week(0b101, start_time=(20, 0))
        self.assertEqual(self.writes, [])

    async def test_noop_edit_reads_but_does_not_write(self):
        self.assertTrue(await self.device.save_verified_aroma_week(1, work_seconds=10))
        self.assertEqual(self.reads, 1)
        self.assertEqual(self.writes, [])
