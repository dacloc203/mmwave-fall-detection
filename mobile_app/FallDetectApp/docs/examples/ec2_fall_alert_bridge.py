#!/usr/bin/env python3
"""Single-device MQTT -> durable alert state -> recurring FCM bridge.

Replaces the old FCM-only bridge, not the FastAPI/SQLite history collector.
See ../recurring-fall-alerts.md before deployment. Dependencies are imported
only by main(), so the state machine can be tested without FCM credentials.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import json
import logging
import os
from pathlib import Path
import signal
import sqlite3
import threading
import time
import uuid

LOG = logging.getLogger("fall-alert-bridge")
STATE_TOPIC = "system/alert_state"
REMINDER_TOPIC = "system/alert_reminder"
APP_ACK_TOPIC = "app/control/alert_ack"
HARDWARE_ACK_TOPIC = "device/alert_ack"
FALL_TOPIC = "radar/fall_alert"
INTERVAL_SECONDS = 5.0


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class AlertRepository:
    def __init__(self, path, device_id="pi-01"):
        self.path = str(path)
        self.device_id = device_id
        self.lock = threading.RLock()
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS current_alert (
                device_id TEXT PRIMARY KEY, revision INTEGER NOT NULL,
                alert_id TEXT, active INTEGER NOT NULL,
                occurred_at TEXT, updated_at TEXT NOT NULL,
                reminder_seq INTEGER NOT NULL DEFAULT 0,
                acknowledged_by TEXT, clear_fcm_pending INTEGER NOT NULL DEFAULT 0
            )""")
            db.execute("""INSERT OR IGNORE INTO current_alert
                (device_id, revision, active, updated_at) VALUES (?, 0, 0, ?)""",
                       (device_id, utc_now()))

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def _row(self, db):
        return dict(db.execute("SELECT * FROM current_alert WHERE device_id = ?",
                               (self.device_id,)).fetchone())

    def read(self):
        with self.lock, self._connect() as db:
            return self._row(db)

    def start(self):
        with self.lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self._row(db)
            if current["active"]:
                return current, False  # One unfinished incident, not a new one every reminder.
            now = utc_now()
            db.execute("""UPDATE current_alert SET revision = revision + 1,
                alert_id = ?, active = 1, occurred_at = ?, updated_at = ?,
                reminder_seq = 0, acknowledged_by = NULL, clear_fcm_pending = 0
                WHERE device_id = ?""", (str(uuid.uuid4()), now, now, self.device_id))
            return self._row(db), True

    def acknowledge(self, ack, source):
        if not isinstance(ack, dict) or ack.get("version") != 1:
            return None
        if ack.get("device_id") != self.device_id or not isinstance(ack.get("alert_id"), str):
            return None
        if type(ack.get("revision")) is not int:
            return None
        with self.lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self._row(db)
            if not current["active"] or ack["alert_id"] != current["alert_id"] or ack["revision"] != current["revision"]:
                return None
            db.execute("""UPDATE current_alert SET revision = revision + 1, active = 0,
                updated_at = ?, acknowledged_by = ?, clear_fcm_pending = 1 WHERE device_id = ?""",
                       (utc_now(), source, self.device_id))
            return self._row(db)

    def next_reminder(self):
        with self.lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self._row(db)["active"]:
                return None
            db.execute("UPDATE current_alert SET reminder_seq = reminder_seq + 1 WHERE device_id = ?",
                       (self.device_id,))
            return self._row(db)

    def clear_delivered(self, state):
        with self.lock, self._connect() as db:
            db.execute("""UPDATE current_alert SET clear_fcm_pending = 0
                WHERE device_id = ? AND revision = ? AND active = 0""",
                       (self.device_id, state["revision"]))

    def is_current(self, state):
        current = self.read()
        return (current["revision"], current["alert_id"], bool(current["active"])) == (
            state["revision"], state["alert_id"], bool(state["active"]))


def wire_state(row, reminder=False):
    state = {"version": 1, "device_id": row["device_id"], "alert_id": row["alert_id"],
             "active": bool(row["active"]), "revision": row["revision"],
             "occurred_at": row["occurred_at"], "updated_at": row["updated_at"]}
    if reminder:
        state["reminder_seq"] = row["reminder_seq"]
    return state


def fcm_data(row):
    data = wire_state(row, reminder=bool(row["active"]))
    data = {key: "" if value is None else str(int(value)) if isinstance(value, bool) else str(value)
            for key, value in data.items()}
    data.update(type="FALL_ALERT" if row["active"] else "FALL_RESOLVED",
                title="⚠️ PHÁT HIỆN TÉ NGÃ!" if row["active"] else "Đã xác nhận cảnh báo",
                body="Hệ thống radar XM125 vừa ghi nhận sự cố bất thường." if row["active"]
                else "Cảnh báo đã được xác nhận trên ứng dụng hoặc phần cứng.")
    return data


class AlertEngine:
    def __init__(self, repository, publish, enqueue_push, clock=time.monotonic):
        self.repository = repository
        self.publish = publish
        self.enqueue_push = enqueue_push
        self.clock = clock
        self.lock = threading.RLock()
        self.next_due = 0.0
        self.next_clear_due = 0.0

    def publish_state(self):
        with self.lock:
            self.publish(STATE_TOPIC, json.dumps(wire_state(self.repository.read())), 1, True)

    def handle(self, topic, payload, retained=False):
        if retained or len(payload) > 4096:
            return
        if isinstance(payload, bytes):
            try:
                payload = payload.decode("utf-8")
            except UnicodeDecodeError:
                return
        with self.lock:
            if topic == FALL_TOPIC and payload.strip() == "1":
                state, created = self.repository.start()
                if created:
                    LOG.warning("New fall alert %s", state["alert_id"])
                    self.next_due = 0.0
                    self.publish_state()
                    self.tick()
            elif topic in (APP_ACK_TOPIC, HARDWARE_ACK_TOPIC):
                try:
                    ack = json.loads(payload)
                except (ValueError, TypeError):
                    return
                source = "app" if topic == APP_ACK_TOPIC else "hardware"
                state = self.repository.acknowledge(ack, source)
                if state is None:
                    # Duplicate/stale acknowledgements must not silence a newer
                    # incident. Return the latest snapshot to drain app outboxes.
                    self.publish_state()
                    return
                LOG.info("Alert %s acknowledged by %s", state["alert_id"], source)
                self.publish_state()
                if source == "app":
                    # Compatibility with the current hardware command. Future
                    # hardware must also reconcile retained alert_state by ID.
                    self.publish("app/control/alert", "dismiss", 1, False)
                self.enqueue_push(state)
                self.next_clear_due = self.clock() + INTERVAL_SECONDS

    def tick(self):
        with self.lock:
            now = self.clock()
            current = self.repository.read()
            if current["active"] and now >= self.next_due:
                state = self.repository.next_reminder()
                self.next_due = now + INTERVAL_SECONDS  # No catch-up burst after downtime.
                if state is not None:
                    self.publish(REMINDER_TOPIC, json.dumps(wire_state(state, reminder=True)), 0, False)
                    self.enqueue_push(state)
            elif not current["active"] and current["clear_fcm_pending"] and now >= self.next_clear_due:
                self.next_clear_due = now + INTERVAL_SECONDS
                self.enqueue_push(current)


class PushWorker(threading.Thread):
    """FCM network I/O never holds the acknowledgement/state-machine lock."""
    def __init__(self, repository, sender, stopping):
        super().__init__(name="fcm", daemon=True)
        self.repository = repository
        self.sender = sender
        self.stopping = stopping
        self.condition = threading.Condition()
        self.latest = None

    def enqueue(self, state):
        with self.condition:
            self.latest = state  # Replace an unsent old reminder, never build a backlog.
            self.condition.notify()

    def run(self):
        while not self.stopping.is_set():
            with self.condition:
                if self.latest is None:
                    self.condition.wait(timeout=0.5)
                state, self.latest = self.latest, None
            if state is None or not self.repository.is_current(state):
                continue
            try:
                self.sender(state)
                if not state["active"]:
                    self.repository.clear_delivered(state)
            except Exception:
                LOG.exception("FCM failed; next scheduled delivery will retry")


def firebase_sender(key_path, topic):
    import firebase_admin
    from firebase_admin import credentials, messaging
    firebase_admin.initialize_app(credentials.Certificate(key_path))

    def send(state):
        collapse = "fall-" + state["device_id"]
        ttl_seconds = 60 if state["active"] else 86400
        data = fcm_data(state)
        # Android displays active alerts even when the React Native process is
        # absent. Keep incident metadata in data for taps/acknowledgements.
        # Resolutions stay silent. APNs retains its existing background flow.
        notification = messaging.AndroidNotification(
            title=data["title"], body=data["body"], channel_id="critical_alert",
            tag="fall-" + state["device_id"] + "-" + state["alert_id"],
            sound="default", color="#E74C3C", priority="high",
            sticky=True,
        ) if state["active"] else None
        message = messaging.Message(
            data=data, topic=topic,
            android=messaging.AndroidConfig(priority="high", ttl=timedelta(seconds=ttl_seconds),
                                            collapse_key=collapse, notification=notification),
            apns=messaging.APNSConfig(
                headers={"apns-priority": "5", "apns-push-type": "background", "apns-collapse-id": collapse,
                         "apns-expiration": str(int(time.time()) + ttl_seconds)},
                payload=messaging.APNSPayload(messaging.Aps(content_available=True)),
            ),
        )
        response = messaging.send(message)
        LOG.info("FCM accepted type=%s alert_id=%s revision=%s seq=%s message_id=%s",
                 data["type"], state["alert_id"], state["revision"],
                 data.get("reminder_seq", "-"), response)
    return send


def main():
    import paho.mqtt.client as mqtt
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--broker", default="localhost")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--device-id", default="pi-01")
    parser.add_argument("--database", default="fall_alerts.db")
    parser.add_argument("--firebase-key", default=os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "firebase_key.json"))
    parser.add_argument("--fcm-topic", default="fall_alerts")
    parser.add_argument("--dry-run", action="store_true", help="Log instead of calling FCM; MQTT is still real")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    database = Path(args.database).resolve()
    database.parent.mkdir(parents=True, exist_ok=True)
    # Linux/EC2: one coordinator per database. A second process must not repeat
    # notifications or alternate different retained snapshots.
    lock_file = open(str(database) + ".lock", "a", encoding="utf-8")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Another alert bridge already owns this database")
    stopping = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda signum, frame: stopping.set())
    repository = AlertRepository(database, args.device_id)
    LOG.info("Starting bridge device=%s database=%s broker=%s:%s fcm_topic=%s interval=%ss",
             args.device_id, database, args.broker, args.port, args.fcm_topic, INTERVAL_SECONDS)
    sender = (lambda state: LOG.info("DRY RUN FCM %s", json.dumps(fcm_data(state)))) if args.dry_run else firebase_sender(args.firebase_key, args.fcm_topic)
    push = PushWorker(repository, sender, stopping)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="fall-alert-bridge-" + args.device_id)
    if os.getenv("MQTT_USERNAME"):
        client.username_pw_set(os.environ["MQTT_USERNAME"], os.getenv("MQTT_PASSWORD"))
    client.reconnect_delay_set(1, 10)

    def publish(topic, payload, qos, retained):
        if client.is_connected():
            client.publish(topic, payload, qos=qos, retain=retained)

    engine = AlertEngine(repository, publish, push.enqueue)

    def on_connect(mqtt_client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            LOG.error("MQTT connection rejected: %s", reason_code)
            return
        result, mid = mqtt_client.subscribe([(FALL_TOPIC, 1), (APP_ACK_TOPIC, 1), (HARDWARE_ACK_TOPIC, 1)])
        LOG.info("MQTT connected; subscribe request rc=%s mid=%s", result, mid)
        engine.publish_state()

    def on_subscribe(mqtt_client, userdata, mid, reason_codes, properties):
        if any(code.is_failure for code in reason_codes):
            LOG.error("MQTT subscription rejected: %s", reason_codes)
        else:
            LOG.info("MQTT subscriptions ready mid=%s", mid)

    def on_disconnect(mqtt_client, userdata, disconnect_flags, reason_code, properties):
        LOG.warning("MQTT disconnected: %s; automatic reconnect enabled", reason_code)

    def on_message(mqtt_client, userdata, message):
        try:
            engine.handle(message.topic, message.payload, message.retain)
        except Exception:
            LOG.exception("Failed to process MQTT message on %s", message.topic)

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.connect_async(args.broker, args.port, 30)
    client.loop_start()
    push.start()
    try:
        while not stopping.wait(0.1):
            engine.tick()
    finally:
        stopping.set()
        client.disconnect()
        client.loop_stop()
        push.join(timeout=3)
        lock_file.close()


if __name__ == "__main__":
    main()
