"""Core 2 dispatcher: một chủ trạng thái/báo động, hai thread có queue riêng.

  thread 'actuator' (gpio.py)    relay/còi, nút tắt còi, LED, PWR_EN_SIM
  thread 'network'  (network.py) MQTT/bridge/heartbeat, Wi-Fi, SIM internet hoặc gọi/SMS
Nút, callback MQTT, thread network và bàn phím (main process, qua control_q) chỉ
post_command(); chỉ dispatcher đổi self.state. Khi dừng: tắt còi ngay, đóng network
TRƯỚC (dừng PPP/SMS), rồi mới đóng actuator (hạ PWR_EN_SIM, giải phóng GPIO).
"""
import logging
import math
import queue
import threading
import time

from . import perf_hook
from .alarm_rules import AlarmConfig, EventAlarm

LOG = logging.getLogger('pi-fall.manager')
WATCHDOG_SEC = 10.
NETWORK_STOP_SEC = 90.  # SimInternetWorker.close() chờ dừng PPP tới 72 s.
ACTUATOR_STOP_SEC = 18.


class FallAlarm:
    """Threshold/K/cooldown, sharing the causal policy used for offline evaluation."""

    def __init__(self, threshold: float = 0.5, consecutive: int = 2,
                 cooldown_sec: float = 0., stride_sec: float = .5):
        self.threshold, self.consecutive = threshold, consecutive
        self.cooldown_sec, self.stride_sec = cooldown_sec, stride_sec
        self._policy = EventAlarm(AlarmConfig(threshold, consecutive, cooldown_sec=cooldown_sec), stride_sec)
        self._clock = -stride_sec

    def reset_sequence(self):
        """Forget an interrupted positive run; preserve the last alarm's cooldown."""
        self._policy.reset_sequence()

    def update(self, prob: float, end_sec: float | None = None) -> bool:
        end_sec = self._clock + self.stride_sec if end_sec is None else end_sec
        fired = self._policy.update(prob, end_sec)
        self._clock = end_sec
        return fired

class AlertManager:
    def __init__(self, actuators, uplink, watchdog_sec=WATCHDOG_SEC, warmup_sec=6.4,
                 allow_simulated_falls=False, pre_alarm_sec=0.0, clock=time.monotonic, perf_events=False):
        if not math.isfinite(pre_alarm_sec) or pre_alarm_sec < 0:
            raise ValueError("pre_alarm_sec must be finite and non-negative")
        self.actuators, self.uplink = actuators, uplink
        self.watchdog_sec, self.warmup_sec = watchdog_sec, warmup_sec
        self.allow_simulated_falls = allow_simulated_falls
        self.pre_alarm_sec = float(pre_alarm_sec)
        self.clock = clock
        self._act_q, self._net_q, self._control_q = queue.Queue(), queue.Queue(), queue.Queue()
        self.state = dict(system_on=True, alarm_on=False, radar_connected=bool(allow_simulated_falls))
        self.state.update(model_ready=False, last_result_monotonic=None, sim_power=False)
        self.alarm = None
        self._pending_fall = None
        self._network_alarm_on = False
        self._threads = []
        # perf_events=True (đang ghi bản ghi): gửi ('event', tên, monotonic, chi tiết) về main -> <tên>_events.csv
        self.perf_events, self._report_q = perf_events, None

    def _perf_event(self, name, detail=''):
        if self.perf_events and self._report_q is not None:
            self._report_q.put(('event', name, time.monotonic(), detail, time.time()))

    def post_command(self, command, *, acknowledge=False):
        # Button and MQTT callbacks only enter this queue. The dispatcher owns state.
        self._control_q.put((command, acknowledge))

    def _net_state(self):
        return dict(self.state, alarm_on=self._network_alarm_on)

    def _emit(self, event):
        self._act_q.put(dict(event, state=dict(self.state)))
        self._net_q.put(dict(event, state=self._net_state()))

    def _trigger_fall(self, event):
        if self.pre_alarm_sec <= 0:
            self._perf_event('alarm', f"prob={event.get('prob', '')}")
            self.state['alarm_on'] = True
            self._network_alarm_on = True
            self._emit(event)
            return
        if self._pending_fall is not None:
            self.state['alarm_on'] = True
            return
        self.state['alarm_on'] = True
        self._perf_event('pre_alarm_start', f"{self.pre_alarm_sec:g}s")
        self._pending_fall = {'event': dict(event), 'deadline': self.clock() + self.pre_alarm_sec}
        self._act_q.put(dict(event, pre_alarm_sec=self.pre_alarm_sec, state=dict(self.state)))
        LOG.warning("Cảnh báo cục bộ (pre-alarm %gs): bật còi; nhấn nút tắt trong %gs để hủy không gửi app/SIM.",
                    self.pre_alarm_sec, self.pre_alarm_sec)

    def _flush_pending_fall(self):
        if self._pending_fall is None or self.clock() < self._pending_fall['deadline']:
            return
        pending = self._pending_fall
        self._pending_fall = None
        if self.state['system_on'] and self.state['alarm_on']:
            self._network_alarm_on = True
            self._perf_event('escalate_network')
            LOG.warning("Hết %gs pre-alarm chưa hủy -> gửi cảnh báo khẩn cấp lên MQTT/app/SIM.",
                        self.pre_alarm_sec)
            self._net_q.put(dict(pending['event'], state=self._net_state()))

    def _service(self, inbox, backend, name):
        try:
            backend.start(self.post_command)
            while True:
                try:
                    event = inbox.get(timeout=.02)
                except queue.Empty:
                    event = ...
                if event is None:
                    break
                if event is not ...:
                    started = time.monotonic()
                    backend.handle(event)
                    if isinstance(event, dict) and event.get('type') in ('fall', 'silence', 'sensor_fault'):
                        # mốc thread actuator (còi bật/tắt) và network (gửi MQTT/SIM) xử lý xong sự kiện
                        self._perf_event(f"{name}:{event['type']}",
                                         f"ms={(time.monotonic() - started) * 1000:.1f}")
                backend.tick(time.monotonic())
        except Exception as exc:
            self._control_q.put(('error', f'{name}: {exc!r}'))
        finally:
            try:
                backend.close()
            except Exception as exc:
                self._control_q.put(('error', f'{name} close: {exc!r}'))

    def _commands(self, report_q):
        for _ in range(32):
            try:
                command, value = self._control_q.get_nowait()
            except queue.Empty:
                break
            if command == 'error':
                report_q.put(('error', value))
                return False
            if command == 'stop':
                return False
            if command in ('on', 'off'):
                enabled = command == 'on'
                if enabled != self.state['system_on']:
                    self.state['system_on'] = enabled
                    if self.alarm is not None:
                        self.alarm.reset_sequence()
                    if not enabled:
                        self._pending_fall = None
                        self.state['alarm_on'] = False
                        self._network_alarm_on = False
                    self._emit({'type': 'state'})
            elif command == 'silence':
                was_pending = self._pending_fall is not None
                had_network_alarm = self._network_alarm_on
                self._pending_fall = None
                self.state['alarm_on'] = False
                self._perf_event('pre_alarm_cancelled' if was_pending and not had_network_alarm else 'silence',
                                 f"acknowledge={bool(value)}")
                if was_pending and not had_network_alarm:
                    LOG.info("Đã hủy cảnh báo trong thời gian chờ pre-alarm (không gửi MQTT/app/SIM).")
                    self._act_q.put({'type': 'silence', 'acknowledge': False,
                                     'pre_alarm_cancelled': True, 'state': dict(self.state)})
                else:
                    self._network_alarm_on = False
                    # This event reaches the network BEFORE any later state snapshot,
                    # so an early physical ACK can still wait for the bridge alert ID.
                    self._emit({'type': 'silence', 'acknowledge': bool(value)})
            elif command == 'fall' and self.allow_simulated_falls and self.state['system_on']:
                self._trigger_fall({'type': 'fall', 'time_sec': self.clock(), 'prob': 1.})
            elif command in ('sim_power_on', 'sim_power_off'):
                # Thread network yêu cầu; chỉ thread actuator ghi chân PWR_EN_SIM.
                self.state['sim_power'] = command == 'sim_power_on'
                self._act_q.put({'type': 'sim_power', 'on': self.state['sim_power'], 'state': dict(self.state)})
            elif command == 'wifi_lost' and self.allow_simulated_falls:
                self._net_q.put({'type': 'wifi_override', 'lost': True, 'state': dict(self.state)})
            elif command == 'wifi_auto':
                self._net_q.put({'type': 'wifi_override', 'lost': False, 'state': dict(self.state)})
        return True

    def _external(self, control_q):
        """Lệnh từ main process (bàn phím): (command, acknowledge)."""
        if control_q is None:
            return
        for _ in range(8):
            try:
                command, acknowledge = control_q.get_nowait()
            except queue.Empty:
                break
            self.post_command(command, acknowledge=acknowledge)

    def run(self, in_q, report_q, stop_event=None, control_q=None):
        self._report_q = report_q
        if self.perf_events:
            perf_hook.set_sink(self._perf_event)   # mốc MQTT/bridge/SIM từ thread network
        self._threads = [
            threading.Thread(target=self._service, args=(self._act_q, self.actuators, 'gpio'),
                             name='actuator', daemon=True),
            threading.Thread(target=self._service, args=(self._net_q, self.uplink, 'network'),
                             name='network', daemon=True),
        ]
        for thread in self._threads:
            thread.start()
        self._emit({'type': 'state'})
        last_window, faulted, n_windows = None, False, 0
        try:
            while stop_event is None or not stop_event.is_set():
                self._external(control_q)
                if not self._commands(report_q):
                    break
                self._flush_pending_fall()
                try:
                    msg = in_q.get(timeout=.02)
                except queue.Empty:
                    if last_window is not None and self.watchdog_sec is not None:
                        limit = self.watchdog_sec + (self.warmup_sec if n_windows == 0 else 0.)
                        if not faulted and self.clock() - last_window >= limit:
                            faulted = True
                            self.alarm.reset_sequence()
                            self.state['radar_connected'] = False
                            self._emit({'type': 'sensor_fault', 'silent_sec': self.watchdog_sec})
                            report_q.put(('fault', self.watchdog_sec))
                            self._perf_event('watchdog', f"{self.watchdog_sec:g}s")
                    continue
                kind = msg[0]
                if kind == 'ready':
                    self.alarm = FallAlarm(msg[1], msg[2], msg[3] if len(msg) > 3 else 0.,
                                           msg[4] if len(msg) > 4 else .5)
                    last_window, faulted, n_windows = self.clock(), False, 0
                    self.state['model_ready'] = True
                    self._emit({'type': 'state'})
                elif kind == 'window':
                    if self.alarm is None:
                        raise ValueError('Inference must announce ready before sending windows')
                    t_in = time.monotonic()
                    _, idx, end_sec, prob, ms_img, ms_model, *rest = msg
                    n_windows += 1
                    last_window, faulted = self.clock(), False
                    self.state['last_result_monotonic'] = last_window
                    recovered = not self.state['radar_connected']
                    self.state['radar_connected'] = True
                    fired = self.alarm.update(prob, end_sec) if self.state['system_on'] else False
                    if fired:
                        self._perf_event('fall_detected', f"end_sec={end_sec:.1f} prob={prob:.4f}")
                        self._trigger_fall({'type': 'fall', 'time_sec': end_sec, 'prob': prob})
                    elif recovered:
                        self._emit({'type': 'state'})
                    self._net_q.put({'type': 'telemetry', 'state': self._net_state()})
                    if rest:   # mốc hiệu năng từ core 0/1 (src/perf.py): thêm mốc core 2 rồi chuyển về main
                        perf = dict(rest[0], t_in=t_in, t_dec=time.monotonic())
                        report_q.put(('window', idx, end_sec, prob, fired, ms_img, ms_model, perf))
                    else:
                        report_q.put(('window', idx, end_sec, prob, fired, ms_img, ms_model))
                elif kind == 'gap':
                    if self.alarm is not None:
                        self.alarm.reset_sequence()
                    n_windows, last_window, faulted = 0, self.clock(), False
                    self.state['radar_connected'] = False
                    self._emit({'type': 'state'})
                    report_q.put(msg)
                    self._perf_event('gap', f"{msg[1]} cột")
                elif kind == 'error':
                    report_q.put(msg)
                    break
                elif kind == 'done':
                    break
                else:
                    raise ValueError(f'Unknown inference message: {kind}')
        except KeyboardInterrupt:
            pass
        except Exception as exc:
            report_q.put(('error', f'alert: {exc!r}'))
        finally:
            # Tắt còi ngay, không chờ mạng/PPP dừng.
            if self.perf_events:
                perf_hook.set_sink(None)
            self._pending_fall = None
            self._network_alarm_on = False
            self.state['alarm_on'] = False
            self._act_q.put({'type': 'state', 'state': dict(self.state)})
            actuator, network = self._threads
            for inbox, thread, limit in ((self._net_q, network, NETWORK_STOP_SEC),
                                         (self._act_q, actuator, ACTUATOR_STOP_SEC)):
                inbox.put(None)
                thread.join(timeout=limit)
                if thread.is_alive():
                    report_q.put(('error', f'{thread.name} did not stop within {limit:g}s'))
            # Report failures discovered during backend shutdown before done.
            while not self._control_q.empty():
                command, value = self._control_q.get_nowait()
                if command == 'error':
                    report_q.put(('error', value))
            report_q.put(('done',))
