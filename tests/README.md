# Offline timer tests

Run from the repository root using Python's standard library; no third-party
packages or Home Assistant installation are needed:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -X dev -W error::ResourceWarning -m unittest discover -s tests -t . -v
```

The suite imports the complete production device, protocol and timer entity
modules. `offline.py` supplies explicitly minimal HA, Bleak and aiohttp import
stubs under a temporary `sys.modules` patch. It bypasses only the integration's
service-registration `__init__.py`; it does not extract or copy production
methods. BLE/HTTP transport construction and network connections are forbidden.
The peer holds a separate synthetic device table and delivers framed replies
through the production notification parser and state callbacks.

## Contract covered

- A write succeeds only when a new read-back contains the complete expected
  target record, including all unchanged fields, serial and timer ID.
- ACK with missing, absent-target or mismatched read-back fails; missing ACK
  with an exact read-back succeeds. A matching old cache is not confirmation.
- Only observed tables reach the cache: missing replies retain the last read
  values; mismatched replies remain visible as actually read, not rolled back
  or replaced by requested values. There is no automatic write retry.
- Read-modify-write preserves identity and the other slots. The existing shared
  timer-write lock serializes edits to both the same and different slots.
- Transport errors keep the existing teardown path. Unexpected exceptions and
  cancellation propagate, release locks and do not leave event-wait tasks.
- All timer entity setters (duration, time, weekdays, enable and disable) surface
  a `False` result as `HomeAssistantError`; conversions and successful results
  are tested through the actual entity methods too.

The ACK/table timeout is shortened for tests; event waits and the existing
post-write settle delay are real asyncio operations. These tests do not prove
HA service dispatch, translations, BLE/proxy behavior, firmware timing or a
physical device write. No live credentials, logs or captures are used.


## Aroma-Link full-week comparison

The same command checks the complete 35-slot schedule using synthetic,
fragmented protocol reports. Verification compares the seven-day table byte
for byte, including untouched records and the raw enable and level flags.
An invalid checksum, incomplete or oversized table, or another register's
report cannot confirm a match. The explicit Aroma-Link Bluetooth schedule action reads on a subscribed
link, modifies only fields provided for the first slot on selected days,
sends complete day records without default padding, and confirms the result
with a separate fresh week query. Offline tests simulate these exchanges;
they do not establish device timing or physical compatibility.

## Home Assistant tests (`tests/ha/`)

The tests above load single modules against stubs. `tests/ha/` runs the
whole integration inside a real Home Assistant core with Bluetooth mocked:
every device family is set up, diagnosed and unloaded, the options flow and
the oil estimate are driven through the UI flow, Bluetooth discovery is
exercised, and captured frames are fed to the entities. No Bluetooth
hardware and no network are used.

They need Home Assistant itself, so they are not part of the `unittest`
run. With Python 3.13:

```sh
uv venv --python 3.13 .venv-ha
uv pip install --python .venv-ha/bin/python -r tests/ha/requirements.txt
.venv-ha/bin/python -m pytest -c tests/ha/pytest.ini tests/ha -q
```
