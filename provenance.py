"""Fail closed unless the installed Polars pin matches the source release."""

from __future__ import annotations

import base64
import hashlib
import os
import re
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

PINNED_VERSION = "2.1.0"
PINNED_SHA = "7f902bd3ffd27ff82d14278a09a295ff2f7aed92"
RUNTIME_DISTRIBUTIONS = ("polars", "polars-runtime-32")


def upstream_root() -> Path:
    override = os.environ.get("OSI_POLARS_UPSTREAM", "")
    if not override:
        raise RuntimeError("run through gated_run.py")
    return Path(override)


def source_version(root: Path | None = None) -> str:
    text = (root or upstream_root()).joinpath("py-polars", "pyproject.toml").read_text(
        encoding="utf-8"
    )
    match = re.search(r'(?m)^version\s*=\s*"([^"]+)"\s*$', text)
    if match is None:
        raise RuntimeError("source version missing")
    return match.group(1)


def _record_digest(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    encoded = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return "sha256=" + encoded


def verify_record(dist_name: str) -> int:
    dist = distribution(dist_name)
    record = dist.read_text("RECORD")
    if not record:
        raise RuntimeError("missing RECORD")
    checked = 0
    for line in record.splitlines():
        if not line:
            continue
        path_text, file_hash, size_text = (line.split(",") + ["", ""])[:3]
        if not file_hash:
            continue
        payload = dist.locate_file(path_text).read_bytes()
        if _record_digest(payload) != file_hash:
            raise RuntimeError("record hash mismatch")
        if size_text and int(size_text) != len(payload):
            raise RuntimeError("record size mismatch")
        checked += 1
    if checked < 1:
        raise RuntimeError("record checked nothing")
    return checked


def verify_installed() -> dict[str, int | str]:
    root = upstream_root()
    version = source_version(root)
    if version != PINNED_VERSION:
        raise RuntimeError("source version mismatch")
    head = os.environ.get("OSI_POLARS_HEAD", "")
    if head != PINNED_SHA:
        raise RuntimeError("upstream pin was not verified")
    counts: dict[str, int | str] = {"version": version, "sha": head}
    for name in RUNTIME_DISTRIBUTIONS:
        try:
            dist = distribution(name)
        except PackageNotFoundError:
            raise RuntimeError("distribution missing") from None
        if dist.version != PINNED_VERSION:
            raise RuntimeError("installed version mismatch")
        counts[name] = verify_record(name)
    return counts
