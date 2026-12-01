"""Offline tests for the Bigben Aromasound (Lilywood) protocol."""
from datetime import datetime
import unittest

from tests.offline import MODULES

proto_mod = MODULES.protocol_ble
const = MODULES.const


def frame(hex_: str) -> bytes:
    return bytes.fromhex(hex_.replace(" ", ""))


class AromasoundFrameTests(unittest.TestCase):
    def setUp(self):
        self.proto = proto_mod.AromasoundProtocol()

    def test_crc8_matches_app_algorithm(self):
        # SendData.CRC8: reflected poly 0x8C. Check value of CRC-8/MAXIM.
        self.assertEqual(proto_mod.aromasound_crc8(b"123456789"), 0xA1)

    def test_frame_layout(self):
        data = self.proto.frame(0xF1, [1])
        self.assertEqual(len(data), 12)
        self.assertEqual(data[:3], frame("AA F1 01"))
        self.assertEqual(data[3:10], bytes(7))
        self.assertEqual(data[10], 0xFF)
        self.assertEqual(data[11], proto_mod.aromasound_crc8(data[:11]))

    def test_mist_frame_keeps_other_fields(self):
        self.proto.build_mist(level=3, timer=2, intermittent=True)
        data = self.proto.build_power(True)
        self.assertEqual(data[:6], frame("AA F7 03 01 02 01"))
        data = self.proto.build_mist(level=9)
        self.assertEqual(data[:6], frame("AA F7 05 01 02 01"))

    def test_unknown_timer_rejected(self):
        with self.assertRaises(ValueError):
            self.proto.build_mist(timer=7)

    def test_rgb_is_sent_blue_red_green(self):
        self.assertEqual(self.proto.build_rgb(0x11, 0x22, 0x33)[:5], frame("AA F4 33 11 22"))

    def test_warm_brightness_clamped(self):
        self.assertEqual(self.proto.build_warm_brightness(5)[2], 20)
        self.assertEqual(self.proto.build_color_brightness(300)[2], 100)

    def test_time_sync(self):
        data = self.proto.build_time_sync(datetime(2026, 11, 30, 21, 5, 9))
        self.assertEqual(data[:9], frame("AA E0 07 EA 0B 1E 15 05 09"))


class AromasoundParseTests(unittest.TestCase):
    def setUp(self):
        self.proto = proto_mod.AromasoundProtocol()

    def test_light_state(self):
        updates = self.proto.parse_notification(frame("BB F0 01 01 30 10 20 50 80 00"))
        self.assertEqual(updates, {
            "light_color_mode": True,
            "rgb_on": True,
            "rgb_color": (0x10, 0x20, 0x30),
            "color_brightness": 0x50,
            "warm_brightness": 0x80,
        })

    def test_mist_state_updates_cache(self):
        updates = self.proto.parse_notification(frame("BB FB 04 01 03 01 00 00"))
        self.assertEqual(updates["level"], 4)
        self.assertTrue(updates["power"])
        self.assertEqual(updates["phase"], "spraying")
        self.assertEqual(updates["mist_timer"], 3)
        self.assertTrue(updates["mist_intermittent"])
        # The next F7 starts from what the unit reported.
        self.assertEqual(self.proto.build_power(False)[:6], frame("AA F7 04 00 03 01"))

    def test_dd_f7_same_as_bb_fb(self):
        self.assertEqual(
            self.proto.parse_notification(frame("DD F7 02 00 00 00")),
            {"power": False, "phase": "off", "mist_intermittent": False,
             "level": 2, "mist_timer": 0},
        )

    def test_button_toggle(self):
        self.assertEqual(
            self.proto.parse_notification(frame("DD F5 02")),
            {"power": True, "phase": "spraying", "mist_intermittent": True},
        )
        self.assertEqual(
            self.proto.parse_notification(frame("DD F5 00")),
            {"power": False, "phase": "off"},
        )

    def test_short_or_unknown_frames_ignored(self):
        self.assertEqual(self.proto.parse_notification(b"\xbb"), {})
        self.assertEqual(self.proto.parse_notification(frame("BB F0 01")), {})
        self.assertEqual(self.proto.parse_notification(frame("EE F1 01 90")), {})


class AromasoundModelTests(unittest.TestCase):
    def proto(self, name):
        return proto_mod.get_protocol(const.DeviceType.AROMASOUND, name=name)

    def test_model_from_name(self):
        for name, model in (
            ("Lilywood-ble", "Lilywood"), ("iAroma_ble", "Lilywood"),
            ("Lampion_BLE", "Lampion"), ("KUMO-BLE", "Kumo"), ("kumo-ble", "Kumo"),
            ("FUJI-ble", "Fuji"), ("LANTAO-BLE", "Lantao"),
            ("Symphoney_BLE", "Symphoney"), ("Honey", "Honey"), ("Honey-ble", "Honey"),
        ):
            self.assertEqual(self.proto(name).model.name, model, name)
        # Unknown names fall back to the Lilywood profile.
        self.assertEqual(self.proto(None).model.name, "Lilywood")

    def test_rgb_order_per_model(self):
        self.assertEqual(self.proto("KUMO-ble").build_rgb(1, 2, 3)[2:5], bytes([1, 2, 3]))
        self.assertEqual(self.proto("Lampion-ble").build_rgb(1, 2, 3)[2:5], bytes([3, 1, 2]))
        self.assertEqual(self.proto("Honey").build_rgb(1, 2, 3)[2:5], bytes([2, 1, 3]))

    def test_three_level_models(self):
        kumo = self.proto("KUMO-ble")
        self.assertEqual((kumo.model.level_min, kumo.model.level_max), (1, 3))
        self.assertEqual(kumo.build_mist(level=3, on=True)[2:4], bytes([6, 1]))
        self.assertEqual(kumo.build_mist(level=1)[2], 2)
        lampion = self.proto("Lampion-ble")
        self.assertEqual(lampion.build_mist(level=2)[2], 3)
        for wire, level in ((1, 1), (2, 1), (3, 2), (4, 2), (5, 3), (6, 3)):
            self.assertEqual(kumo.parse_notification(bytes([0xDD, 0xF7, wire, 1, 0, 0]))["level"], level)

    def test_models_without_timer_send_constant(self):
        fuji = self.proto("FUJI-ble")
        fuji.mist_timer, fuji.mist_intermittent = 3, True
        self.assertEqual(fuji.build_power(True)[2:6], bytes([4, 1, 0, 0]))

    def test_kumo_colour_brightness_cap(self):
        self.assertEqual(self.proto("KUMO-ble").build_color_brightness(100)[2], 80)


class AromasoundDetectionTests(unittest.TestCase):
    def test_names(self):
        for name in (
            "Lilywood-ble", "Lily-ble", "iAroma_ble", "Lampion_ble", "KUMO-ble",
            "FUJI-BLE", "Lantao-BLE", "Symphoney_ble", "Honey", "Honey_BLE",
        ):
            self.assertEqual(
                proto_mod.detect_device_type(name), const.DeviceType.AROMASOUND, name
            )
        # The classic-Bluetooth audio side and look-alike names must not match.
        for name in ("Lilywood", "Honeywell T6", "KUMO", "Lilywood-ble2"):
            self.assertIsNone(proto_mod.detect_device_type(name), name)

    def test_get_protocol(self):
        self.assertIsInstance(
            proto_mod.get_protocol(const.DeviceType.AROMASOUND),
            proto_mod.AromasoundProtocol,
        )


if __name__ == "__main__":
    unittest.main()
