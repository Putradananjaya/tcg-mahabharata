"""Unit tests for src.infrastructure.provenance (CLAUDE.md Aturan 2)."""
import datetime
from pathlib import Path

from src.infrastructure.provenance import run_provenance

REPO_ROOT = Path(__file__).resolve().parent.parent
REQUIRED_KEYS = {
    "git_commit", "git_branch", "git_dirty", "python_version",
    "platform", "library_versions", "timestamp_utc",
}


def test_run_provenance_has_every_required_field():
    record = run_provenance(REPO_ROOT)
    assert REQUIRED_KEYS <= set(record)


def test_timestamp_is_timezone_aware_utc():
    record = run_provenance(REPO_ROOT)
    parsed = datetime.datetime.fromisoformat(record["timestamp_utc"])
    assert parsed.utcoffset() == datetime.timedelta(0)


def test_missing_package_is_recorded_as_none_not_guessed():
    record = run_provenance(REPO_ROOT, packages=("fixture_package_that_does_not_exist",))
    assert record["library_versions"] == {"fixture_package_that_does_not_exist": None}


def test_git_fields_are_none_outside_a_repository(tmp_path):
    record = run_provenance(tmp_path, packages=())
    assert record["git_commit"] is None
    assert record["git_dirty"] is None
