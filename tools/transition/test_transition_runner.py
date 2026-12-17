"""Run with python3 -m unittest discover -s tools/transition."""
from contextlib import redirect_stdout
import os
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from case import Card, needs_warm_cache
from evidence import (KEY, LISTS, SOURCE, STATE, STOCK_TESTING, SUMMARY, TESTING, WORKER, check_coverage,
                      check_status, expected_testing, failed_check, fingerprint, save, signed_summary,
                      stable_only, stage_stable, stem, stock_bytes, validate_cut, validate_source,
                      worker_version)
from run import VERSIONS, digest, endpoint, image, main, matrix, select


class Transition(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.url = "https://old.example.org/archive"
        self.stable = self.root / SOURCE
        self.stable.parent.mkdir(parents=True)
        self.source = (f"Types: deb\nURIs: {self.url}\nSuites: trixie-stable\nComponents: main\n"
                       "Signed-By: /usr/share/keyrings/handtop-archive.asc\n")
        self.stable.write_bytes(self.source.encode())
        self.channel = self.root / TESTING

    def test_matrix(self):
        self.assertEqual(matrix("stable"), [("stable", "0.5.0")])
        self.assertEqual(matrix("dry-run"), [("cut-testing", "0.6.1"),
                                             ("cut-stable-isolated", "0.6.1")])
        self.assertEqual(matrix("testing"), [
            ("cut-testing", "0.6.2"), ("cut-stable-isolated", "0.6.2"),
            *(("testing", v) for v in VERSIONS),
            ("edited", "0.6.2"), ("held", "0.6.2"), ("rollback", "0.6.2"),
            ("coverage", "0.6.2"), ("fresh", "0.6.3")])

    def test_failed_cuts_still_report_the_rest_of_testing(self):
        def simulate(cmd, check):
            folder, case, version, target = cmd[3:7]
            if case.startswith("cut-"):
                raise OSError("simulated interruption failure")
            save(folder / "row.json", dict(worker=version, installed=target, candidate=target,
                                           hashes={"handtop": "a"}, check="official"))

        with patch("run.image", return_value=(self.stable, "digest")), \
                patch("run.subprocess.run", side_effect=simulate), redirect_stdout(io.StringIO()):
            rc = main(self.root, "testing", self.root, self.url, "https://new.example.org")
        self.assertEqual(rc, 1)
        rows = json.loads((self.root / "results.json").read_text())
        self.assertEqual([(r["case"], r["image"]) for r in rows], matrix("testing"))
        self.assertEqual([r["result"] for r in rows], ["FAIL"] * 2 + ["PASS"] * 10)

    def test_case_selection(self):
        full = matrix("testing")
        self.assertEqual(select(full, ""), full)
        self.assertEqual(select(full, "rollback"), [("rollback", "0.6.2")])
        self.assertEqual(select(full, "rollback, testing@0.5.1"), [("testing", "0.5.1"), ("rollback", "0.6.2")])
        self.assertEqual(select(full, "cut-stable-isolated,cut-testing"), full[:2])
        for bad in ("rollbak", "testing@0.4.1", "cut-stable-isolated", ",", " , ,"):
            with self.assertRaises(ValueError):
                select(full, bad)

    def test_partial_round_is_marked(self):
        def simulate(cmd, check):
            folder, case, version, target = cmd[3:7]
            save(folder / "row.json", dict(worker=version, installed=target, candidate=target,
                                           hashes={"handtop": "a"}, check="official"))

        with patch.dict(os.environ, {"HANDTOP_TRANSITION_CASES": "rollback"}), \
                patch("run.image", return_value=(self.stable, "digest")), \
                patch("run.subprocess.run", side_effect=simulate), redirect_stdout(io.StringIO()) as log:
            rc = main(self.root, "testing", self.root, self.url, "https://new.example.org")
        self.assertEqual(rc, 0)
        rows = json.loads((self.root / "results.json").read_text())
        self.assertEqual([(r["case"], r["image"], r["result"]) for r in rows], [("rollback", "0.6.2", "PASS")])
        self.assertEqual((self.root / "selection.txt").read_text(), "rollback@0.6.2\n")
        self.assertTrue((self.root / "results.md").read_text().startswith("Partial round: rollback@0.6.2"))
        self.assertIn("PARTIAL ROUND", log.getvalue())

    def test_warm_cache_only_for_the_emulated_rollback(self):
        self.assertTrue(needs_warm_cache("rollback", True, True))
        self.assertFalse(needs_warm_cache("rollback", False, True))
        self.assertFalse(needs_warm_cache("rollback", True, False))
        for case in ("cut-testing", "cut-stable-isolated", "testing", "edited", "held", "coverage", "stable"):
            self.assertFalse(needs_warm_cache(case, True, True))

    def test_round_requires_both_resumes(self):
        def simulate(cmd, check):
            folder = cmd[3]
            row = dict(worker="0.6.1", installed="0.6.2", candidate="0.6.2",
                       hashes={"handtop": "a"}, check="legacy", resume="finished")
            if cmd[4] == "cut-testing":
                row["resume_worker"] = "0.6.2"
            save(folder / "row.json", row)

        with patch("run.image", return_value=(self.stable, "digest")), \
                patch("run.subprocess.run", side_effect=simulate), redirect_stdout(io.StringIO()):
            rc = main(self.root, "dry-run", self.root, self.url, "https://new.example.org")
        self.assertEqual(rc, 1)
        table = (self.root / "results.md").read_text()
        self.assertEqual(table.count("PASS"), 1)
        self.assertEqual(table.count("FAIL"), 1)

    def test_image(self):
        path = self.root / "handtop-00000000-v0.6.2-rg35xx-h.img.xz"
        path.write_bytes(b"stock")
        sidecar = Path(str(path) + ".sha256")
        sidecar.write_text(f"{digest(path)}  {path.name}\n")
        self.assertEqual(image(self.root, "0.6.2")[0], path)
        path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            image(self.root, "0.6.2")
        sidecar.write_text(f"{digest(path)}  another.img.xz\n")
        with self.assertRaises(ValueError):
            image(self.root, "0.6.2")

    def test_trust(self):
        self.assertEqual(endpoint(self.url + "/"), self.url)
        with self.assertRaises(ValueError):
            endpoint("http://old.example.org")
        validate_source(self.source, self.url, "stable")
        for bad in (self.source + "Trusted: yes\n", self.source.replace("Signed-By", "# Signed-By"),
                    self.source.replace("stable", "testing")):
            with self.assertRaises(RuntimeError):
                validate_source(bad, self.url, "stable")

    def test_worker_identity(self):
        known = {"1": digest(self.stable)}
        worker_version(self.stable, "1", known)
        with self.assertRaises(RuntimeError):
            worker_version(self.stable, "2", known)
        self.stable.write_bytes(b"different")
        with self.assertRaises(RuntimeError):
            worker_version(self.stable, "1", known)

    def test_signed_summary(self):
        lines = [SUMMARY, "Debian security updates for passwd and wpasupplicant",
                 "Known limit — edited sources and a held keyring"]
        signed_summary(lines)
        signed_summary([" ".join(lines)])
        for bad in (lines[1:], lines[:2], [SUMMARY.rstrip("."), *lines[1:]],
                    [SUMMARY, "security updates for passwd", lines[-1]]):
            with self.assertRaises(RuntimeError):
                signed_summary(bad)

    def test_exact_repair(self):
        legacy = "https://junsulee119.github.io/handtop-apt"
        old = (b"# Written by 'handtop-update channel testing' (Update app); 'channel stable' removes it.\n"
               b"# Packages from testing stay installed until stable has the same or newer versions.\n"
               b"Types: deb\nURIs: https://junsulee119.github.io/handtop-apt\nSuites: trixie-testing\n"
               b"Components: main\nSigned-By: /usr/share/keyrings/handtop-archive.asc\n")
        self.channel.write_bytes(old)
        self.assertEqual(stock_bytes(self.channel, STOCK_TESTING), old)
        desired = expected_testing(old, legacy, self.url)
        (self.root / WORKER).parent.mkdir(parents=True)
        (self.root / WORKER).write_bytes(b"old worker")
        card = Card(self.root, self.root, "testing", "0.6.2", "0.6.3", legacy, self.url)
        self.channel.write_bytes(desired)
        card.expect_testing(desired)
        for bad in (old, desired.rstrip(), desired.replace(b"\n", b"\r\n"), desired + b"# edit\n"):
            self.channel.write_bytes(bad)
            with self.assertRaises(RuntimeError):
                card.expect_testing(desired)
        with self.assertRaises(RuntimeError):
            expected_testing(old + b"# changed\n", legacy, self.url)

    def test_verified_identity(self):
        result = dict(plan="p", gen="g")
        observed = dict(time=20, **result)
        coverage = dict(verified=True, stable="official", testing="official",
                        reason="official", channel="testing")
        answer = dict(ok=True, coverage=coverage)
        checked = dict(**answer, planned=True, time=20, last_verified=observed)
        args = ("official", "official", "official", result, None)
        self.assertEqual(check_coverage(answer, checked, *args), observed)
        for invalid in (dict(checked, ok=False), dict(checked, planned=False),
                        dict(checked, last_verified=dict(observed, gen="old")),
                        dict(checked, last_verified=dict(observed, plan="other")),
                        dict(checked, last_verified=dict(observed, time=19)),
                        dict(checked, coverage=dict(coverage, reason="mixed"))):
            with self.assertRaises(RuntimeError):
                check_coverage(answer, invalid, *args)
        for bad in ({"ok": True}, dict(answer, coverage=dict(coverage, testing="legacy")),
                    dict(answer, coverage=dict(coverage, verified=False))):
            with self.assertRaises(RuntimeError):
                check_coverage(bad, checked, *args)

    def test_partial_and_disabled(self):
        for stable, testing, channel, reason in (
                ("missing", "missing", "stable", "missing"),
                ("missing", "disabled", "stable", "missing"),
                ("official", "disabled", "stable", "official"),
                ("official", "missing", "stable", "official"),
                ("legacy", "official", "testing", "mixed"),
                ("official", "legacy", "testing", "mixed")):
            ok = reason == "official"
            previous = dict(time=10, plan=None, gen=None)
            observation = dict(previous, time=15) if ok else previous
            cov = dict(stable=stable, testing=testing, verified=ok, channel=channel, reason=reason)
            answer = dict(ok=True, coverage=cov)
            checked = dict(ok=ok, planned=True, coverage=cov, time=15, last_verified=observation)
            args = (stable, testing, reason, None, previous)
            self.assertEqual(check_coverage(answer, checked, *args), observation)
            with self.assertRaises(RuntimeError):
                check_coverage(answer, dict(checked, ok=not ok), *args)

    def test_failure_revokes_permission_but_remembers(self):
        previous = dict(plan="p", gen="g", time=20)
        failed = dict(ok=False, last_verified=previous)
        failed_check({"ok": False}, failed, previous)
        for bad in (dict(failed, ok=True), dict(failed, planned=True), dict(failed, last_verified=None)):
            with self.assertRaises(RuntimeError):
                failed_check({"ok": False}, bad, previous)

    def test_status(self):
        result = dict(plan="p", gen="g", ok=True, final=True, rollback_available=True)
        status = dict(last_result=result, check_again=True, channel="testing", last_verified=None,
                      target_version=None, plan=None, kind=None, scheduled=False)
        check_status(status, "testing", True, None, result)
        with self.assertRaises(RuntimeError):
            check_status(dict(status, check_again=False), "testing", True, None, result)
        previous = dict(plan="p", gen="g", time=20)
        status.update(check_again=False, last_verified=20)
        check_status(status, "testing", False, previous, result)
        with self.assertRaises(RuntimeError):
            check_status(dict(status, check_again=True), "testing", False, previous, result)
        plan = dict(id="next", kind="update", packages=[dict(name="handtop", new="2")])
        status.update(target_version="2", kind="update", plan="next", scheduled=True)
        check_status(status, "testing", False, previous, result, plan, True)
        with self.assertRaises(RuntimeError):
            check_status(dict(status, target_version=None), "testing", False, previous, result, plan, True)

    def test_extra_testing(self):
        for suffix in ("list", "sources"):
            path = self.stable.with_name("extra." + suffix)
            path.write_text("Suites: trixie-testing")
            with self.assertRaises(RuntimeError):
                stable_only(self.root)
            path.write_text("")
        self.channel.write_bytes(b"")
        with self.assertRaises(RuntimeError):
            stable_only(self.root)

    def test_staging(self):
        fixture = self.root / "fixture"
        lists = self.root / LISTS
        fixture.mkdir()
        lists.mkdir(parents=True)
        src = stem(self.url, "testing")
        suffix = "main_binary-arm64_Packages.lz4"
        dest = lists / (stem(self.url, "stable") + suffix)
        dest.write_bytes(b"old")
        data = b"Package: handtop\nVersion: 2\nSHA256: example\n"
        (fixture / (src + suffix)).write_bytes(data)
        (fixture / (src + "InRelease")).write_text(
            "Header\nOrigin: Handtop\nSuite: trixie-testing\nSHA256:\n"
            f" {hashlib.sha256(data).hexdigest()} {len(data)} main/binary-arm64/Packages\n")
        with patch("evidence.subprocess.check_output", return_value=data):
            packages = stage_stable(self.root, fixture, self.url)
        self.assertEqual(packages["handtop", "2"], "example")
        self.assertEqual(dest.read_bytes(), data)
        self.assertEqual(self.stable.read_bytes(), self.source.encode())
        with patch("evidence.subprocess.check_output", return_value=b"bad"):
            with self.assertRaises(RuntimeError):
                stage_stable(self.root, fixture, self.url)
        (lists / (src + suffix)).write_bytes(data)
        with self.assertRaises(RuntimeError):
            stable_only(self.root)

    def test_cut(self):
        s = self.root / STATE
        (s / "lists").mkdir(parents=True)
        (s / "lists/frozen").write_bytes(b"first")
        plan = {"id": "p", "packages": [{"name": KEY, "new": "2"}]}
        save(s / "plan.json", plan)
        for name in ("schedule", "in-progress", "plan-changed"):
            save(s / (name + ".json"), {"plan": "p", "gen": "g"})
        marker = "/var/lib/dpkg/updates/0001"
        (self.root / "run").mkdir()
        (self.root / "run/keyring.cut").write_text(marker)
        journal = self.root / marker[1:]
        journal.parent.mkdir(parents=True)
        journal.write_text(f"Package: {KEY}\nStatus: install ok installed\nVersion: 2\n")
        args = (self.root, plan, "g", fingerprint(s / "lists"), self.stable.read_bytes())
        with patch("evidence.os.readlink", return_value="/" + STATE):
            validate_cut(*args, None)
            self.channel.write_bytes(b"stock")
            validate_cut(*args, b"stock")
            for bad in (None, b"unrelated"):
                with self.assertRaises(RuntimeError):
                    validate_cut(*args, bad)
            for path in (self.stable, self.channel, journal, s / "lists/frozen"):
                old = path.read_bytes()
                path.write_bytes(b"changed")
                with self.assertRaises(RuntimeError):
                    validate_cut(*args, b"stock")
                path.write_bytes(old)
            save(s / "schedule.json", {"plan": "p", "gen": "another"})
            with self.assertRaises(RuntimeError):
                validate_cut(*args, b"stock")


if __name__ == "__main__":
    unittest.main()
