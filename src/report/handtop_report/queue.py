"""Private, durable storage for reports the user has submitted."""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import logging
import os
from pathlib import Path
import re
import stat
import tempfile
import time
from uuid import UUID, uuid4

from . import format as report_format

LOG = logging.getLogger(__name__)
_STATES = ("queue", "sent", "failed")
_ISSUE_URL = re.compile(
    r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+/issues/([1-9][0-9]*)"
)


def _state_dir():
    return Path(os.environ.get("HANDTOP_REPORT_STATE") or
                Path.home() / ".local/state/handtop-report")


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sync_dir(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _mkdir(directory):
    if not directory.is_dir():
        _mkdir(directory.parent)
        directory.mkdir(mode=0o700, exist_ok=True)
        _sync_dir(directory.parent)


def _private_dir(directory):
    _mkdir(directory)
    mode = directory.lstat().st_mode
    if not stat.S_ISDIR(mode):
        raise OSError("The reporter state path must be a directory.")
    if stat.S_IMODE(mode) != 0o700:
        directory.chmod(0o700)


def _prepare_state():
    directory = _state_dir()
    _private_dir(directory)
    for state in _STATES:
        _private_dir(directory / state)
    return directory


def _move(source, destination):
    os.replace(source, destination)
    _sync_dir(destination.parent)
    if source.parent != destination.parent:
        _sync_dir(source.parent)


def _write_atomic(path, data, staging=None):
    fd, name = tempfile.mkstemp(prefix=".report-", dir=staging or path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        _move(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_record(path, record):
    data = json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    # A cut can leave a temporary file. Keep it outside the timer's queue directory.
    _write_atomic(path, data.encode("utf-8"), staging=path.parent.parent)


def _valid_id(report_id):
    try:
        identifier = UUID(report_id)
    except (AttributeError, TypeError, ValueError):
        return False
    return identifier.version == 4 and str(identifier) == report_id


def _path(state, report_id):
    if not _valid_id(report_id):
        raise ValueError("Invalid report ID.")
    return _state_dir() / state / (report_id + ".json")


def _valid_issue(issue, url):
    if type(issue) is not int or issue <= 0 or not isinstance(url, str):
        return False
    match = _ISSUE_URL.fullmatch(url)
    return bool(match and match[1] == str(issue))


def _valid_record(path, record):
    if not isinstance(record, dict):
        return False
    report = record.get("report")
    if (not isinstance(report, dict) or not _valid_id(path.stem)
            or report.get("report_id") != path.stem or report_format.validate(report)):
        return False
    status = record.get("status")
    if status not in _STATES or path.parent.name not in ("queue", status):
        return False
    if status == "sent":
        return _valid_issue(record.get("issue"), record.get("url")) and isinstance(record.get("sent"), str)
    if status == "failed":
        return isinstance(record.get("message"), str)
    attempts = record.get("attempts")
    started, due = record.get("retry_started"), record.get("retry_at")
    return (type(attempts) is int and attempts >= 0
            and type(started) in (int, float) and type(due) in (int, float)
            and 0 <= started <= due < float("inf"))


def _quarantine(path):
    directory = path.parent.parent / "corrupt"
    try:
        _private_dir(directory)
        _move(path, directory / (path.parent.name + "-" + str(uuid4()) + ".json"))
    except FileNotFoundError:
        return
    LOG.warning("Moved a corrupt report record aside.")


def _read_record(path):
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError
        record = json.loads(path.read_text(encoding="utf-8"))
        if not _valid_record(path, record):
            raise ValueError
    except FileNotFoundError:
        return None
    except (ValueError, RecursionError):
        _quarantine(path)
        return None
    return record


def _paths(state):
    try:
        return sorted(path for path in (_state_dir() / state).iterdir() if path.suffix == ".json")
    except FileNotFoundError:
        return []


def _records(state):
    try:
        paths = _paths(state)
    except OSError:
        LOG.warning("Could not list saved reports.")
        return
    for path in paths:
        try:
            record = _read_record(path)
        except OSError:
            LOG.warning("Could not read a saved report.")
            continue
        if record is not None:
            yield record


@contextmanager
def _send_lock():
    fd = os.open(_prepare_state() / "send.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True
    finally:
        # Leave the inode in place so every sender uses the same lock.
        os.close(fd)


def submit(report):
    """Save the approved report before any send.

    The app gives the draft its ID and time when it builds the public preview, so the issue's footer
    is the one the user saw; a draft without them gets new ones here.
    """
    report = dict(report)
    if not _valid_id(report.get("report_id")):
        report["report_id"] = str(uuid4())
        report["created"] = _utc_now()
    elif not isinstance(report.get("created"), str):
        report["created"] = _utc_now()
    if report_format.validate(report):
        raise ValueError("Invalid report.")
    record = {"report": report, "status": "queue", "attempts": 0, "retry_started": 0, "retry_at": 0}
    try:
        state = _prepare_state()
        # A second Submit of the same preview must not make a second report with the same ID.
        if any((state / name / (report["report_id"] + ".json")).exists() for name in _STATES):
            raise FileExistsError
        _write_record(state / "queue" / (report["report_id"] + ".json"), record)
    except FileExistsError:
        raise ValueError("Report already saved.") from None
    except OSError:
        raise OSError("Could not save the report.") from None
    return report["report_id"]


def pending():
    """Return reports that still need to be sent."""
    return [record["report"] for record in _records("queue")]


def sent():
    """Return the issue receipts for sent reports."""
    return [{"report_id": record["report"]["report_id"], "title": record["report"]["title"],
             "issue": record["issue"], "url": record["url"], "sent": record["sent"]}
            for record in _records("sent")]


def failed():
    """Return the reports that need to be posted manually."""
    return [{**record["report"], "message": record["message"]} for record in _records("failed")]


RETRY_LATER_SECONDS = 3600


def retry_later(report_id) -> bool:
    """Put a report the relay refused for good back in the queue, to be tried again every hour
    with the same ID (for when the report service is down or being fixed). False if it is no
    longer waiting for manual posting or the sender holds the lock."""
    failed_path = _path("failed", report_id)
    try:
        with _send_lock() as acquired:
            if not acquired:
                return False
            record = _read_record(failed_path)
            if record is None:
                return False
            now = time.time()
            record.update(status="queue", retry_started=now, retry_at=now + RETRY_LATER_SECONDS)
            record.pop("message", None)
            _write_record(failed_path, record)
            _move(failed_path, _state_dir() / "queue" / failed_path.name)
            return True
    except OSError:
        raise OSError("Could not save the report.") from None
