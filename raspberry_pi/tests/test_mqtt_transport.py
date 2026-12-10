"""Real Paho/TCP tests against an isolated, minimal loopback MQTT311 test peer.

No connection is made to the configured production broker. This is transport
fault injection, not a replacement for Mosquitto or Pi hardware acceptance.
"""
from pathlib import Path
import socket
import sys
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from raspberry_pi.src.alert.mqtt.client import MqttUplink


def packet(header, payload=b''):
    remaining, data = len(payload), bytearray([header])
    while True:
        digit, remaining = remaining % 128, remaining // 128
        data.append(digit | (128 if remaining else 0))
        if not remaining: break
    return bytes(data) + payload


class Peer:
    def __init__(self):
        self.socket = socket.socket()
        self.socket.bind(('127.0.0.1', 0))
        self.socket.listen(2)
        self.socket.settimeout(.1)
        self.port = self.socket.getsockname()[1]
        self.stopping, self.ack_falls = threading.Event(), threading.Event()
        self.ack_falls.set()
        self.messages = []
        self.connection = None
        self.connections = 0
        self.thread = threading.Thread(target=self.run, name='mqtt-test-peer', daemon=True)
        self.thread.start()

    def run(self):
        while not self.stopping.is_set():
            try:
                connection, _ = self.socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            self.connection = connection
            self.connections += 1
            connection.settimeout(.1)
            buffer = bytearray()
            try:
                while not self.stopping.is_set():
                    try:
                        block = connection.recv(8192)
                    except socket.timeout:
                        continue
                    if not block: break
                    buffer.extend(block)
                    while len(buffer) >= 2:
                        remaining, multiplier, index = 0, 1, 1
                        while index < len(buffer):
                            value = buffer[index]
                            remaining += (value & 127) * multiplier
                            index += 1
                            multiplier *= 128
                            if not value & 128: break
                        else:
                            break
                        if len(buffer) < index + remaining: break
                        header, body = buffer[0], bytes(buffer[index:index + remaining])
                        del buffer[:index + remaining]
                        kind = header >> 4
                        if kind == 1:
                            connection.sendall(b'\x20\x02\x00\x00')
                        elif kind == 8:
                            pos, count = 2, 0
                            while pos < len(body):
                                size = int.from_bytes(body[pos:pos + 2], 'big')
                                pos += 2 + size + 1
                                count += 1
                            connection.sendall(packet(0x90, body[:2] + bytes([1]) * count))
                        elif kind == 3:
                            size = int.from_bytes(body[:2], 'big')
                            topic = body[2:2 + size].decode()
                            qos, offset = (header >> 1) & 3, 2 + size
                            mid = body[offset:offset + 2] if qos else b''
                            payload = body[offset + (2 if qos else 0):]
                            self.messages.append(dict(topic=topic, payload=payload, qos=qos, duplicate=bool(header & 8)))
                            if qos == 1 and (topic != 'radar/fall_alert' or self.ack_falls.is_set()):
                                connection.sendall(packet(0x40, mid))
                            if topic.startswith('diagnostics/'):
                                encoded = topic.encode()
                                connection.sendall(packet(0x32, len(encoded).to_bytes(2, 'big') + encoded + b'\x80\x01' + payload))
                        elif kind == 12:
                            connection.sendall(b'\xd0\x00')
                        elif kind == 14:
                            break
            except OSError:
                pass
            finally:
                connection.close()
                self.connection = None

    def drop(self):
        if self.connection is not None:
            try: self.connection.shutdown(socket.SHUT_RDWR)
            except OSError: pass

    def close(self):
        self.stopping.set()
        self.drop()
        self.socket.close()
        self.thread.join(3)


class SimRecorder:
    def __init__(self): self.requests = []
    def is_alive(self): return True
    def submit(self, **request): self.requests.append(request); return True
    def snapshot(self): return dict(stage='queued' if self.requests else 'idle')


class MqttTransportTests(unittest.TestCase):
    def setUp(self):
        self.peer = Peer()
        self.service = MqttUplink(broker='127.0.0.1', port=self.peer.port, heartbeat_sec=1., ack_timeout=.2)
        self.service.start(lambda *a, **k: None)
        self.sim = SimRecorder()
        self.service.sim_worker = self.sim
        self.wait(lambda: self.service.ready.is_set())

    def tearDown(self):
        # The recorder is not a real Thread and owns no UART.
        self.service.sim_worker = None
        self.peer.ack_falls.set()
        self.service.close()
        self.peer.close()

    def wait(self, predicate, timeout=5.):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.service.tick(time.monotonic())
            if predicate(): return
            time.sleep(.01)
        self.fail('Timed out waiting for loopback MQTT condition')

    def test_real_puback_completes_delivery_without_sim(self):
        self.service.trigger_fall()
        self.wait(lambda: not self.service.pending_fall)
        self.assertFalse(self.sim.requests)
        falls = [m for m in self.peer.messages if m['topic'] == 'radar/fall_alert']
        self.assertEqual([(m['qos'], m['payload']) for m in falls], [(1, b'1')])

    def test_real_publish_and_puback_marks_for_events_csv(self):
        from raspberry_pi.src.alert import perf_hook
        marks = []
        perf_hook.set_sink(lambda name, detail: marks.append(name))
        self.addCleanup(perf_hook.set_sink, None)
        self.service.trigger_fall()
        self.wait(lambda: not self.service.pending_fall)
        self.assertEqual(marks, ['mqtt_publish_fall', 'mqtt_puback_fall'])

    def test_live_tcp_without_puback_fails_over_and_reconnect_delivers(self):
        self.peer.ack_falls.clear()
        self.service.trigger_fall()
        self.wait(lambda: bool(self.sim.requests))
        self.assertTrue(self.service.connected.is_set())
        self.assertEqual(self.sim.requests[0]['reason'], 'mqtt_puback_timeout')
        self.peer.ack_falls.set()
        self.peer.drop()
        self.wait(lambda: not self.service.pending_fall, timeout=7.)
        self.assertGreaterEqual(self.peer.connections, 2)
        self.assertEqual(len(self.sim.requests), 1)

    def test_expired_legacy_message_is_not_replayed_on_new_connection(self):
        self.peer.ack_falls.clear()
        self.service.trigger_fall()
        self.wait(lambda: any(m['topic'] == 'radar/fall_alert' for m in self.peer.messages))
        self.service.delivery.events[0].created -= 181
        self.service.tick(time.monotonic())
        self.wait(lambda: self.peer.connections >= 2 and self.service.ready.is_set())
        self.assertFalse(self.service.pending_fall)
        self.assertEqual(len([m for m in self.peer.messages if m['topic'] == 'radar/fall_alert']), 1)

    def test_real_heartbeat_publishes_without_radar(self):
        self.wait(lambda: len([m for m in self.peer.messages if m['topic'] == 'system/heartbeat']) >= 2, timeout=3.)
        beats = [m for m in self.peer.messages if m['topic'] == 'system/heartbeat']
        self.assertTrue(all(m['qos'] == 0 for m in beats))

    def test_acceptance_probe_uses_only_unique_diagnostic_topic(self):
        from raspberry_pi.src.tools.hardware_check import mqtt_probe
        # The minimal peer serves one connection at a time, so release the service first.
        self.service.sim_worker = None
        self.service.close()
        self.service.client = None
        details = mqtt_probe('127.0.0.1', self.peer.port, timeout=3.)
        self.assertTrue(details['puback'] and details['round_trip'])
        topics = [m['topic'] for m in self.peer.messages if m['topic'].startswith('diagnostics/')]
        self.assertEqual(len(topics), 1)


if __name__ == '__main__': unittest.main()
