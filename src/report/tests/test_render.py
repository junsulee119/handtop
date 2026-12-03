import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from handtop_report import render as rendering
from handtop_report.format import validate

_VECTORS = Path(__file__).with_name("vectors")
_PROFILES = SimpleNamespace(models=lambda: ["rg35xx-h", "rg35xx-sp", "rg40xx-v", "rgcubexx"])


class RenderTests(unittest.TestCase):
    def test_shared_vectors(self):
        files = sorted(_VECTORS.glob("*.json"))
        self.assertGreaterEqual(len(files), 8)
        with patch.object(rendering, "_profile_tools", return_value=_PROFILES):
            for file in files:
                with self.subTest(vector=file.stem):
                    report = json.loads(file.read_text(encoding="utf-8"))
                    self.assertEqual(validate(report), [])
                    if file.stem == "character-limits":
                        payload = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
                        self.assertEqual(len(payload.encode("utf-8")), 32768)
                    title, body, labels = rendering.render(report)
                    self.assertEqual(title, file.with_suffix(".title.txt").read_text(encoding="utf-8").removesuffix("\n"))
                    self.assertEqual(body, file.with_suffix(".body.md").read_text(encoding="utf-8").removesuffix("\n"))
                    self.assertEqual(labels, file.with_suffix(".labels.txt").read_text(encoding="utf-8").splitlines())

    def test_preview_before_report_id_is_assigned(self):
        report = json.loads((_VECTORS / "problem.json").read_text(encoding="utf-8"))
        del report["report_id"], report["created"]
        with patch.object(rendering, "_profile_tools", return_value=None):
            _, body, labels = rendering.render(report)
        self.assertTrue(body.endswith("report (assigned on submission)</sub>"))
        self.assertEqual(labels, ["bug", "area:wifi", "needs-triage"])
