"""Core-2 ownership, cancellation, ACK and shutdown regressions; no real I/O."""
import argparse
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from raspberry_pi.src.alert.gpio import GpioActuators, ReleaseButton
from raspberry_pi.src.alert.manager import AlertManager, FallAlarm
from raspberry_pi.src.alert.mqtt.client import MqttUplink
from raspberry_pi.src.alert.alarm_rules import AlarmConfig
from raspberry_pi.src.main import add_alert_arguments, make_alert_options
from raspberry_pi.src.model.runtime_policy import resolve_runtime_settings


class Recorder:
    def __init__(self, block_fall=None):
        self.events, self.owners = [], []
        self.fall = threading.Event()
        self.silenced = threading.Event()
        self.closed = threading.Event()
        self.block_fall = block_fall

    def start(self, sink):
        self.sink = sink

    def handle(self, event):
        self.events.append(event)
        self.owners.append(threading.current_thread().name)
        if event['type'] == 'fall':
            self.fall.set()
            if self.block_fall is not None:
                self.block_fall.wait(2)
        elif event['type'] == 'silence':
            self.silenced.set()

    def tick(self, now):
        pass

    def close(self):
        self.closed.set()


class ManagerTests(unittest.TestCase):
    def launch(self, gpio=None, network=None, **kwargs):
        gpio, network = gpio or Recorder(), network or Recorder()
        manager = AlertManager(gpio, network, **kwargs)
        incoming, reports = queue.Queue(), queue.Queue()
        thread = threading.Thread(target=manager.run, args=(incoming, reports), name='dispatcher')
        thread.start()
        self.addCleanup(self.finish, thread, incoming)
        return manager, incoming, reports, thread, gpio, network

    @staticmethod
    def finish(thread, incoming):
        incoming.put(('done',))
        thread.join(3)
        if thread.is_alive():
            raise AssertionError('Dispatcher failed to stop')

    def test_gap_breaks_confirmation_and_workers_close(self):
        manager, incoming, reports, thread, gpio, network = self.launch()
        for message in [('ready', .5, 2, 0., .5), ('window', 0, 6.4, .9, 0., 0.),
                        ('gap', 2), ('window', 1, 7.4, .9, 0., 0.),
                        ('window', 2, 7.9, .9, 0., 0.), ('done',)]:
            incoming.put(message)
        thread.join(3)
        self.assertFalse(thread.is_alive())
        messages = list(reports.queue)
        self.assertEqual([m[4] for m in messages if m[0] == 'window'], [False, False, True])
        self.assertEqual(len([e for e in network.events if e['type'] == 'fall']), 1)
        self.assertEqual(set(gpio.owners), {'actuator'})
        self.assertEqual(set(network.owners), {'network'})
        self.assertTrue(gpio.closed.is_set() and network.closed.is_set())
        self.assertFalse(any(m[0] == 'error' for m in messages))

    def test_blocked_network_does_not_delay_gpio_or_cancel(self):
        release = threading.Event()
        self.addCleanup(release.set)
        manager, incoming, _, _, gpio, network = self.launch(network=Recorder(release))
        incoming.put(('ready', .5, 1, 0., .5))
        incoming.put(('window', 0, 6.4, .9, 0., 0.))
        self.assertTrue(network.fall.wait(1))
        self.assertTrue(gpio.fall.wait(.5))
        manager.post_command('silence', acknowledge=True)
        self.assertTrue(gpio.silenced.wait(.5))
        self.assertFalse(gpio.events[-1]['state']['alarm_on'])
        release.set()

    def test_watchdog_and_cancel_work_while_inference_is_idle(self):
        manager, incoming, reports, _, gpio, _ = self.launch(watchdog_sec=.06, warmup_sec=0.)
        incoming.put(('ready', .5, 1, 0., .5))
        incoming.put(('window', 0, 6.4, .9, 0., 0.))
        self.assertTrue(gpio.fall.wait(1))
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            message = reports.get(timeout=1)
            if message[0] == 'fault':
                break
        else:
            self.fail('No watchdog event')
        manager.post_command('silence', acknowledge=True)
        self.assertTrue(gpio.silenced.wait(.5))
        self.assertFalse(manager.state['radar_connected'])

    def test_power_off_disarms_without_stopping_result_reporting(self):
        manager, incoming, reports, _, gpio, _ = self.launch()
        incoming.put(('ready', .5, 1, 0., .5))
        manager.post_command('off')
        deadline = time.monotonic() + 1
        while manager.state['system_on'] and time.monotonic() < deadline:
            time.sleep(.005)
        incoming.put(('window', 0, 6.4, .99, 0., 0.))
        message = reports.get(timeout=1)
        self.assertEqual(message[0], 'window')
        self.assertFalse(message[4])
        self.assertFalse(gpio.fall.is_set())

    def test_simulated_fall_is_disabled_in_real_pipeline(self):
        manager, _, _, _, gpio, _ = self.launch()
        manager.post_command('fall')
        time.sleep(.06)
        self.assertFalse(gpio.fall.is_set())

    def test_backend_error_reaches_parent_and_closes_other_service(self):
        class Broken(Recorder):
            def start(self, sink):
                raise RuntimeError('missing GPIO')
        _, _, reports, thread, _, network = self.launch(gpio=Broken())
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertTrue(any(m[0] == 'error' and 'missing GPIO' in m[1] for m in reports.queue))
        self.assertTrue(network.closed.is_set())

    def test_cooldown_is_preserved_across_gap(self):
        alarm = FallAlarm(.5, 1, 5., .5)
        self.assertTrue(alarm.update(.9, 6.4))
        alarm.reset_sequence()
        self.assertFalse(alarm.update(.9, 7.4))
        self.assertTrue(alarm.update(.9, 11.4))

    def test_pre_alarm_cancelled_locally_never_notifies_network(self):
        manager, incoming, reports, _, gpio, network = self.launch(pre_alarm_sec=.3)
        incoming.put(('ready', .5, 1, 0., .5))
        incoming.put(('window', 0, 6.4, .9, 0., 0.))
        self.assertTrue(gpio.fall.wait(1))
        self.assertFalse(network.fall.is_set())
        telemetry = [e for e in network.events if e['type'] == 'telemetry']
        self.assertFalse(any(e['state']['alarm_on'] for e in telemetry))
        manager.post_command('silence', acknowledge=True)
        self.assertTrue(gpio.silenced.wait(1))
        self.assertFalse(gpio.events[-1]['state']['alarm_on'])
        time.sleep(.4)
        self.assertEqual([e for e in network.events if e['type'] in ('fall', 'silence')], [])
        self.assertEqual(reports.get(timeout=1)[0], 'window')

    def test_pre_alarm_escalates_to_network_after_timeout(self):
        manager, incoming, _, _, gpio, network = self.launch(pre_alarm_sec=.08)
        incoming.put(('ready', .5, 1, 0., .5))
        incoming.put(('window', 0, 6.4, .9, 0., 0.))
        self.assertTrue(gpio.fall.wait(1))
        self.assertFalse(network.fall.is_set())
        self.assertTrue(network.fall.wait(1))
        self.assertTrue([e for e in network.events if e['type'] == 'fall'][0]['state']['alarm_on'])
        manager.post_command('silence', acknowledge=True)
        self.assertTrue(network.silenced.wait(1))
        silence_net = [e for e in network.events if e['type'] == 'silence']
        self.assertTrue(silence_net[-1]['acknowledge'])

    def test_pre_alarm_power_off_cancels_before_network(self):
        manager, incoming, _, _, gpio, network = self.launch(pre_alarm_sec=.3)
        incoming.put(('ready', .5, 1, 0., .5))
        incoming.put(('window', 0, 6.4, .9, 0., 0.))
        self.assertTrue(gpio.fall.wait(1))
        manager.post_command('off')
        deadline = time.monotonic() + 1
        while manager.state['system_on'] and time.monotonic() < deadline:
            time.sleep(.005)
        time.sleep(.4)
        self.assertEqual([e for e in network.events if e['type'] == 'fall'], [])


class GpioTests(unittest.TestCase):
    def test_button_emits_once_on_debounced_release(self):
        button = ReleaseButton(True, 0.)
        self.assertFalse(button.update(False, 1.))
        self.assertFalse(button.update(False, 1.06))
        self.assertFalse(button.update(True, 2.))
        self.assertTrue(button.update(True, 2.06))
        self.assertFalse(button.update(True, 3.))

    def test_pin_collisions_are_rejected_before_opening_gpio(self):
        with self.assertRaises(ValueError):
            GpioActuators(relay_pin=16, button_pin=16)

    def test_fake_gpio_applies_power_silence_and_closes_on_owner_thread(self):
        devices = {}
        class Device:
            def __init__(self, pin, **kwargs):
                self.pin, self.is_pressed, self.closed = pin, False, False
                self.value = False
                self.owner = threading.current_thread().name
                devices[pin] = self
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.closed = True
            def off(self):
                self.value = False
        module = ModuleType('gpiozero')
        module.Button = module.LED = module.OutputDevice = Device
        with patch.dict(sys.modules, {'gpiozero': module}):
            incoming, reports = queue.Queue(), queue.Queue()
            network = Recorder()
            manager = AlertManager(GpioActuators(leds=True, red_pin=25, green_pin=26), network)
            for msg in [('ready', .5, 1, 0., .5), ('window', 0, 6.4, .9, 0., 0.), ('done',)]:
                incoming.put(msg)
            manager.run(incoming, reports)
        self.assertEqual(set(devices), {16, 23, 24, 25, 26})  # nút, PWR_EN_SIM, relay, 2 LED
        self.assertTrue(all(d.owner == 'actuator' and d.closed for d in devices.values()))
        self.assertFalse(any(d.value for d in devices.values()))
        self.assertFalse(any(m[0] == 'error' for m in reports.queue))


class FakeClient:
    def __init__(self):
        self.sent = []
        self.rc = 0
        self.mid = 0
    def publish(self, topic, payload, qos=0, retain=False):
        self.sent.append((topic, payload, qos, retain))
        self.mid += 1
        return SimpleNamespace(rc=self.rc, mid=self.mid, is_published=lambda: self.rc == 0)


class NetworkTests(unittest.TestCase):
    def make_uplink(self):
        service = MqttUplink(enabled=False)
        service.enabled = True
        service.mqtt = SimpleNamespace(MQTT_ERR_SUCCESS=0, MQTT_ERR_NO_CONN=4)
        service.client = FakeClient()
        return service

    def bridge_state(self, service, revision=1, active=True, alert_id='a', device_id='pi-01'):
        state = dict(version=1, device_id=device_id, revision=revision, active=active, alert_id=alert_id)
        service.on_message(None, None, SimpleNamespace(topic='system/alert_state', payload=json.dumps(state).encode()))
        service.bridge.process_alert_states()

    def test_mqtt_controls_enqueue_without_writing_gpio(self):
        service = self.make_uplink()
        commands = []
        service._command_sink = commands.append
        for topic, payload in [('app/control/power', b'off'), ('app/control/alert', b'dismiss')]:
            service.on_message(None, None, SimpleNamespace(topic=topic, payload=payload))
        self.assertEqual(commands, ['off', 'silence'])
        self.assertTrue(service.system_on)

    def test_paho_1_callbacks_accept_integer_return_codes(self):
        service = self.make_uplink()
        service.client.subscribe = lambda topics: (0, 42)
        service.on_connect(service.client, None, {}, 0)
        service.on_subscribe(service.client, None, 42, [1, 1, 1, 1])
        self.assertTrue(service.ready.is_set())
        self.assertTrue(service.connected.is_set())
        service.on_disconnect(service.client, None, 1)
        self.assertFalse(service.ready.is_set())

    def test_paho_2_callbacks_accept_reason_code_objects(self):
        service = self.make_uplink()
        service.client.subscribe = lambda topics: (0, 42)
        success = SimpleNamespace(is_failure=False)
        service.on_connect(service.client, None, {}, success, None)
        service.on_subscribe(service.client, None, 42, [success] * 4, None)
        self.assertTrue(service.ready.is_set())
        service.on_disconnect(service.client, None, {}, success, None)
        self.assertFalse(service.ready.is_set())

    def test_paho_2_constructor_selects_new_callback_api(self):
        import paho.mqtt.client as mqtt
        client = SimpleNamespace(will_set=lambda *a, **k: None,
            max_queued_messages_set=lambda *a: None, reconnect_delay_set=lambda **k: None)
        with patch.object(mqtt, 'CallbackAPIVersion', SimpleNamespace(VERSION2=2), create=True), \
             patch.object(mqtt, 'Client', return_value=client) as constructor:
            service = MqttUplink(enabled=True)
        self.assertEqual(constructor.call_args.kwargs['callback_api_version'], 2)
        self.assertIs(service.client, client)

    def test_early_hardware_ack_waits_for_bridge_id_and_revision(self):
        service = self.make_uplink()
        service.alarm_on = True
        service.silence(acknowledge=True)
        self.assertIsNotNone(service.bridge.ack_wait_until)
        self.bridge_state(service)
        self.assertEqual(service.bridge.pending_ack, dict(version=1, device_id='pi-01', alert_id='a', revision=1))
        service.ready.set()
        service.bridge.service_ack(time.monotonic(), ready=service.ready.is_set(), publish=service._publish_hardware_ack)
        topic, payload, qos, retain = service.client.sent[-1]
        self.assertEqual((topic, qos, retain), ('device/alert_ack', 1, False))
        self.assertEqual(json.loads(payload)['alert_id'], 'a')
        self.assertIsNotNone(service.bridge.pending_ack)  # PUBACK does not complete the bridge ACK.
        self.bridge_state(service, revision=2, active=False)
        self.assertIsNone(service.bridge.pending_ack)

    def test_stale_and_other_device_bridge_states_are_ignored(self):
        service = self.make_uplink()
        self.bridge_state(service, revision=5, alert_id='new')
        self.bridge_state(service, revision=4, alert_id='old')
        self.bridge_state(service, revision=6, alert_id='wrong', device_id='other')
        self.assertEqual(service.bridge.alert_state['alert_id'], 'new')

    def test_app_dismiss_does_not_generate_hardware_ack(self):
        service = self.make_uplink()
        self.bridge_state(service)
        service.alarm_on = True
        service.silence(acknowledge=False)
        self.assertIsNone(service.bridge.pending_ack)
        self.assertFalse(service.alarm_on)

    def test_bridge_callback_queues_without_mutating_network_state(self):
        service = self.make_uplink()
        for revision in range(1, 21):
            state = dict(version=1, device_id='pi-01', revision=revision, active=True, alert_id='a')
            service.on_message(None, None, SimpleNamespace(topic='system/alert_state',
                payload=json.dumps(state).encode()))
        self.assertIsNone(service.bridge.alert_state)
        self.assertEqual(service.bridge.alert_states.qsize(), 16)
        service.bridge.process_alert_states()
        self.assertEqual(service.bridge.alert_state['revision'], 20)

    def test_expired_button_press_does_not_acknowledge_a_later_bridge_alert(self):
        service = self.make_uplink()
        now = [100.]
        service.bridge.clock = lambda: now[0]
        service.alarm_on = True
        service.silence(acknowledge=True)
        now[0] = 111.
        self.bridge_state(service)
        self.assertIsNone(service.bridge.ack_wait_until)
        self.assertIsNone(service.bridge.pending_ack)

    def test_new_fall_clears_an_earlier_button_press_waiting_for_bridge_id(self):
        service = self.make_uplink()
        service.alarm_on = True
        service.silence(acknowledge=True)
        self.assertIsNotNone(service.bridge.ack_wait_until)
        service.trigger_fall()
        self.bridge_state(service, alert_id='new-fall')
        self.assertIsNone(service.bridge.ack_wait_until)
        self.assertIsNone(service.bridge.pending_ack)
        self.assertFalse(service.delivery.events[-1].canceled)

    def test_transport_reset_keeps_ack_identity_and_retries_after_reconnect(self):
        service = self.make_uplink()
        self.bridge_state(service)
        service.alarm_on = True
        service.silence(acknowledge=True)
        bridge = service.bridge
        bridge.service_ack(100., ready=True, publish=service._publish_hardware_ack)
        original = dict(bridge.pending_ack)
        bridge.reset_transport()
        self.assertIsNone(bridge.ack_info)
        bridge.service_ack(103., ready=False, publish=service._publish_hardware_ack)
        self.assertEqual(len(service.client.sent), 1)
        bridge.service_ack(103., ready=True, publish=service._publish_hardware_ack)
        self.assertEqual(json.loads(service.client.sent[-1][1]), original)
        self.assertEqual(bridge.pending_ack, original)

    def test_failed_publish_remains_pending_until_puback_and_uses_qos1(self):
        service = self.make_uplink()
        service.ready.set()
        service.connected.set()
        service.dirty.clear()
        service.trigger_fall()
        service.client.rc = 4
        service.service_mqtt(1.)
        self.assertTrue(service.pending_fall)
        service.client.rc = 0
        service.service_mqtt(2.)
        self.assertFalse(service.pending_fall)
        self.assertIn(('radar/fall_alert', '1', 1, False), service.client.sent)

    def test_mqtt_lifecycle_uses_nonblocking_connect_and_stops_loop(self):
        service = self.make_uplink()
        calls = []
        service.client.connect_async = lambda *a, **k: calls.append(('connect', a, k))
        service.client.loop_start = lambda: calls.append(('start',))
        service.client.is_connected = lambda: False
        service.client.disconnect = lambda: calls.append(('disconnect',))
        service.client.loop_stop = lambda: calls.append(('stop',))
        service.start(lambda command: None)
        service.close()
        # Mặc định route ('wifi', ''): bind '' = để hệ điều hành chọn IP nguồn.
        self.assertEqual(calls[0], ('connect', (service.broker, 1883), {'keepalive': 15, 'bind_address': ''}))
        self.assertEqual([c[0] for c in calls], ['connect', 'start', 'disconnect', 'stop'])

    def test_attached_sim_worker_receives_puback_timeout_fallback(self):
        # Runtime không gắn sim_worker (SMS/gọi do alert/network.py theo SIM_MODE);
        # hook vẫn giữ cho ai muốn gửi SMS khi broker không xác nhận.
        class Sim:
            jobs = 0
            def is_alive(self):
                return True
            def submit(self, **kwargs):
                Sim.jobs += 1
                return True
        service = MqttUplink(enabled=False, ack_timeout=1.)
        service.sim_worker = Sim()
        service.start(lambda command: None)
        service.handle(dict(type='fall', state=dict(system_on=True, alarm_on=True, radar_connected=True)))
        service.tick(time.monotonic() + 2)
        service.close()
        self.assertIsNone(service.client)
        self.assertEqual(Sim.jobs, 1)


class EntryPointTests(unittest.TestCase):
    def test_sensor_and_alert_imports_do_not_load_torch_or_gpiozero(self):
        code = ('import sys; import raspberry_pi.src.workers; '
                'import raspberry_pi.src.alert.gpio; import raspberry_pi.src.alert.mqtt.client; '
                'assert "torch" not in sys.modules; assert "gpiozero" not in sys.modules')
        result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))

    def test_external_backends_are_opt_in(self):
        parser = argparse.ArgumentParser()
        add_alert_arguments(parser)
        with patch.dict('os.environ', {'SIM_PHONE': '+84123456789'}):
            options = make_alert_options(parser.parse_args([]), parser)
        self.assertFalse(options['gpio'] or options['mqtt'] or options['sim'])
        live = make_alert_options(parser.parse_args([]), parser, live=True)
        self.assertTrue(live['gpio'] and live['mqtt'] and live['sim'])
        console = make_alert_options(parser.parse_args(['--console']), parser, live=True)
        self.assertFalse(console['gpio'] or console['mqtt'] or console['sim'])

    def test_pre_alarm_defaults_and_cli_override(self):
        from raspberry_pi.src import config
        parser = argparse.ArgumentParser()
        add_alert_arguments(parser)
        replay_opts = make_alert_options(parser.parse_args([]), parser, live=False)
        self.assertEqual(replay_opts['pre_alarm_sec'], 0.0)
        with patch.dict('os.environ', {'SIM_PHONE': '+84123456789'}):
            live_opts = make_alert_options(parser.parse_args([]), parser, live=True)
            zero_opts = make_alert_options(parser.parse_args(['--pre-alarm', '0']), parser, live=True)
            custom_opts = make_alert_options(parser.parse_args(['--pre-alarm', '15']), parser, live=True)
        self.assertEqual(live_opts['pre_alarm_sec'], config.PRE_ALARM_SECONDS)
        self.assertEqual(zero_opts['pre_alarm_sec'], 0.0)
        self.assertEqual(custom_opts['pre_alarm_sec'], 15.0)

    def test_policy_and_model_paths_survive_package_move(self):
        from raspberry_pi.src.sensor.sources import PI_ROOT, RECORDINGS
        self.assertEqual(PI_ROOT, ROOT / 'raspberry_pi')
        self.assertEqual(RECORDINGS, ROOT / 'raspberry_pi/recordings')
        settings = resolve_runtime_settings(PI_ROOT / 'models/mobilenet_v2_radar_final.pt', .5, 2,
            stride_frames=5, window_frames=64, frame_rate_hz=10.)
        AlarmConfig(settings['threshold'], settings['consecutive'], cooldown_sec=settings['cooldown_sec'])
        with self.assertRaises(ValueError):
            resolve_runtime_settings(PI_ROOT / 'models/mobilenet_v2_radar_final.pt', .5, 2,
                stride_frames=10, window_frames=64, frame_rate_hz=10.)

    def test_direct_script_and_both_package_entry_points(self):
        cases = [(ROOT, ['raspberry_pi/src/main.py', '--help']),
                 (ROOT, ['-m', 'raspberry_pi.src.main', '--help']),
                 (ROOT / 'raspberry_pi', ['-m', 'src.main', '--help'])]
        for cwd, args in cases:
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))

    def test_radar_and_sim_cannot_share_serial_port(self):
        result = subprocess.run([sys.executable, '-m', 'raspberry_pi.src.main', '--radar',
            '--port', '/dev/serial0'], cwd=ROOT, capture_output=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('không được dùng chung một cổng UART', result.stderr.decode())


if __name__ == '__main__':
    unittest.main()
