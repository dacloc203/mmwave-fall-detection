"""Pi acceptance probes. A PC preflight never reports physical hardware as passed."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import sys
import threading
import time
import uuid

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = 'src.tools'

PI_ROOT = Path(__file__).resolve().parents[2]


def pi_model():
    path = Path('/proc/device-tree/model')
    return path.read_text().strip('\0\n') if path.is_file() else None


def mqtt_probe(host, port, timeout=15., transport='tcp'):
    """Self-topic round trip and PUBACK; never publishes a fall or device status."""
    import paho.mqtt.client as mqtt
    options = ({'callback_api_version': mqtt.CallbackAPIVersion.VERSION2}
               if hasattr(mqtt, 'CallbackAPIVersion') else {})
    client = mqtt.Client(client_id='diag-' + uuid.uuid4().hex[:12], protocol=mqtt.MQTTv311,
                         transport=transport, **options)
    subscribed, received = threading.Event(), threading.Event()
    topic, payload = 'diagnostics/' + uuid.uuid4().hex, uuid.uuid4().hex
    def connected(c, userdata, flags, rc, properties=None):
        if rc.is_failure if hasattr(rc, 'is_failure') else rc != 0:
            return
        c.subscribe(topic, qos=1)
    def subscribe(c, userdata, mid, reasons, properties=None):
        if reasons and all(not (v.is_failure if hasattr(v, 'is_failure') else v >= 128) for v in reasons):
            subscribed.set()
    def message(c, userdata, m):
        if m.topic == topic and m.payload.decode() == payload:
            received.set()
    client.on_connect, client.on_subscribe, client.on_message = connected, subscribe, message
    try:
        client.connect_async(host, port, keepalive=15)
        client.loop_start()
        deadline = time.monotonic() + timeout
        if not subscribed.wait(timeout): raise TimeoutError('MQTT subscription did not complete')
        info = client.publish(topic, payload, qos=1, retain=False)
        info.wait_for_publish(timeout=max(.1, deadline - time.monotonic()))
        if not info.is_published(): raise TimeoutError('No broker PUBACK')
        if not received.wait(max(.1, deadline - time.monotonic())): raise TimeoutError('No subscriber round trip')
        return dict(puback=True, round_trip=True, transport=transport,
                    scope='diagnostic topic only, not app/FCM delivery')
    finally:
        client.disconnect()
        client.loop_stop()


def gpio_probe(seconds, active_low):
    from ..alert.gpio import GpioActuators
    commands = []
    from .. import config
    leds = config.LED_RED_PIN is not None and config.LED_GREEN_PIN is not None
    gpio = GpioActuators(leds=leds, active_low=active_low)
    try:
        gpio.start(lambda command, **values: commands.append(command))
        state = dict(system_on=True, alarm_on=True, radar_connected=True)
        gpio.handle(dict(type='fall', state=state))
        print('GPIO: coi/LED dang bat; nhan-roi-nha BCM16 de tat. Se tu tat khi het han.', file=sys.stderr)
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and 'silence' not in commands:
            gpio.tick(time.monotonic())
            time.sleep(.02)
        if 'silence' not in commands:
            raise TimeoutError('No debounced BCM16 press/release observed during GPIO test')
        return dict(output_write=True, button_release='silence' in commands,
                    observation='Human must confirm actual LED/buzzer operation')
    finally:
        gpio.close()


def radar_probe(port, seconds):
    from ..sensor.xm125 import Xm125Source
    from ..sensor.dsp import N_FFT
    source, count = Xm125Source(port), 0
    try:
        for frame in source:
            if frame.ndim != 2 or frame.shape[0] != N_FFT:
                raise ValueError(f'Unexpected radar frame shape: {frame.shape}')
            count += 1
            if count >= max(2, round(seconds * 10)): break
        if not count: raise RuntimeError('Radar produced no frames')
        return dict(frames=count, missed=source.missed, scope='acquisition only, not fall accuracy')
    finally:
        source.close()


def modem_probe(port, baud, phone='', sms=False, call=False):
    import serial
    from ..alert.sim.modem import ATModem
    with serial.Serial(port, baud, timeout=.2, write_timeout=2, exclusive=True) as uart:
        modem = ATModem(uart, threading.Event())
        modem.command('AT', timeout=2)
        modem.command('ATE0', timeout=2)
        identity = modem.identify()
        if 'A7680' not in identity['model'].upper():
            raise ValueError('Expected A7680-family modem; check model/UART before sending test alerts')
        modem.prepare(time.monotonic() + 75)
        report = dict(identity, registered=True)
        if sms:
            modem.send_sms(phone, 'RADAR FALL DETECTION: TEST SMS. Please confirm receipt with the operator.')
            report['sms'] = 'MODEM_ACCEPTED; recipient receipt requires human confirmation'
        if call:
            modem.call(phone)
            report['call'] = 'DIAL_COMMAND_ACCEPTED; recipient ringing/answer requires human confirmation'
        return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gpio', action='store_true', help='exercise real relay/LEDs and cancel button')
    parser.add_argument('--radar', action='store_true', help='read real XM125 frames')
    parser.add_argument('--mqtt', action='store_true', help='test broker on a unique diagnostic topic')
    parser.add_argument('--modem', action='store_true', help='identify/register A7680C; no call/SMS by default')
    parser.add_argument('--sms', action='store_true', help='send one real test SMS to SIM_PHONE')
    parser.add_argument('--call', action='store_true', help='make one real test call to SIM_PHONE')
    parser.add_argument('--seconds', type=float, default=5.)
    parser.add_argument('--active-low', action='store_true')
    parser.add_argument('--radar-port', default='/dev/ttyUSB0')
    parser.add_argument('--sim-port', default='/dev/serial0')
    parser.add_argument('--sim-baud', type=int, default=os.environ.get('SIM_BAUD', '115200'))
    parser.add_argument('--broker', default=os.environ.get('MQTT_HOST', '127.0.0.1'))
    parser.add_argument('--mqtt-port', type=int, default=1883)
    parser.add_argument('--websocket-port', type=int, default=9001)
    parser.add_argument('--report', type=Path, default=PI_ROOT / 'outputs/hardware_check.json')
    args = parser.parse_args(argv)
    if not 1 <= args.seconds <= 60 or args.sim_baud <= 0 or not all(1 <= p <= 65535 for p in (args.mqtt_port, args.websocket_port)):
        parser.error('seconds must be 1..60; baud positive; MQTT port 1..65535')
    phone = os.environ.get('SIM_PHONE', '')
    if (args.sms or args.call) and not re.fullmatch(r'\+[1-9][0-9]{7,14}', phone):
        parser.error('Set SIM_PHONE to the international-format test recipient')
    if args.radar and (args.modem or args.sms or args.call) and Path(args.radar_port).resolve() == Path(args.sim_port).resolve():
        parser.error('Radar and modem cannot share one UART')
    model = pi_model()
    physical_pi = platform.system() == 'Linux' and model is not None and 'Raspberry Pi' in model
    checks = {}
    def run(name, selected, function, physical=False):
        if not selected:
            checks[name] = dict(status='NOT_RUN', reason='not selected')
        elif physical and not physical_pi:
            checks[name] = dict(status='NOT_RUN', reason='No physical Raspberry Pi detected')
        else:
            try:
                details = function()
                status = 'MANUAL_CONFIRMATION_REQUIRED' if name == 'gpio' else 'PASS'
                checks[name] = dict(status=status, details=details)
            except Exception as exc: checks[name] = dict(status='FAIL', error=f'{type(exc).__name__}: {exc}')
    dependencies = {}
    for name in ('numpy', 'cv2', 'torch', 'acconeer.exptool', 'gpiozero', 'paho.mqtt.client', 'serial'):
        try: dependencies[name] = importlib.util.find_spec(name) is not None
        except ModuleNotFoundError: dependencies[name] = False
    def model_policy():
        from ..model.runtime_policy import resolve_runtime_settings
        return resolve_runtime_settings(PI_ROOT / 'models/mobilenet_v2_radar_final.pt', .5, 2,
            stride_frames=5, window_frames=64, frame_rate_hz=10.)
    run('model_policy', True, model_policy)
    run('gpio', args.gpio, lambda: gpio_probe(args.seconds, args.active_low), physical=True)
    run('radar', args.radar, lambda: radar_probe(args.radar_port, args.seconds), physical=True)
    run('mqtt_tcp', args.mqtt, lambda: mqtt_probe(args.broker, args.mqtt_port))
    run('mqtt_websocket', args.mqtt, lambda: mqtt_probe(args.broker, args.websocket_port, transport='websockets'))
    run('modem', args.modem or args.sms or args.call,
        lambda: modem_probe(args.sim_port, args.sim_baud, phone, args.sms, args.call), physical=True)
    report = dict(created_at=datetime.now(timezone.utc).isoformat(), host=platform.system(),
                  board=model, physical_pi=physical_pi, dependencies=dependencies, checks=checks,
                  acceptance='INCOMPLETE',
                  outstanding=['Confirm real buzzer/LED and cancel-button behavior',
                               'Confirm SMS receipt and incoming call on the target phone',
                               'Test Internet/broker outage, reconnect and app/FCM end to end',
                               'Run a labelled continuous session and review CPU/RAM/temperature'])
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))
    return 1 if any(v['status'] == 'FAIL' for v in checks.values()) else 2


if __name__ == '__main__': raise SystemExit(main())
