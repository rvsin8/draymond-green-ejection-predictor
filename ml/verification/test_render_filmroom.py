"""Check that the visible figure values still come from the frozen report."""

import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from render_filmroom import TARGETS, loss_margin, rare_events, reports


class FilmRoomTests(unittest.TestCase):
    def test_visible_frozen_denominators_and_model_margins(self):
        data = reports()
        with tempfile.TemporaryDirectory() as folder:

            def labels(figure, name):
                path = Path(folder) / name
                figure.savefig(path, format="svg", metadata={"Date": None})
                return [
                    n.text
                    for n in ET.parse(path).getroot().iter("{http://www.w3.org/2000/svg}text")
                ]

            alerts = labels(rare_events(data), "alerts.svg")
            row = data["ejection"]["thresholds"][1]
            self.assertIn(f"{row['flagged']:,} alerted player-games", alerts)
            self.assertIn(f"{row['true_positives']} ejections", alerts)
            self.assertIn(f"{row['flagged'] - row['true_positives']} non-ejections", alerts)
            self.assertIn("RETROSPECTIVE ONLY  ·  NO LIVE FORECASTS  ·  NO BETTING SIGNAL", alerts)
            margins = labels(loss_margin(data), "margin.svg")
            for target, title in TARGETS:
                report = data[target]
                models = report["test"]["models"]
                gain = (
                    1
                    - models[report["served_model"]]["log_loss"]
                    / models[report["reference_model"]]["log_loss"]
                )
                self.assertIn(title, margins)
                self.assertIn(f"{gain * 100:.1f}%", margins)


if __name__ == "__main__":
    unittest.main()
