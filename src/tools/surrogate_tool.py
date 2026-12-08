"""The surrogate as a tool of src/tools/interface.py (Fase LLMTOOLS-2, spec 6).

Used by the LLMTOOLS-3 runner only if the gate passed. The text gives the
predicted win rate of the 6 cross-faction cells (same order and wording as
the measured feedback in src/agents_llm/prompts.py) and the predicted largest
deviation, labelled with the mean error X measured at the gate.
"""
from __future__ import annotations

import numpy as np

from src.simulator.fitness import BOUNDS
from src.surrogate.llmtools_data import CELL_KEYS
from src.surrogate.llmtools_models import d_hat

TOOL_NAME = "surrogate"
PARAMETER_ORDER = tuple(sorted(BOUNDS))      # the column order of the training data


def theta_row(theta: dict) -> np.ndarray:
    return np.array([[float(theta[k]) for k in PARAMETER_ORDER]])


class SurrogateTool:
    """Wraps a fitted model with `predict_cells(X) -> (n, 6)` win rates in percent."""

    name = TOOL_NAME

    def __init__(self, model, mean_error_pp: float):
        self.model = model
        self.mean_error_pp = float(mean_error_pp)

    def describe(self, anchor_theta: dict, candidate_theta: dict) -> str:
        cells = self.model.predict_cells(np.vstack([theta_row(anchor_theta), theta_row(candidate_theta)]))
        before, after = cells[0], cells[1]
        d_before, d_after = d_hat(cells)
        lines = [f"SURROGATE MODEL (prediction, mean error +/- {self.mean_error_pp:.1f} pp on held-out designs). "
                 "Values: anchor -> candidate.",
                 "Predicted win rate:"]
        for key, b, a in zip(CELL_KEYS, before, after):
            row, col = key.split("_vs_")
            lines.append(f"- {row} vs {col}: {b:.1f}% -> {a:.1f}%")
        lines.append(f"Predicted largest deviation from 50%: {d_before:.1f} -> {d_after:.1f} points.")
        return "\n".join(lines)
