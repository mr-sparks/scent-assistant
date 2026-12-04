"""Offline regressions for one bounded Aroma-Link timed-stop status read."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from tests.offline import MODULES


Device = MODULES.device.ScentDiffuserDevice
Protocol = MODULES.protocol_ble.AromaLinkBleProtocol


def status(power, command=0x52):
    return bytes([command, 0x0A, 0x07, 0xEA, 12, 4, 10, 30, 0, 5, 0, power, 0])


def framed(payload):
    return Protocol._build_packet(payload)


class TimedStopTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.device = Device(
            ble_address="02:00:00:00:00:02",
            ble_name="Synthetic Aroma-Link diffuser",
            device_type=MODULES.const.DeviceType.AROMA_LINK,
        )
        self.device.state.power = True
        self.device.state.phase = "spraying"
        self.device._ble_client = SimpleNamespace(is_connected=True)
        self.device._ble_notify_subscribed = True
        self.responses = []
        self.sent = []
        self.addCleanup(patch.stopall)
        patch.object(MODULES.device, "AL_TIMED_STOP_READ_TIMEOUT", 0.005).start()
        self.execute = patch.object(self.device, "_ble_execute", side_effect=self.send).start()
        patch.object(self.device, "_ble_send", side_effect=self.send).start()

    async def send(self, packet):
        self.sent.append(packet)
        if packet == self.device._protocol.build_query():
            for frame in self.responses:
                self.notify(frame)
        return True

    def notify(self, frame):
        observer = self.device._al_stop_observer
        if observer:
            observer(frame)
        self.device._on_ble_notification(0, bytearray(frame))

    async def stop(self):
        await self.device._momentary_off_later(0)

    def assert_one_stop_and_read(self):
        proto = self.device._protocol
        self.assertEqual(self.sent, [proto.build_power(False), proto.build_query()])
        self.assertIsNone(self.device._al_stop_observer)

    async def test_fragmented_query_reply_confirms_off(self):
        frame = framed(status(0))
        self.responses = [frame[:10], frame[10:]]
        with self.assertLogs(MODULES.device.__name__, "DEBUG") as logs:
            await self.stop()
        self.assert_one_stop_and_read()
        self.assertTrue(any("device reported power off" in line for line in logs.output))
        self.assertIs(self.device.state.power, False)

    async def test_complete_device_push_in_same_read_window_confirms_off(self):
        self.responses = [framed(status(0, 0x53))]
        with self.assertLogs(MODULES.device.__name__, "DEBUG") as logs:
            await self.stop()
        self.assert_one_stop_and_read()
        self.assertTrue(any("device reported power off" in line for line in logs.output))

    async def test_silence_keeps_state_and_warns_without_retry(self):
        with self.assertLogs(MODULES.device.__name__, "WARNING") as logs:
            await self.stop()
        self.assert_one_stop_and_read()
        self.assertIs(self.device.state.power, True)
        self.assertIn("not confirmed", logs.output[0])

    async def test_still_on_report_does_not_confirm_stop(self):
        self.responses = [framed(status(1))]
        with self.assertLogs(MODULES.device.__name__, "WARNING") as logs:
            await self.stop()
        self.assert_one_stop_and_read()
        self.assertIs(self.device.state.power, True)
        self.assertIn("not confirmed", logs.output[0])

    async def test_cached_off_is_not_evidence(self):
        self.device.state.power = False
        self.device.state.phase = "off"
        with self.assertLogs(MODULES.device.__name__, "WARNING") as logs:
            await self.stop()
        self.assert_one_stop_and_read()
        self.assertIn("not confirmed", logs.output[0])

    async def test_missing_subscription_still_attempts_off_but_never_queries(self):
        self.device._ble_notify_subscribed = False
        with self.assertLogs(MODULES.device.__name__, "WARNING") as logs:
            await self.stop()
        self.assertEqual(self.sent, [self.device._protocol.build_power(False)])
        self.assertIn("not confirmed", logs.output[0])

    async def test_failed_write_never_queries(self):
        self.execute.side_effect = None
        self.execute.return_value = False
        with self.assertLogs(MODULES.device.__name__, "WARNING") as logs:
            await self.stop()
        self.execute.assert_awaited_once_with(self.device._protocol.build_power(False))
        self.assertEqual(self.sent, [])
        self.assertIn("auto power-off failed", logs.output[0])

    async def test_cancel_during_status_read_clears_observer_and_lock(self):
        started = asyncio.Event()

        async def send(_command):
            started.set()
            await asyncio.Event().wait()

        with patch.object(self.device, "_ble_send", send):
            task = asyncio.create_task(self.stop())
            await started.wait()
            self.assertIsNotNone(self.device._al_stop_observer)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertIsNone(self.device._al_stop_observer)
        self.assertFalse(self.device._al_power_status_lock.locked())

    async def test_connection_replacement_closes_verification_window(self):
        observer = self.device._al_stop_observer

        async def read(_command):
            assert observer is None  # No listener survives before the read starts.
            self.device._ble_client = SimpleNamespace(is_connected=True)
            self.notify(framed(status(0)))
            return True

        with patch.object(self.device, "_ble_send", read):
            with self.assertLogs(MODULES.device.__name__, "WARNING") as logs:
                await self.stop()
        self.assertIn("not confirmed", logs.output[0])

    async def test_other_families_keep_existing_stop_path(self):
        self.device._protocol = MODULES.protocol_ble.ScentMarketingAkProtocol()
        with patch.object(self.device, "set_power", AsyncMock(return_value=True)) as legacy:
            await self.stop()
        legacy.assert_awaited_once_with(False)
        self.assertEqual(self.sent, [])

    async def test_cloud_eligible_aroma_link_keeps_existing_stop_path(self):
        self.device._cloud = object()
        self.device._cloud_device_id = "synthetic"
        with patch.object(self.device, "set_power", AsyncMock(return_value=True)) as legacy:
            await self.stop()
        legacy.assert_awaited_once_with(False)
        self.assertEqual(self.sent, [])

    async def test_timed_refresh_does_not_send_parallel_status_query(self):
        async with self.device._al_power_status_lock:
            with patch.object(self.device, "_refresh_state", AsyncMock()) as refresh:
                await self.device.refresh_state(timed=True)
        refresh.assert_not_awaited()


class TimedStopParserTests(unittest.TestCase):
    def test_rejects_ack_bare_invalid_checksum_and_nonbinary_status(self):
        bad_checksum = bytearray(framed(status(0)))
        bad_checksum[3] ^= 0x40
        for payload in (
            framed(bytes([0x57, 0x08, 0])),
            framed(bytes([0x53, 0x08, 0])),
            status(0),
            bytes(bad_checksum),
            framed(status(2)),
            framed(status(0)[:12]),
        ):
            with self.subTest(payload=payload.hex()):
                parser = Protocol()
                self.assertIsNone(parser.parse_framed_status_power(payload))

    def test_new_observer_cannot_complete_an_existing_partial_report(self):
        frame = framed(status(0))
        self.assertIsNone(Protocol().parse_framed_status_power(frame[10:]))

    def test_normal_status_parser_does_not_publish_invalid_power_as_off(self):
        self.assertNotIn("power", Protocol().parse_notification(framed(status(2))))
        self.assertNotIn("power", Protocol().parse_notification(framed(bytes([0x53, 0x08, 2]))))
