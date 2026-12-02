"""Helpers for the existing single-device EC2 bridge; not a deployed server.

Import record_mqtt_message from the existing on_message handler. The existing
logs table and API/auth/FCM configuration remain owned by that server.
"""

import sqlite3
from datetime import datetime, timezone


HISTORY_TOPICS = [
    ("system/power", 1),
    ("system/network", 1),
    ("system/availability", 1),
    ("radar/fall_alert", 1),
]


def subscribe_history_topics(client):
    """Call from on_connect, including broker reconnects, to capture LWT."""
    return client.subscribe(HISTORY_TOPICS)


def classify(topic, payload):
    payload = payload.strip()
    if topic == "system/power":
        normalized = payload.upper()
        if normalized in ("1", "ON", "TRUE"):
            return "SYSTEM_ON", "1"
        if normalized in ("0", "OFF", "FALSE"):
            return "SYSTEM_OFF", "0"
    elif topic == "radar/fall_alert" and payload == "1":
        return "FALL_DETECTED", payload
    elif topic == "system/network" and payload:
        return "NETWORK_SWITCH", payload
    elif topic == "system/availability" and payload.lower() in ("online", "offline"):
        normalized = payload.lower()
        return ("DEVICE_ONLINE" if normalized == "online" else "DEVICE_OFFLINE"), normalized
    return None


def record_mqtt_message(db_path, topic, payload, retained=False):
    """Return True only if a new live event was committed.

    Retained power/network/availability messages establish a baseline, not
    a new event. Keep that baseline in SQLite so reconnect/restart/repeated
    state publications cannot create fake on/off transitions.
    Raw fall=1 has no event ID: never collapse two fall alerts by time/value.
    """
    event = classify(topic, payload)
    if event is None:
        return False
    event_type, payload = event
    state_topic = topic in ("system/power", "system/network", "system/availability")
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""CREATE TABLE IF NOT EXISTS mqtt_last_state (
                topic TEXT PRIMARY KEY, payload TEXT NOT NULL
            )""")
            if state_topic:
                previous = conn.execute(
                    "SELECT payload FROM mqtt_last_state WHERE topic = ?", (topic,)
                ).fetchone()
                # Seed from the existing DB when upgrading a running bridge.
                if previous is None:
                    previous = conn.execute(
                        "SELECT payload FROM logs WHERE topic = ? ORDER BY id DESC LIMIT 1",
                        (topic,),
                    ).fetchone()
                previous_event = classify(topic, previous[0]) if previous else None
                conn.execute(
                    "INSERT OR REPLACE INTO mqtt_last_state (topic, payload) VALUES (?, ?)",
                    (topic, payload),
                )
                if retained or (previous_event and previous_event[1] == payload):
                    return False
            elif retained:
                return False
            timestamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            conn.execute(
                "INSERT INTO logs (topic, payload, event_type, timestamp) VALUES (?, ?, ?, ?)",
                (topic, payload, event_type, timestamp),
            )
        return True
    finally:
        conn.close()
