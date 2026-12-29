"""Hand-derived tests for the independent serving metric bounds."""

import math
import unittest

import numpy as np
from verify_served_snapshot import rank_bounds, scoring_bounds


class BoundTest(unittest.TestCase):
    def test_complete_tie(self):
        result = rank_bounds(np.array([1, 0, 1, 0]), np.full(4, 0.5))
        ap, lo, hi = result["pr_auc"]
        self.assertAlmostEqual(ap, 0.5)
        self.assertAlmostEqual(lo, (1 / 3 + 2 / 4) / 2)
        self.assertAlmostEqual(hi, 1)
        self.assertEqual(result["roc_auc"], (0.5, 0.0, 1.0))

    def test_original_positive_ties_can_exceed_strict_order_ap(self):
        ap, lo, hi = rank_bounds(np.array([0, 1, 1]), np.array([0.9, 0.5, 0.5]))["pr_auc"]
        self.assertAlmostEqual(ap, 2 / 3)
        self.assertAlmostEqual(lo, (1 / 2 + 2 / 3) / 2)
        self.assertAlmostEqual(hi, 2 / 3)

    def test_perfect_rank(self):
        result = rank_bounds(np.array([0, 1, 0, 1]), np.array([0.1, 0.8, 0.2, 0.9]))
        self.assertEqual(result["pr_auc"], (1.0, 1.0, 1.0))
        self.assertEqual(result["roc_auc"], (1.0, 1.0, 1.0))

    def test_decimal_and_float32_rounding_bound(self):
        labels = [0, 1, 1, 0]
        original = [0.0199998, 0.99118, 0.025996, 0.10001]
        rounded = np.array([0.02, 0.9912, 0.026, 0.1000], dtype=np.float32)
        bounds = scoring_bounds(labels, rounded, 4)
        loss = -sum(y * math.log(p) + (1 - y) * math.log1p(-p)
                    for y, p in zip(labels, original, strict=True)) / 4  # fmt: skip
        brier = sum((p - y) ** 2 for y, p in zip(labels, original, strict=True)) / 4
        self.assertLessEqual(bounds["log_loss"][1], loss)
        self.assertLessEqual(loss, bounds["log_loss"][2])
        self.assertLessEqual(bounds["brier"][1], brier)
        self.assertLessEqual(brier, bounds["brier"][2])


if __name__ == "__main__":
    unittest.main()
