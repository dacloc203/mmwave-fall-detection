"""Acceptance reporting never labels missing physical hardware as passed."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from raspberry_pi.src.tools import hardware_check


class AcceptanceReportTests(unittest.TestCase):
    def test_pc_report_keeps_physical_acceptance_incomplete(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(hardware_check, 'pi_model', return_value=None), \
             contextlib.redirect_stdout(io.StringIO()):
            report = Path(temp) / 'report.json'
            code = hardware_check.main(['--gpio', '--radar', '--modem', '--report', str(report)])
            data = json.loads(report.read_text())
        self.assertEqual(code, 2)
        self.assertEqual(data['acceptance'], 'INCOMPLETE')
        self.assertFalse(data['physical_pi'])
        for name in ('gpio', 'radar', 'modem'):
            self.assertEqual(data['checks'][name]['status'], 'NOT_RUN')
        self.assertEqual(data['checks']['model_policy']['status'], 'PASS')

    def test_sms_probe_requires_explicit_real_recipient(self):
        with patch.dict('os.environ', {'SIM_PHONE': ''}), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                hardware_check.main(['--sms'])
        self.assertEqual(caught.exception.code, 2)

    def test_default_preflight_never_opens_gpio_modem_or_network(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()), \
             patch.object(hardware_check, 'gpio_probe') as gpio, \
             patch.object(hardware_check, 'modem_probe') as sim, \
             patch.object(hardware_check, 'mqtt_probe') as mqtt:
            hardware_check.main(['--report', str(Path(temp) / 'report.json')])
        gpio.assert_not_called()
        sim.assert_not_called()
        mqtt.assert_not_called()
