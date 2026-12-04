"""Send only the report the user approved, using the saved ID on every attempt."""

from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
import json
import math
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from . import config, queue

_TIMEOUT = 20
_BACKOFF = (60, 300, 900, 3600)
_PERMANENT = {
    400: "The relay rejected the report.",
    410: "The relay retired this report format.",
    413: "The report is too large for the relay.",
}
_STORAGE_ERROR = "Could not update saved reports."
_PENDING = "The report is saved for retry."


@dataclass(frozen=True)
class Result:
    status: str
    issue: int | None = None
    url: str | None = None
    message: str = ""


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A redirect must never take the approved report to a different endpoint.
        return None


def _endpoint():
    url = config.relay_url()
    parts = urlsplit(url)
    if (parts.scheme != "https"
            and not (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1"))):
        raise ValueError("The report relay must use HTTPS.")
    if (not parts.hostname or parts.username is not None or parts.path not in ("", "/")
            or parts.query or parts.fragment or parts.hostname == urlsplit(config.PLACEHOLDER_RELAY).hostname):
        raise ValueError("The report relay is not configured.")
    return parts._replace(path="/v1/reports").geturl()


def _http_date(value):
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def _retry_after(headers):
    value = headers.get("Retry-After", "").strip()
    if value.isascii() and value.isdecimal():
        seconds = float(value)
        return seconds if math.isfinite(seconds) else None
    due = _http_date(value)
    if due is None:
        return None
    server_time = _http_date(headers.get("Date"))
    return max(0, due - (time.time() if server_time is None else server_time))


def _post(report, timeout):
    try:
        url = _endpoint()
    except ValueError:
        return Result("retry", message="The report relay is not configured."), None

    version = report["device"].get("handtop")
    if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9.+:~_-]{1,64}", version):
        version = str(report["format"])
    data = json.dumps(report, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    request = Request(url, data=data, headers={
        "Content-Type": "application/json",
        "User-Agent": "handtop-report/" + version,
    }, method="POST")
    # Use the configured origin directly, including when testing on loopback.
    opener = build_opener(ProxyHandler({}), _NoRedirects())
    try:
        with opener.open(request, timeout=timeout) as response:
            if response.status == 200:
                answer = json.loads(response.read(8192).decode("utf-8"))
                if (isinstance(answer, dict) and type(answer.get("existing")) is bool
                        and queue._valid_issue(answer.get("issue"), answer.get("url"))):
                    return Result("sent", issue=answer["issue"], url=answer["url"]), None
    except HTTPError as error:
        with error:
            if error.code == 429:
                return Result("retry", message=_PENDING), _retry_after(error.headers)
            # Request timeouts and an in-flight reservation can clear on retry.
            if 400 <= error.code < 500 and error.code not in (408, 409):
                return Result("failed", message=_PERMANENT.get(error.code, "The relay refused the report.")), None
    except (OSError, HTTPException, ValueError, RecursionError):
        pass
    return Result("retry", message=_PENDING), None


def _result(record):
    return Result(record["status"], issue=record.get("issue"), url=record.get("url"),
                  message=record.get("message", ""))


def _send_queued(path, timeout, force=False):
    try:
        record = queue._read_record(path)
        if record is None:
            return None
        state = record["status"]
        if state != "queue":
            # A previous sender stored the answer and stopped before the move.
            queue._move(path, path.parent.parent / state / path.name)
            return _result(record)
        if not force and record["retry_started"] <= time.time() < record["retry_at"]:
            return None

        # Submit can publish a file just before syncing the directory. The ID must
        # survive an interruption even if another sender sees that file immediately.
        queue._sync_dir(path.parent)
        result, delay = _post(record["report"], timeout)
        if result.status == "retry":
            now = time.time()
            index = min(record["attempts"], len(_BACKOFF) - 1)
            record.update(attempts=index + 1, retry_started=now,
                          retry_at=now + (_BACKOFF[index] if delay is None else delay))
            queue._write_record(path, record)
            return result

        record["status"] = result.status
        if result.status == "sent":
            record.update(issue=result.issue, url=result.url, sent=queue._utc_now())
        else:
            record["message"] = result.message
        queue._write_record(path, record)
        queue._move(path, path.parent.parent / result.status / path.name)
        return result
    except OSError:
        queue.LOG.warning(_STORAGE_ERROR)
        return Result("retry", message=_STORAGE_ERROR)


def send_one(report_id, timeout=_TIMEOUT) -> Result:
    """Send one saved report if it is due, or return its known result."""
    path = queue._path("queue", report_id)
    try:
        with queue._send_lock() as acquired:
            if not acquired:
                return Result("retry", message=_PENDING)
            result = _send_queued(path, timeout)
            if result is not None:
                return result
            for state in ("sent", "failed"):
                record = queue._read_record(queue._path(state, report_id))
                if record is not None:
                    return _result(record)
            if path.is_file():
                return Result("retry", message=_PENDING)
            return Result("retry", message="Could not find the saved report.")
    except OSError:
        queue.LOG.warning(_STORAGE_ERROR)
        return Result("retry", message=_STORAGE_ERROR)


def send_pending(force=False) -> list[Result]:
    """Try due reports while holding the same lock as an immediate send. force: try every waiting
    report now, whatever its retry time (the network just came back, or the user asked)."""
    try:
        if queue._paths("queue"):
            with queue._send_lock() as acquired:
                if acquired:
                    results = (_send_queued(path, _TIMEOUT, force) for path in queue._paths("queue"))
                    return [result for result in results if result is not None]
    except OSError:
        queue.LOG.warning(_STORAGE_ERROR)
        return [Result("retry", message=_STORAGE_ERROR)]
    return []


def notify(results):
    """A timed toast for reports sent in the background, with the count when there are several, and
    one when a report needs posting by hand. Never raises: the toast is only a courtesy."""
    sent = [result for result in results if result.status == "sent"]
    failed = [result for result in results if result.status == "failed"]
    toasts = []
    if len(sent) == 1:
        toasts.append(("Report sent", f"Posted as issue #{sent[0].issue}."))
    elif sent:
        numbers = ", ".join(f"#{result.issue}" for result in sent)
        toasts.append((f"{len(sent)} reports sent", f"Posted as issues {numbers}."))
    if failed:
        toasts.append(("A report needs posting by hand" if len(failed) == 1
                       else f"{len(failed)} reports need posting by hand",
                       "Open Reporter → Sent reports."))
    for title, text in toasts:
        try:
            subprocess.run(["notify-send", "-a", "Reporter", "-i", "handtop-report", "-t", "6000", title, text],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=5, check=False)
        except (OSError, subprocess.SubprocessError):
            pass
