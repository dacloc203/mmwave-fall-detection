"""Kiểm tra offline: không mở GPIO/UART, không nối broker, không gửi SMS/FCM.
Chạy từ raspberry_pi: python -m unittest discover -s code_IOT/tests -v
"""
import importlib
import io
import json
from pathlib import Path
import queue
import sys
import threading
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

class FakeInfo:
    def __init__(self, rc=0):
        self.rc, self.done = rc, True
    def is_published(self):
        if self.rc:
            raise RuntimeError('publish failed')
        return self.done
    def wait_for_publish(self, timeout=None): pass

class FakeClient:
    instances = []
    def __init__(self, **kwargs):
        self.sent, self.connected, self.rc = [], False, 0
        self.__class__.instances.append(self)
    def will_set(self, *args, **kwargs): self.will = (args, kwargs)
    def max_queued_messages_set(self, value): pass
    def reconnect_delay_set(self, **kwargs): pass
    def subscribe(self, topics): self.topics = topics; return 0, 7
    def publish(self, topic, payload, qos=0, retain=False):
        self.sent.append((topic, payload, qos, retain))
        return FakeInfo(self.rc)
    def connect_async(self, *args, **kwargs): pass
    def loop_start(self):
        self.connected = True
        good = types.SimpleNamespace(is_failure=False)
        self.on_connect(self, None, None, good, None)
        self.on_subscribe(self, None, 7, [good]*4, None)
    def is_connected(self): return self.connected
    def disconnect(self): self.connected = False
    def loop_stop(self): pass

class FakeGPIO:
    created = []
    def __init__(self, pin, **kwargs):
        self.history = []
        self.pin, self.value, self.is_pressed = pin, False, False
        self.closed = False
        self.__class__.created.append(self)
    @property
    def value(self): return self._value
    @value.setter
    def value(self, v): self._value = bool(v); self.history.append(bool(v))
    def __enter__(self): return self
    def __exit__(self, *args): self.closed = True
    def off(self): self.value = False

# Chỉ thay driver trong tiến trình test này.
paho=types.ModuleType('paho'); paho.__path__=[]
pm=types.ModuleType('paho.mqtt'); pm.__path__=[]
mc=types.ModuleType('paho.mqtt.client')
mc.Client=FakeClient
mc.CallbackAPIVersion=types.SimpleNamespace(VERSION2=2)
mc.MQTTv311=4; mc.MQTT_ERR_SUCCESS=0; mc.MQTT_ERR_NO_CONN=4
sys.modules.update({'paho':paho,'paho.mqtt':pm,'paho.mqtt.client':mc})
gpio=types.ModuleType('gpiozero'); gpio.Button=gpio.OutputDevice=FakeGPIO
sys.modules['gpiozero']=gpio

from code_IOT import config
from code_IOT.controller import Controller
from code_IOT.mqtt_app import MqttApp
from code_IOT.hardware import HardwareIO, ReleaseButton
from code_IOT.fall_detection import FallGate, FallDetector
from code_IOT.simulation import KeyboardSimulation
from code_IOT import sim_alert, sim_modem, sim_internet
from code_IOT.sms_network import CallSmsNetworkMonitor

def no_system_commands(*args, **kwargs):
    # Test không chạy sudo/systemctl/ip/helper WAN thật trên Pi.
    raise OSError('blocked in tests')

def gpio_pin(pin):
    return [g for g in FakeGPIO.created if g.pin == pin][-1]

class Clock:
    """Đồng hồ giả: worker SIM dùng time.monotonic() bên trong step()."""
    def __init__(self): self.t=0.0
    def __call__(self): return self.t
    def at(self, t): self.t=float(t); return self.t

class FakeOutputs:
    def __init__(self): self.value=False
    def update(self, powered, alarm): self.value = powered and alarm
    def off(self): self.value=False

def state(revision=1, active=True, alert_id='A', device_id='pi-01'):
    return dict(version=1,device_id=device_id,revision=revision,active=active,alert_id=alert_id)

class BehaviorTests(unittest.TestCase):
    def setUp(self):
        self.hw=FakeOutputs(); self.link=MqttApp(); self.link.ready.set()
        self.app=Controller(self.hw,self.link,True)
        self.events=[]  # Thứ tự lệnh pinctrl/PPP mà worker SIM đã gửi
        def record(args, timeout=4):
            if args and args[0]==sim_internet.PINCTRL:
                self.events.append(('uart',' '.join(args[2:])))
            return types.SimpleNamespace(stdout='', stderr='')
        patcher=patch.object(sim_internet,'run_command',record)
        patcher.start(); self.addCleanup(patcher.stop)

    def make_sim_worker(self, clock, modem_replies=()):
        worker=sim_internet.SimInternetWorker('1.2.3.4',1883)
        replies=list(modem_replies)
        def control(on):
            if getattr(worker,'fail_stop',False) and not on: raise OSError('stop failed')
            self.events.append(('ppp', 'start' if on else 'stop'))
        def check_modem():
            ok=replies.pop(0) if replies else True
            self.events.append(('at', ok)); return ok
        worker._control=control; worker._check_modem=check_modem
        patcher=patch.object(sim_internet,'time',types.SimpleNamespace(monotonic=clock))
        patcher.start(); self.addCleanup(patcher.stop)
        return worker
    def deliver(self, value, topic='system/alert_state'):
        payload=json.dumps(value).encode() if isinstance(value,dict) else value
        self.link.on_message(self.link.client,None,types.SimpleNamespace(topic=topic,payload=payload))
        self.app.process_commands()
    def test_fall_relay_mqtt_topics_and_order(self):
        self.app.trigger_fall(); self.app.update_outputs(); self.app.service_mqtt(10)
        self.assertTrue(self.hw.value)
        self.assertEqual(self.link.client.sent, [
            ('system/availability','online',0,True),('system/power','1',0,True),
            ('system/radar_status','connected',0,True),('system/network','wifi',0,True),
            ('radar/fall_alert','1',0,False)])
    def test_power_off_ignores_fall_and_app_dismiss_no_ack(self):
        self.deliver(b'off','app/control/power'); self.app.trigger_fall()
        self.assertEqual(self.app.fall_sequence,0)
        self.deliver(b'on','app/control/power'); self.app.trigger_fall()
        self.deliver(state()); self.deliver(b'dismiss','app/control/alert')
        self.app.update_outputs(); self.assertFalse(self.hw.value)
        self.assertIsNone(self.link.pending_ack)
    def test_hardware_ack_exact_then_resolved(self):
        self.deliver(state(alert_id='AbC')); self.app.trigger_fall()
        self.app.silence(acknowledge=True); self.app.update_outputs()
        self.link.service_ack(10)
        topic,payload,qos,retain=self.link.client.sent[-1]
        self.assertEqual((topic,qos,retain),('device/alert_ack',1,False))
        self.assertEqual(json.loads(payload),dict(version=1,device_id='pi-01',alert_id='AbC',revision=1))
        self.assertFalse(self.hw.value)
        self.deliver(state(2,False,'AbC')); self.assertIsNone(self.link.pending_ack)
    def test_offline_ack_retry_and_stale_snapshot(self):
        self.deliver(state()); self.link.ready.clear(); self.app.silence(True)
        self.link.service_ack(10); self.assertEqual(self.link.client.sent,[])
        self.link.ready.set(); self.link.service_ack(11); self.link.service_ack(12)
        self.assertEqual(len(self.link.client.sent),1)
        self.link.service_ack(13); self.assertEqual(len(self.link.client.sent),2)
        self.deliver(state(3,True,'B')); self.deliver(state())
        self.assertEqual(self.link.alert_state['alert_id'],'B')
        self.assertIsNone(self.link.pending_ack)
    def test_early_button_waits_but_does_not_ack_future_fall(self):
        self.app.trigger_fall(); self.app.silence(True)
        self.assertIsNone(self.link.pending_ack)
        self.deliver(state()); self.assertIsNotNone(self.link.pending_ack)
        self.link.pending_ack=None; self.link.alert_state=None
        self.app.trigger_fall(); self.app.silence(True); self.link.ack_wait_until=0
        self.deliver(state(3,True,'B')); self.assertIsNone(self.link.pending_ack)
    def test_idle_silence_and_new_fall_cancel_deferred_ack(self):
        self.app.silence(True); self.deliver(state()); self.assertIsNone(self.link.pending_ack)
        self.link.alert_state=None; self.app.trigger_fall(); self.app.silence(True)
        self.app.trigger_fall(); self.deliver(state(3,True,'B'))
        self.assertIsNone(self.link.pending_ack)
    def test_invalid_json_device_revision_and_oversize(self):
        for value in [b'bad', b'[]', b'\xff', b'x'*4097,
                      state(device_id='other'),state(revision=True),state(active='1')]:
            self.deliver(value); self.assertIsNone(self.link.alert_state)
    def test_queued_falls_before_ack_do_not_reopen_alarm(self):
        self.deliver(state()); self.app.trigger_fall(); self.link.pending_fall=True
        self.app.silence(True)
        self.assertTrue(self.link.falls.empty()); self.assertFalse(self.link.pending_fall)
        self.app.trigger_fall(); self.assertFalse(self.link.falls.empty())
    def test_four_topics_subscribed_and_inflight_not_flooded(self):
        self.link.client.loop_start()
        self.assertEqual(len(self.link.client.topics),4)
        self.deliver(state()); self.app.silence(True); self.link.service_ack(10)
        self.link.ack_info.done=False; self.link.service_ack(20)
        self.assertEqual(len(self.link.client.sent),1)
        self.link.ack_info.rc=4; self.link.service_ack(22)
        self.assertEqual(len(self.link.client.sent),2)
    def test_button_debounce_and_hardware_no_sim_power(self):
        FakeGPIO.created=[]
        with HardwareIO(active_low=True) as hardware:
            button=hardware.silence_input
            self.assertFalse(hardware.poll_silence_button(10))
            button.is_pressed=True; hardware.poll_silence_button(11); hardware.poll_silence_button(11.1)
            button.is_pressed=False; hardware.poll_silence_button(12)
            self.assertTrue(hardware.poll_silence_button(12.1))
            self.assertFalse(hardware.poll_silence_button(12.2))
            hardware.update(True,True); self.assertTrue(hardware.relay.value)
            self.assertEqual(hardware.relay.pin, 24)
            power = gpio_pin(config.PWR_EN_SIM)
            self.assertEqual(power.pin, 23); self.assertFalse(power.value)
            hardware.set_sim_power(True); self.assertTrue(power.value)
            hardware.off(); self.assertTrue(power.value)  # off() chỉ tắt relay
        self.assertEqual(sorted(g.pin for g in FakeGPIO.created), [16, 23, 24])  # không còn BCM27
        self.assertTrue(all(g.closed for g in FakeGPIO.created))
        self.assertFalse(hardware.relay.value); self.assertFalse(power.value)
    def test_fall_gate_hysteresis_and_no_retrigger_on_high(self):
        gate=FallGate()
        self.assertEqual([gate.update(1) for _ in range(config.CONFIRM_WINDOWS)],
                         [False]*(config.CONFIRM_WINDOWS-1)+[True])
        self.assertFalse(any(gate.update(1) for _ in range(10)))
        for _ in range(config.CLEAR_WINDOWS): gate.update(0)
        self.assertTrue([gate.update(1) for _ in range(config.CONFIRM_WINDOWS)][-1])
    def test_simulation_no_uart_model_and_real_mode_guard(self):
        detector=FallDetector(True); detector.start(); detector.poll(self.app,10); detector.close()
        self.assertIsNone(detector.worker)
        with self.assertRaises(ValueError): FallDetector(False)
        with patch('code_IOT.simulation.sys.stdin',io.StringIO('f\ns\nq\n')), \
             patch('code_IOT.simulation.select.select',return_value=([1],[],[])):
            keyboard=KeyboardSimulation(True,False)
            self.assertIsNone(keyboard.poll()); self.assertEqual(keyboard.poll(),'silence')
            self.assertEqual(keyboard.poll(),'quit')
    def test_sim_calls_only_on_wifi_loss_plus_fall_and_cooldown(self):
        jobs=[]; worker=types.SimpleNamespace(is_alive=lambda:True,submit=lambda:jobs.append(1) or True)
        for wifi,fall in [(True,True),(None,True),(False,False)]:
            self.assertFalse(sim_alert.alert_via_sim_when_wifi_lost(wifi,fall,worker))
        self.assertTrue(sim_alert.alert_via_sim_when_wifi_lost(False,True,worker))
        self.assertEqual(jobs,[1])
        w=sim_alert.SimAlertWorker('+84912345678')
        self.assertTrue(w.submit()); self.assertFalse(w.submit())
        w.pending=False; self.assertFalse(w.submit())
    def test_phone_validation_and_internet_mode_rejected(self):
        with patch.object(sim_alert,'SIM_MODE','call_sms'), \
             patch.object(sim_alert,'SIM_ALERT_ENABLED',True), \
             patch.object(sim_alert,'SIM_PHONE','+84912345678'):
            self.assertIsInstance(sim_alert.create_sim_alert_worker(),sim_alert.SimAlertWorker)
        with patch.object(sim_alert,'SIM_MODE','call_sms'), \
             patch.object(sim_alert,'SIM_PHONE','0912345678'):
            with self.assertRaises(ValueError): sim_alert.create_sim_alert_worker()
        with patch.object(sim_alert,'SIM_MODE','internet'):
            with self.assertRaises(ValueError): sim_alert.create_sim_alert_worker()
    def test_modem_registration_and_sms_response_patterns(self):
        writes=[]
        port=types.SimpleNamespace(write=writes.append)
        modem=sim_modem.ATModem(port,threading.Event())
        replies={'AT':'OK','ATE0':'OK','AT+CPIN?':'+CPIN: READY\r\nOK',
                 'AT+CREG?':'+CREG: 0,0\r\nOK','AT+CEREG?':'+CEREG: 0,1\r\nOK'}
        modem.command=lambda command,**kwargs: replies[command]
        modem.prepare(sim_modem.time.monotonic()+1)
        commands=[]; modem.command=lambda command,**kwargs: commands.append(command)
        modem.response=lambda **kwargs:'+CMGS: 42\r\nOK'
        modem.send_sms('+84912345678','TEST')
        self.assertEqual(commands,['AT+CMGF=1','AT+CSCS="GSM"','AT+CMGS="+84912345678"'])
        self.assertEqual(writes,[b'TEST\x1a'])
    def test_real_detector_drops_stale_and_old_epoch_results(self):
        detector=FallDetector(True)
        results=queue.Queue()
        fake=types.SimpleNamespace(healthy=lambda now:True,state=lambda:(True,2),results=results)
        detector.worker=fake
        for seq in range(1,10): results.put((1,seq,10,1.0))
        detector.poll(self.app,10); self.assertEqual(self.app.fall_sequence,0)
        for seq in range(1,4): results.put((2,seq,0,1.0))
        detector.poll(self.app,10); self.assertEqual(self.app.fall_sequence,0)
        for seq in range(1,config.CONFIRM_WINDOWS+1): results.put((2,seq,10,1.0))
        detector.poll(self.app,10); self.assertEqual(self.app.fall_sequence,1)
    def test_keyboard_wifi_override_and_restore_actual_state(self):
        keyboard=KeyboardSimulation(True,True)
        for actual in (True,False,None):
            self.assertIs(keyboard.effective_wifi_state(actual),actual)
        with patch('code_IOT.simulation.sys.stdin',io.StringIO('w\nr\n')), \
             patch('code_IOT.simulation.select.select',return_value=([1],[],[])):
            self.assertEqual(keyboard.poll(),'wifi_lost')
            for actual in (True,False,None):
                self.assertIs(keyboard.effective_wifi_state(actual),False)
            self.assertEqual(keyboard.poll(),'wifi_auto')
            for actual in (True,False,None):
                self.assertIs(keyboard.effective_wifi_state(actual),actual)
        self.assertFalse(KeyboardSimulation(True,True).force_wifi_lost)

    def test_wifi_simulation_locked_in_real_mode(self):
        keyboard=KeyboardSimulation(True,False)
        with patch('code_IOT.simulation.sys.stdin',io.StringIO('w\nr\n')), \
             patch('code_IOT.simulation.select.select',return_value=([1],[],[])):
            self.assertIsNone(keyboard.poll())
            self.assertIs(keyboard.effective_wifi_state(True),True)
            self.assertEqual(keyboard.poll(),'wifi_auto')

    def test_main_wifi_simulation_sends_only_first_fall_to_sim(self):
        from code_IOT.main import main
        class WiFi:
            ident=None
            def start(self): self.ident=1
            def snapshot(self): return True
            def close(self): pass
        jobs=[]
        class Worker:
            ident=None
            def start(self): self.ident=1
            def is_alive(self): return True
            def busy(self): return False
            def submit(self): jobs.append('sms_call'); return True
            def close(self): pass
        FakeGPIO.created=[]
        with patch('sys.argv',['main.py','--keyboard']), \
             patch.object(config,'SIM_MODE','call_sms'), \
             patch.object(config,'SIM_POWER_OFF_MIN_SECONDS',0), \
             patch.object(sim_internet,'run_command',no_system_commands), \
             patch('code_IOT.main.signal.signal'), \
             patch('code_IOT.wifi_monitor.WifiMonitor',WiFi), \
             patch('code_IOT.sim_alert.create_sim_alert_worker',return_value=Worker()), \
             patch('code_IOT.simulation.sys.stdin',io.StringIO('w\nf\nr\nf\nq\n')), \
             patch('code_IOT.simulation.select.select',return_value=([1],[],[])):
            main()
        self.assertEqual(jobs,['sms_call'])
        self.assertEqual(FakeClient.instances[-1].sent.count(('radar/fall_alert','1',0,False)),2)
        power = gpio_pin(config.PWR_EN_SIM)
        self.assertIn(True, power.history)  # w -> mất Wi-Fi -> HIGH
        self.assertFalse(power.value); self.assertTrue(power.closed)

    def test_main_f_s_q_start_and_cleanup(self):
        from code_IOT.main import main
        class WiFi:
            ident=None
            def start(self): self.ident=1
            def snapshot(self): return True
            def close(self): pass
        FakeGPIO.created=[]
        with patch('sys.argv',['main.py','--keyboard']), \
             patch.object(config,'SIM_MODE','call_sms'), \
             patch.object(sim_internet,'run_command',no_system_commands), \
             patch('code_IOT.main.signal.signal'), \
             patch('code_IOT.wifi_monitor.WifiMonitor',WiFi), \
             patch('code_IOT.sim_alert.create_sim_alert_worker',return_value=None), \
             patch('code_IOT.simulation.sys.stdin',io.StringIO('f\ns\nq\n')), \
             patch('code_IOT.simulation.select.select',return_value=([1],[],[])):
            main()
        self.assertTrue(all(g.closed for g in FakeGPIO.created))
        self.assertNotIn(True, gpio_pin(config.PWR_EN_SIM).history)  # Wi-Fi tốt: luôn LOW
        self.assertIn(('radar/fall_alert','1',0,False),FakeClient.instances[-1].sent)
        self.assertIn(('system/availability','offline',1,True),FakeClient.instances[-1].sent)

    def test_internet_power_sequence_uart_isolation_and_at_before_ppp(self):
        clock=Clock(); w=self.make_sim_worker(clock)
        OFF, DELAY = config.SIM_POWER_OFF_MIN_SECONDS, config.SIM_POWER_ON_DELAY
        good=lambda now: {'outcome':True,'failures':0,'good_since':0.0,'checked_at':now}
        with patch.object(sim_internet,'probe_route',return_value=None):
            w.update(True); w.step(clock.at(0))       # Khởi động: dừng PPP cũ, cách ly UART
            self.assertEqual(self.events,[('ppp','stop'),('uart','14,15 ip pd')])
            w.update(False); w.step(clock.at(1))      # Mất Wi-Fi: chờ tụ C4 xả hết
            self.assertFalse(w.sim_power_requested())
            w.step(clock.at(OFF))                     # Đủ thời gian tắt: bật nguồn
            self.assertTrue(w.sim_power_requested())
            w.step(clock.at(OFF+DELAY-0.1))           # Modem đang khởi động: chưa AT/PPP
            self.assertEqual(len(self.events),2)
            w.step(clock.at(OFF+DELAY))               # UART bật lại -> AT OK -> PPP start
            self.assertEqual(self.events[2:],[('uart','14 a0 pn'),('uart','15 a0 pu'),
                                              ('at',True),('ppp','start')])
            w.update(True); w.wan.snapshot=good       # Wi-Fi tốt ổn định > 30s
            w.fail_stop=True
            with self.assertRaises(OSError): w.step(clock.at(100))
            self.assertTrue(w.sim_power_requested())  # PPP chưa dừng: giữ nguồn
            w.fail_stop=False; w.step(clock.at(111))
            self.assertEqual(self.events[-2:],[('ppp','stop'),('uart','14,15 ip pd')])
            self.assertFalse(w.sim_power_requested()) # PPP dừng -> cách ly UART -> tắt nguồn
            w.update(False); w.step(clock.at(112))    # Mất Wi-Fi lại ngay: phải chờ tụ xả
            self.assertFalse(w.sim_power_requested())
            w.step(clock.at(111+OFF)); self.assertTrue(w.sim_power_requested())

    def test_modem_no_at_reply_power_cycles_then_backs_off(self):
        clock=Clock(); w=self.make_sim_worker(clock, modem_replies=[False,False,False,True])
        OFF, DELAY = config.SIM_POWER_OFF_MIN_SECONDS, config.SIM_POWER_ON_DELAY
        with patch.object(sim_internet,'probe_route',return_value=None):
            w.update(False); w.step(clock.at(0))
            t=0
            for attempt in range(config.SIM_POWER_RETRY_LIMIT):
                t+=OFF; w.step(clock.at(t)); self.assertTrue(w.sim_power_requested())
                t+=DELAY; w.step(clock.at(t))          # AT không trả lời
                self.assertFalse(w.sim_power_requested(), attempt)  # tắt nguồn để bật lại
            self.assertNotIn(('ppp','start'),self.events)
            w.step(clock.at(t+OFF))                    # Sau 3 lần lỗi: chờ lâu hơn
            self.assertFalse(w.sim_power_requested())
            t+=config.SIM_POWER_RETRY_BACKOFF; w.step(clock.at(t))
            self.assertTrue(w.sim_power_requested())
            t+=DELAY; w.step(clock.at(t))              # Lần này modem trả lời
            self.assertEqual(self.events[-2:],[('at',True),('ppp','start')])
            self.assertEqual(w.power_failures,0)

    def test_ppp_stall_restarts_modem_power(self):
        clock=Clock(); w=self.make_sim_worker(clock)
        OFF, DELAY = config.SIM_POWER_OFF_MIN_SECONDS, config.SIM_POWER_ON_DELAY
        with patch.object(sim_internet,'probe_route',return_value=None):
            w.update(False); w.step(clock.at(0)); w.step(clock.at(OFF))
            start=OFF+DELAY; w.step(clock.at(start))
            self.assertEqual(self.events[-1],('ppp','start'))
            w.step(clock.at(start+config.SIM_PPP_STALL_SECONDS-1))   # chưa quá hạn
            self.assertTrue(w.sim_power_requested())
            w.step(clock.at(start+config.SIM_PPP_STALL_SECONDS+1))   # PPP treo
            self.assertEqual(self.events[-2:],[('ppp','stop'),('uart','14,15 ip pd')])
            self.assertFalse(w.sim_power_requested())
            self.assertEqual(w.power_failures,1)

    def test_call_sms_power_waits_for_discharge_and_holds(self):
        OFF, HOLD = config.SIM_POWER_OFF_MIN_SECONDS, config.SIM_POWER_HOLD_SECONDS
        net=CallSmsNetworkMonitor()
        busy=[False]; worker=types.SimpleNamespace(busy=lambda:busy[0])
        net.update(True); self.assertFalse(net.sim_power_needed(worker,100))
        net.update(False); self.assertFalse(net.sim_power_needed(worker,101))  # chờ tụ xả
        self.assertTrue(net.sim_power_needed(worker,100+OFF))
        net.update(True); t=100+OFF
        self.assertTrue(net.sim_power_needed(worker,t+HOLD-0.1))
        self.assertFalse(net.sim_power_needed(worker,t+HOLD))
        busy[0]=True
        self.assertFalse(net.sim_power_needed(worker,t+HOLD+1))  # SMS chờ, nguồn chờ tụ xả
        self.assertTrue(net.sim_power_needed(worker,t+HOLD+OFF))

    def test_main_internet_mode_drives_pwr_en_sim(self):
        from code_IOT.main import main
        class WiFi:
            ident=None
            def start(self): self.ident=1
            def snapshot(self): return True
            def close(self): pass
        class Internet:
            ident=None
            def __init__(self, broker, port): self.wifi=None
            def start(self): self.ident=1
            def update(self, wifi): self.wifi=wifi
            def request_network(self, value): pass
            def snapshot(self): return ('wifi','')
            def sim_power_requested(self): return self.wifi is False
            def close(self): pass
        FakeGPIO.created=[]
        with patch('sys.argv',['main.py','--keyboard']), \
             patch.object(config,'SIM_MODE','internet'), \
             patch('code_IOT.main.signal.signal'), \
             patch('code_IOT.wifi_monitor.WifiMonitor',WiFi), \
             patch('code_IOT.sim_internet.SimInternetWorker',Internet), \
             patch('code_IOT.simulation.sys.stdin',io.StringIO('w\nr\nq\n')), \
             patch('code_IOT.simulation.select.select',return_value=([1],[],[])):
            main()
        power=gpio_pin(config.PWR_EN_SIM)
        self.assertEqual(power.history,[False,True,False])  # init LOW, w HIGH, r LOW
        self.assertTrue(power.closed)

    def test_inactive_state_without_alert_id_does_not_crash(self):
        self.deliver(state()); self.app.silence(True)
        inactive=dict(version=1,device_id='pi-01',revision=2,active=False)  # không có alert_id
        self.deliver(inactive)
        self.assertIsNone(self.link.alert_state['alert_id'])
        self.assertIsNone(self.link.pending_ack)  # bridge đã chuyển trạng thái

    def test_single_probe_failure_keeps_mqtt_route(self):
        worker=sim_internet.SimInternetWorker('1.2.3.4',1883)
        worker._control=lambda on: None
        worker.update(True)
        replies=['10.0.0.5', OSError('timeout'), OSError('timeout'), OSError('timeout'), '10.0.0.5']
        def probe(*args):
            value=replies.pop(0)
            if isinstance(value, Exception): raise value
            return value
        with patch.object(sim_internet,'probe_route',side_effect=probe):
            worker.step(0); self.assertEqual(worker.snapshot(),('wifi','10.0.0.5'))
            worker.step(3.1); self.assertEqual(worker.snapshot(),('wifi','10.0.0.5'))  # lỗi 1/3
            worker.step(6.2); self.assertEqual(worker.snapshot(),('wifi','10.0.0.5'))  # lỗi 2/3
            worker.step(9.3); self.assertIsNone(worker.snapshot())                    # lỗi 3/3
            worker.step(12.4); self.assertEqual(worker.snapshot(),('wifi','10.0.0.5'))

if __name__=='__main__': unittest.main()
