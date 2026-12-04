"""Offline regression: entities disabled in the registry get no state callbacks."""
import types
import unittest

from tests.offline import MODULES


Device = MODULES.device.ScentDiffuserDevice
DeviceType = MODULES.const.DeviceType


class Listener:
    def __init__(self, disabled_by=None, registered=True):
        self.calls = 0
        if registered:
            self.registry_entry = types.SimpleNamespace(disabled_by=disabled_by)

    def on_update(self):
        self.calls += 1


class DisabledEntityTests(unittest.TestCase):
    def test_only_enabled_listeners_are_called(self):
        device = Device(
            ble_address="02:00:00:00:00:05",
            ble_name="Synthetic diffuser",
            device_type=DeviceType.AROMA_LINK,
        )
        enabled, disabled, plain = Listener(), Listener("user"), Listener(registered=False)
        calls = []
        for listener in (enabled, disabled, plain):
            device.register_state_callback(listener.on_update)
        device.register_state_callback(lambda: calls.append(1))
        device._notify_state_changed()
        self.assertEqual((enabled.calls, disabled.calls, plain.calls, len(calls)), (1, 0, 1, 1))


if __name__ == "__main__":
    unittest.main()
