"""Quy tắc gán nhãn cửa sổ của src/tools/export_windows.py."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from raspberry_pi.src.tools.export_windows import label_window


class LabelWindowTests(unittest.TestCase):
    def test_fall_window_must_contain_whole_fall_motion(self):
        info = dict(has_fall=True, falls=[dict(motion_sec=[18.0, 19.0])])
        self.assertEqual(label_window(13.0, 19.4, info), 1)     # chứa trọn đoạn ngã
        self.assertEqual(label_window(18.5, 24.9, info), None)  # chỉ chứa một phần -> bỏ qua
        self.assertEqual(label_window(12.0, 18.4, info), None)  # sát trước cú ngã -> bỏ qua
        self.assertEqual(label_window(2.0, 8.4, info), 0)       # xa cú ngã -> không ngã
        self.assertEqual(label_window(20.5, 26.9, info), 0)     # sau cú ngã > 1 s -> không ngã

    def test_ignore_ranges_skip_windows_with_unconfirmed_labels(self):
        info = dict(has_fall=True, falls=[dict(motion_sec=[15.0, 16.2])], ignore_sec=[[138.0, 151.6]])
        self.assertEqual(label_window(10.0, 16.4, info), 1)
        self.assertEqual(label_window(132.0, 138.4, info), None)   # chạm đoạn chưa rõ
        self.assertEqual(label_window(130.0, 136.4, info), 0)

    def test_recording_without_fall_is_all_negative_even_if_model_fired(self):
        self.assertEqual(label_window(27.5, 33.9, dict(has_fall=False, false_alarms=[dict(alarm_sec=33.9)])), 0)


if __name__ == '__main__':
    unittest.main()
