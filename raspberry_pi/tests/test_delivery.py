"""Failure injection for PUBACK loss, broker outage, TTL, heartbeat and SIM failover."""
from pathlib import Path
import json
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from raspberry_pi.src.alert.mqtt.alert_delivery import FallDelivery
from raspberry_pi.src.alert.mqtt.client import MqttUplink


class Clock:
    def __init__(self):
        self.now = 100.
    def __call__(self):
        return self.now
    def advance(self, seconds):
        self.now += seconds


class Message:
    def __init__(self, mid, rc=0, done=False):
        self.mid, self.rc, self.done = mid, rc, done
    def is_published(self):
        if self.rc == 4:
            raise RuntimeError('Queued while disconnected')
        return self.done


class Client:
    def __init__(self):
        self.sent, self.messages = [], []
        self.rc = 0
    def publish(self, topic, payload, qos=0, retain=False):
        self.sent.append((topic, payload, qos, retain))
        message = Message(len(self.sent), self.rc, done=qos == 0)
        self.messages.append(message)
        return message


class Sim:
    def __init__(self, alive=True, accepted=True):
        self.requests = []
        self.alive, self.accepted = alive, accepted
    def is_alive(self):
        return self.alive
    def submit(self, **kwargs):
        self.requests.append(kwargs)
        return self.accepted
    def snapshot(self):
        return dict(stage='queued' if self.requests else 'idle', pending=bool(self.requests))


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.queue = FallDelivery(clock=self.clock)
        self.published, self.fallbacks = [], []
    def publish(self, event):
        info = Message(len(self.published) + 1)
        self.published.append(info)
        return info
    def fallback(self, event, reason):
        self.fallbacks.append((event.event_id, reason))
        return True
    def tick(self, connected=True, **kwargs):
        self.queue.service(self.clock(), connected=connected, publish=self.publish, fallback=self.fallback, **kwargs)

    def test_publish_success_is_not_puback(self):
        self.queue.add()
        self.tick()
        self.assertEqual(len(self.queue.events), 1)
        self.assertEqual(self.queue.delivered, 0)
        self.clock.advance(10)
        self.tick()
        self.assertEqual(self.fallbacks[0][1], 'mqtt_puback_timeout')

    def test_puback_before_timeout_prevents_sim(self):
        self.queue.add()
        self.tick()
        self.queue.acknowledge(1)
        self.clock.advance(12)
        self.tick()
        self.assertEqual(self.queue.delivered, 1)
        self.assertFalse(self.fallbacks)

    def test_no_manual_republish_of_inflight_qos1(self):
        self.queue.add()
        self.tick()
        for _ in range(20):
            self.clock.advance(1)
            self.tick()
        self.assertEqual(len(self.published), 1)
        self.assertEqual(len(self.fallbacks), 1)

    def test_broker_down_triggers_sim_without_wifi_hint(self):
        self.queue.add()
        self.tick(connected=False)
        self.clock.advance(10)
        self.tick(connected=False)
        self.assertEqual(len(self.fallbacks), 1)
        self.assertFalse(self.published)

    def test_connection_recovery_can_still_deliver_after_sim_request(self):
        self.queue.add()
        self.clock.advance(10)
        self.tick(connected=False)
        self.tick(connected=True)
        self.queue.acknowledge(1)
        self.tick()
        self.assertEqual(len(self.fallbacks), 1)
        self.assertEqual(self.queue.delivered, 1)

    def test_expired_inflight_requires_clearing_transport_queue(self):
        self.queue.add()
        self.tick()
        self.clock.advance(180)
        self.tick()
        self.assertTrue(self.queue.reset_required)
        self.assertFalse(self.queue.events)
        self.assertEqual(self.queue.expired, 1)

    def test_cancel_fence_does_not_cancel_a_new_fall(self):
        old, _ = self.queue.add()
        self.tick()
        self.queue.cancel_before(self.clock())
        self.clock.advance(.5)
        new, _ = self.queue.add()
        self.tick(connected=False)
        self.assertEqual([e.event_id for e in self.queue.events], [new.event_id])
        self.assertNotEqual(old.event_id, new.event_id)
        self.assertTrue(self.queue.reset_required)

    def test_no_conn_info_can_be_acknowledged_by_callback(self):
        self.queue.add()
        self.tick()
        self.published[0].rc = 4
        self.queue.acknowledge(1)
        self.tick()
        self.assertEqual(self.queue.delivered, 1)

    def test_queue_is_bounded_and_overflow_is_visible(self):
        for _ in range(32): self.queue.add()
        _, queued = self.queue.add()
        self.assertFalse(queued)
        self.assertEqual(self.queue.snapshot()['overflow'], 1)
        self.assertEqual(len(self.queue.events), 32)

    def test_invalid_time_settings_are_rejected(self):
        for config in [dict(ack_timeout=0), dict(ack_timeout=float('nan')), dict(ttl=2, ack_timeout=3)]:
            with self.assertRaises(ValueError): FallDelivery(**config)


class NetworkReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.service = MqttUplink(enabled=False, clock=self.clock)
        self.service.enabled = True
        self.service.mqtt = SimpleNamespace(MQTT_ERR_SUCCESS=0, MQTT_ERR_NO_CONN=4)
        self.service.client = Client()
        self.service.sim_worker = Sim()
        self.service.connected.set()
        self.service.ready.set()
    def tick(self): self.service.tick(self.clock())
    def falls(self): return [m for m in self.service.client.sent if m[0] == 'radar/fall_alert']

    def test_heartbeat_repeats_without_sensor_events(self):
        self.tick()
        self.clock.advance(4.9)
        self.tick()
        beats = [m for m in self.service.client.sent if m[0] == 'system/heartbeat']
        self.assertEqual(len(beats), 1)
        self.clock.advance(.1)
        self.tick()
        beats = [m for m in self.service.client.sent if m[0] == 'system/heartbeat']
        self.assertEqual(len(beats), 2)
        self.assertEqual(beats[0][2:], (0, False))
        first, second = [json.loads(m[1]) for m in beats]
        self.assertEqual(second['sequence'], first['sequence'] + 1)
        self.assertEqual(first['boot_id'], second['boot_id'])

    def test_heartbeat_reports_last_inference_age(self):
        self.service.handle(dict(type='telemetry', state=dict(system_on=True, alarm_on=False,
            radar_connected=True, model_ready=True, last_result_monotonic=self.clock())))
        self.clock.advance(5)
        self.tick()
        beat = next(json.loads(m[1]) for m in self.service.client.sent if m[0] == 'system/heartbeat')
        self.assertEqual(beat['last_result_age_sec'], 5)
        self.assertTrue(beat['model_ready'])

    def test_wifi_connected_but_missing_puback_still_triggers_sim(self):
        self.service.wifi = SimpleNamespace(snapshot=lambda: True)
        self.service.trigger_fall()
        self.tick()
        self.assertEqual(self.falls(), [('radar/fall_alert', '1', 1, False)])
        self.clock.advance(10)
        self.tick()
        self.assertEqual(len(self.service.sim_worker.requests), 1)
        self.assertEqual(self.service.sim_worker.requests[0]['reason'], 'mqtt_puback_timeout')

    def test_offline_broker_and_unknown_wifi_still_triggers_sim(self):
        self.service.connected.clear()
        self.service.ready.clear()
        self.service.wifi = SimpleNamespace(snapshot=lambda: None)
        self.service.trigger_fall()
        self.clock.advance(10)
        self.tick()
        self.assertEqual(len(self.service.sim_worker.requests), 1)

    def test_puback_callback_completes_pending_fall(self):
        self.service.trigger_fall()
        self.tick()
        info = next(info for info, sent in zip(self.service.client.messages, self.service.client.sent)
                    if sent[0] == 'radar/fall_alert')
        self.service.on_publish(self.service.client, None, info.mid)
        self.clock.advance(20)
        self.tick()
        self.assertFalse(self.service.pending_fall)
        self.assertFalse(self.service.sim_worker.requests)

    def test_connected_ethernet_does_not_trigger_sim_on_wifi_loss_alone(self):
        self.service.wifi = SimpleNamespace(snapshot=lambda: False)
        self.service.trigger_fall()
        self.tick()
        self.assertFalse(self.service.sim_worker.requests)

    def test_missing_sim_does_not_mark_fallback_complete(self):
        self.service.sim_worker = None
        self.service.trigger_fall()
        self.clock.advance(10)
        self.tick()
        self.assertFalse(self.service.delivery.events[0].fallback_done)

    def test_sim_cooldown_coalesces_instead_of_requeueing_every_tick(self):
        self.service.sim_worker.accepted = False
        self.service.trigger_fall()
        self.clock.advance(10)
        self.tick()
        self.clock.advance(10)
        self.tick()
        self.assertEqual(len(self.service.sim_worker.requests), 1)

    def test_alarm_publishes_even_if_control_subscriptions_not_ready(self):
        self.service.ready.clear()
        self.service.trigger_fall()
        self.tick()
        self.assertEqual(len(self.falls()), 1)
