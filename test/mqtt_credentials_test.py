#!/usr/bin/env python3
"""
MQTT credentials & topics test for the M5_based_sensing-unit firmware.

All connection details are read at runtime from src/secrets.cpp — no
credentials are hardcoded in this file. The script then verifies, step by
step, that:
  1. The broker is reachable over TCP.
  2. The username/password from secrets.cpp are accepted (same login the
     firmware uses in mqtt_init()).
  3. The broker accepts a subscription to mqtt_topic.
  4. Simulated sensor data (same JSON shape as mqtt_send()) can be published
     to mqtt_topic with QoS 1 and comes back on that topic.

Uses only the Python standard library (raw MQTT 3.1.1 over sockets), so
there is nothing to install.

Usage:  python3 test/mqtt_credentials_test.py
Exit code 0 = TEST PASSED, 1 = TEST FAILED (the issue is printed).
"""

import argparse
import random
import re
import socket
import sys
import time
from pathlib import Path

SECRETS_FILE = Path(__file__).resolve().parent.parent / "src" / "secrets.cpp"

# Distinct from the firmware client ID "M5_unit_1" so this test does not
# kick the device off the broker if it is currently connected.
CLIENT_ID = "M5_unit_1_python_test"
KEEP_ALIVE_S = 60
TIMEOUT_S = 10

# Simulated sensor data ranges. Actual values are randomized on every run.
# Same JSON format as mqtt_send() in src/mqtt_hal.cpp
TEMP_RANGE = (-10.0, 40.0)  # °C
HUM_RANGE = (0.0, 100.0)  # %
GAS_RANGE = (0.0, 1000.0)  # kOhms

# Packet identifiers used by this test client
SUBSCRIBE_PACKET_ID = 1
PUBLISH_PACKET_ID = 2


class TestFailure(Exception):
    """A check failed; the message describes the issue."""


def fail(message):
    raise TestFailure(message)


# ---------------------------------------------------------------------------
# Read credentials from src/secrets.cpp
# ---------------------------------------------------------------------------

def parse_secrets(path):
    if not path.is_file():
        fail(f"Secrets file not found: {path}")
    text = path.read_text(encoding="utf-8")

    config = {}
    # const char* mqtt_server = "...";
    for name, value in re.findall(
        r'const\s+char\s*\*\s*(\w+)\s*=\s*"((?:[^"\\]|\\.)*)"', text
    ):
        config[name] = value.replace('\\"', '"').replace("\\\\", "\\")
    # const int mqtt_port = 1772;   (also matches "extern const int ... = ...;")
    for name, value in re.findall(r"const\s+int\s+(\w+)\s*=\s*(\d+)", text):
        config[name] = int(value)

    required = [
        "mqtt_server",
        "mqtt_port",
        "mqtt_user",
        "mqtt_password",
        "mqtt_topic",
        "mqtt_sub_topic",
    ]
    missing = [key for key in required if key not in config]
    if missing:
        fail(
            f"Could not parse {', '.join(missing)} from {path}. Expected lines "
            'like: const char* mqtt_server = "...";'
        )
    return config


def validate(config):
    if not 1 <= config["mqtt_port"] <= 65535:
        fail(f"mqtt_port={config['mqtt_port']} is not a valid TCP port (1-65535).")
    topic = config["mqtt_topic"]
    if not topic:
        fail("mqtt_topic is empty in secrets.cpp; the firmware would publish to no topic.")
    if "+" in topic or "#" in topic:
        fail(
            f"mqtt_topic=\"{topic}\" contains a wildcard (+/#). Publish topics must "
            "be concrete topics, not filters."
        )


# ---------------------------------------------------------------------------
# Minimal MQTT 3.1.1 packet helpers
# ---------------------------------------------------------------------------

def encode_remaining_length(length):
    encoded = bytearray()
    while True:
        digit = length % 128
        length //= 128
        if length > 0:
            digit |= 0x80
        encoded.append(digit)
        if length == 0:
            return bytes(encoded)


def mqtt_string(value):
    data = value.encode("utf-8")
    return len(data).to_bytes(2, "big") + data


def send_packet(sock, packet_type, flags, payload=b""):
    header = bytes([(packet_type << 4) | flags]) + encode_remaining_length(len(payload))
    sock.sendall(header + payload)


def _read_exact(sock, count):
    data = bytearray()
    while len(data) < count:
        chunk = sock.recv(count - len(data))
        if not chunk:
            fail("Connection closed by the broker")
        data.extend(chunk)
    return bytes(data)


def read_packet(sock):
    first = _read_exact(sock, 1)[0]
    multiplier = 1
    remaining = 0
    for _ in range(4):
        digit = _read_exact(sock, 1)[0]
        remaining += (digit & 0x7F) * multiplier
        if not digit & 0x80:
            break
        multiplier *= 128
    else:
        fail("Malformed remaining length received from broker")
    payload = _read_exact(sock, remaining) if remaining else b""
    return first >> 4, first & 0x0F, payload


# ---------------------------------------------------------------------------
# MQTT operations
# ---------------------------------------------------------------------------

def mqtt_login(sock, config):
    # Connect flags: username (0x80) | password (0x40) | clean session (0x02)
    flags = 0xC2
    variable_header = (
        mqtt_string("MQTT") + bytes([4, flags]) + KEEP_ALIVE_S.to_bytes(2, "big")
    )
    payload = (
        mqtt_string(CLIENT_ID)
        + mqtt_string(config["mqtt_user"])
        + mqtt_string(config["mqtt_password"])
    )
    send_packet(sock, 1, 0, variable_header + payload)

    packet_type, _, payload = read_packet(sock)
    if packet_type != 2 or len(payload) < 2:
        fail("[2/4] MQTT login: expected CONNACK from broker, got something else.")
    return_code = payload[1]
    if return_code != 0:
        reasons = {
            1: "unacceptable protocol version",
            2: "client identifier rejected",
            3: "broker unavailable",
            4: "bad username or password",
            5: "not authorized",
        }
        fail(
            f"[2/4] MQTT login: broker rejected the credentials (CONNACK code "
            f"{return_code}: {reasons.get(return_code, 'unknown')}). Check "
            f"mqtt_user/mqtt_password in {SECRETS_FILE.name}."
        )


def mqtt_subscribe(sock, topic):
    payload = (
        SUBSCRIBE_PACKET_ID.to_bytes(2, "big") + mqtt_string(topic) + b"\x00"  # QoS 0
    )
    send_packet(sock, 8, 2, payload)  # SUBSCRIBE

    while True:
        packet_type, _, payload = read_packet(sock)
        if packet_type == 9:  # SUBACK
            if len(payload) < 3:
                fail(f"[3/4] Subscribe: malformed SUBACK for topic \"{topic}\".")
            if payload[2] == 0x80:
                fail(
                    f"[3/4] Subscribe: broker denied subscription to \"{topic}\" "
                    "(not authorized). Check mqtt_topic and the broker ACLs."
                )
            return
        # Any other packet is ignored while waiting for SUBACK.


def mqtt_publish(sock, topic, message):
    # PUBLISH with QoS 1 so the broker acknowledges with PUBACK
    payload = (
        mqtt_string(topic) + PUBLISH_PACKET_ID.to_bytes(2, "big") + message
    )
    send_packet(sock, 3, 2, payload)


def wait_for_puback_and_echo(sock, topic, message):
    """Wait until the broker PUBACKs our publish and our message comes back
    on the subscription. Returns (puback_received, echo_received)."""
    puback_received = False
    echo_received = False
    deadline = time.monotonic() + TIMEOUT_S

    while time.monotonic() < deadline and not (puback_received and echo_received):
        sock.settimeout(max(0.1, deadline - time.monotonic()))
        try:
            packet_type, flags, payload = read_packet(sock)
        except socket.timeout:
            break

        if packet_type == 4 and len(payload) >= 2:  # PUBACK
            if int.from_bytes(payload[:2], "big") == PUBLISH_PACKET_ID:
                puback_received = True
        elif packet_type == 3:  # PUBLISH received on our subscription
            topic_len = int.from_bytes(payload[:2], "big")
            received_topic = payload[2 : 2 + topic_len].decode("utf-8", "replace")
            qos = (flags >> 1) & 0x03
            offset = 2 + topic_len
            if qos > 0:
                offset += 2  # skip packet identifier
            received_message = payload[offset:]
            if received_topic == topic and received_message == message:
                echo_received = True

    return puback_received, echo_received


# ---------------------------------------------------------------------------
# Main test
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", help="Override mqtt_server from secrets.cpp")
    parser.add_argument("--port", type=int, help="Override mqtt_port from secrets.cpp")
    args = parser.parse_args()

    print("MQTT credentials & topics test")
    config = parse_secrets(SECRETS_FILE)
    if args.server is not None:
        config["mqtt_server"] = args.server
        print(f"(overriding mqtt_server -> {args.server})")
    if args.port is not None:
        config["mqtt_port"] = args.port
        print(f"(overriding mqtt_port -> {args.port})")
    validate(config)

    server = config["mqtt_server"]
    port = config["mqtt_port"]
    topic = config["mqtt_topic"]
    sub_topic = config["mqtt_sub_topic"]

    print(f"Secrets file : {SECRETS_FILE}")
    print(f"Broker       : {server}:{port}")
    print(f"Username     : {config['mqtt_user']} (password not displayed)")
    print(f"Publish topic: {topic}")
    print()

    # Step 1: TCP connection
    try:
        sock = socket.create_connection((server, port), timeout=TIMEOUT_S)
    except socket.gaierror as exc:
        fail(f"[1/4] TCP connection: cannot resolve broker host \"{server}\": {exc}. "
             "Check mqtt_server in secrets.cpp.")
    except ConnectionRefusedError:
        fail(f"[1/4] TCP connection: connection to {server}:{port} was refused. "
             "Is the broker running, and is this machine on the same network?")
    except socket.timeout:
        fail(f"[1/4] TCP connection: timed out connecting to {server}:{port}. "
             "Check mqtt_server/mqtt_port and network reachability.")
    except OSError as exc:
        fail(f"[1/4] TCP connection: cannot connect to {server}:{port}: {exc}")

    print("[1/4] TCP connection to broker ............... OK")
    sock.settimeout(TIMEOUT_S)

    try:
        # Step 2: MQTT authentication
        mqtt_login(sock, config)
        print("[2/4] MQTT login (username/password) ...... OK")

        # Optional: verify the firmware's subscription topic too
        if sub_topic:
            if sub_topic == topic:
                print("       (mqtt_sub_topic equals mqtt_topic; already subscribed)")
            else:
                mqtt_subscribe(sock, sub_topic)
                print(f"       mqtt_sub_topic \"{sub_topic}\" subscription ... OK")
        else:
            print("       NOTE: mqtt_sub_topic is empty; the firmware now skips")
            print("       subscribing (no command channel). Publish topic unaffected.")

        # Step 3: subscribe to the publish topic (needed for the round-trip check)
        mqtt_subscribe(sock, topic)
        print(f"[3/4] Subscribe to \"{topic}\" ........... OK")

        # Step 4: publish simulated data (randomized each run) and verify it
        sim_temp = random.uniform(*TEMP_RANGE)
        sim_hum = random.uniform(*HUM_RANGE)
        sim_gas = random.uniform(*GAS_RANGE)
        message = (
            f'{{"TP": {sim_temp:.2f}, "HM": {sim_hum:.2f}, "GR": {sim_gas:.2f}}}'
        ).encode("utf-8")
        mqtt_publish(sock, topic, message)
        puback, echo = wait_for_puback_and_echo(sock, topic, message)

        if not puback:
            fail(
                "[4/4] Publish: broker did not acknowledge the message (PUBACK "
                f"timeout) for topic \"{topic}\". Check mqtt_topic and broker ACLs."
            )
        if not echo:
            fail(
                "[4/4] Round-trip: publish was acknowledged, but the message was not "
                f"received back on \"{topic}\". Check the topic name and broker ACLs."
            )
        print("[4/4] Publish simulated data + round-trip . OK")
        print(f"       Simulated payload sent: {message.decode()}")

        send_packet(sock, 14, 0)  # DISCONNECT
        print("\nTEST PASSED: credentials and topics work with the MQTT broker.")
        return 0
    finally:
        sock.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TestFailure as exc:
        print(f"\nTEST FAILED: {exc}")
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
