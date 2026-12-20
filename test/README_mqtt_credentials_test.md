# MQTT credentials & topics test

`mqtt_credentials_test.py` verifies that the MQTT settings in
`src/secrets.cpp` actually work against your broker **before** you flash the
firmware to the M5.

It reads the server, port, username, password and topics **directly from
`src/secrets.cpp` at runtime** — no credentials are stored in the script.

## Requirements

- Python 3 (tested with 3.14)
- No third-party packages — it uses only the Python standard library
  (raw MQTT 3.1.1 over sockets), so there is nothing to `pip install`.
- This machine must be on the same network as the MQTT broker.

## How to run

From the project root:

```bash
python3 test/mqtt_credentials_test.py
```

You can also run it from any other directory by using the full path:

```bash
python3 /home/gavomon/workspace/M5_based_sensing-unit/test/mqtt_credentials_test.py
```

## What it checks

1. **TCP connection** — the broker host/port is reachable.
2. **MQTT login** — the username/password from `secrets.cpp` are accepted.
3. **Subscribe** — the broker allows subscribing to `mqtt_topic`.
4. **Publish + round-trip** — simulated sensor data
   (`{"TP": ..., "HM": ..., "GR": ...}`, same format as `mqtt_send()`) is
   published to `mqtt_topic` with QoS 1 and received back on that topic.

Each step prints `OK` or a description of the issue. The final line is
`TEST PASSED` or `TEST FAILED: <reason>`.

**Exit code:** `0` = passed, `1` = failed.

## Optional overrides

To test a different host/port without editing `secrets.cpp`:

```bash
python3 test/mqtt_credentials_test.py --server <SERVER-IP-ADDRESS> --port <PORT>
```

## Notes

- The test **publishes a real message** to `mqtt_topic` with randomly
  generated sensor values (new values on every run), so it may briefly show
  up in anything subscribed to that topic (e.g. a dashboard).
- It uses the client ID `M5_unit_1_python_test`, so it will not kick the
  M5 off the broker if the device is connected (the firmware uses
  `M5_unit_1`).
- The password is never printed.
- If `mqtt_sub_topic` is empty, the script prints a note: the firmware skips
  subscribing (no command channel). This does not affect publishing.
