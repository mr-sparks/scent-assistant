"""Offline tests for the AFT Aroma (AF-05S) managed schedule slot."""
import asyncio
import unittest
from unittest import mock

from tests.offline import MODULES

proto_mod = MODULES.protocol_ble
const = MODULES.const
Device = MODULES.device.ScentDiffuserDevice
HomeAssistantError = MODULES.device.HomeAssistantError


def slot_frame(slot, enabled, start=(8, 0), end=(20, 0), work=3, pause=24, mask=0x7F):
    body = bytes([0xCC, 0x02, 9, slot, *start, *end, work, pause, mask, 1 if enabled else 0])
    return body + bytes([sum(body) & 0xFF])


class ManagedSlotTests(unittest.TestCase):
    def setUp(self):
        self.proto = proto_mod.AftAromaProtocol()
        self.slot = proto_mod.ScheduleSlot(
            start_hour=9, start_minute=0, end_hour=18, end_minute=0,
            enabled=True, work_seconds=15, pause_seconds=120,
        )

    def test_no_schedule_frame_before_the_slots_are_read(self):
        with self.assertRaises(ValueError):
            self.proto.build_schedule(self.slot)
        self.assertIsNone(self.proto.managed_slot)

    def test_partial_read_does_not_fix_a_slot(self):
        for index in (1, 2, 3):
            updates = self.proto.parse_notification(slot_frame(index, index == 2))
            self.assertNotIn("aft_managed_slot", updates)
        self.assertIsNone(self.proto.managed_slot)

    def test_first_enabled_slot_is_chosen_after_a_full_read(self):
        updates = {}
        for index in (1, 2, 3, 4):
            updates = self.proto.parse_notification(slot_frame(index, index == 2))
        self.assertEqual(updates["aft_managed_slot"], 2)
        frame = self.proto.build_schedule(self.slot)
        self.assertEqual(frame[:4], bytes([0xBC, 0x02, 9, 2]))
        self.assertEqual(frame[-1], sum(frame[:-1]) & 0xFF)

    def test_saved_slot_is_used_without_a_read(self):
        proto = proto_mod.AftAromaProtocol(managed_slot=3)
        self.assertEqual(proto.build_schedule(self.slot)[3], 3)

    def test_stock_ti_gatt_layout_is_not_classified_as_aft(self):
        layout = {
            const.AFT_CHAR_WRITE_UUID: {"write"},
            const.AFT_CHAR_NOTIFY_UUID: {"notify"},
        }
        self.assertIsNone(proto_mod.classify_gatt(layout))


class BlindWriteTests(unittest.TestCase):
    def test_schedule_edit_is_refused_while_the_slots_are_unread(self):
        device = Device(
            ble_address="02:00:00:00:00:06",
            ble_name="Synthetic AF-05S",
            device_type=const.DeviceType.AFT_AROMA,
        )
        sent = []
        chosen = []
        device.on_aft_slot_chosen = chosen.append

        async def connect():
            return False

        async def send(data):
            sent.append(bytes(data))
            return True

        with mock.patch.object(device, "_last_seen_hint", lambda: ""), \
                mock.patch.object(device, "_ble_connect", connect), \
                mock.patch.object(device, "_ble_send", send):
            with self.assertRaises(HomeAssistantError):
                asyncio.run(device._write_schedule_to_device(enabled=True))
        self.assertEqual((sent, chosen), ([], []))


if __name__ == "__main__":
    unittest.main()
