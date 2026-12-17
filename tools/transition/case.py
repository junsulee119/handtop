"""One disposable stock card. Called inside card.sh's private namespaces."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from evidence import (KEY, LISTS, SOURCE, STATE, STOCK_STABLE, STOCK_TESTING, TESTING, WORKER,
                      archive, check_coverage, check_status, expected_testing, failed_check,
                      fingerprint, index_files, member, plan_version, read, require, save,
                      signed_indexes, signed_summary, stable_only, stage_stable, stem, stock_bytes,
                      validate_cut, validate_source, worker_version)
from maintenance import ENV, apply
from run import digest


def emulated():
    return os.uname().machine not in ("aarch64", "arm64")


def needs_warm_cache(case, forward, machine_emulated):
    """Test accommodation, under emulation only. After handtop=previous the old worker's first apt
    call (apt-mark showhold) rebuilds apt's binary cache from the card's full package lists. Under
    QEMU that takes about as long as the 0.6.2 worker's 60 s limit; on the handheld, seconds."""
    return case == "rollback" and forward and machine_emulated


def list_digest(path):
    h = hashlib.sha256()
    for p in sorted(path.iterdir()):
        if p.is_file() and p.name != "lock":
            h.update(p.name.encode() + b"\0")
            h.update(p.read_bytes())
    return h.hexdigest()


class Card:
    def __init__(self, root, folder, case, old, target, legacy, official):
        self.r, self.out = root, folder
        self.case, self.old, self.target, self.legacy = case, old, target, legacy
        self.dry = target == "0.6.2"
        self.new = legacy if self.dry else official
        self.isolated = case == "cut-stable-isolated"
        self.testing = case != "stable" and not self.isolated
        self.state, self.stable, self.channel = root / STATE, root / SOURCE, root / TESTING
        self.fixture = folder.parent / "testing-snapshot"
        self.workers = {old: digest(root / WORKER)}
        self.row = {}
        self.seq = 0
        self.result = self.last_verified = None
        self.pending = False

    def record(self, **items):
        self.row.update(items)
        save(self.out / "row.json", self.row)

    def cmd(self, *args, offline=False, allow_error=False):
        prefix = ["unshare", "--net"] if offline else []
        start = time.monotonic()
        with subprocess.Popen([*prefix, "chroot", self.r, *ENV, *args],
                              stdout=subprocess.PIPE, text=True) as proc:
            try:
                while True:
                    try:
                        output, _ = proc.communicate(timeout=30)
                        break
                    except subprocess.TimeoutExpired:
                        elapsed = round(time.monotonic() - start)
                        count = len(list((self.state / "cache").glob("*.deb")))
                        print(*args[:2], f"{elapsed}s, {count} cached archives", flush=True)
                        require(elapsed < 7500, f"{args[0]} timed out")
            finally:
                if proc.poll() is None:
                    proc.kill()
        if not allow_error:
            require(proc.returncode == 0, f"{args[0]} failed ({proc.returncode}): {output[-1200:]}")
        return output

    def hu(self, *args, negative=False, offline=False):
        self.seq += 1
        label = "%02d-%s" % (self.seq, "-".join(args))
        print(label, flush=True)
        data = self.cmd("/" + WORKER, *args, allow_error=negative, offline=offline)
        (self.out / (label + ".json")).write_text(data)
        ans = json.loads(data)
        if args[0] == "check":
            save(self.out / (label + "-record.json"), read(self.state / "checked.json"))
        if not negative and args[0] != "status":
            require(ans.get("ok") is True, f"{label}: {data[-1000:]}")
        return ans

    def status(self, channel, plan=None, scheduled=False):
        status = self.hu("status")
        check_status(status, channel, self.pending and not plan, self.last_verified,
                     self.result, plan, scheduled)
        return status

    def completed_check(self, stable, testing, reason):
        answer = self.hu("check")
        checked = read(self.state / "checked.json")
        self.last_verified = check_coverage(answer, checked, stable, testing, reason,
                                            self.result, self.last_verified)
        if reason == "official":
            self.pending = False
        self.status(answer["coverage"]["channel"])
        require((read(self.state / "last-result.json") if self.result else None) == self.result,
                "check changed the install result")
        print("Coverage", answer["coverage"], "check again", self.pending, flush=True)
        return answer

    def packages(self):
        text = self.cmd("dpkg-query", "-W", "-f", r"${Package}\t${Version}\t${Status}\n", "handtop*")
        return {p: (version, status) for p, version, status in
                (line.split("\t") for line in text.splitlines())}

    def identify(self, label):
        version = self.packages()["handtop-core"][0]
        identity = worker_version(self.r / WORKER, version, self.workers)
        save(self.out / (label + "-worker.json"), identity)
        print(label, "worker", version, identity["sha256"], flush=True)
        return version

    def sources(self, label):
        files = [self.r / "etc/apt/sources.list"]
        files += sorted(self.stable.parent.glob("*.sources")) + sorted(self.stable.parent.glob("*.list"))
        save(self.out / (label + "-sources.json"),
             {p.name: p.read_text() for p in files if p.is_file()})
        if not self.testing:
            stable_only(self.r)

    def indexes(self, label, stable_url, testing_url):
        self.sources(label)
        lists = self.r / LISTS
        targets = self.cmd("apt-get", "indextargets", "--format", "$(URI)", "Identifier: Packages")
        (self.out / (label + "-targets.txt")).write_text(targets)
        all_packages = {}
        for suite, url in (("stable", stable_url), ("testing", testing_url)):
            active = [t for t in targets.splitlines() if f"/dists/trixie-{suite}/" in t]
            if url is None:
                require(not active, f"unexpected {suite} index: {active}")
                continue
            require(active and all(t.startswith(url + "/dists/") for t in active),
                    f"{suite} is not active exclusively at {url}: {active}")
            data = signed_indexes(lists, url, suite)
            present = ("handtop", self.target) in data
            expect = self.dry or self.case == "stable" or suite == "testing"
            require(present == expect, f"unexpected {self.target} availability on {url} {suite}")
            require(("handtop", "0.6.2") in data, f"missing baseline on {url} {suite}")
            for key, value in data.items():
                require(all_packages.setdefault(key, value) == value, f"conflicting hashes: {key}")
            if suite == "testing" and label == "before" and self.case == "cut-testing":
                self.fixture.mkdir()
                for p in [lists / (stem(url, suite) + "InRelease"), *index_files(lists, url, suite)]:
                    shutil.copyfile(p, self.fixture / p.name)
        save(self.out / (label + "-lists.json"), fingerprint(lists))
        return all_packages

    def check(self, forward):
        label = "forward" if forward else "before"
        if self.testing:
            self.hu("channel", "testing")
            self.stock = stock_bytes(self.channel, STOCK_TESTING)
            self.repaired = expected_testing(self.stock, self.legacy, self.new)
        else:
            stable_only(self.r)
        if needs_warm_cache(self.case, forward, emulated()):
            self.warm_cache()
        data = self.hu("check")
        indexes = self.indexes(label, self.new if forward else self.legacy,
                               self.legacy if self.testing else None)
        if self.isolated:
            indexes = stage_stable(self.r, self.fixture, self.legacy)
            print("Isolated Stable cache staged from authenticated Testing Packages")
        else:
            offered = [i["new"] for i in data["updates"] if i["name"] == "handtop"]
            require(offered == [self.target] and data["new_image_needed"] == [], "wrong worker offer")
            notes = data["release_notes"]
            require(notes["release"] == self.target and notes["lines"], "missing signed summary")
            if not self.dry:
                signed_summary(notes["lines"])
        policy = self.cmd("apt-cache", "policy", "handtop", KEY)
        (self.out / (label + "-policy.txt")).write_text(policy)
        require("  Candidate: " + self.target in policy.split("handtop-keyring:")[0].splitlines(),
                "wrong Handtop candidate")
        self.record(candidate=self.target, origin="isolated" if self.isolated else self.legacy)
        print("Candidate", self.target, flush=True)
        return indexes

    def warm_cache(self):
        """The existing lists only: no refresh, no change to sources, worker or time limits."""
        lists = self.r / "var/lib/apt/lists"
        before = list_digest(lists)
        start = time.monotonic()
        self.cmd("apt-cache", "gencaches")
        seconds = round(time.monotonic() - start, 1)
        require(list_digest(lists) == before, "the warm-up changed the package lists")
        save(self.out / "accommodation.json", dict(
            accommodation="apt binary cache rebuilt before the old worker's forward check",
            reason="emulation: the rebuild takes about as long as the 0.6.2 worker's 60 s apt-mark limit",
            command="apt-cache gencaches", seconds=seconds, lists_sha256=before,
            worker_sha256=digest(self.r / WORKER)))
        self.record(notes=f"cache warm-up (emulation), {seconds} s")
        print(f"Accommodation: apt cache rebuilt in {seconds} s before the old worker's check", flush=True)

    def schedule(self, label, indexes, change_key):
        result = self.hu("download")
        require(result["rollback"]["possible"], "rollback unavailable")
        pid = result["plan"]
        require(self.hu("schedule", "restart", pid)["plan"] == pid, "schedule changed plan")
        plan = read(self.state / "plan.json")
        schedule = read(self.state / "schedule.json")
        require(plan["id"] == schedule["plan"] == pid and plan["kind"] == "update"
                and os.readlink(self.r / "system-update") == "/" + STATE, "wrong scheduled plan")
        require(plan_version(plan, "handtop") == self.target, "download differs from offer")
        save(self.out / (label + "-plan.json"), plan)
        save(self.out / (label + "-schedule.json"), schedule)
        cache = self.state / "cache"
        hashes = {}
        for p in plan["packages"]:
            name = p["name"]
            require(p["algo"] == "sha256" and digest(cache / p["file"]) == p["hash"],
                    f"changed approved bytes: {name}")
            if name.startswith("handtop"):
                require(p["new"] == self.target and indexes[name, self.target] == p["hash"],
                        f"unsigned or unexpected version for {name}")
                hashes[name] = p["hash"]
        require((KEY in hashes) == change_key, "unexpected keyring transaction")
        if change_key:
            self.key_source = member(archive(plan, cache, KEY), SOURCE)
            validate_source(self.key_source.decode(), self.new, "stable")
        core = archive(plan, cache, "handtop-core")
        self.workers[self.target] = hashlib.sha256(member(core, WORKER)).hexdigest()
        self.record(hashes=hashes)
        print(f"Approved plan {pid}, {len(plan['packages'])} archives verified", flush=True)
        return plan, schedule["gen"]

    def resume(self, plan, gen, testing):
        frozen = fingerprint(self.state / "lists")
        live = fingerprint(self.r / LISTS)
        require(frozen == live, "lists differ from the worker's frozen copies")
        save(self.out / "frozen.json", frozen)
        self.sources("scheduled")
        apply(self.r, self.out, "cut", plan, gen, cut=True)
        shutil.copyfile(self.r / "var/log/dpkg.log", self.out / "cut-order.log")
        self.sources("cut")
        save(self.out / "cut-packages.json", self.packages())
        names = [p["name"] for p in plan["packages"] if p["name"].startswith("handtop")]
        policy = self.cmd("apt-cache", "-o", "Dir::State::Lists=/" + STATE + "/lists",
                          "-o", "Dir::Cache::pkgcache=", "-o", "Dir::Cache::srcpkgcache=",
                          "policy", *names, offline=True, allow_error=True)
        (self.out / "cut-policy.txt").write_text(policy)
        candidates = {}
        name = ""
        for line in policy.splitlines():
            if line.endswith(":") and not line.startswith(" "):
                name = line[:-1]
            elif line.startswith("  Candidate: "):
                candidates[name] = line.split()[-1]
        missing = [n for n in names if candidates.get(n) != plan_version(plan, n)]
        save(self.out / "cut-candidates.json", {"candidates": candidates, "missing": missing})
        print("Planned versions without matching candidate at cut:", missing, flush=True)
        journal = validate_cut(self.r, plan, gen, frozen, self.key_source, testing)
        (self.out / "installed-record.txt").write_text(journal)
        # Simulate a fresh /run. No hook, network, refresh, repair command,
        # schedule or newly calculated plan is available to the next apply.
        subprocess.run(["mount", "-t", "tmpfs", "tmpfs", self.r / "run"], check=True)
        worker = self.identify("resume")
        self.record(resume_worker=worker, resume="started")
        apply(self.r, self.out, "resume", plan, gen)
        require(fingerprint(self.r / LISTS) == live, "live lists changed during offline replay")
        self.record(resume="finished")

    def clean(self, label, version, key_version):
        state = self.packages()
        save(self.out / (label + "-packages.json"), state)
        names = {"handtop", "handtop-core", "handtop-desktop", "handtop-video", KEY}
        names.update(self.row.get("hashes", {}))
        for name in names:
            expected = key_version if name == KEY else version
            require(state[name][0] == expected and state[name][1].endswith(" ok installed"),
                    f"{label}: {name} {state[name]}")
        require(not self.cmd("dpkg", "--audit").strip(), "dpkg --audit is not clean")
        require(self.identify(label) == version, "unexpected installed worker")
        if self.case == "held":
            require(KEY in self.cmd("apt-mark", "showhold").split(), "lost keyring hold")

    def expect_testing(self, expected):
        if self.testing:
            require(not self.channel.is_symlink() and self.channel.stat().st_nlink == 1
                    and self.channel.read_bytes() == expected, "unexpected Testing bytes or link")
        else:
            stable_only(self.r)

    def expect_failure(self, offline):
        answer = self.hu("check", negative=True, offline=offline)
        error = answer.get("error", "")
        require(("could not refresh" if offline else "solver") in error.lower(),
                f"wrong check failure: {answer}")
        failed_check(answer, read(self.state / "checked.json"), self.last_verified)
        self.status("testing")
        self.expect_testing(self.repaired)
        refused = self.hu("download", negative=True, offline=True)
        require(refused.get("ok") is False and "check for updates first" in refused.get("error", ""),
                "download did not reject the failed check")

    def failed_checks(self):
        # Even offline, repair precedes refresh. Only verification dismisses the hint.
        self.expect_failure(offline=True)
        for f in (self.stable, self.channel):
            f.rename(self.out / f.name)
        missing = self.completed_check("missing", "missing", "missing")
        targets = self.cmd("apt-get", "indextargets", "--format", "$(ORIGIN) $(ARCHITECTURE)",
                           "Identifier: Packages")
        (self.out / "missing-targets.txt").write_text(targets)
        require("Debian arm64" in targets.splitlines() and not missing["handtop"]
                and missing["debian"] == len(missing["updates"]), "missing usable Debian results")
        require(not self.stable.exists() and not os.path.lexists(self.channel), "recreated missing sources")
        for f in (self.stable, self.channel):
            (self.out / f.name).rename(f)
        # A completed partial plan still permits download. A solver failure must revoke it.
        conf = self.r / "etc/apt/apt.conf.d/99transition-solver"
        require(not conf.exists(), "unexpected fixture collision")
        conf.write_text('APT::Solver "transition-no-such-solver";\n')
        self.expect_failure(offline=False)
        conf.rename(self.out / conf.name)

    def custom_testing(self):
        # Disabled Testing is a Stable card. Without Stable it cannot verify anything.
        self.channel.rename(self.out / "verified-testing.sources")
        disabled = self.stock + b"Enabled: no\n"
        self.channel.write_bytes(disabled)
        self.completed_check("official", "disabled", "official")
        self.expect_testing(disabled)
        self.sources("disabled")
        self.stable.rename(self.out / "disabled-stable.sources")
        self.completed_check("missing", "disabled", "missing")
        self.expect_testing(disabled)
        (self.out / "disabled-stable.sources").rename(self.stable)
        for name in ("edited", "linked", "hardlinked"):
            self.channel.rename(self.out / ("pre-" + name))
            if name == "edited":
                content = self.stock + b"# local choice\n"
                self.channel.write_bytes(content)
            else:
                target = self.channel.with_name(name + ".disabled")
                target.write_bytes(self.stock)
                if name == "linked":
                    self.channel.symlink_to(target.name)
                else:
                    self.channel.hardlink_to(target)
            self.completed_check("official", "legacy", "mixed")
            self.sources(name)
            if name == "edited":
                self.expect_testing(content)
            else:
                require(self.channel.samefile(target) and target.read_bytes() == self.stock,
                        "changed linked Testing file or target")
                if name == "linked":
                    require(os.readlink(self.channel) == target.name, "replaced symlink")
                else:
                    require(not self.channel.is_symlink(), "replaced hard link")
        self.channel.rename(self.out / "pre-channel")
        self.channel.write_bytes(self.stock)
        answer = self.hu("channel", "testing")
        require(answer["channel"] == "testing" and answer["cancelled_update"] is False,
                "same-channel repair switched channels")
        self.expect_testing(self.repaired)
        self.status("testing")

    def upgrade(self, forward=False):
        label = "again" if forward else "first"
        custom = self.case in ("edited", "held")
        original = self.stable.read_bytes()
        indexes = self.check(forward)
        testing = self.stock if self.testing else None
        plan, gen = self.schedule(label, indexes, not forward and self.case != "held")
        self.expect_testing(testing)
        if self.case.startswith("cut-"):
            self.resume(plan, gen, testing)
        else:
            apply(self.r, self.out, label, plan, gen)
        self.sources(label + "-installed")
        require(self.stable.read_bytes() == (original if custom else self.key_source),
                "wrong Stable conffile after install")
        if self.case == "edited":
            require(Path(str(self.stable) + ".dpkg-dist").read_bytes() == self.key_source,
                    "missing package version alongside edit")
        self.expect_testing(testing)
        self.clean(label, self.target, self.old if self.case == "held" else self.target)
        self.record(installed=self.target)
        if self.dry:
            status = self.hu("status")
        else:
            self.result = read(self.state / "last-result.json")
            require(self.result.get("rollback_available") is True, "no kept release in final result")
            self.pending, self.last_verified = True, None  # old worker's check carries no verification
            status = self.status("testing" if self.testing else "stable")
        require(status["previous_release"] == self.old, "wrong rollback release")
        self.expect_testing(testing)  # status must leave the install's Testing file alone
        if self.case == "coverage":
            self.failed_checks()
        if self.dry:
            data = self.hu("check")
        elif custom:
            data = self.completed_check("legacy", "official", "mixed")
            if self.case == "held":
                require(any(KEY in warning and "held" in warning for warning in data["warnings"]),
                        "missing keyring hold warning")
        else:
            data = self.completed_check("official", "official" if self.testing else "missing", "official")
        self.expect_testing(self.repaired if self.testing else None)
        require(self.stable.read_bytes() == (original if custom else self.key_source),
                "check rewrote Stable")
        hashes = self.indexes(label + "-checked", self.legacy if custom else self.new,
                              self.new if self.testing else None)
        if not self.dry:
            self.record(coverage=data["coverage"], check_again=self.pending, last_verified=self.last_verified)
        if custom:
            self.record(check="mixed (expected)")
        else:
            require(read(self.state / "checked.json")["ok"] and not data["new_image_needed"],
                    "first check unverified")
            require(not any(u["name"] == "handtop" for u in data["updates"]),
                    "unexpected new Handtop offer")
            if not self.isolated:
                for name, value in self.row["hashes"].items():
                    require(hashes[name, self.target] == value, f"{name}: archive changed after install")
            self.record(check="legacy" if self.dry else "official")
        if self.case == "coverage":
            require(data["updates"] == [], "retry did not exercise an empty verified plan")
            stamp = self.channel.stat().st_mtime_ns
            self.completed_check("official", "official", "official")
            self.expect_testing(self.repaired)
            require(self.channel.stat().st_mtime_ns == stamp, "repeat check rewrote repaired Testing")
            self.expect_failure(offline=True)  # no return of the dismissed reminder
            self.custom_testing()

    def rollback(self):
        (self.r / "boot/firmware/recovery.txt").write_text("handtop=previous\n")
        self.cmd("/usr/local/sbin/handtop-recovery")
        plan = read(self.state / "plan.json")
        schedule = read(self.state / "schedule.json")
        require(plan["kind"] == "recovery" and plan["release"] == self.old
                and schedule["plan"] == plan["id"], "no matching recovery")
        save(self.out / "recovery-plan.json", plan)
        self.status("testing", plan, scheduled=True)
        apply(self.r, self.out, "recovery", plan, schedule["gen"])
        self.clean("recovery", self.old, self.target)
        require(self.stable.read_bytes() == self.key_source, "keyring rolled back")
        result = read(self.state / "last-result.json")
        require("rollback_available" not in result and "migrated_from" not in result,
                "recovery looked like a new Handtop install")
        self.hu("channel", "stable")
        require(not os.path.lexists(self.channel), "old worker did not switch to Stable")
        self.upgrade(forward=True)

    def fresh(self):
        validate_source(self.stable.read_text(), self.new, "stable")
        self.clean("fresh", self.target, self.target)
        self.record(worker=self.target, installed=self.target)
        require(not (self.state / "last-result.json").exists(), "fresh card has a previous result")
        self.status("stable")
        data = self.completed_check("official", "missing", "official")
        self.indexes("fresh", self.new, None)
        require(not any(i["name"] == "handtop" for i in data["updates"]), "unexpected offer")
        self.record(check="official", coverage=data["coverage"], check_again=self.pending,
                    last_verified=self.last_verified)

    def run(self):
        stable_only(self.r)
        if self.case == "fresh":
            self.testing = False
            self.fresh()
            return
        validate_source(stock_bytes(self.stable, STOCK_STABLE).decode(), self.legacy, "stable")
        require(self.packages()["handtop"][0] == self.old, "wrong stock image")
        self.record(worker=self.identify("original"))
        self.sources("stock")
        if self.case == "held":
            self.cmd("apt-mark", "hold", KEY)
        if self.case == "edited":
            self.stable.write_bytes(self.stable.read_bytes() + b"# local edit\n")
        self.upgrade()
        if self.case == "rollback":
            self.rollback()


if __name__ == "__main__":
    card = Card(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
    try:
        card.run()
    finally:
        for p in (card.r / "var/log/dpkg.log", card.state / "last-result.json"):
            if p.is_file():
                shutil.copyfile(p, card.out / p.name)
        for p in (card.r / "var/log/handtop-update").glob("*.log"):
            if p.is_file():
                shutil.copyfile(p, card.out / p.name)
