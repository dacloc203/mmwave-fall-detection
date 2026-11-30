"""Core 2 sau khi chuyển code_IOT vào src/alert: Wi-Fi, SIM internet/gọi-SMS, PWR_EN_SIM,
bàn phím, đổi route MQTT và thứ tự dừng. Không mở GPIO/UART, không nối broker, không chạy sudo.
Phần lớn test SIM được chuyển nguyên từ code_IOT/tests/test_behavior.py.
"""
from contextlib import ExitStack
import io
from pathlib import Path
import queue
import sys
import threading
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from raspberry_pi.src import config
from raspberry_pi.src.alert import keyboard as keyboard_mod
from raspberry_pi.src.alert import network as network_mod
from raspberry_pi.src.alert.sim import internet as sim_internet, modem as sim_modem, sms_alert as sim_alert
from raspberry_pi.src.alert.gpio import GpioActuators
from raspberry_pi.src.alert.keyboard import KeyboardSimulation, forward
from raspberry_pi.src.alert.manager import AlertManager
from raspberry_pi.src.alert.mqtt.client import MqttUplink
from raspberry_pi.src.alert.network import NetworkBackend
from raspberry_pi.src.alert.sim.sms_network import CallSmsNetworkMonitor


class Clock:
    """Đồng hồ giả: worker SIM dùng time.monotonic() bên trong step()."""
    def __init__(self):
        self.t = 0.0
    def __call__(self):
        return self.t
    def at(self, t):
        self.t = float(t)
        return self.t


class Recorder:
    """Backend giả cho AlertManager: ghi lại sự kiện và thời điểm đóng."""
    def __init__(self, name, closed_order):
        self.name, self.closed_order, self.events = name, closed_order, []
    def start(self, sink):
        self.sink = sink
    def handle(self, event):
        self.events.append(event)
    def tick(self, now):
        pass
    def close(self):
        self.closed_order.append(self.name)


def keys(text):
    return (patch.object(keyboard_mod.sys, 'stdin', io.StringIO(text)),
            patch.object(keyboard_mod.select, 'select', return_value=([1], [], [])))


class SimInternetTests(unittest.TestCase):
    def setUp(self):
        self.events = []  # Thứ tự lệnh pinctrl/PPP mà worker SIM đã gửi
        def record(args, timeout=4):
            if args and args[0] == sim_internet.PINCTRL:
                self.events.append(('uart', ' '.join(args[2:])))
            return SimpleNamespace(stdout='', stderr='')
        patcher = patch.object(sim_internet, 'run_command', record)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_sim_worker(self, clock, modem_replies=()):
        worker = sim_internet.SimInternetWorker('1.2.3.4', 1883)
        replies = list(modem_replies)
        def control(on):
            if getattr(worker, 'fail_stop', False) and not on:
                raise OSError('stop failed')
            self.events.append(('ppp', 'start' if on else 'stop'))
        def check_modem():
            ok = replies.pop(0) if replies else True
            self.events.append(('at', ok))
            return ok
        worker._control, worker._check_modem = control, check_modem
        patcher = patch.object(sim_internet, 'time', SimpleNamespace(monotonic=clock))
        patcher.start()
        self.addCleanup(patcher.stop)
        return worker

    def test_internet_power_sequence_uart_isolation_and_at_before_ppp(self):
        clock = Clock(); w = self.make_sim_worker(clock)
        OFF, DELAY = config.SIM_POWER_OFF_MIN_SECONDS, config.SIM_POWER_ON_DELAY
        good = lambda now: {'outcome': True, 'failures': 0, 'good_since': 0.0, 'checked_at': now}
        with patch.object(sim_internet, 'probe_route', return_value=None):
            w.update(True); w.step(clock.at(0))       # Khởi động: dừng PPP cũ, cách ly UART
            self.assertEqual(self.events, [('ppp', 'stop'), ('uart', '14,15 ip pd')])
            w.update(False); w.step(clock.at(1))      # Mất Wi-Fi: chờ tụ C4 xả hết
            self.assertFalse(w.sim_power_requested())
            w.step(clock.at(OFF))                     # Đủ thời gian tắt: bật nguồn
            self.assertTrue(w.sim_power_requested())
            w.step(clock.at(OFF + DELAY - 0.1))       # Modem đang khởi động: chưa AT/PPP
            self.assertEqual(len(self.events), 2)
            w.step(clock.at(OFF + DELAY))             # UART bật lại -> AT OK -> PPP start
            self.assertEqual(self.events[2:], [('uart', '14 a0 pn'), ('uart', '15 a0 pu'),
                                               ('at', True), ('ppp', 'start')])
            w.update(True); w.wan.snapshot = good     # Wi-Fi tốt ổn định > 30s
            w.fail_stop = True
            with self.assertRaises(OSError):
                w.step(clock.at(100))
            self.assertTrue(w.sim_power_requested())  # PPP chưa dừng: giữ nguồn
            w.fail_stop = False; w.step(clock.at(111))
            self.assertEqual(self.events[-2:], [('ppp', 'stop'), ('uart', '14,15 ip pd')])
            self.assertFalse(w.sim_power_requested()) # PPP dừng -> cách ly UART -> tắt nguồn
            w.update(False); w.step(clock.at(112))    # Mất Wi-Fi lại ngay: phải chờ tụ xả
            self.assertFalse(w.sim_power_requested())
            w.step(clock.at(111 + OFF)); self.assertTrue(w.sim_power_requested())

    def test_modem_no_at_reply_power_cycles_then_backs_off(self):
        clock = Clock(); w = self.make_sim_worker(clock, modem_replies=[False, False, False, True])
        OFF, DELAY = config.SIM_POWER_OFF_MIN_SECONDS, config.SIM_POWER_ON_DELAY
        with patch.object(sim_internet, 'probe_route', return_value=None):
            w.update(False); w.step(clock.at(0))
            t = 0
            for attempt in range(config.SIM_POWER_RETRY_LIMIT):
                t += OFF; w.step(clock.at(t)); self.assertTrue(w.sim_power_requested())
                t += DELAY; w.step(clock.at(t))       # AT không trả lời
                self.assertFalse(w.sim_power_requested(), attempt)
            self.assertNotIn(('ppp', 'start'), self.events)
            w.step(clock.at(t + OFF))                 # Sau 3 lần lỗi: chờ lâu hơn
            self.assertFalse(w.sim_power_requested())
            t += config.SIM_POWER_RETRY_BACKOFF; w.step(clock.at(t))
            self.assertTrue(w.sim_power_requested())
            t += DELAY; w.step(clock.at(t))           # Lần này modem trả lời
            self.assertEqual(self.events[-2:], [('at', True), ('ppp', 'start')])
            self.assertEqual(w.power_failures, 0)

    def test_ppp_stall_restarts_modem_power(self):
        clock = Clock(); w = self.make_sim_worker(clock)
        OFF, DELAY = config.SIM_POWER_OFF_MIN_SECONDS, config.SIM_POWER_ON_DELAY
        with patch.object(sim_internet, 'probe_route', return_value=None):
            w.update(False); w.step(clock.at(0)); w.step(clock.at(OFF))
            start = OFF + DELAY; w.step(clock.at(start))
            self.assertEqual(self.events[-1], ('ppp', 'start'))
            w.step(clock.at(start + config.SIM_PPP_STALL_SECONDS - 1))
            self.assertTrue(w.sim_power_requested())
            w.step(clock.at(start + config.SIM_PPP_STALL_SECONDS + 1))   # PPP treo
            self.assertEqual(self.events[-2:], [('ppp', 'stop'), ('uart', '14,15 ip pd')])
            self.assertFalse(w.sim_power_requested())
            self.assertEqual(w.power_failures, 1)

    def test_single_probe_failure_keeps_mqtt_route(self):
        worker = sim_internet.SimInternetWorker('1.2.3.4', 1883)
        worker._control = lambda on: None
        worker.update(True)
        replies = ['10.0.0.5', OSError('timeout'), OSError('timeout'), OSError('timeout'), '10.0.0.5']
        def probe(*args):
            value = replies.pop(0)
            if isinstance(value, Exception):
                raise value
            return value
        with patch.object(sim_internet, 'probe_route', side_effect=probe):
            worker.step(0); self.assertEqual(worker.snapshot(), ('wifi', '10.0.0.5'))
            worker.step(3.1); self.assertEqual(worker.snapshot(), ('wifi', '10.0.0.5'))  # lỗi 1/3
            worker.step(6.2); self.assertEqual(worker.snapshot(), ('wifi', '10.0.0.5'))  # lỗi 2/3
            worker.step(9.3); self.assertIsNone(worker.snapshot())                       # lỗi 3/3
            worker.step(12.4); self.assertEqual(worker.snapshot(), ('wifi', '10.0.0.5'))


class CallSmsTests(unittest.TestCase):
    def test_call_sms_power_waits_for_discharge_and_holds(self):
        OFF, HOLD = config.SIM_POWER_OFF_MIN_SECONDS, config.SIM_POWER_HOLD_SECONDS
        net = CallSmsNetworkMonitor()
        busy = [False]; worker = SimpleNamespace(busy=lambda: busy[0])
        net.update(True); self.assertFalse(net.sim_power_needed(worker, 100))
        net.update(False); self.assertFalse(net.sim_power_needed(worker, 101))  # chờ tụ xả
        self.assertTrue(net.sim_power_needed(worker, 100 + OFF))
        net.update(True); t = 100 + OFF
        self.assertTrue(net.sim_power_needed(worker, t + HOLD - 0.1))
        self.assertFalse(net.sim_power_needed(worker, t + HOLD))
        busy[0] = True
        self.assertFalse(net.sim_power_needed(worker, t + HOLD + 1))  # SMS chờ, nguồn chờ tụ xả
        self.assertTrue(net.sim_power_needed(worker, t + HOLD + OFF))

    def test_sim_calls_only_on_wifi_loss_plus_fall_and_cooldown(self):
        jobs = []; worker = SimpleNamespace(is_alive=lambda: True, submit=lambda: jobs.append(1) or True)
        for wifi, fall in [(True, True), (None, True), (False, False)]:
            self.assertFalse(sim_alert.alert_via_sim_when_wifi_lost(wifi, fall, worker))
        self.assertTrue(sim_alert.alert_via_sim_when_wifi_lost(False, True, worker))
        self.assertEqual(jobs, [1])
        w = sim_alert.SimAlertWorker('+84912345678')
        self.assertTrue(w.submit()); self.assertFalse(w.submit())
        w.pending = False; self.assertFalse(w.submit())

    def test_phone_validation_and_internet_mode_rejected(self):
        with patch.object(sim_alert, 'SIM_MODE', 'call_sms'), \
             patch.object(sim_alert, 'SIM_ALERT_ENABLED', True), \
             patch.object(sim_alert, 'SIM_PHONE', '+84912345678'):
            self.assertIsInstance(sim_alert.create_sim_alert_worker(), sim_alert.SimAlertWorker)
        with patch.object(sim_alert, 'SIM_MODE', 'call_sms'), patch.object(sim_alert, 'SIM_PHONE', '0912345678'):
            with self.assertRaises(ValueError):
                sim_alert.create_sim_alert_worker()
        with patch.object(sim_alert, 'SIM_MODE', 'internet'):
            with self.assertRaises(ValueError):
                sim_alert.create_sim_alert_worker()
        with patch.object(config, 'SIM_MODE', 'pppoe'):
            with self.assertRaises(ValueError):
                network_mod.validate_sim_config()

    def test_modem_registration_and_sms_response_patterns(self):
        writes = []
        modem = sim_modem.ATModem(SimpleNamespace(write=writes.append), threading.Event())
        replies = {'AT': 'OK', 'ATE0': 'OK', 'AT+CPIN?': '+CPIN: READY\r\nOK',
                   'AT+CREG?': '+CREG: 0,0\r\nOK', 'AT+CEREG?': '+CEREG: 0,1\r\nOK'}
        modem.command = lambda command, **kwargs: replies[command]
        modem.prepare(sim_modem.time.monotonic() + 1)
        commands = []; modem.command = lambda command, **kwargs: commands.append(command)
        modem.response = lambda **kwargs: '+CMGS: 42\r\nOK'
        modem.send_sms('+84912345678', 'TEST')
        self.assertEqual(commands, ['AT+CMGF=1', 'AT+CSCS="GSM"', 'AT+CMGS="+84912345678"'])
        self.assertEqual(writes, [b'TEST\x1a'])


class KeyboardTests(unittest.TestCase):
    def test_real_mode_locks_f_and_w(self):
        stdin, select = keys('f\ns\nw\nr\nq\n')
        with stdin, select:
            keyboard = KeyboardSimulation(True, simulation_mode=False)
            self.assertEqual([keyboard.poll() for _ in range(5)], [None, 'silence', None, 'wifi_auto', 'quit'])

    def test_simulation_keys_forward_to_manager_commands(self):
        stdin, select = keys('f\ns\nw\nr\n')
        posted = []
        with stdin, select:
            keyboard = KeyboardSimulation(True, simulation_mode=True)
            for _ in range(4):
                forward(keyboard.poll(), lambda command, acknowledge=False: posted.append((command, acknowledge)))
        self.assertEqual(posted, [('fall', False), ('silence', True), ('wifi_lost', False), ('wifi_auto', False)])

    def test_closed_stdin_disables_keyboard(self):
        stdin, select = keys('')
        with stdin, select:
            keyboard = KeyboardSimulation(True, simulation_mode=True)
            self.assertIsNone(keyboard.poll())
            self.assertFalse(keyboard.enabled)


class FakeWifi:
    def __init__(self, value=True):
        self.value, self.ident, self.closed = value, None, False
    def start(self):
        self.ident = 1
    def snapshot(self):
        return self.value
    def close(self):
        self.closed = True


class NetworkBackendTests(unittest.TestCase):
    def make(self, sim_mode, internet=None, sim_worker=None):
        wan = SimpleNamespace(update=lambda wifi: None, snapshot=lambda now: None,
                              start=lambda: None, close=lambda: None)
        with ExitStack() as stack:
            stack.enter_context(patch('raspberry_pi.src.alert.wifi_monitor.WifiMonitor', FakeWifi))
            stack.enter_context(patch('raspberry_pi.src.alert.sim.sms_network.WifiInternetMonitor', lambda: wan))
            stack.enter_context(patch('raspberry_pi.src.alert.sim.sms_alert.create_sim_alert_worker', lambda: sim_worker))
            if internet is not None:
                stack.enter_context(patch('raspberry_pi.src.alert.sim.internet.SimInternetWorker',
                                          lambda broker, port: internet))
            backend = NetworkBackend(mqtt=False, sim=True, sim_mode=sim_mode)
        commands = []
        backend.start(lambda command, acknowledge=False: commands.append(command))
        return backend, commands

    def test_call_sms_keyboard_wifi_loss_sends_only_first_fall_to_sim(self):
        jobs = []
        class Worker:
            ident = None
            def start(self): self.ident = 1
            def is_alive(self): return True
            def busy(self): return False
            def submit(self): jobs.append('sms_call'); return True
            def close(self): self.closed = True
        worker = Worker()
        state = dict(system_on=True, alarm_on=True, radar_connected=True)
        with patch.object(config, 'SIM_POWER_OFF_MIN_SECONDS', 0):
            backend, commands = self.make('call_sms', sim_worker=worker)
            backend.handle(dict(type='wifi_override', lost=True, state=state))
            backend.handle(dict(type='fall', time_sec=1., prob=1., state=state))
            backend.tick(100.)
            backend.handle(dict(type='wifi_override', lost=False, state=state))
            backend.handle(dict(type='fall', time_sec=2., prob=1., state=state))
            backend.tick(101.)
            backend.close()
        self.assertEqual(jobs, ['sms_call'])          # Wi-Fi thật tốt: lần ngã thứ hai đi MQTT
        self.assertEqual(commands, ['sim_power_on'])  # Mất Wi-Fi -> yêu cầu nguồn modem (giữ HOLD giây)
        self.assertTrue(worker.closed)

    def test_internet_mode_routes_power_network_requests_and_mqtt_target(self):
        class Internet:
            ident = None
            def __init__(self): self.wifi, self.requests, self.closed = None, [], False
            def start(self): self.ident = 1
            def update(self, wifi): self.wifi = wifi
            def request_network(self, value): self.requests.append(value)
            def snapshot(self): return ('sim', '10.64.0.2') if self.wifi is False else ('wifi', '')
            def sim_power_requested(self): return self.wifi is False
            def close(self): self.closed = True
        internet = Internet()
        backend, commands = self.make('internet', internet=internet)
        self.assertIsNone(backend.uplink.network_active)       # Chưa kiểm chứng route: chưa nối MQTT
        backend.uplink.network_request = 'sim'
        backend.tick(1.)
        self.assertEqual(internet.requests, ['sim'])
        self.assertEqual(backend.uplink.network_target, ('wifi', ''))
        backend.handle(dict(type='wifi_override', lost=True, state={}))
        backend.tick(2.)
        self.assertEqual(backend.uplink.network_target, ('sim', '10.64.0.2'))
        self.assertEqual(backend.sim_snapshot()['route'], 'sim')
        backend.handle(dict(type='wifi_override', lost=False, state={}))
        backend.tick(3.)
        backend.close()
        self.assertEqual(commands, ['sim_power_on', 'sim_power_off'])
        self.assertTrue(internet.closed)

    def test_replay_mqtt_has_no_wifi_or_sim_workers(self):
        backend = NetworkBackend(mqtt=False, sim=False)
        self.assertIsNone(backend.wifi or backend.internet or backend.sim_worker)
        self.assertIsNone(backend.sim_snapshot())


class ManagerCore2Tests(unittest.TestCase):
    def run_manager(self, commands, allow_simulated_falls=False):
        order = []
        gpio, net = Recorder('actuator', order), Recorder('network', order)
        manager = AlertManager(gpio, net, watchdog_sec=None, allow_simulated_falls=allow_simulated_falls)
        control = queue.Queue()
        for command in commands:
            control.put(command)
        stop = threading.Event()
        thread = threading.Thread(target=manager.run, args=(queue.Queue(), queue.Queue(), stop, control))
        thread.start()
        deadline = time.monotonic() + 1
        while not control.empty() and time.monotonic() < deadline:
            time.sleep(.01)
        time.sleep(.1)
        stop.set(); thread.join(3)
        self.assertFalse(thread.is_alive())
        return manager, gpio, net, order

    def test_sim_power_goes_to_actuator_and_network_closes_first(self):
        manager, gpio, net, order = self.run_manager([('sim_power_on', False), ('fall', False)],
                                                     allow_simulated_falls=True)
        power = [e for e in gpio.events if e['type'] == 'sim_power']
        self.assertEqual([e['on'] for e in power], [True])
        self.assertFalse(any(e['type'] == 'sim_power' for e in net.events))
        self.assertTrue(manager.state['sim_power'])
        self.assertEqual(order, ['network', 'actuator'])         # PPP/SMS dừng trước, rồi mới hạ GPIO
        self.assertFalse(gpio.events[-1]['state']['alarm_on'])   # Còi tắt ngay khi dừng

    def test_wifi_override_blocked_in_real_mode(self):
        _, _, net, _ = self.run_manager([('wifi_lost', False), ('wifi_auto', False)])
        overrides = [e['lost'] for e in net.events if e['type'] == 'wifi_override']
        self.assertEqual(overrides, [False])

    def test_fake_gpio_drives_pwr_en_sim_and_releases_low(self):
        devices = {}
        class Device:
            def __init__(self, pin, **kwargs):
                self.pin, self.is_pressed, self.history = pin, False, []
                self._value = kwargs.get('initial_value', False)
                devices[pin] = self
            @property
            def value(self): return self._value
            @value.setter
            def value(self, v): self._value = bool(v); self.history.append(bool(v))
            def __enter__(self): return self
            def __exit__(self, *args): self.closed = True
            def off(self): self.value = False
        module = ModuleType('gpiozero')
        module.Button = module.LED = module.OutputDevice = Device
        with patch.dict(sys.modules, {'gpiozero': module}):
            order = []
            manager = AlertManager(GpioActuators(), Recorder('network', order), watchdog_sec=None)
            control = queue.Queue()
            control.put(('sim_power_on', False))
            stop = threading.Event()
            thread = threading.Thread(target=manager.run, args=(queue.Queue(), queue.Queue(), stop, control))
            thread.start(); time.sleep(.2); stop.set(); thread.join(3)
        self.assertEqual(set(devices), {config.RELAY_PIN, config.BUTTON_PIN, config.PWR_EN_SIM})
        power = devices[config.PWR_EN_SIM]
        self.assertIn(True, power.history)
        self.assertFalse(power.value)
        self.assertTrue(all(getattr(d, 'closed', False) for d in devices.values()))


class MqttRouteTests(unittest.TestCase):
    def make(self):
        calls = []
        service = MqttUplink(enabled=False)
        service.enabled = True
        service.mqtt = SimpleNamespace(MQTT_ERR_SUCCESS=0, MQTT_ERR_NO_CONN=4)
        sent = []
        service.client = SimpleNamespace(
            connect_async=lambda *a, **k: calls.append(('connect', k['bind_address'])),
            loop_start=lambda: calls.append(('start',)),
            loop_stop=lambda: calls.append(('stop',)),
            disconnect=lambda: calls.append(('disconnect',)),
            is_connected=lambda: True,
            publish=lambda topic, payload, qos=0, retain=False: sent.append((topic, payload, qos, retain))
                    or SimpleNamespace(rc=0, mid=len(sent), is_published=lambda: True,
                                       wait_for_publish=lambda timeout=None: None))
        return service, calls, sent

    def test_route_change_reconnects_with_bound_source_ip(self):
        service, calls, sent = self.make()
        service.set_network(None)
        service.start(lambda command: None)
        self.assertEqual(calls, [])                       # Chưa có route đã kiểm tra
        service.set_network(('wifi', '192.168.1.5'))
        service.tick(1.)
        self.assertEqual(calls, [('connect', '192.168.1.5'), ('start',)])
        service.connected.set()
        service.set_network(('sim', '10.64.0.2'))
        service.tick(2.)
        self.assertIn(('system/availability', 'offline', 1, True), sent)
        self.assertEqual(calls[2:], [('disconnect',), ('stop',), ('connect', '10.64.0.2'), ('start',)])
        service.connected.set()
        service.tick(3.)
        self.assertIn(('system/network', 'sim', 0, True), sent)

    def test_network_command_mailbox_ignores_retained(self):
        service, _, _ = self.make()
        message = lambda value, retain=False: SimpleNamespace(topic='app/control/network',
                                                              payload=value.encode(), retain=retain)
        service.on_message(None, None, message('sim', retain=True))
        self.assertIsNone(service.take_network_request())
        service.on_message(None, None, message('wifi'))
        service.on_message(None, None, message('AUTO'))
        self.assertEqual(service.take_network_request(), 'auto')   # Yêu cầu mới nhất thắng
        self.assertIsNone(service.take_network_request())


if __name__ == '__main__':
    unittest.main()


class RadarReconnectTests(unittest.TestCase):
    """Core 0: radar chưa cắm / bị rút thì thử lại mãi (như code_IOT), không làm dừng chương trình."""

    def make_source(self, plan):
        import numpy as np
        from raspberry_pi.src.sensor import xm125
        patches = [patch.object(xm125, 'RETRY_SEC', .02), patch.object(xm125, 'WAIT_TICK_SEC', .01)]
        for p in patches:
            p.start(); self.addCleanup(p.stop)
        source = xm125.Xm125Source('/dev/khong-co', persistent=True)
        tick = [0.]

        class Client:
            def __init__(self, frames):
                self.frames = frames
            def get_next(self):
                if not self.frames:
                    raise OSError('radar unplugged')
                self.frames -= 1
                tick[0] += .1
                return SimpleNamespace(tick_time=tick[0], data_saturated=False,
                                       frame=np.zeros((64, 3), np.complex64))
            def stop_session(self): pass
            def close(self): pass

        def fake_open():
            step = plan.pop(0)
            if step == 'fail':
                raise OSError('no such port')
            source._client = Client(step)
        source._open = fake_open
        return source

    def test_unplugged_at_start_and_mid_stream_keeps_retrying(self):
        source = self.make_source(['fail', 'fail', 3, 'fail', 2])
        items = []
        for item in source:
            items.append('frame' if item is not None else None)
            if items.count('frame') == 5:
                break
        frames_at = [i for i, x in enumerate(items) if x == 'frame']
        self.assertEqual(len(frames_at), 5)
        self.assertIsNone(items[0])                         # chờ mở lại: yield None, không raise
        self.assertIn(None, items[frames_at[2]:frames_at[3]])  # rút giữa chừng: chờ rồi nối lại
        self.assertGreater(source.missed, 0)                # core 1 thấy khoảng hở và gom lại cửa sổ

    def test_sensor_worker_skips_none_and_stops_while_disconnected(self):
        from raspberry_pi.src import workers
        import numpy as np
        stop = threading.Event()
        frame = np.zeros((64, 3), np.complex64)
        class Source:
            missed = 0
            closed = False
            def __iter__(self):
                yield frame
                yield None
                yield frame
                while True:          # radar mất hẳn: chỉ còn None, phải dừng được khi có lệnh
                    stop.set()
                    yield None
            def close(self):
                Source.closed = True
        sensor_q = queue.Queue()
        with patch.object(workers, 'setup_logging'), patch.object(workers, 'stop_on_sigterm'):
            workers.sensor_worker(Source, sensor_q, stop)
        items = []
        while not sensor_q.empty():
            items.append(sensor_q.get_nowait())
        self.assertEqual([m[0] for m in items if m is not None], [0, 1])
        self.assertTrue(Source.closed)

