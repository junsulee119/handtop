"""Read the reporter's packaged relay and GitHub settings."""

import os
from pathlib import Path
import re

RELAY_CONF = Path("/usr/local/share/handtop-report/relay.conf")
PLACEHOLDER_RELAY = "https://handtop-report.example.workers.dev"


def _setting(key):
    try:
        lines = RELAY_CONF.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        raise ValueError("Reporter configuration is unavailable.") from None
    for line in lines:
        name, equals, value = line.partition("=")
        if equals and name.strip() == key and value.strip():
            return value.strip()
    raise ValueError("Reporter configuration is incomplete.")


def relay_url() -> str:
    return os.environ.get("HANDTOP_REPORT_RELAY") or _setting("url")


def _repository():
    repository = _setting("repo")
    if (not re.fullmatch(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}", repository)
            or repository.rsplit("/", 1)[1] in (".", "..")):
        raise ValueError("Reporter repository is invalid.")
    return repository
