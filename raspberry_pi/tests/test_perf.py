"""Ghi hiệu năng giữa các core (src/perf.py) + mốc thời gian đi qua core 0 -> 1 -> 2."""
import csv
import json
from pathlib import Path
import queue
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from raspberry_pi.src import workers
from raspberry_pi.src.alert.manager import AlertManager
from raspberry_pi.src.alert import perf_hook
from raspberry_pi.src.alert.mqtt.alert_delivery import FallDelivery
from raspberry_pi.src.alert.mqtt.bridge_ack import BridgeAck
from raspberry_pi.src.perf import PERF_COLUMNS, PerfRecorder, SystemSampler

from test_runtime import Recorder as FakeBackend


class FixedSampler:
    def sample(self):
        return dict(cpu={0: 10.0, 1: 80.0, 2: 5.0, 3: 1.0}, temp_c=50.5, freq_mhz=1500.0)


class PerfRecorderTests(unittest.TestCase):
    def test_rows_events_and_summary(self):
        with tempfile.TemporaryDirectory() as temp:
            perf = PerfRecorder(temp, 'rec', sampler=FixedSampler())
            stamps = dict(t_rx=100.0, ms_col=0.4, dropped=0, missed=2, t_get=100.010, q_depth=1,
                          t_out=100.300, t_in=100.302, t_dec=100.303)
            perf.window((0, 6.4, 0.9, False, 2.0, 280.0), stamps, t_main=100.305)
            perf.window((1, 6.9, 0.1, False, 1.5, 220.0), None, t_main=101.0)   # bản tin cũ không có mốc
            perf.event('fall_detected', 100.303, 'prob=0.9', wall=1765348361.012)
            perf.event('gap', 101.5, '3 cột')
            # file được ghi dần: đọc được ngay khi chưa đóng
            with open(perf.perf_path, encoding='utf-8') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 2)
            self.assertEqual(list(rows[0]), PERF_COLUMNS)
            self.assertAlmostEqual(float(rows[0]['q01_ms']), 10.0, places=1)
            self.assertAlmostEqual(float(rows[0]['q12_ms']), 2.0, places=1)
            self.assertAlmostEqual(float(rows[0]['e2e_ms']), 303.0, places=1)
            self.assertEqual(rows[0]['cpu1_pct'], '80.0')
            self.assertEqual(rows[1]['q01_ms'], '')
            perf.close()
            with open(perf.events_path, encoding='utf-8') as f:
                events = list(csv.DictReader(f))
            self.assertEqual([e['event'] for e in events], ['fall_detected', 'gap'])
            self.assertEqual(events[0]['epoch_ms'], '1765348361012')   # giờ thực lấy tại nơi xảy ra
            self.assertRegex(events[0]['time'], r'^2025-12-10T\d\d:\d\d:41\.01[12][+-]\d\d:\d\d$')
            summary = perf.summary()
            json.dumps(summary)
            self.assertEqual(summary['windows'], 2)
            self.assertEqual(summary['missed_frames'], 2)
            self.assertEqual(summary['gaps'], 1)
            self.assertEqual(summary['stats']['core1_ms_model']['max'], 280.0)
            self.assertEqual(summary['stats']['e2e_ms']['mean'], 303.0)

    def test_empty_session_leaves_no_files(self):
        with tempfile.TemporaryDirectory() as temp:
            perf = PerfRecorder(temp, 'rec', sampler=FixedSampler())
            perf.close()
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_system_sampler_per_core_load(self):
        with tempfile.TemporaryDirectory() as temp:
            stat, temp_file = Path(temp) / 'stat', Path(temp) / 'temp'
            stat.write_text('cpu  0 0 0 0\ncpu0 100 0 0 900 0\ncpu1 100 0 0 900 0\n')
            temp_file.write_text('45000\n')
            sampler = SystemSampler(stat, temp_file, Path(temp) / 'missing')
            stat.write_text('cpu  0 0 0 0\ncpu0 150 0 0 950 0\ncpu1 190 0 0 910 0\n')
            sample = sampler.sample()
            self.assertEqual(sample['cpu'], {0: 50.0, 1: 90.0})
            self.assertEqual(sample['temp_c'], 45.0)
            self.assertIsNone(sample['freq_mhz'])


class StampTests(unittest.TestCase):
    def test_sensor_worker_attaches_core0_stamps(self):
        stop = threading.Event()
        frame = np.zeros((64, 3), np.complex64)

        class Source:
            missed = 4

            def __iter__(self):
                yield frame
                stop.set()
                yield frame

        sensor_q = queue.Queue()
        with patch.object(workers, 'setup_logging'), patch.object(workers, 'stop_on_sigterm'):
            workers.sensor_worker(Source, sensor_q, stop)
        seq, _, meta = sensor_q.get_nowait()
        self.assertEqual(seq, 4)
        self.assertEqual(set(meta), {'t_rx', 'ms_col', 'dropped', 'missed'})
        self.assertEqual(meta['missed'], 4)

    def test_manager_adds_core2_stamps_and_events(self):
        gpio, network = FakeBackend(), FakeBackend()
        manager = AlertManager(gpio, network, perf_events=True)
        incoming, reports = queue.Queue(), queue.Queue()
        stamps = dict(t_rx=1.0, t_out=1.3)
        for msg in [('ready', .5, 1, 0., .5), ('window', 0, 6.4, .9, 1., 2., stamps), ('done',)]:
            incoming.put(msg)
        manager.run(incoming, reports)
        messages = list(reports.queue)
        window = next(m for m in messages if m[0] == 'window')
        self.assertTrue(window[4])
        self.assertEqual(len(window), 8)
        self.assertLessEqual(window[7]['t_in'], window[7]['t_dec'])
        self.assertEqual(window[7]['t_rx'], 1.0)
        events = [m[1] for m in messages if m[0] == 'event']
        self.assertIn('fall_detected', events)
        self.assertIn('alarm', events)
        self.assertIn('gpio:fall', events)
        self.assertIn('network:fall', events)

    def test_manager_without_perf_keeps_old_messages(self):
        manager = AlertManager(FakeBackend(), FakeBackend())
        incoming, reports = queue.Queue(), queue.Queue()
        for msg in [('ready', .5, 1, 0., .5), ('window', 0, 6.4, .9, 1., 2.), ('done',)]:
            incoming.put(msg)
        manager.run(incoming, reports)
        messages = list(reports.queue)
        self.assertFalse(any(m[0] == 'event' for m in messages))
        self.assertEqual(len(next(m for m in messages if m[0] == 'window')), 7)


class NetworkMarkTests(unittest.TestCase):
    def setUp(self):
        self.marks = []
        perf_hook.set_sink(lambda name, detail: self.marks.append((name, detail)))
        self.addCleanup(perf_hook.set_sink, None)

    def test_puback_and_fallback_marks(self):
        now = [100.0]
        delivery = FallDelivery(clock=lambda: now[0], ack_timeout=1.)

        class Info:
            mid, done = 7, False

            def is_published(self):
                return self.done

        info = Info()
        event, _ = delivery.add()
        now[0] = 100.2
        delivery.service(now[0], connected=True, publish=lambda e: info, fallback=lambda e, r: True)
        now[0] = 101.5   # quá ack_timeout chưa có PUBACK -> SIM fallback
        delivery.service(now[0], connected=True, publish=lambda e: info, fallback=lambda e, r: True)
        info.done = True
        now[0] = 101.75
        delivery.service(now[0], connected=True, publish=lambda e: info, fallback=lambda e, r: True)
        names = [m[0] for m in self.marks]
        self.assertEqual(names, ['sim_fallback', 'mqtt_puback_fall'])
        self.assertIn(event.event_id, self.marks[1][1])
        self.assertIn('ms_since_queued=1750', self.marks[1][1])

    def test_bridge_state_mark(self):
        bridge = BridgeAck('pi-01', lambda when: None)
        bridge.receive(json.dumps({'version': 1, 'device_id': 'pi-01', 'active': True,
                                   'alert_id': 'a1', 'revision': 3}).encode())
        bridge.process_alert_states()
        self.assertEqual(self.marks, [('bridge_state', 'active=True alert_id=a1 revision=3')])

    def test_emit_without_sink_is_noop(self):
        perf_hook.set_sink(None)
        perf_hook.emit('mqtt_publish_fall')
        self.assertEqual(self.marks, [])


if __name__ == '__main__':
    unittest.main()
