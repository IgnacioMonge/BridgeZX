"""XDG-style config for IP history and defaults."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List


def config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        base = Path(xdg)
    else:
        base = Path.home() / ".config"
    d = base / "bridgezx"
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return config_dir() / "config.json"


def load_config() -> Dict[str, Any]:
    path = config_path()
    if not path.is_file():
        return {"ip_history": [], "last_ip": ""}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"ip_history": [], "last_ip": ""}
        data.setdefault("ip_history", [])
        data.setdefault("last_ip", "")
        return data
    except (OSError, json.JSONDecodeError):
        return {"ip_history": [], "last_ip": ""}


def save_config(data: Dict[str, Any]) -> None:
    path = config_path()
    payload = json.dumps(data, indent=2) + chr(10)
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
    save_config(cfg)
