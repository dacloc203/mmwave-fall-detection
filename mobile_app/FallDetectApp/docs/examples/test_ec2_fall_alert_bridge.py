import json
from pathlib import Path
import tempfile
import types
import threading
import time
import unittest
from unittest.mock import Mock, patch

from ec2_fall_alert_bridge import (
    AlertRepository, AlertEngine, PushWorker, fcm_data, wire_state, firebase_sender,
    FALL_TOPIC, STATE_TOPIC, REMINDER_TOPIC, APP_ACK_TOPIC, HARDWARE_ACK_TOPIC,
)


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / 'alerts.db'
        self.repo = AlertRepository(self.db)
        self.now = 0.0
        self.published = []
        self.pushed = []
        self.engine = AlertEngine(self.repo, lambda *args: self.published.append(args),
                                  self.pushed.append, lambda: self.now)

    def tearDown(self):
        self.temp.cleanup()

    def start(self):
        self.engine.handle(FALL_TOPIC, '1')
        return self.repo.read()

    def ack(self, state, topic=APP_ACK_TOPIC):
        self.engine.handle(topic, json.dumps({
            'version': 1, 'device_id': state['device_id'],
            'alert_id': state['alert_id'], 'revision': state['revision'],
        }))

    def test_empty_and_retained_fall_do_not_start_alarm(self):
        self.engine.publish_state()
        self.engine.handle(FALL_TOPIC, '1', retained=True)
        self.engine.handle(FALL_TOPIC, '0')
        self.engine.tick()
        state = json.loads(self.published[0][1])
        self.assertEqual((state['active'], state['revision'], state['alert_id']), (False, 0, None))
        self.assertEqual(self.pushed, [])

    def test_immediate_then_every_five_seconds_without_history_republication(self):
        initial = self.start()
        self.assertEqual(len(self.pushed), 1)
        self.now = 4.99
        self.engine.tick()
        self.assertEqual(len(self.pushed), 1)
        self.now = 5.0
        self.engine.tick()
        self.now = 10.0
        self.engine.tick()
        self.assertEqual([s['reminder_seq'] for s in self.pushed], [1, 2, 3])
        self.assertEqual({s['alert_id'] for s in self.pushed}, {initial['alert_id']})
        self.assertEqual(self.published[0][0], STATE_TOPIC)
        self.assertEqual(len([p for p in self.published if p[0] == REMINDER_TOPIC]), 3)
        self.assertFalse(any(p[0] == FALL_TOPIC for p in self.published))

    def test_more_raw_falls_keep_one_unacknowledged_incident(self):
        initial = self.start()
        self.now = 2
        self.engine.handle(FALL_TOPIC, '1')
        self.assertEqual(self.repo.read()['alert_id'], initial['alert_id'])
        self.assertEqual(len(self.pushed), 1)
        self.now = 5
        self.engine.tick()
        self.assertEqual(len(self.pushed), 2)

    def test_app_ack_stops_reminders_and_sends_existing_hardware_dismiss(self):
        initial = self.start()
        self.ack(initial)
        cleared = self.repo.read()
        self.assertFalse(cleared['active'])
        self.assertEqual(cleared['revision'], initial['revision'] + 1)
        self.assertIn(('app/control/alert', 'dismiss', 1, False), self.published)
        self.repo.clear_delivered(cleared)
        count = len(self.pushed)
        self.now = 100
        self.engine.tick()
        self.assertEqual(len(self.pushed), count)

    def test_hardware_ack_stops_all_reminders(self):
        self.ack(self.start(), HARDWARE_ACK_TOPIC)
        self.assertFalse(self.repo.read()['active'])
        self.assertEqual(self.repo.read()['acknowledged_by'], 'hardware')
        self.now = 5
        self.engine.tick()
        self.assertTrue(all(not s['active'] for s in self.pushed[1:]))

    def test_stale_duplicate_foreign_and_retained_ack_never_clear_new_incident(self):
        old = self.start()
        self.ack(old)
        new = self.start()
        self.ack(old)
        self.ack({**new, 'device_id': 'other-device'})
        self.ack({**new, 'revision': new['revision'] - 1})
        self.engine.handle(APP_ACK_TOPIC, json.dumps({'version': 1, 'device_id': 'pi-01',
            'alert_id': new['alert_id'], 'revision': new['revision']}), retained=True)
        self.assertTrue(self.repo.read()['active'])
        self.assertEqual(self.repo.read()['alert_id'], new['alert_id'])

    def test_restarts_continue_same_incident_with_increasing_sequence(self):
        initial = self.start()
        reopened = AlertRepository(self.db)
        pushed = []
        restarted = AlertEngine(reopened, lambda *args: None, pushed.append, lambda: 0)
        restarted.tick()
        self.assertEqual(pushed[0]['alert_id'], initial['alert_id'])
        self.assertEqual(pushed[0]['reminder_seq'], 2)
        self.ack(reopened.read())
        restarted.tick()
        self.assertFalse(reopened.read()['active'])

    def test_failed_clear_delivery_is_retried_without_restarting_active_reminders(self):
        self.ack(self.start())
        self.now = 5
        self.engine.tick()
        self.now = 10
        self.engine.tick()
        self.assertEqual(len(self.pushed), 4)
        self.assertTrue(all(not state['active'] for state in self.pushed[1:]))
        self.repo.clear_delivered(self.repo.read())
        self.now = 15
        self.engine.tick()
        self.assertEqual(len(self.pushed), 4)

    def test_scheduler_does_not_burst_after_a_long_pause(self):
        self.start()
        self.now = 1000
        self.engine.tick()
        self.engine.tick()
        self.assertEqual(len(self.pushed), 2)

    def test_fcm_contract_has_only_strings_and_preserves_incident_metadata(self):
        state = self.start()
        data = fcm_data(state)
        self.assertTrue(all(isinstance(v, str) for v in data.values()))
        self.assertEqual(data['type'], 'FALL_ALERT')
        self.assertEqual(data['active'], '1')
        self.assertEqual(data['alert_id'], state['alert_id'])
        self.assertEqual(data['reminder_seq'], '1')
        self.ack(state)
        clear = fcm_data(self.repo.read())
        self.assertEqual(clear['type'], 'FALL_RESOLVED')
        self.assertEqual(clear['active'], '0')
        self.assertEqual(wire_state(self.repo.read())['revision'], 2)

    def test_android_renders_active_push_without_js_and_clear_stays_silent(self):
        firebase = types.ModuleType('firebase_admin')
        firebase.initialize_app = Mock()
        firebase.credentials = types.SimpleNamespace(Certificate=Mock())
        messaging = types.SimpleNamespace(
            Message=lambda **kwargs: types.SimpleNamespace(**kwargs),
            AndroidConfig=lambda **kwargs: types.SimpleNamespace(**kwargs),
            AndroidNotification=lambda **kwargs: types.SimpleNamespace(**kwargs),
            APNSConfig=lambda **kwargs: types.SimpleNamespace(**kwargs),
            APNSPayload=lambda value: value, Aps=lambda **kwargs: kwargs, send=Mock(),
        )
        firebase.messaging = messaging
        with patch.dict('sys.modules', {'firebase_admin': firebase}):
            send = firebase_sender('fixture-key.json', 'fall_alerts')
            state = self.start()
            send(state)
            message = messaging.send.call_args.args[0]
            self.assertFalse(hasattr(message, 'notification'))
            self.assertEqual(message.topic, 'fall_alerts')
            self.assertEqual(message.android.priority, 'high')
            self.assertEqual(message.android.ttl.total_seconds(), 60)
            self.assertEqual(message.android.notification.channel_id, 'critical_alert')
            self.assertEqual(message.android.notification.tag, 'fall-pi-01-' + state['alert_id'])
            self.assertEqual(message.android.notification.title, message.data['title'])
            self.assertTrue(message.android.notification.sticky)
            self.now = 5
            self.engine.tick()
            send(self.repo.read())
            repeated = messaging.send.call_args.args[0]
            self.assertEqual(repeated.android.notification.tag, message.android.notification.tag)
            self.assertEqual(repeated.data['reminder_seq'], '2')
            self.assertEqual(repeated.android.collapse_key, message.android.collapse_key)
            self.assertEqual(message.apns.headers['apns-push-type'], 'background')
            self.ack(state)
            send(self.repo.read())
            message = messaging.send.call_args.args[0]
            self.assertEqual(message.data['type'], 'FALL_RESOLVED')
            self.assertEqual(message.android.ttl.total_seconds(), 86400)
            self.assertIsNone(message.android.notification)

    def test_slow_fcm_never_blocks_hardware_acknowledgement(self):
        entered = threading.Event()
        release = threading.Event()
        stopped = threading.Event()
        sent = []

        def sender(state):
            if state['active']:
                entered.set()
                release.wait(2)
            sent.append(state)

        worker = PushWorker(self.repo, sender, stopped)
        self.engine.enqueue_push = worker.enqueue
        worker.start()
        try:
            state = self.start()
            self.assertTrue(entered.wait(1))
            began = time.monotonic()
            self.ack(state, HARDWARE_ACK_TOPIC)
            self.assertLess(time.monotonic() - began, 0.5)
            self.assertFalse(self.repo.read()['active'])
            release.set()
            deadline = time.monotonic() + 2
            while len(sent) < 2 and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual([bool(s['active']) for s in sent], [True, False])
        finally:
            release.set()
            stopped.set()
            worker.join(2)

    def test_real_firebase_sdk_encodes_payload_offline_when_installed(self):
        try:
            from firebase_admin import messaging
        except ImportError:
            self.skipTest('Install bridge requirements to run the real SDK contract check')
        # Real constructors/validator; replace only credentials and network.
        with patch('firebase_admin.initialize_app'), patch('firebase_admin.credentials.Certificate'), \
             patch('firebase_admin.messaging.send', return_value='offline-test') as send:
            sender = firebase_sender('unused-test-key.json', 'fall_alerts')
            state = self.start()
            sender(state)
            payload = messaging._MessagingService.encode_message(send.call_args.args[0])
            self.assertEqual(payload['android']['notification']['channel_id'], 'critical_alert')
            self.assertTrue(payload['android']['notification']['sticky'])
            self.assertEqual(payload['android']['notification']['notification_priority'], 'PRIORITY_HIGH')
            self.assertEqual(payload['android']['ttl'], '60s')
            self.assertEqual(payload['data']['reminder_seq'], '1')
            self.ack(state)
            sender(self.repo.read())
            payload = messaging._MessagingService.encode_message(send.call_args.args[0])
            self.assertNotIn('notification', payload['android'])
            self.assertEqual(payload['android']['ttl'], '86400s')


if __name__ == '__main__':
    unittest.main()
