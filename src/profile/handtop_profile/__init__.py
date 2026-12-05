"""Read Handtop's model identity and its model and platform profiles."""

import os
import sys
from pathlib import Path

from .validate import (
    FACTS_NAME,
    SCHEMA,
    _Evidence,
    _check_model,
    _check_platform,
    _is_id,
    _profile_paths,
    _read_facts,
    _read_toml,
)

DEFAULT_ROOT = "/usr/local/share/handtop/profiles"
MODEL_FILE = "/etc/handtop/model"


class ProfileError(Exception):
    """The selected profiles cannot be used."""


class Profile:
    def __init__(self, model: dict, platform: dict):
        self.id = model["id"]
        self.platform_id = platform["id"]
        self.model = model
        self.platform = platform

    def get(self, key: str, default=None):
        parts = key.split(".")
        values = self.model
        if len(parts) > 1 and parts[0] == "platform":
            values = self.platform
            parts = parts[1:]
        if parts[0] in ("sources", "unconfirmed"):
            return default
        for part in parts:
            if not isinstance(values, dict) or part not in values:
                return default
            values = values[part]
        return values

    def unconfirmed(self) -> dict:
        return {
            **self.model.get("unconfirmed", {}),
            **{f"platform.{k}": v for k, v in self.platform.get("unconfirmed", {}).items()},
        }


def _root(root):
    return Path(root if root is not None else os.environ.get("HANDTOP_PROFILE_ROOT", DEFAULT_ROOT))


def _identity_path(path):
    return Path(path if path is not None else os.environ.get("HANDTOP_MODEL_FILE", MODEL_FILE))


def read_identity(path=None) -> dict | None:
    """Read the card's key=value identity, including files edited on Windows."""
    try:
        path = _identity_path(path)
        if not path.is_file():
            return None
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        return None

    values = {}
    for line in text.splitlines():
        line = line.strip()
        key, separator, value = line.partition("=")
        if separator and key.strip() and not line.startswith("#"):
            values[key.strip()] = value.strip()
    return values


def _load_files(model_path, platform_path=None):
    errors = []
    model = _read_toml(model_path, errors)
    if platform_path is None and model is not None and _is_id(model.get("platform")):
        platform_path = model_path.parent.parent / "platforms" / f"{model['platform']}.toml"
    platform = _read_toml(platform_path, errors) if platform_path is not None else None

    # Installed profiles have already passed CI. The evidence stays in ports/
    # and can be checked again when loading from the checkout's profile tree.
    evidence_dir = model_path.parent.parent.parent / "evidence"
    try:
        has_evidence = model_path.parent.name == "models" and evidence_dir.is_dir()
    except OSError as error:
        errors.append(f"{evidence_dir}: <directory>: {error}")
        has_evidence = False
    evidence = _Evidence(evidence_dir if has_evidence else None)
    dtbs = _read_facts(evidence_dir / FACTS_NAME, errors) if has_evidence else None

    if platform is not None:
        _check_platform(platform_path, platform, evidence, errors)
    if model is not None:
        _check_model(model_path, model, platform, evidence, dtbs, errors)
    if errors:
        raise ProfileError("\n".join(errors))
    return Profile(model, platform)


def load_files(model_path, platform_path) -> Profile:
    """Read a model and platform or raise ProfileError with their diagnostics."""
    return _load_files(Path(model_path), Path(platform_path))


def _log_error(error):
    message = "handtop-profile: " + " | ".join(str(error).splitlines())
    try:
        if sys.stderr is not None:
            print(message, file=sys.stderr)
            return
    except Exception:
        # A caller may have closed or redirected stderr.
        pass
    try:
        import syslog
        syslog.syslog(syslog.LOG_ERR, message)
    except Exception:
        # Some hosts have no syslog, and logging must not interrupt callers.
        pass


def _load_selected(model_id=None, root=None) -> Profile:
    if model_id is None:
        path = _identity_path(None)
        identity = read_identity(path)
        if identity is None:
            raise ProfileError(f"cannot read {path}")
        if not identity.get("model"):
            raise ProfileError(f"{path} has no model= value")
        model_id = identity["model"]
    if not _is_id(model_id):
        raise ProfileError(f"invalid model ID {model_id!r}")
    return _load_files(_root(root) / "models" / f"{model_id}.toml")


def load(model_id=None, root=None) -> Profile | None:
    """Load the selected profile. A failure is logged and returns None."""
    try:
        return _load_selected(model_id, root)
    except Exception as error:
        _log_error(error)
        return None


def models(root=None, platform=None) -> list[str]:
    """Return sorted IDs of usable model profiles, optionally for one platform."""
    result = []
    for path in _profile_paths(_root(root) / "models", []):
        try:
            profile = _load_files(path)
        except ProfileError:
            continue
        if platform is None or profile.platform_id == platform:
            result.append(profile.id)
    return result
