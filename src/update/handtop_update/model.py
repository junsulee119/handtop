"""What the Update app shows, as plain data (no GTK): tested by tests/test_model.py."""
import re
import time

STATE = "/var/lib/handtop-update"


def short_version(v, release=None):
    """The release a version belongs to: '0.5.1' -> '0.5.1', '0.5.0+202611231200.gabc1234' -> '0.5.0 (dev build)'.
    release: the metapackage's Handtop-Release field, which names it when present."""
    if not v:
        return release or "unknown"
    if release:
        return release + ("" if v == release else " (dev build)")
    m = re.match(r"^([0-9][0-9.]*)(\+.*)?$", v)
    if not m:
        return v
    return m.group(1) + (" (dev build)" if m.group(2) else "")


def mb(x):
    if x is None:
        return "?"
    return "%.1f MB" % x if x < 100 else "%d MB" % round(x)


def coverage_message(coverage):
    """Fixed labels only. Older helpers return package results without coverage evidence."""
    if not coverage:
        return "This version of the update helper can't confirm which Handtop sources were checked."
    if coverage.get("verified") is True:
        return ""
    reason = coverage.get("reason")
    channel = "Testing" if coverage.get("testing") == reason and coverage.get("stable") == "official" else "Stable"
    return {
        "missing": "The Handtop %s package list is missing. Check the source settings." % channel,
        "disabled": "The Handtop %s source is disabled." % channel,
        "legacy": "The old Handtop archive no longer gets new releases. Check the Handtop source settings.",
        "mixed": "Handtop sources use different archives. Check the Stable and Testing settings.",
        "custom": "A custom Handtop source is in use. It may have different releases.",
        "migration": "Resume the move before checking for a newer release.",
        "bridge": "The temporary migration source is still active. Check the Handtop source settings.",
    }.get(reason, "Some Handtop package lists could not be verified. Check the source settings.")


def safe_text(text):
    return re.sub(r"\b[\w+.-]+:/\S+", "update source", text)


def summarize(check):
    """The check's JSON -> what the results page lists."""
    ups = check.get("updates") or []
    handtop = [u for u in ups if u["name"] == "handtop" or u["name"].startswith("handtop-")
               or "Handtop" in (u.get("origin") or "")]
    debian = [u for u in ups if u not in handtop]
    notes = check.get("release_notes") or {}
    meta = next((u for u in ups if u["name"] == "handtop"), None)
    coverage = check.get("coverage") or {}
    notice = coverage_message(coverage)
    warnings = [safe_text(w) for w in check.get("warnings") or [] if w]
    return {
        "nothing": not ups,
        "notice": notice,
        "channel": coverage.get("channel"),
        "all_clear": not (ups or notice or warnings or check.get("new_image_needed")),
        "handtop_release": notes.get("release") or (short_version(meta["new"]) if meta else None),
        "handtop_count": len(handtop),
        "notes": notes.get("lines") or [],
        "debian": [(u["name"], u.get("old") or "new", u["new"]) for u in debian],
        "new_image": bool(check.get("new_image_needed")),
        "download_mb": check.get("download_mb"),
        "warnings": warnings,
    }


def page_for(status):
    """Which page the app opens on, from the worker's status."""
    if status.get("foreign_offline_update"):
        return "foreign"
    if status.get("scheduled"):
        return "scheduled"
    if status.get("downloaded") and status.get("kind") == "update":
        return "ready"
    return "main"


def result_text(res, check_again=False):
    """(title, body, is_error) for the last result, or None."""
    if not res:
        return None
    when = time.strftime("%d %b %Y, %H:%M", time.localtime(res.get("time") or 0))
    msg = safe_text((res.get("message") or "").strip())
    if res.get("ok"):
        title = "Updated on %s" % when
        if msg.startswith("back to the previous"):
            title = "Went back to the previous release on %s" % when
        if res.get("migrated_from"):
            title = "Moved onto packages on %s (from Handtop %s)" % (when, res["migrated_from"])
        parts = []
        if check_again and not msg.startswith("back to the previous"):
            parts.append("Check again to see if a newer Handtop release is available.")
        if res.get("kept_config"):
            parts.append("These settings files were kept because you had edited them; the new version "
                         "of each is saved next to it:\n" + "\n".join("  " + p for p in res["kept_config"][:8])
                         + ("\n  and %d more" % (len(res["kept_config"]) - 8) if len(res["kept_config"]) > 8 else ""))
        # What the install noted (backups, boot partition files, ...): review 2026-11-26 #60, #72
        parts += [n[:1].upper() + n[1:] + ("" if n.endswith(".") else ".") for n in (res.get("notes") or [])[:6]]
        return title, "\n\n".join(parts), False
    if res.get("ok") is None:
        return "Update waiting", msg[:1].upper() + msg[1:], False
    title = "The update stopped (%s)" % when if res.get("interrupted") else "The update failed (%s)" % when
    msg = re.sub(r"^update (failed|not installed): ", "", msg)
    return title, (msg[:1].upper() + msg[1:]) if msg else "", True


def boot_pending_text(files):
    """Boot partition files the migration couldn't write yet (written at a later start)."""
    if not files:
        return None
    return ("Not on the SD card's boot partition yet: %s. It is written at a later start; until then "
            "recovery.txt may be missing there." % ", ".join(files))


def migration_kept_text():
    return ("The move onto packages hasn't finished. It is kept on the handheld: Resume installs it at the "
            "next restart (the same command from docs/migrate.md does too). Updates wait until it is done.")


def can_install(plan_status):
    """The worker would schedule this plan as far as going back is concerned (it checks the rest)."""
    rb = (plan_status or {}).get("rollback") or {}
    return bool(rb.get("possible", True) or rb.get("no_predecessor"))


def rollback_text(plan_status, previous_release):
    rb = (plan_status or {}).get("rollback") or {}
    if rb.get("no_predecessor"):
        return "This is the first update of this card: going back to the current release won't be possible."
    if rb.get("needed") is False:
        if rb.get("kept_after"):
            return ("Only Debian's packages change; Handtop stays as it is. Going back to the release kept "
                    "earlier won't be possible afterwards: %s" % rb["kept_after"])
        return "Only Debian's packages change; Handtop stays as it is."
    if rb.get("possible"):
        return "If something goes wrong, recovery.txt on the SD card can go back to the release you have now."
    return "Going back would not be possible: %s" % (rb.get("reason") or "unknown reason")


def source_name(line):
    """'Err:1 https://deb.debian.org/debian trixie InRelease' -> 'Debian'."""
    if "handtop" in line:
        return "Handtop"
    if "security" in line:
        return "Debian security"
    if "debian" in line:
        return "Debian"
    return "custom source" if "custom source" in line or "://" in line else None


def friendly_error(err, details=None):
    """Worker errors -> a sentence for the app (the worker's own text is already plain)."""
    if not err:
        return "Something went wrong."
    e = safe_text(err.strip())
    low = e.lower()
    if "could not refresh" in low:
        text = " ".join(details or []).lower()
        if any(k in text for k in ("no_pubkey", "badsig", "is not signed", "expkeysig", "not valid yet",
                                   "is expired", "invalid signature", "weak security")):
            return ("The update server's signature couldn't be checked. Check that the date and time are "
                    "right, then try again; if it keeps happening, the server may have a problem.")
        names = sorted({n for n in (source_name(d) for d in details or [] if d.startswith(("Err", "E:")))
                        if n})
        which = (" (%s)" % ", ".join(names)) if names else ""
        return "Couldn't reach every update server%s. Check the Wi-Fi connection and try again." % which
    if "check for updates first" in low:
        return "Check for updates first."
    if "a password is required" in low or "sudo" in low and "not allowed" in low:
        return "The update helper can't run (sudo rule missing). Reinstalling the image fixes this."
    return e[:1].upper() + e[1:]
