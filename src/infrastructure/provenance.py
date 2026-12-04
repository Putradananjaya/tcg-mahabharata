"""Run provenance for experiment artifacts (CLAUDE.md Aturan 2).

Every artifact in results/ must record the master seed, git commit hash,
library versions, and a timestamp. Seeds are recorded by each experiment
itself; this module collects everything else in one consistent shape.
"""
from __future__ import annotations

import datetime
import platform
import subprocess
from importlib import metadata
from pathlib import Path

DEFAULT_PACKAGES = ("numpy", "matplotlib")


def _git(args: list, cwd: Path):
    """Run a git command and return its stripped stdout, or None if git fails."""
    try:
        completed = subprocess.run(
            ["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return completed.stdout.strip()


def run_provenance(repo_root: Path, packages: tuple = DEFAULT_PACKAGES) -> dict:
    """Collect git commit, branch, dirty flag, Python/library versions and a UTC timestamp.

    git_dirty is True when TRACKED files have uncommitted changes, meaning the
    recorded commit hash does not fully describe the code that produced the
    artifact. Untracked files (e.g. earlier outputs in results/) are ignored.
    Any value that cannot be determined is recorded as None, never guessed.
    """
    status = _git(["status", "--porcelain", "--untracked-files=no"], repo_root)
    library_versions = {}
    for package in packages:
        try:
            library_versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            library_versions[package] = None

    return {
        "git_commit": _git(["rev-parse", "HEAD"], repo_root),
        "git_branch": _git(["rev-parse", "--abbrev-ref", "HEAD"], repo_root),
        "git_dirty": None if status is None else bool(status),
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "library_versions": library_versions,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }


def last_commit_touching(repo_root: Path, relative_path: str):
    """Hash of the last commit that modified relative_path, or None if unknown."""
    return _git(["log", "-1", "--format=%H", "--", relative_path], repo_root) or None
