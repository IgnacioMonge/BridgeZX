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
_WINDOWS_RESERVED_LEAVES = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CLOCK$", "CONIN$", "CONOUT$"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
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
    operations (currently backtick), which become ``_``. A trailing dot also
    becomes ``_``: esxDOS resolves ``NAME.`` as ``NAME``, so the Spectrum
    rejects such a component.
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
    adapted = "".join(out) or "_"
    return (
        adapted[:-1] + "_"
        if adapted.endswith(".") and not adapted.startswith(".")
        else adapted
    )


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


def validate_received_leaf(name: str) -> None:
    """Validate one portable PC destination leaf without rewriting it."""
    validate_remote_path(name, max_len=C.MAX_REL_PATH_LEN)
    if "/" in name:
        raise ValueError("Received name must be a single path component")
    if name.endswith((" ", ".")):
        raise ValueError("Received name has an unsafe Windows suffix")
    if name.split(".", 1)[0].rstrip(" .").upper() in _WINDOWS_RESERVED_LEAVES:
        raise ValueError("Received name is reserved on Windows")


def validate_received_path(name: str) -> None:
    """Validate a queued destination: a leaf below any number of folders."""
    validate_remote_path(name, max_len=C.MAX_REL_PATH_LEN)
    for part in name.split("/"):
        validate_received_leaf(part)


def is_brzx_autoupdate_name(remote: str) -> bool:
    """True only for reserved solo autoupdate name BRZX (leaf, no '/')."""
    return remote == "BRZX"


def leaf_of(remote_path: str) -> str:
    """Return the final component of a validated remote path unchanged."""
    if not remote_path:
        return ""
    return remote_path.rstrip("/").rsplit("/", 1)[-1]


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
    planner = RequestedRemoteNames(max_len=max_len)
    result: dict[str, str] = {}
    for key, parts in entries:
        result[key] = planner.add(key, parts)
    return result


class RequestedRemoteNames:
    """Allocate incremental imports while preserving queued files and folders.

    Existing entries contain their visible remote paths; ``add`` takes raw
    name components. No filesystem access is needed. A rejected file reserves
    no names, so subsequent valid files get the same names as a clean import.
    """

    def __init__(
        self,
        existing: Iterable[tuple[str, str]] = (),
        *,
        max_len: int = C.MAX_REL_PATH_LEN,
    ) -> None:
        self._max_len = max_len
        self._remotes = dict(existing)
        self._used = set(self._remotes.values())
        self._dir_remote: dict[str, str] = {}
        self._dir_taken: dict[str, set[str]] = {}
        for key, remote in self._remotes.items():
            parts = remote.split("/")
            parent = ""
            for depth, name in enumerate(parts[:-1]):
                resolved = f"{parent}/{name}" if parent else name
                self._dir_remote.setdefault(_local_dir_at(key, parts, depth), resolved)
                self._dir_taken.setdefault(parent, set()).add(name)
                parent = resolved

    def add(self, key: str, parts: Sequence[str]) -> str:
        if key in self._remotes:
            return self._remotes[key]
        _check_raw_parts(parts)
        new_dirs: list[tuple[str, str, str, str]] = []
        remote_parent = ""
        for depth, raw in enumerate(parts[:-1]):
            local_dir = _local_dir_at(key, parts, depth)
            resolved = self._dir_remote.get(local_dir)
            if resolved is None:
                taken = self._dir_taken.get(remote_parent, ())
                suffix = 0
                name = raw
                while name in taken:
                    suffix += 1
                    name = suffix_remote_component(raw, suffix)
                resolved = f"{remote_parent}/{name}" if remote_parent else name
                new_dirs.append((local_dir, remote_parent, name, resolved))
            remote_parent = resolved

        remote = f"{remote_parent}/{parts[-1]}" if remote_parent else parts[-1]
        remote = unique_requested_remote(
            remote, self._used, max_len=self._max_len, max_suffix=None
        )
        validate_remote_path(remote, max_len=self._max_len)
        for local_dir, parent, name, resolved in new_dirs:
            self._dir_remote[local_dir] = resolved
            self._dir_taken.setdefault(parent, set()).add(name)
        self._used.add(remote)
        self._remotes[key] = remote
        return remote


def materialize_remote_paths(
    logical_paths: Sequence[str], target: str | None, *, long_names: bool = False
) -> list[str]:
    """Return target-specific stored paths, preserving input order.

    Unicode is first adapted to deterministic ASCII. Next keeps the adapted
    long spelling, and so does Classic when ``long_names`` says its esxDOS
    stores long names. Otherwise, and for a component esxDOS cannot create
    (over 65 characters), Classic uses a DOS 8.3 alias per remote parent.
    A Classic long-name queue with a path over esxDOS's 126 bytes is
    materialized entirely as 8.3.
    Allocation is sorted so aliases do not depend on queue order.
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
            alias = None
            if target == "next" or long_names:
                suffix = 0
                alias = raw
                while alias.casefold() in used:
                    suffix += 1
                    if suffix > 999:
                        raise ValueError(f"Cannot resolve remote path collision: {raw}")
                    alias = suffix_remote_component(raw, suffix)
                if target == "classic" and len(alias) > C.ESXDOS_LFN_MAX:
                    alias = None
            if alias is None:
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
        if (
            long_names
            and target == "classic"
            and len(actual.encode("ascii")) > C.ESXDOS_PATH_MAX
        ):
            # shortcut: one 127-byte path sends the whole queue as 8.3; fall
            # back per path instead if such queues stop being rare.
            return materialize_remote_paths(paths, target)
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


def unique_requested_remote(
    remote: str, used: set[str], *, max_len: int = C.MAX_REL_PATH_LEN,
    max_suffix: int | None = 999,
) -> str:
    """Suffix exact requested-path duplicates without changing spelling."""
    if remote not in used:
        return remote
    if "/" in remote:
        parent, leaf = remote.rsplit("/", 1)
        prefix = f"{parent}/"
    else:
        leaf = remote
        prefix = ""
    suffix = 1
    while max_suffix is None or suffix <= max_suffix:
        candidate = f"{prefix}{suffix_remote_component(leaf, suffix)}"
        if candidate not in used:
            validate_remote_path(candidate, max_len=max_len)
            return candidate
        suffix += 1
    raise ValueError(f"Cannot resolve remote path collision for {remote}")


def format_spectrum_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes}B"
    if num_bytes < 1048576:
        return f"{(num_bytes + 1023) // 1024}K"
    return f"{num_bytes / 1048576.0:0.1f}M"


def format_manifest_file_size(num_bytes: int) -> str:
    text = format_spectrum_size(num_bytes)
    return text if len(text) <= 6 else f"{(num_bytes + 524288) // 1048576}M"


def format_fixed_ascii(text: str | None, width: int) -> str:
    clean = "" if text is None else text
    clean = _SAFE_DISPLAY.sub("_", clean.upper())
    if len(clean) > width:
        clean = clean[:width]
    return clean.ljust(width, " ")
