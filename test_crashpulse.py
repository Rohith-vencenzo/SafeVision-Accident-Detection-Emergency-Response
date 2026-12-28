"""Portable regression checks: python -m unittest test_crashpulse (no weights)."""
import unittest
from pathlib import Path

import numpy as np

from traffic_accident.config import DecisionConfig
from traffic_accident.decision import TemporalDecisionEngine
from traffic_accident.detector import normalize_contrast
from traffic_accident.evaluate import GroundTruthEvent, ManifestVideo, score_results
from traffic_accident.observations import Detection


class CrashPulseTests(unittest.TestCase):
    def test_stretch_preserves_source_and_coordinates(self):
        frame = np.repeat(np.arange(96, dtype=np.uint8)[None, :, None], 54, axis=0)
        frame = np.repeat(frame, 3, axis=2)
        source = frame.copy()
        enhanced = normalize_contrast(frame)
        np.testing.assert_array_equal(frame, source)
        self.assertEqual(enhanced.shape, frame.shape)
        self.assertEqual(enhanced.dtype, frame.dtype)
        self.assertGreater(np.ptp(enhanced), np.ptp(frame))
        self.assertTrue(np.all(np.diff(enhanced.astype(float), axis=1) >= 0))

    def test_flat_or_broad_histogram_is_unchanged(self):
        for frame in (np.full((60, 120, 3), 5, np.uint8),
                      np.tile(np.arange(256, dtype=np.uint8)[None, :, None], (54, 1, 3))):
            self.assertIs(normalize_contrast(frame), frame)

    def test_one_incident_through_separation_and_short_occlusion(self):
        engine = TemporalDecisionEngine({0: "Accident"}, DecisionConfig(spatial_consistency=True))
        left = Detection(0, "Accident", .8, (0, 0, 50, 50))
        right = Detection(0, "Accident", .9, (200, 0, 250, 50))
        for i in range(6):
            engine.observe(i, i / 10, [left])
        engine.observe(6, .6, [left, right])
        engine.observe(7, .7, [right])
        engine.advance(1.8)
        for i in range(6):
            engine.observe(i + 8, 1.9 + i / 10, [right])
        result = engine.finish(2.4, complete=True)
        self.assertEqual(len(result["incidents"]), 1)
        self.assertEqual(result["incidents"][0]["confirmed_at_seconds"], .5)
        self.assertEqual(result["decision_diagnostics"]["confirmed_reassociations"], 1)

    def test_disjoint_short_observations_do_not_confirm(self):
        engine = TemporalDecisionEngine({0: "Accident"}, DecisionConfig(spatial_consistency=True))
        for i in range(10):
            x = 100 * (i % 2)
            engine.observe(i, i / 10, [Detection(0, "Accident", .95, (x, 1, x + 30, 20))])
        self.assertFalse(engine.finish(.9, complete=True)["accident_detected"])

    def test_long_support_tail_cannot_turn_early_alarm_into_timely_alert(self):
        video = ManifestVideo("a", Path("a"), "accident", "test", None, None, (GroundTruthEvent(8, 9),))
        result = {"complete_video_processed": True, "accident_detected": True,
                  "incidents": [{"start_seconds": 0, "end_seconds": 9, "confirmed_at_seconds": 1}]}
        alerts = score_results([(video, result)])["alert_level"]
        self.assertEqual((alerts["true_positive"], alerts["false_positive"], alerts["false_negative"]), (0, 1, 1))
