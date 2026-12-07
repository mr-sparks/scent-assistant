"""Shared BLE lifecycle guarantees, using the real device and an inert GATT peer."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from tests.offline import MODULES


class BleLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def device(self, kind):
        return MODULES.device.ScentDiffuserDevice(
            ble_address="02:00:00:00:00:02", device_type=kind,
        )

    def peer(self):
        peer = SimpleNamespace(is_connected=True, stop_notify=AsyncMock())

        async def disconnect():
            peer.is_connected = False

        peer.disconnect = AsyncMock(side_effect=disconnect)
        return peer

    def bind(self, device, peer):
        device._ble_client = peer
        device._ble_connected = True
        device._ble_notify_subscribed = True

    async def test_shutdown_order_and_no_reconnect_on_aroma_link_or_ak(self):
        for kind in (MODULES.const.DeviceType.AROMA_LINK,
                     MODULES.const.DeviceType.SCENT_MARKETING_AK):
            with self.subTest(kind=kind):
                device, peer = self.device(kind), self.peer()
                self.bind(device, peer)
                events = []

                async def stop(_):
                    events.append('unsubscribe')

                async def disconnect():
                    events.append('disconnect')
                    peer.is_connected = False

                peer.stop_notify.side_effect = stop
                peer.disconnect.side_effect = disconnect
                await device.async_shutdown()
                self.assertEqual(events, ['unsubscribe', 'disconnect'])
                self.assertIsNone(device._ble_client)
                self.assertFalse(device._ble_connected)
                self.assertFalse(device._ble_notify_subscribed)
                self.assertFalse(await device._ble_connect())
                self.assertFalse(await device._ble_send(b'\x00'))
                device._schedule_disconnect()
                self.assertIsNone(device._ble_disconnect_task)

    async def test_unload_waits_for_inflight_connect_and_releases_late_client(self):
        device, peer = self.device(MODULES.const.DeviceType.SCENT_MARKETING_AK), self.peer()
        entered, release = asyncio.Event(), asyncio.Event()

        async def connect(*args, **kwargs):
            entered.set()
            await release.wait()
            return peer

        with patch.object(MODULES.device, 'establish_connection', connect):
            async with asyncio.TaskGroup() as group:
                opening = group.create_task(device._ble_connect())
                await asyncio.wait_for(entered.wait(), 1)
                shutdown = group.create_task(device.async_shutdown())
                await asyncio.sleep(0)
                self.assertFalse(shutdown.done())
                release.set()
            self.assertFalse(opening.result())
        peer.disconnect.assert_awaited_once()
        peer.stop_notify.assert_not_awaited()
        self.assertIsNone(device._ble_client)
        self.assertIsNone(device._ble_disconnect_task)

    async def test_connect_cannot_reuse_client_while_idle_teardown_owns_lock(self):
        device, peer = self.device(MODULES.const.DeviceType.SCENT_MARKETING_AK), self.peer()
        self.bind(device, peer)
        entered, release = asyncio.Event(), asyncio.Event()

        async def stop(_):
            entered.set()
            await release.wait()

        peer.stop_notify.side_effect = stop
        with patch.object(MODULES.device, 'BLE_IDLE_DISCONNECT_SECONDS', 0), \
             patch.object(MODULES.device, 'establish_connection', AsyncMock(side_effect=MODULES.device.BleakError('offline'))) as connect:
            async with asyncio.TaskGroup() as group:
                device._ble_disconnect_task = group.create_task(device._delayed_disconnect())
                await asyncio.wait_for(entered.wait(), 1)
                opening = group.create_task(device._ble_connect())
                await asyncio.sleep(0)
                connect.assert_not_awaited()
                self.assertFalse(opening.done())
                release.set()
            self.assertFalse(opening.result())
            connect.assert_awaited_once()
        peer.disconnect.assert_awaited_once()
        self.assertIsNone(device._ble_client)

    async def test_cancellation_during_unsubscribe_releases_client(self):
        device, peer = self.device(MODULES.const.DeviceType.AROMA_LINK), self.peer()
        self.bind(device, peer)
        entered = asyncio.Event()

        async def stop(_):
            entered.set()
            await asyncio.Event().wait()

        peer.stop_notify.side_effect = stop
        with patch.object(MODULES.device, 'BLE_IDLE_DISCONNECT_SECONDS', 0):
            async with asyncio.TaskGroup() as group:
                task = group.create_task(device._delayed_disconnect())
                await asyncio.wait_for(entered.wait(), 1)
                task.cancel()
        self.assertTrue(task.cancelled())
        peer.disconnect.assert_awaited_once()
        self.assertIsNone(device._ble_client)
        self.assertFalse(device._ble_lock.locked())

    async def test_unload_waits_for_idle_disconnect_already_in_progress(self):
        for family in (MODULES.const.DeviceType.AROMA_LINK,
                       MODULES.const.DeviceType.SCENT_MARKETING_AK):
            with self.subTest(family=family):
                device, peer = self.device(family), self.peer()
                self.bind(device, peer)
                entered, release = asyncio.Event(), asyncio.Event()

                async def disconnect():
                    entered.set()
                    await release.wait()
                    peer.is_connected = False

                peer.disconnect.side_effect = disconnect
                with patch.object(MODULES.device, 'BLE_IDLE_DISCONNECT_SECONDS', 0):
                    async with asyncio.timeout(2), asyncio.TaskGroup() as group:
                        idle = group.create_task(device._delayed_disconnect())
                        device._ble_disconnect_task = idle
                        await entered.wait()
                        shutdown = group.create_task(device.async_shutdown())
                        await asyncio.sleep(0)
                        try:
                            self.assertFalse(shutdown.done())
                            self.assertEqual(idle.cancelling(), 0)
                        finally:
                            release.set()
                self.assertFalse(peer.is_connected)
                peer.disconnect.assert_awaited_once()
                self.assertIsNone(device._ble_client)

    async def test_shutdown_cancels_pending_idle_delay(self):
        device, peer = self.device(MODULES.const.DeviceType.SCENT_MARKETING_AK), self.peer()
        self.bind(device, peer)
        with patch.object(MODULES.device, 'BLE_IDLE_DISCONNECT_SECONDS', 60):
            device._schedule_disconnect()
            pending = device._ble_disconnect_task
            await asyncio.sleep(0)
            await asyncio.wait_for(device.async_shutdown(), 2)
        self.assertTrue(pending.cancelled())
        peer.disconnect.assert_awaited_once()
        self.assertFalse(peer.is_connected)
