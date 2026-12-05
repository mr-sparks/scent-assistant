"""Offline checks for the multi-schedule Aromely units (`YGZK-XXJ-TJ-…`).

The expected frames come from a live iPhone HCI trace and from a bench
session against a `-TJ-` unit (see PROTOCOL.md), so they pin the wire format
to real hardware rather than to the implementation.
"""
import asyncio
from datetime import datetime
import unittest
from unittest import mock

from tests.offline import MODULES, HomeAssistantError

Aromely = MODULES.protocol_ble.AromelyAroMaxProtocol
ScheduleSlot = MODULES.protocol_ble.ScheduleSlot
ScentTechTimer = MODULES.protocol_ble.ScentTechTimer
Device = MODULES.device.ScentDiffuserDevice
DeviceType = MODULES.const.DeviceType
get_protocol = MODULES.protocol_ble.get_protocol

TJ_NAME = "YGZK-XXJ-TJ-9DEDF1D5B9BD"
ARO_PRO_NAME = "YGZK-XXJ-V3TJ-0123456789AB"

PROGRAM = [0x01, 0x52, 0x09, 0x00, 0x13, 0x00, 0x00, 0x05, 0x03, 0x84]
# The `D1` reply read from the unit: schedule 1 enabled with a day mask but no
# window or seconds, schedule 2 the real program (09:00-19:00, 5 s / 900 s,
# Tue+Fri+Sun), the rest empty.
LIVE_BLOCK = bytes([0x01, 0x1F] + [0] * 8 + PROGRAM + [0] * 30)


def notification(cmd: int, payload: bytes) -> bytes:
    """Build a device->app frame the way the firmware does."""
    body = bytes([0x11, cmd, 0x05, len(payload)]) + payload
    return bytes([0x55]) + body + bytes([sum(body) & 0xFF])


def record(enabled, mask, start, stop, work, pause) -> bytes:
    return bytes([
        1 if enabled else 0, mask,
        start // 60, start % 60, stop // 60, stop % 60,
        work >> 8, work & 0xFF, pause >> 8, pause & 0xFF,
    ])


class FrameTests(unittest.TestCase):
    def setUp(self) -> None:
        self.protocol = Aromely(TJ_NAME)

    def test_reads_match_trace(self) -> None:
        self.assertEqual(self.protocol.build_query(), bytes.fromhex("5510D100E1"))
        queries = self.protocol.build_read_queries()
        self.assertEqual(queries[0], bytes.fromhex("5510D100E1"))
        self.assertIn(bytes.fromhex("5510DB00EB"), queries)

    def test_time_sync_matches_trace(self) -> None:
        # Sunday 2026-11-22 14:31:50 -> day flag 0x40, then binary H/M/S.
        frame = self.protocol.build_time_sync(datetime(2026, 11, 22, 14, 31, 50))
        self.assertEqual(frame, bytes.fromhex("55100005 04400E1F32 B8".replace(" ", "")))

    def test_slot_frames_match_the_trace(self) -> None:
        timer = ScentTechTimer(
            enabled=True, serial=2, weekdays=0x52 | 0x80,
            start_minute=9 * 60, stop_minute=19 * 60,
            run_seconds=5, pause_seconds=900, timer_id=2,
        )
        # The edit captured on Setting 2; the shared entities' bit 7 stripped.
        self.assertEqual(
            self.protocol.build_slot_frame(2, timer),
            bytes.fromhex("551002050952 09001300 0005 0384 1A".replace(" ", "")),
        )
        self.assertEqual(self.protocol.build_slot_frame(5, timer)[2], 0x05)
        later = timer.with_changes(start_minute=11 * 60)
        self.assertEqual(
            self.protocol.build_slot_frame(2, later),
            bytes.fromhex("551002050952 0B001300 0005 0384 1C".replace(" ", "")),
        )

    def test_enable_frames_match_the_trace(self) -> None:
        self.assertEqual(self.protocol.build_slot_enable(2, True), bytes.fromhex("55101205010129"))
        self.assertEqual(self.protocol.build_slot_enable(3, True), bytes.fromhex("5510130501012A"))
        self.assertEqual(self.protocol.build_slot_enable(3, False), bytes.fromhex("55101305010029"))


class CapabilityTests(unittest.TestCase):
    def test_tj_unit_has_five_schedules_and_no_power_or_fan(self) -> None:
        protocol = get_protocol(DeviceType.AROMELY_ARO_MAX, name=TJ_NAME)
        self.assertEqual(protocol.slot_count, 5)
        self.assertFalse(protocol.supports_power())
        self.assertFalse(protocol.supports_fan())

    def test_other_aromely_names_keep_the_single_schedule_behaviour(self) -> None:
        # The Aro Pro advertises as YGZK-XXJ-V3TJ-…; a name with a marker
        # somewhere inside must not be taken for this layout either.
        for name in (ARO_PRO_NAME, "Spa-DC-1", "Lobby-TJ-0001", "", None):
            protocol = get_protocol(DeviceType.AROMELY_ARO_MAX, name=name)
            self.assertEqual(protocol.slot_count, 1, name)
            self.assertTrue(protocol.supports_power(), name)
            self.assertTrue(protocol.supports_fan(), name)
            self.assertEqual(protocol.build_query(), bytes.fromhex("5510F100 01".replace(" ", "")))

    def test_device_reports_how_many_schedules_it_has(self) -> None:
        def slots(name):
            return Device(
                ble_address="11:22:33:44:55:66", ble_name=name,
                device_type=DeviceType.AROMELY_ARO_MAX,
            ).schedule_slot_count
        self.assertEqual(slots(TJ_NAME), 5)
        self.assertEqual(slots(ARO_PRO_NAME), 1)

    def test_single_schedule_unit_ignores_the_block(self) -> None:
        protocol = Aromely(ARO_PRO_NAME)
        self.assertEqual(protocol.parse_notification(notification(0xF2, LIVE_BLOCK)), {})

    def test_detection_is_unchanged(self) -> None:
        # The family was already matched by its YGZK-XXJ- name prefix.
        self.assertEqual(
            MODULES.protocol_ble.detect_device_type(TJ_NAME, None),
            DeviceType.AROMELY_ARO_MAX,
        )


class ParseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.protocol = Aromely(TJ_NAME)

    def test_block_fills_all_five_schedules(self) -> None:
        for cmd in (0xD1, 0xF2):  # the unit answers D1 with F2
            state = self.protocol.parse_notification(notification(cmd, LIVE_BLOCK))
            self.assertEqual(sorted(state["timer_slots"]), [1, 2, 3, 4, 5])
            second = state["timer_slots"][2]
            self.assertEqual(second.weekdays, 0x52)
            self.assertEqual((second.start_minute, second.stop_minute), (9 * 60, 19 * 60))
            self.assertEqual((second.run_seconds, second.pause_seconds), (5, 900))
            self.assertTrue(second.enabled)
            self.assertFalse(state["timer_slots"][3].enabled)

    def test_schedule_with_only_a_day_mask_is_not_the_one_in_use(self) -> None:
        # Schedule 1 is enabled with mask 0x1F and nothing else: the program
        # is schedule 2, and the single entities have to follow that one.
        state = self.protocol.parse_notification(notification(0xF2, LIVE_BLOCK))
        self.assertEqual(self.protocol.slot, 2)
        self.assertEqual(state["weekday_mask"], 0x52)
        self.assertEqual((state["start_hour"], state["start_minute"]), (9, 0))
        self.assertEqual((state["end_hour"], state["end_minute"]), (19, 0))
        self.assertEqual((state["work_seconds"], state["pause_seconds"]), (5, 900))
        self.assertEqual(state["phase"], "idle")

    def test_nothing_programmed_follows_schedule_one(self) -> None:
        state = self.protocol.parse_notification(notification(0xF2, bytes(50)))
        self.assertEqual(self.protocol.slot, 1)
        self.assertFalse(state["schedule_enabled"])
        self.assertEqual(state["phase"], "off")

    def test_disabled_program_is_still_the_one_in_use(self) -> None:
        payload = bytes(10) + bytes([0x00] + PROGRAM[1:]) + bytes(30)
        state = self.protocol.parse_notification(notification(0xF2, payload))
        self.assertEqual(self.protocol.slot, 2)
        self.assertFalse(state["schedule_enabled"])

    def test_name_and_note(self) -> None:
        self.assertEqual(self.protocol.parse_notification(notification(0xDA, bytes(16))), {})
        note = b"Note".ljust(16, b"\x00")
        self.assertEqual(
            self.protocol.parse_notification(notification(0xDB, note)),
            {"device_label": "Note"},
        )

    def test_unanswered_registers_and_echoes_change_nothing(self) -> None:
        # 0x06 and 0xD2 never answer on this unit; the write echoes (record
        # registers and flag registers) say nothing about what was stored.
        for cmd, payload in (
            (0x06, b"\x02"), (0xD2, b"\x01"), (0x26, b"\x5A"),
            (0x01, bytes(PROGRAM[1:])), (0x13, b"\x01"), (0x11, b"\x01"),
        ):
            self.assertEqual(self.protocol.parse_notification(notification(cmd, payload)), {}, cmd)

    def test_malformed_input(self) -> None:
        self.assertEqual(self.protocol.parse_notification(b""), {})
        self.assertEqual(self.protocol.parse_notification(b"\x55\x11\xD1\x05"), {})
        self.assertEqual(self.protocol.parse_notification(bytes.fromhex("5510D100E1")), {})
        self.assertEqual(self.protocol.parse_notification(notification(0xD1, b"\x01")), {})


class FakeUnit:
    """The unit side of a connection: records, flags, and what it answers."""

    def __init__(self, device, block: bytes = LIVE_BLOCK) -> None:
        self.device = device
        self.records = [bytearray(block[i * 10 + 1:i * 10 + 10]) for i in range(5)]
        self.flags = [block[i * 10] for i in range(5)]
        self.frames: list[bytes] = []
        self.fail_registers: set[int] = set()  # writes to these are refused
        self.drop_registers: set[int] = set()  # writes are acknowledged, not applied

    def block(self) -> bytes:
        return b"".join(bytes([flag]) + bytes(rec) for flag, rec in zip(self.flags, self.records))

    async def execute(self, frame: bytes) -> bool:
        self.frames.append(frame)
        reg = frame[2]
        if reg in self.fail_registers:
            return False
        if reg == 0xD1:
            self.device._on_ble_notification(0, bytearray(notification(0xF2, self.block())))
        elif 0x01 <= reg <= 0x05 and reg not in self.drop_registers:
            self.records[reg - 1] = bytearray(frame[5:5 + frame[4]])
        elif 0x11 <= reg <= 0x15 and reg not in self.drop_registers:
            self.flags[reg - 0x11] = frame[5]
        return True

    def writes(self) -> list[bytes]:
        return [f for f in self.frames if f[2] != 0xD1]


class DeviceFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.device = Device(
            ble_address="11:22:33:44:55:66",
            ble_name=TJ_NAME,
            device_type=DeviceType.AROMELY_ARO_MAX,
        )
        self.unit = FakeUnit(self.device)
        self.device._on_ble_notification(0, bytearray(notification(0xF2, LIVE_BLOCK)))

    def run_device(self, coro_fn, *args, **kwargs):
        async def connect():
            return True

        async def no_sleep(_seconds):
            return None

        with mock.patch.object(self.device, "_ble_connect", connect), \
                mock.patch.object(self.device, "_ble_execute", self.unit.execute), \
                mock.patch.object(MODULES.device.asyncio, "sleep", no_sleep):
            return asyncio.run(coro_fn(*args, **kwargs))

    # -- manual spray ------------------------------------------------------

    def test_spray_pulses_a_free_schedule_that_is_off(self) -> None:
        # Schedule 1 is enabled but holds no program, 3..5 are off and empty:
        # an off one is preferred, so the pulse lands on 3.
        self.assertEqual(self.device._spray_slot(), 3)
        self.assertTrue(self.run_device(self.device.spray_now))
        self.assertEqual(
            self.unit.writes(),
            [bytes.fromhex("5510130501012A"), bytes.fromhex("55101305010029")],
        )
        self.assertEqual(self.unit.flags, [1, 1, 0, 0, 0])

    def test_enabled_schedule_without_a_program_is_usable_when_nothing_else_is(self) -> None:
        for slot in (3, 4, 5):
            self.unit.records[slot - 1] = bytearray(PROGRAM[1:])
        self.device._on_ble_notification(0, bytearray(notification(0xF2, self.unit.block())))
        self.assertEqual(self.device._spray_slot(), 1)
        self.assertTrue(self.run_device(self.device.spray_now))
        # Flipped off, then put back on: schedule 1 ends as it started.
        self.assertEqual(
            self.unit.writes(),
            [bytes.fromhex("55101105010027"), bytes.fromhex("55101105010128")],
        )
        self.assertEqual(self.unit.flags[0], 1)

    def test_spray_refuses_when_every_schedule_holds_a_program(self) -> None:
        for slot in range(1, 6):
            self.unit.records[slot - 1] = bytearray(PROGRAM[1:])
        self.device._on_ble_notification(0, bytearray(notification(0xF2, self.unit.block())))
        with self.assertRaises(HomeAssistantError):
            self.run_device(self.device.spray_now)
        self.assertEqual(self.unit.writes(), [])

    def test_failed_restore_is_reported_and_retried(self) -> None:
        results = iter([True, False, True])  # flip ok, restore fails, retry ok

        async def execute(frame):
            self.unit.frames.append(frame)
            if frame[2] == 0x13:
                return next(results)
            return await FakeUnit.execute(self.unit, frame)

        async def connect():
            return True

        async def no_sleep(_seconds):
            return None

        with mock.patch.object(self.device, "_ble_connect", connect), \
                mock.patch.object(self.device, "_ble_execute", execute), \
                mock.patch.object(MODULES.device.asyncio, "sleep", no_sleep):
            self.assertFalse(asyncio.run(self.device.spray_now()))
        self.assertEqual(len([f for f in self.unit.frames if f[2] == 0x13]), 3)

    def test_failed_flip_is_reported(self) -> None:
        self.unit.fail_registers.add(0x13)
        self.assertFalse(self.run_device(self.device.spray_now))

    def test_flag_that_does_not_end_where_it_started_is_a_failure(self) -> None:
        self.unit.drop_registers.add(0x13)  # acknowledged, never stored
        self.unit.flags[2] = 1  # the unit holds it on while HA believes it off
        self.assertFalse(self.run_device(self.device.spray_now))

    # -- schedule edits ----------------------------------------------------

    def test_enable_flag_rides_with_a_schedule_edit(self) -> None:
        # set_schedule on the schedule in use: record and, because the flag
        # changes, register 0x12.
        self.assertTrue(self.run_device(
            self.device.set_schedule,
            0x52, 10, 0, 19, 0, 5, 900, False,
        ))
        regs = [f[2] for f in self.unit.writes()]
        self.assertEqual(regs, [0x02, 0x12])
        self.assertEqual(self.unit.flags[1], 0)
        self.assertEqual(self.unit.records[1][1:3], bytearray([10, 0]))

    def test_unchanged_flag_is_not_rewritten(self) -> None:
        self.assertTrue(self.run_device(self.device.set_work_duration, 6))
        self.assertEqual([f[2] for f in self.unit.writes()], [0x02])
        self.assertEqual(self.unit.records[1][5:7], bytearray([0, 6]))

    def test_edit_follows_the_schedule_in_use_not_the_masked_one(self) -> None:
        self.assertTrue(self.run_device(self.device.set_pause_duration, 600))
        self.assertEqual([f[2] for f in self.unit.writes()], [0x02])

    def test_unconfirmed_write_is_a_failure(self) -> None:
        self.unit.drop_registers.add(0x02)
        self.assertFalse(self.run_device(self.device.set_work_duration, 6))

    def test_refused_flag_write_is_a_failure(self) -> None:
        self.unit.fail_registers.add(0x12)
        self.assertFalse(self.run_device(
            self.device.set_timer_slot, 2, enabled=False,
        ))

    def test_schedule_switch_writes_its_own_slot(self) -> None:
        self.assertTrue(self.run_device(self.device.set_timer_slot, 3, enabled=True))
        self.assertEqual(self.unit.flags[2], 1)
        self.assertIn(0x13, [f[2] for f in self.unit.writes()])


if __name__ == "__main__":
    unittest.main()
