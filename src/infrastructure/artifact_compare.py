"""Value-by-value comparison of a re-run against a stored artifact (Fase LLMTOOLS-0).

Used to check whether another machine reproduces stored simulator results.
Integers, booleans, strings and None must be equal exactly (a bool never
equals an int, and an int never equals a float); floats may differ by at most
`float_abs_tol`, because floating-point results can differ in the last bits
between platforms (e.g. a Wilson lower bound of 0.0 on Apple Silicon is
2.8e-17 on x86-64; see tests/test_winrate.py). Dict keys and list lengths
must match exactly. NaN never matches.
"""
from __future__ import annotations

from dataclasses import dataclass, field

MAX_REPORTED_MISMATCHES = 50   # the count is always complete; only the listed examples are capped


@dataclass
class Comparison:
    """Running totals of one comparison."""

    n_values: int = 0              # leaf values compared (dicts and lists are not counted)
    n_floats: int = 0
    n_floats_exact: int = 0        # floats that are bit-for-bit equal
    max_float_abs_diff: float = 0.0
    n_mismatches: int = 0
    mismatches: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "n_values": self.n_values,
            "n_floats": self.n_floats,
            "n_floats_exact": self.n_floats_exact,
            "max_float_abs_diff": self.max_float_abs_diff,
            "n_mismatches": self.n_mismatches,
            "mismatches_first": self.mismatches,
        }


def _mismatch(result: Comparison, path: str, kind: str, stored, rerun) -> None:
    result.n_mismatches += 1
    if len(result.mismatches) < MAX_REPORTED_MISMATCHES:
        result.mismatches.append({"path": path, "kind": kind, "stored": stored, "rerun": rerun})


def compare_values(stored, rerun, float_abs_tol: float, path: str = "",
                   result: Comparison | None = None) -> Comparison:
    """Compare two JSON-like values recursively and return the totals.

    stored, rerun: values as loaded from JSON (dict, list, str, int, float, bool, None).
    float_abs_tol: largest allowed absolute difference between two floats.
    path: label of this value in mismatch reports, e.g. "rs/search/candidates/3".
    """
    if float_abs_tol < 0:
        raise ValueError("float_abs_tol must be >= 0")
    result = Comparison() if result is None else result

    if isinstance(stored, dict) and isinstance(rerun, dict):
        only_stored, only_rerun = sorted(set(stored) - set(rerun)), sorted(set(rerun) - set(stored))
        if only_stored or only_rerun:
            _mismatch(result, path, "keys", only_stored, only_rerun)
        for key in sorted(set(stored) & set(rerun)):
            compare_values(stored[key], rerun[key], float_abs_tol, f"{path}/{key}", result)
        return result

    if isinstance(stored, list) and isinstance(rerun, list):
        if len(stored) != len(rerun):
            _mismatch(result, path, "length", len(stored), len(rerun))
        for index, (a, b) in enumerate(zip(stored, rerun)):
            compare_values(a, b, float_abs_tol, f"{path}/{index}", result)
        return result

    result.n_values += 1
    if type(stored) is float and type(rerun) is float:
        result.n_floats += 1
        diff = abs(stored - rerun)
        if diff == 0.0:
            result.n_floats_exact += 1
        if diff > result.max_float_abs_diff:
            result.max_float_abs_diff = diff
        if not diff <= float_abs_tol:   # written this way so that NaN is a mismatch
            _mismatch(result, path, "float", stored, rerun)
        return result

    if type(stored) is not type(rerun) or stored != rerun:
        _mismatch(result, path, "value", stored, rerun)
    return result
