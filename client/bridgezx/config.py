"""XDG-style config for IP history and defaults."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List


_LOG = logging.getLogger(__name__)


def _default_config() -> Dict[str, Any]:
    return {
        "ip_history": [],
        "last_ip": "",
        "last_browse_dir": "",
        "last_receive_dir": "",
    }


def config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        base = Path(xdg)
    else:
        base = Path.home() / ".config"
    return base / "bridgezx"


def config_path() -> Path:
    return config_dir() / "config.json"


def load_config() -> Dict[str, Any]:
    try:
        path = config_path()
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _default_config()
    except (OSError, UnicodeError, json.JSONDecodeError, RuntimeError) as exc:
        _LOG.warning("Cannot read BridgeZX preferences: %s", exc)
        return _default_config()
    if not isinstance(data, dict):
        return _default_config()
    for key, default in _default_config().items():
        if not isinstance(data.get(key), type(default)):
            data[key] = default
    if not all(isinstance(ip, str) for ip in data["ip_history"]):
        data["ip_history"] = []
    return data


def save_config(data: Dict[str, Any]) -> None:
    path = config_path()
    payload = json.dumps(data, indent=2) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _save_preferences(data: Dict[str, Any]) -> None:
    try:
        save_config(data)
    except (OSError, RuntimeError) as exc:
        _LOG.warning("Cannot save BridgeZX preferences: %s", exc)


def remember_ip(ip: str, max_history: int = 5) -> None:
    ip = ip.strip()
    if not ip:
        return
    cfg = load_config()
    hist: List[str] = [str(x) for x in cfg.get("ip_history", [])]
    if ip in hist:
        hist.remove(ip)
    hist.insert(0, ip)
    cfg["ip_history"] = hist[:max_history]
    cfg["last_ip"] = ip
    _save_preferences(cfg)


def _remember_dir(key: str, path: str | Path) -> None:
    if isinstance(path, str):
        if not path.strip():
            return
    elif not str(path).strip():
        return
    try:
        directory = str(Path(path).expanduser())
    except RuntimeError as exc:
        _LOG.warning("Cannot resolve BridgeZX directory %r: %s", path, exc)
        return
    if not directory:
        return
    cfg = load_config()
    cfg[key] = directory
    _save_preferences(cfg)


def remember_browse_dir(path: str | Path) -> None:
    """Persist the last directory used by either Qt add dialog."""
    _remember_dir("last_browse_dir", path)


def remember_receive_dir(path: str | Path) -> None:
    """Persist the destination used for files received from the ZX."""
    _remember_dir("last_receive_dir", path)
