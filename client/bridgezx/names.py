"""Remote path validation and deterministic Spectrum name planning."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from pathlib import Path

from . import constants as C


_NON_BASE = re.compile(r"[^A-Z0-9_]")
_NON_EXT = re.compile(r"[^A-Z0-9.]")
_SAFE_DISPLAY = re.compile(r"[^A-Z0-9._ -]")
_REMOTE_RESERVED = frozenset('*?<>|":')
# NextZXOS/esxDOS can create a long name containing a backtick through F_OPEN,
# but F_UNLINK then fails to resolve that same path. Adapt it before collision
# planning so failed-CRC cleanup remains reliable and the preview is exact.
_ESXDOS_UNSAFE_ASCII = frozenset("`")
_UNICODE_ASCII_EXPANSIONS = str.maketrans(
    {
        "ß": "ss",
        "ẞ": "SS",
        "Æ": "AE",
        "æ": "ae",
        "Œ": "OE",
        "œ": "oe",
        "Ø": "O",
        "ø": "o",
        "Ł": "L",
        "ł": "l",
        "Đ": "D",
        "đ": "d",
        "Ð": "D",
        "ð": "d",
        "Þ": "TH",
        "þ": "th",
        "ı": "i",
    }
)


def adapt_remote_component(component: str) -> str:
    """Return a deterministic ASCII spelling for one local name component.

    Accents are removed (``más`` -> ``mas``), common Latin letters are
    expanded, and characters without an ASCII representation become ``_``.
    ASCII spelling, case, spaces, dots, and reserved characters are otherwise
    left untouched, except for bytes known to be asymmetric across esxDOS file
    operations (currently backtick), which become ``_``.
    """
    if not isinstance(component, str) or not component:
        raise ValueError("Empty path component")
    normalized = unicodedata.normalize(
        "NFKD", component.translate(_UNICODE_ASCII_EXPANSIONS)
    )
    out: list[str] = []
    for char in normalized:
        if unicodedata.combining(char):
            continue
        out.append(
            char
            if ord(char) < 0x80 and char not in _ESXDOS_UNSAFE_ASCII
            else "_"
        )
    return "".join(out) or "_"


def adapt_remote_path(remote: str) -> str:
    """Adapt Unicode path components to ASCII without hiding bad structure."""
    if not isinstance(remote, str) or not remote:
        raise ValueError("Empty remote path")
    return "/".join(
        adapt_remote_component(part) if part else part for part in remote.split("/")
    )


def normalize_filename(path: str | Path, suffix: int = 0) -> str:
    p = Path(path)
    base = p.stem
    ext = p.suffix.upper()
    ext = _NON_EXT.sub("_", ext)

    if not base or not str(base).strip():
        base = "FILE"

    base = _NON_BASE.sub("_", base.upper())

    if len(ext) > 4:
        ext = ext[:4]

    if suffix > 0:
        suffix_str = str(suffix)
        max_base = 8 - len(suffix_str)
        if len(base) > max_base:
            base = base[:max_base]
        base = f"{base}{suffix_str}"
    else:
        if len(base) > 8:
            base = base[:8]

    return f"{base}{ext}"


def validate_remote_path(remote: str, *, max_len: int = C.MAX_REL_PATH_LEN) -> None:
    """Validate a relative ASCII path without changing its spelling."""
    if not isinstance(remote, str) or not remote:
        raise ValueError("Empty remote path")
    try:
        encoded = remote.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError(f"Remote path must be ASCII: {remote!r}") from exc
    if len(encoded) > max_len:
        raise ValueError(f"Remote path exceeds {max_len} bytes: {remote}")
    if any(byte < 0x20 or byte == 0x7F for byte in encoded):
        raise ValueError(f"Remote path contains a control character: {remote!r}")
    if any(char in _REMOTE_RESERVED for char in remote):
        raise ValueError(f"Remote path contains a reserved character: {remote!r}")
    if "\\" in remote:
        raise ValueError(f"Remote path must use '/': {remote}")
    if remote.startswith("/"):
        raise ValueError(f"Absolute or dotted remote path not allowed: {remote}")
    for part in remote.split("/"):
        if not part or not part.strip():
            raise ValueError(f"Empty path component in: {remote}")
        if part in (".", "..") or part.startswith("."):
            raise ValueError(f"Invalid path component {part!r} in: {remote}")


def is_brzx_autoupdate_name(remote: str) -> bool:
    """True only for reserved solo autoupdate name BRZX (leaf, no '/')."""
    return remote.upper() == "BRZX" and "/" not in remote


def leaf_of(remote_path: str) -> str:
    """Return the final component of a validated remote path unchanged."""
    if not remote_path:
        return ""
    return remote_path.rstrip("/").rsplit("/", 1)[-1]


def resolve_filename_collisions(paths: Iterable[str | Path]) -> dict[str, str]:
    """Map local paths to exact leaf names, suffixing only exact collisions."""
    result: dict[str, str] = {}
    used: set[str] = set()

    for path in paths:
        key = str(path)
        leaf = Path(key).name
        validate_remote_path(leaf)
        suffix = 0
        name = leaf
        while name in used:
            suffix += 1
            name = suffix_remote_component(leaf, suffix)
            validate_remote_path(name)
        used.add(name)
        result[key] = name

    return result


def _local_dir_at(key: str, parts: Sequence[str], depth: int) -> str:
    """Local directory that produced component ``depth`` of ``parts``.

    ``key`` is the local file path and ``parts`` its raw remote components, so
    the directory for component *k* is the (len(parts)-2-k)-th parent. Two
    different local directories must not be allowed to share one remote name.
    """
    return str(Path(key).parents[len(parts) - 2 - depth])


def resolve_remote_path_collisions(
    entries: Iterable[tuple[str, Sequence[str]]],
    *,
    max_len: int = C.MAX_REL_PATH_LEN,
) -> dict[str, str]:
    """Map local_path_str -> full remote path, preserving every valid byte.

    ``entries`` is ordered (local_key, raw_name_parts).

    Directory components are resolved by local directory identity, so two
    distinct local folders with the same exact remote component do not merge.
    Names that merely share an old 8.3 prefix stay unchanged. A numeric suffix
    is added only for an exact remote collision and is placed before the leaf's
    extension.
    """
    result: dict[str, str] = {}
    used: set[str] = set()
    # local dir -> resolved remote dir path
    dir_remote: dict[str, str] = {}
    # remote parent -> {remote child name: local dir that owns it}
    dir_taken: dict[str, dict[str, str]] = {}

    for key, parts in entries:
        _check_raw_parts(parts)

        remote_parent = ""
        for depth, raw in enumerate(parts[:-1]):
            local_dir = _local_dir_at(key, parts, depth)
            resolved = dir_remote.get(local_dir)
            if resolved is None:
                taken = dir_taken.setdefault(remote_parent, {})
                suffix = 0
                name = raw
                while taken.get(name, local_dir) != local_dir:
                    suffix += 1
                    name = suffix_remote_component(raw, suffix)
                if taken.get(name, local_dir) != local_dir:
                    raise ValueError(
                        f"Cannot resolve remote directory collision for {raw!r}"
                    )
                taken[name] = local_dir
                resolved = f"{remote_parent}/{name}" if remote_parent else name
                dir_remote[local_dir] = resolved
            remote_parent = resolved

        suffix = 0
        leaf = parts[-1]
        remote = f"{remote_parent}/{leaf}" if remote_parent else leaf
        while remote in used:
            suffix += 1
            leaf = suffix_remote_component(parts[-1], suffix)
            remote = f"{remote_parent}/{leaf}" if remote_parent else leaf
        if remote in used:
            raise ValueError(f"Cannot resolve remote path collision for {key}")
        validate_remote_path(remote, max_len=max_len)
        used.add(remote)
        result[key] = remote

    return result


def materialize_remote_paths(
    logical_paths: Sequence[str], target: str | None
) -> list[str]:
    """Return target-specific stored paths, preserving input order.

    Unicode is first adapted to deterministic ASCII. Classic then uses DOS 8.3
    aliases per remote parent; Next keeps the adapted long spelling. Allocation
    is sorted so aliases do not depend on queue order.
    """
    if target not in {"classic", "next"}:
        raise ValueError("Unknown server target")
    paths = [str(path) for path in logical_paths]
    original_parts_by_path = {path: tuple(path.split("/")) for path in paths}
    adapted_parts_by_path = {
        path: tuple(adapt_remote_component(part) if part else part for part in parts)
        for path, parts in original_parts_by_path.items()
    }
    for path in paths:
        validate_remote_path(
            "/".join(adapted_parts_by_path[path]), max_len=C.MAX_REL_PATH_LEN
        )
    if len(set(paths)) != len(paths):
        raise ValueError("Duplicate remote path")

    dir_alias: dict[tuple[str, ...], str] = {}
    leaf_alias: dict[str, str] = {}
    children: dict[
        tuple[str, ...], dict[tuple[str, tuple[str, ...] | str], str]
    ] = {}
    for path, parts in original_parts_by_path.items():
        adapted = adapted_parts_by_path[path]
        for depth in range(1, len(parts)):
            key = parts[:depth]
            children.setdefault(key[:-1], {})[("dir", key)] = adapted[depth - 1]
        children.setdefault(parts[:-1], {})[("leaf", path)] = adapted[-1]

    used_by_parent: dict[tuple[str, ...], set[str]] = {}
    # Keep the next untested suffix per parent/base for Classic only. ``used``
    # remains the authority, including cross-family collisions.
    next_suffix_by_parent_base: dict[tuple[tuple[str, ...], str], int] = {}
    for parent in sorted(
        children,
        key=lambda key: (len(key), tuple(part.casefold() for part in key), key),
    ):
        used = used_by_parent.setdefault(parent, set())
        entries = sorted(
            [
                (kind, raw, node)
                for (kind, node), raw in children[parent].items()
            ],
            key=lambda entry: (
                entry[1].casefold(),
                entry[1],
                entry[0],
                repr(entry[2]).casefold(),
                repr(entry[2]),
            ),
        )
        for kind, raw, node in entries:
            if target == "classic":
                base_alias = normalize_filename(raw)
                base_key = (parent, base_alias.casefold())
                suffix = next_suffix_by_parent_base.get(base_key, 0)
                while True:
                    if suffix > 999:
                        raise ValueError(f"Cannot resolve remote path collision: {raw}")
                    alias = (
                        base_alias
                        if suffix == 0
                        else normalize_filename(raw, suffix)
                    )
                    if alias.casefold() not in used:
                        next_suffix_by_parent_base[base_key] = suffix + 1
                        break
                    suffix += 1
            else:
                suffix = 0
                alias = raw
                while alias.casefold() in used:
                    suffix += 1
                    if suffix > 999:
                        raise ValueError(f"Cannot resolve remote path collision: {raw}")
                    alias = suffix_remote_component(raw, suffix)
            used.add(alias.casefold())
            if kind == "dir":
                dir_alias[node] = alias  # type: ignore[index]
            else:
                leaf_alias[node] = alias  # type: ignore[index]

    result: list[str] = []
    actual_seen: set[str] = set()
    for path in paths:
        parts = original_parts_by_path[path]
        actual = "/".join(
            [
                *(dir_alias[parts[:depth]] for depth in range(1, len(parts))),
                leaf_alias[path],
            ]
        )
        validate_remote_path(actual, max_len=C.MAX_REL_PATH_LEN)
        folded = actual.casefold()
        if folded in actual_seen:
            raise ValueError(f"Duplicate remote path: {actual}")
        actual_seen.add(folded)
        result.append(actual)
    return result


def _check_raw_parts(parts: Sequence[str]) -> None:
    if not parts:
        raise ValueError("Empty remote path")
    for part in parts:
        if not isinstance(part, str) or not part:
            raise ValueError("Empty path component")
        if part in (".", ".."):
            raise ValueError(f"Invalid path component {part!r}")
        if "/" in part or "\\" in part:
            raise ValueError(f"Path separators not allowed in component: {part!r}")


def suffix_remote_component(component: str, suffix: int) -> str:
    """Insert a deterministic numeric suffix before the final extension."""
    stem, dot, ext = component.rpartition(".")
    if dot and stem:
        return f"{stem}{suffix}{dot}{ext}"
    return f"{component}{suffix}"


def format_spectrum_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes}B"
    if num_bytes < 1048576:
        return f"{(num_bytes + 1023) // 1024}K"
    return f"{num_bytes / 1048576.0:0.1f}M"


def format_fixed_ascii(text: str | None, width: int) -> str:
    clean = "" if text is None else text
    clean = _SAFE_DISPLAY.sub("_", clean.upper())
    if len(clean) > width:
        clean = clean[:width]
    return clean.ljust(width, " ")
