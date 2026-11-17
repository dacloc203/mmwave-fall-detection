"""A7680C AT parser and worker tests using a fragmented UART emulator, no SMS/calls."""
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from raspberry_pi.src.alert.sim import ATModem, ModemError, SimAlertWorker


class Uart:
    def __init__(self):
        self.buffer = bytearray()
        self.writes = []
        self.sms_reply = b'\r\n+CMGS: 17\r\nOK\r\n'
        self.dial_reply = b'\r\nOK\r\n'
        self.overrides = {}
    @property
    def in_waiting(self): return len(self.buffer)
    def reset_input_buffer(self): self.buffer.clear()
    def write(self, data):
        self.writes.append(data)
        replies = {
            b'AT+CGMM\r': b'\r\nA7680C\r\nOK\r\n',
            b'AT+CGMR\r': b'\r\nTEST-FIRMWARE\r\nOK\r\n',
            b'AT+CPIN?\r': b'\r\n+CPIN: READY\r\nOK\r\n',
            b'AT+CREG?\r': b'\r\n+CREG: 0,0\r\nOK\r\n',
            b'AT+CEREG?\r': b'\r\n+CEREG: 0,1\r\nOK\r\n',
        }
        if data.endswith(b'\x1a'):
            self.buffer.extend(self.sms_reply)
        elif data.startswith(b'AT+CMGS='):
            self.buffer.extend(b'\r\n> ')
        elif data.startswith(b'ATD'):
            self.buffer.extend(self.dial_reply)
        else:
            self.buffer.extend(self.overrides.get(data, replies.get(data, b'\r\nOK\r\n')))
        return len(data)
    def read(self, size):
        size = min(size, 3, len(self.buffer))
        if not size: time.sleep(.001)
        data = bytes(self.buffer[:size])
        del self.buffer[:size]
        return data


class ModemTests(unittest.TestCase):
    def setUp(self):
        self.port, self.stop = Uart(), threading.Event()
        self.modem = ATModem(self.port, self.stop)

    def test_identification_is_model_and_firmware_without_imei(self):
        self.assertEqual(self.modem.identify(), dict(model='A7680C', firmware='TEST-FIRMWARE'))

    def test_lte_registration_can_succeed_when_creg_is_not_registered(self):
        self.modem.prepare(time.monotonic() + 1)
        self.assertIn(b'AT+CEREG?\r', self.port.writes)

    def test_sms_waits_for_prompt_and_requires_cmgs(self):
        self.modem.send_sms('+84123456789', 'TEST')
        self.assertEqual(self.port.writes[-1], b'TEST\x1a')
        self.port.sms_reply = b'\r\nOK\r\n'
        with self.assertRaises(ModemError): self.modem.send_sms('+84123456789', 'TEST')

    def test_unicode_sms_is_rejected_before_entering_prompt(self):
        with self.assertRaises(UnicodeEncodeError): self.modem.send_sms('+84123456789', '\u1ea1')
        self.assertFalse(self.port.writes)

    def test_invalid_recipient_cannot_inject_at_commands(self):
        with self.assertRaises(ValueError): self.modem.send_sms('123"\rAT', 'TEST')
        with self.assertRaises(ValueError): self.modem.call('123;AT')
        self.assertFalse(self.port.writes)

    def test_voice_call_uses_chup_even_after_dial_error(self):
        self.port.dial_reply = b'\r\nERROR\r\n'
        with self.assertRaises(ModemError): self.modem.call('+84123456789')
        self.assertEqual(self.port.writes[-2:], [b'AT+CHUP\r', b'AT+CLCC\r'])

    def test_voice_call_is_bounded_and_hangs_up(self):
        with patch('raspberry_pi.src.alert.sim.SIM_CALL_SECONDS', .01):
            self.modem.call('+84123456789')
        self.assertEqual(self.port.writes[-2:], [b'AT+CHUP\r', b'AT+CLCC\r'])

    def test_response_honors_cancellation(self):
        self.stop.set()
        with self.assertRaises(ModemError): self.modem.response(.1)

    def test_active_call_after_chup_is_reported_as_failure(self):
        self.port.overrides[b'AT+CLCC\r'] = b'\r\n+CLCC: 1,0,0,0,0\r\nOK\r\n'
        with patch('raspberry_pi.src.alert.sim.SIM_CALL_SECONDS', .001):
            with self.assertRaisesRegex(ModemError, 'Cannot confirm call hangup'):
                self.modem.call('+84123456789')

    def test_response_timeout_is_explicit(self):
        with self.assertRaisesRegex(ModemError, 'Timeout'): self.modem.response(.005)

    def test_worker_queue_coalesces_and_reports_json_safe_status(self):
        worker = SimAlertWorker('+84123456789')
        self.assertTrue(worker.submit(event_id='a', reason='mqtt_puback_timeout', occurred_at='test-time'))
        self.assertFalse(worker.submit(event_id='b'))
        state = worker.snapshot()
        self.assertTrue(state['pending'])
        self.assertEqual(state['event_id'], 'a')
        self.assertEqual(state['reason'], 'mqtt_puback_timeout')
        self.assertEqual(worker.jobs.get_nowait(), (worker.last_accepted, 'test-time', 'a', 'mqtt_puback_timeout'))


if __name__ == '__main__': unittest.main()
