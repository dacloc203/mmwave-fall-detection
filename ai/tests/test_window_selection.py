"""Regression checks for fall sampling, manual review, and non-fall selection.

Run from the repository root: python -m unittest discover -s ai/tests -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from window_selection import limit_fall_windows, process_trial, select_event_windows


class FallWindowLimitTests(unittest.TestCase):
    def setUp(self):
        self.starts = [0, 10, 20, 30, 40, 50]
        self.info = {"onset": 48, "offset": 56, "peak": 52}

    def test_full_event_candidates_nearest_peak_center(self):
        self.assertEqual(limit_fall_windows(range(5), self.starts, self.info), [1, 2, 3])
        self.assertEqual(limit_fall_windows(range(5), self.starts, self.info, 2), [2, 3])

    def test_event_coverage_takes_priority_over_peak_center(self):
        # Window 3 has the peak at its center, but misses the event's first frame.
        info = {"onset": 29, "offset": 63, "peak": 61}
        self.assertEqual(limit_fall_windows([0, 1, 2, 3], self.starts, info, 2), [1, 2])

    def test_limit_does_not_fill_or_duplicate_candidates(self):
        self.assertEqual(limit_fall_windows([4, 4], self.starts, self.info), [4])
        self.assertEqual(limit_fall_windows([], self.starts, self.info), [])

    def test_zero_preserves_uncapped_selection(self):
        self.assertEqual(limit_fall_windows(range(6), self.starts, self.info, 0), list(range(6)))

    def test_missing_event_uses_chronological_manual_candidates(self):
        info = {"onset": None, "offset": None, "peak": 0}
        self.assertEqual(limit_fall_windows([5, 3, 4, 1], self.starts, info), [1, 3, 4])

    def test_invalid_limit_is_rejected(self):
        with self.assertRaises(ValueError):
            limit_fall_windows([], self.starts, self.info, 4)

    def test_partial_event_fallback_remains_identifiable(self):
        curve = np.zeros(121)
        curve[20:111] = 1
        curve[70] = 2
        candidates, reasons, info = select_event_windows(curve, 0.03, self.starts, 45)
        selected = limit_fall_windows(candidates, self.starts, info, 2)
        self.assertEqual(len(selected), 2)
        self.assertTrue(all(reasons[k] == "max_overlap_event" for k in selected))


class ProcessTrialTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.doppler = np.ones((121, 64))
        self.doppler[50:55, 0] = 10000
        np.save(self.root / "trial.npy", self.doppler)
        self.trial = {"person_id": "1", "trial_id": "fall_trial", "label": "fall",
                      "fulltrial_npy": "trial.npy", "action_cue_sec": "4.5"}
        self.rows = [{"window_id": k, "start_frame": k * 10} for k in range(6)]

    def run_trial(self, overrides=None, limit=3):
        return process_trial(self.trial, self.rows, self.root, overrides or {}, None,
                             max_fall_windows=limit)

    def test_auto_cap_updates_metadata_without_changing_source(self):
        original = (self.root / "trial.npy").read_bytes()
        info, selected = self.run_trial()
        self.assertEqual(selected, [1, 2, 3])
        self.assertEqual(sum(r["selected"] for r in self.rows), 3)
        self.assertEqual(self.rows[0]["reason"], "fall_window_limit")
        self.assertEqual(info["auto_reasons"][0], "contains_event")
        self.assertEqual((self.root / "trial.npy").read_bytes(), original)

    def test_manual_candidates_are_capped_after_override(self):
        _, selected = self.run_trial({("1", "fall_trial"): [0, 1, 2, 3, 4]}, limit=2)
        self.assertEqual(selected, [2, 3])
        self.assertEqual(self.rows[0]["reason"], "manual_window_limit")
        self.assertEqual(self.rows[2]["reason"], "manual_keep")

    def test_manual_empty_selection_stays_empty(self):
        _, selected = self.run_trial({("1", "fall_trial"): []})
        self.assertEqual(selected, [])
        self.assertTrue(all(r["reason"] == "manual_drop" for r in self.rows))

    def test_override_is_scoped_to_person(self):
        _, selected = self.run_trial({("2", "fall_trial"): []})
        self.assertEqual(len(selected), 3)

    def test_nonfall_keeps_every_window_without_loading_spectrogram(self):
        self.trial.update(label="non-fall", fulltrial_npy="does_not_exist.npy")
        _, selected = self.run_trial(limit=2)
        self.assertEqual(selected, list(range(6)))
        self.assertTrue(all(r["reason"] == "all_nonfall" for r in self.rows))

    def test_flat_pbc_does_not_fabricate_positive_windows(self):
        np.save(self.root / "trial.npy", np.ones((121, 64)))
        _, selected = self.run_trial()
        self.assertEqual(selected, [])
        self.assertTrue(all(r["reason"] == "no_event" for r in self.rows))

    def test_invalid_manual_window_is_still_rejected(self):
        with self.assertRaisesRegex(ValueError, "window_id"):
            self.run_trial({("1", "fall_trial"): [99]})


if __name__ == "__main__":
    unittest.main()
