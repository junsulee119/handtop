import hashlib
import json
from pathlib import Path
import runpy
import unittest


helper = runpy.run_path(str(Path(__file__).resolve().parents[1] / "ci-expectations.py"))
propose = helper["propose"]


class Expectations(unittest.TestCase):
    def test_record(self):
        checks = helper["load"]()
        record = {"schema": 1, "checks": checks}
        validate = helper["validate"]
        self.assertRaises(ValueError, validate, '{"schema": 1, ' + json.dumps(record)[1:])
        for bad in (True, 0, -1, 4097, "1"):
            checks["update-h700"]["count"] = bad
            self.assertRaises(ValueError, validate, json.dumps(record))
        del checks["update-h700"]
        self.assertRaises(ValueError, validate, json.dumps(record))

    def test_update(self):
        version = "0.6.4+202612191234.gabcdef0"
        lines = "PASS: Handtop at @candidate+t2, newer\n" + "PASS: Handtop at @candidate, original\n" * 2
        log = lines.replace("@candidate", version) + "update-test: 3 passed, 0 failed\n"
        self.assertEqual(propose("update-h700", version, log),
                         {"count": 3, "sha256": hashlib.sha256(lines.encode()).hexdigest()})
        self.assertRaises(ValueError, propose, "update-h700", "0.6.4", log)

    def test_jump(self):
        log = ("PASS: Handtop's packages at 0.6.4 (forward again)\n"
               "handtop-20261217-v0.6.3-rg35xx-h.img.xz to 0.6.4: 1 passed, 0 failed\n")
        self.assertEqual(propose("jump-v0.6.3", "0.6.4", log)["count"], 1)
        self.assertRaises(ValueError, propose, "jump-v0.6.3", "0.6.4", log.replace("0.6.3", "0.6.2"))

    def test_migration(self):
        log = "PASS: Handtop at 0.6.4\nv0.4.1: 1 passed, 0 failed\n"
        self.assertEqual(propose("migration-v0.4.1", "0.6.4", log)["count"], 1)
        for bad in (log[:-1], log + log, "SKIP: x\n" + log, "FAIL: x\n" + log,
                    log.replace("v0.4.1", "v0.4.0"), log.replace("0.6.4", "@candidate")):
            self.assertRaises(ValueError, propose, "migration-v0.4.1", "0.6.4", bad)


if __name__ == "__main__":
    unittest.main()
