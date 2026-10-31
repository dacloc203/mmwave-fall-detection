import sqlite3
import tempfile
import unittest
from pathlib import Path

from ec2_mqtt_history import record_mqtt_message, subscribe_history_topics


class HistoryBridgeTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = str(Path(self.directory.name) / "logs.db")
        with sqlite3.connect(self.db) as conn:
            conn.execute("""CREATE TABLE logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT,
                payload TEXT, event_type TEXT, timestamp TEXT
            )""")

    def tearDown(self):
        self.directory.cleanup()

    def rows(self):
        with sqlite3.connect(self.db) as conn:
            return conn.execute("SELECT payload, event_type, timestamp FROM logs ORDER BY id").fetchall()

    def test_retained_baseline_then_real_power_changes_only(self):
        self.assertFalse(record_mqtt_message(self.db, "system/power", "0", True))
        self.assertTrue(record_mqtt_message(self.db, "system/power", "1"))
        self.assertFalse(record_mqtt_message(self.db, "system/power", "1"))
        self.assertFalse(record_mqtt_message(self.db, "system/power", "ON", True))
        self.assertTrue(record_mqtt_message(self.db, "system/power", "OFF"))
        self.assertEqual([(r[0], r[1]) for r in self.rows()], [("1", "SYSTEM_ON"), ("0", "SYSTEM_OFF")])
        self.assertTrue(all(r[2].endswith("Z") for r in self.rows()))

    def test_upgrade_uses_payload_even_if_old_event_type_was_wrong(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO logs (topic, payload, event_type, timestamp) VALUES (?, ?, ?, ?)",
                         ("system/power", "1", "SYSTEM_OFF", "2026-10-28T16:36:23Z"))
        self.assertFalse(record_mqtt_message(self.db, "system/power", "1"))
        self.assertTrue(record_mqtt_message(self.db, "system/power", "0"))
        self.assertEqual(len(self.rows()), 2)

    def test_invalid_power_and_retained_fall_are_not_events(self):
        self.assertFalse(record_mqtt_message(self.db, "system/power", "garbage"))
        self.assertFalse(record_mqtt_message(self.db, "radar/fall_alert", "1", True))
        self.assertEqual(self.rows(), [])

    def test_two_real_falls_are_preserved(self):
        self.assertTrue(record_mqtt_message(self.db, "radar/fall_alert", "1"))
        self.assertTrue(record_mqtt_message(self.db, "radar/fall_alert", "1"))
        self.assertEqual(len(self.rows()), 2)

    def test_subscriptions_include_hardware_last_will_topic(self):
        class Client:
            def subscribe(self, topics):
                self.topics = topics
                return (0, 1)
        client = Client()
        self.assertEqual(subscribe_history_topics(client), (0, 1))
        self.assertIn(("system/availability", 1), client.topics)
        self.assertIn(("system/power", 1), client.topics)

    def test_app_shutdown_and_later_power_loss_are_separate_events(self):
        self.assertFalse(record_mqtt_message(self.db, "system/availability", "online", True))
        self.assertFalse(record_mqtt_message(self.db, "system/power", "1", True))
        self.assertTrue(record_mqtt_message(self.db, "system/power", "0"))
        self.assertTrue(record_mqtt_message(self.db, "system/availability", "offline"))
        self.assertFalse(record_mqtt_message(self.db, "system/availability", "offline"))
        self.assertTrue(record_mqtt_message(self.db, "system/availability", "online"))
        self.assertEqual([(row[0], row[1]) for row in self.rows()], [
            ("0", "SYSTEM_OFF"), ("offline", "DEVICE_OFFLINE"), ("online", "DEVICE_ONLINE"),
        ])

    def test_retained_offline_is_a_baseline_not_a_new_outage(self):
        self.assertFalse(record_mqtt_message(self.db, "system/availability", "offline", True))
        self.assertFalse(record_mqtt_message(self.db, "system/availability", "offline"))
        self.assertEqual(self.rows(), [])
        self.assertTrue(record_mqtt_message(self.db, "system/availability", "ONLINE"))
        self.assertEqual(self.rows()[0][1], "DEVICE_ONLINE")

    def test_availability_dedup_survives_collector_restart(self):
        self.assertTrue(record_mqtt_message(self.db, "system/availability", "offline"))
        # Each helper call opens a fresh SQLite connection, as after restart.
        self.assertFalse(record_mqtt_message(self.db, "system/availability", "offline"))
        self.assertFalse(record_mqtt_message(self.db, "system/availability", "offline", True))
        self.assertEqual(len(self.rows()), 1)

    def test_invalid_availability_does_not_invent_a_power_off(self):
        self.assertFalse(record_mqtt_message(self.db, "system/availability", "no-power"))
        self.assertEqual(self.rows(), [])


if __name__ == "__main__":
    unittest.main()
