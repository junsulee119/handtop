"""The GitHub issue forms match what the Reporter's by-hand link fills in (fallback.py)."""
import re
import tomllib
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_FORMS = {"problem.yml": "happened", "suggestion.yml": "suggestion"}


class IssueFormTests(unittest.TestCase):
    def test_forms_have_the_prefilled_fields_and_every_model(self):
        models = [tomllib.loads(path.read_text(encoding="utf-8"))
                  for path in sorted((_ROOT / "ports/profiles/models").glob("*.toml"))]
        self.assertTrue(models)
        for form, text_field in _FORMS.items():
            text = (_ROOT / ".github/ISSUE_TEMPLATE" / form).read_text(encoding="utf-8")
            ids = set(re.findall(r"^    id: (\S+)$", text, re.MULTILINE))
            with self.subTest(form=form):
                self.assertLessEqual({"area", "model", "ram", "panel", "handtop", "image", text_field, "report"}, ids)
                for model in models:
                    option = f'{model["name"].removeprefix("Anbernic ")} ({model["id"]})'
                    self.assertIn(f"        - {option}\n", text)
                for option in ("Other or unknown", "DDR3", "DDR4", "Unknown", "Wi-Fi", "Apps"):
                    self.assertIn(f"        - {option}\n", text)

    def test_test_report_form_lists_every_model(self):
        text = (_ROOT / ".github/ISSUE_TEMPLATE/test-report.yml").read_text(encoding="utf-8")
        for path in sorted((_ROOT / "ports/profiles/models").glob("*.toml")):
            model = tomllib.loads(path.read_text(encoding="utf-8"))
            option = f'{model["name"].removeprefix("Anbernic ")} ({model["id"]})'
            self.assertIn(f"        - {option}\n", text)
        for page in ("ports/testing/checklist.md", "docs/testing.md"):
            self.assertTrue((_ROOT / page).exists(), page)


if __name__ == "__main__":
    unittest.main()
