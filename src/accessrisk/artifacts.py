"""Validate replay inputs and SHA-256 manifests before exporting views."""

import hashlib
import re
from pathlib import Path

CHECKSUM_LINE = re.compile(r"([0-9a-f]{64}) [ *](\S+)")
PATH_COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
def canonical_parts(name: str) -> list[str]:
    parts = name.split("/")
    if not all(PATH_COMPONENT.fullmatch(part) for part in parts):
        raise ValueError(f"Invalid checksum path: {name!r}")
    return parts


def checked_path(root: Path, name: str) -> Path:
    """Reject symlink components before opening a known project-relative path."""
    path = root
    for part in canonical_parts(name):
        path = path / part
        if path.is_symlink():
            raise ValueError(f"Symlink is not permitted: {path.relative_to(root)}")
    return path


def require_file(root: Path, name: str) -> Path:
    path = checked_path(root, name)
    if not path.is_file():
        raise ValueError(f"Missing regular file: {name}")
    return path


def read_checksums(root: Path, name: str) -> dict[str, str]:
    entries = {}
    for line_number, line in enumerate(
        require_file(root, name).read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line:
            continue
        match = CHECKSUM_LINE.fullmatch(line)
        if match is None:
            raise ValueError(f"Invalid SHA-256 entry in {name}:{line_number}")
        digest, entry = match.groups()
        canonical_parts(entry)
        if entry in entries:
            raise ValueError(f"Duplicate SHA-256 entry for {entry} in {name}:{line_number}")
        entries[entry] = digest
    if not entries:
        raise ValueError(f"No SHA-256 entries in {name}")
    return entries


def sha256(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verify_digest(root: Path, name: str, expected: str, source: str) -> None:
    actual = sha256(require_file(root, name))
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {name} from {source}: {actual} != {expected}")
