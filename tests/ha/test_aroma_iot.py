"""Aroma IOT binding, diagnostics masking and detection."""
import asyncio
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.core import HomeAssistant

from custom_components.scent_assistant import config_flow
from custom_components.scent_assistant.const import DeviceType
from custom_components.scent_assistant.diagnostics import async_get_config_entry_diagnostics
from custom_components.scent_assistant.protocol_ble import AromaIotProtocol, detect_device_type

from helpers import make_entry, setup

ADDRESS = "02:00:00:00:03:01"


def reply(command, value):
    return AromaIotProtocol()._frame(command, bytes((value,)))


class Unit:
    """A unit that binds on request but loses the replies listed in `lose`."""

    def __init__(self, lose):
        self.lose = list(lose)
        self.bound = None
        self.binds = 0

    async def start_notify(self, _uuid, callback):
        self.notify = callback

    async def disconnect(self):
        pass

    async def write_gatt_char(self, _uuid, frame, response=False):
        command, credentials = frame[3], bytes(frame[4:-2])
        if command == 0x01:
            self.binds += 1
            ok = self.bound is None
            if ok:
                self.bound = credentials
            answer = ("bind", reply(0x81, 0 if ok else 1))
        else:
            answer = ("login", reply(0x82, 0 if credentials == self.bound else 1))
        if self.lose and self.lose[0] == (answer[0], self.bound is not None):
            self.lose.pop(0)
            return
        self.notify(None, bytearray(answer[1]))


async def bind(hass, unit, submits):
    flow = config_flow.ScentDiffuserConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow._selected_ble_address = ADDRESS
    flow._selected_ble_name = "TMSJ-test"
    flow._selected_device_type = DeviceType.AROMA_IOT
    real_wait_for = asyncio.wait_for

    async def connect(*_args, **_kwargs):
        return unit

    with patch.object(config_flow, "async_ble_device_from_address", return_value=object()), \
         patch.object(config_flow, "establish_connection", connect), \
         patch.object(config_flow.asyncio, "wait_for", lambda aw, _t: real_wait_for(aw, 0.05)):
        return [await flow.async_step_aiot_bind({"bind": True}) for _ in range(submits)]


async def test_lost_bind_reply_is_recovered_by_retrying(hass: HomeAssistant):
    unit = Unit(lose=[("bind", True)])
    first, second = await bind(hass, unit, 2)
    assert first["errors"] == {"base": "probe_failed"}
    assert second["type"] == "create_entry", second
    assert unit.binds == 1
    assert second["data"]["aiot_code"].encode() in unit.bound


async def test_lost_login_reply_after_bind_still_creates_the_entry(hass: HomeAssistant):
    unit = Unit(lose=[("login", True)])
    (result,) = await bind(hass, unit, 1)
    assert result["type"] == "create_entry", result
    assert result["data"]["aiot_code"].encode() in unit.bound


async def test_diagnostics_hold_no_credentials(hass: HomeAssistant):
    entry = make_entry(DeviceType.AROMA_IOT, 1)
    entry_data = {**entry.data, "aiot_nid": "123456789", "aiot_code": "feedfacecafebeef"}
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data=entry_data)
    assert await hass.config_entries.async_setup(entry.entry_id)
    device = hass.data["scent_assistant"][entry.entry_id]

    async def write_gatt_char(*_args, **_kwargs):
        pass

    device._ble_client = SimpleNamespace(is_connected=True, write_gatt_char=write_gatt_char)
    device._write_needs_response = lambda: False
    proto = device._protocol
    await device._ble_send(proto.build_login())
    await device._ble_send(proto.build_bind())
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    for secret in ("123456789", "feedfacecafebeef"):
        assert secret not in text
        assert secret.encode().hex() not in text
    assert "55aa" in text
    device._ble_client = None
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_refused_login_counts_as_answered_and_warns_once(caplog):
    proto = AromaIotProtocol("1", "code")
    assert not proto.session_answered
    proto.parse_notification(reply(0x82, 1))
    proto.parse_notification(reply(0x82, 1))
    assert proto.session_answered and not proto.logged_in
    assert caplog.text.count("login refused") == 1
    proto.reset_session()
    assert not proto.session_answered


def test_only_the_observed_manufacturer_id_is_matched():
    def seen(mid):
        return detect_device_type("", SimpleNamespace(manufacturer_data={mid: b"A"}, service_uuids=[]))

    assert seen(0x4D54) == DeviceType.AROMA_IOT
    assert seen(0x544D) != DeviceType.AROMA_IOT
