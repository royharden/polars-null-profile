"""Verify the Polars reference and run the check under a Linux network filter."""

from __future__ import annotations

import os
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parent
EXPECTED_SHA = "7f902bd3ffd27ff82d14278a09a295ff2f7aed92"


def isolate(upstream: Path) -> None:
    home = BUILD / ".local" / "home"
    tmp = BUILD / ".local" / "tmp"
    home.mkdir(parents=True, exist_ok=True)
    tmp.mkdir(parents=True, exist_ok=True)
    kept = {
        key: os.environ[key]
        for key in ("PATH", "LANG", "LC_ALL")
        if key in os.environ
    }
    os.environ.clear()
    os.environ.update(kept)
    os.environ["HOME"] = str(home)
    os.environ["TMPDIR"] = str(tmp)
    os.environ["TEMP"] = str(tmp)
    os.environ["TMP"] = str(tmp)
    os.environ["XDG_CACHE_HOME"] = str(tmp / "cache")
    os.environ["XDG_CONFIG_HOME"] = str(home / "config")
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["PYTHONNOUSERSITE"] = "1"
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    os.environ["POLARS_MAX_THREADS"] = "1"
    os.environ["OSI_POLARS_UPSTREAM"] = str(upstream)


def _git(upstream: Path, *args: str) -> str:
    import subprocess

    completed = subprocess.run(
        ["git", "-C", str(upstream), *args],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if completed.returncode != 0 or completed.stderr:
        raise RuntimeError("upstream pin command failed")
    return completed.stdout.strip()


def confirm_source_pin(upstream: Path) -> None:
    if _git(upstream, "rev-parse", "HEAD") != EXPECTED_SHA:
        raise RuntimeError("upstream pin mismatch")
    os.environ["OSI_POLARS_HEAD"] = EXPECTED_SHA


def main() -> int:
    if sys.platform != "linux" or len(sys.argv) < 2:
        print('{"error":"CHECKER_ERROR"}')
        return 2
    source = os.environ.get("POLARS_SOURCE")
    if not source:
        raise RuntimeError("set POLARS_SOURCE to the pinned checkout")
    upstream = Path(source).resolve(strict=True)
    isolate(upstream)
    os.chdir(BUILD)
    # Isolated mode does not put this directory on sys.path.
    sys.path.insert(0, str(BUILD))
    confirm_source_pin(upstream)
    from network_gate import verify_tree

    verify_tree()
    os.execv(sys.executable, [sys.executable, "-I", "-B", *sys.argv[1:]])
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        print('{"error":"CHECKER_ERROR"}')
        sys.exit(2)
