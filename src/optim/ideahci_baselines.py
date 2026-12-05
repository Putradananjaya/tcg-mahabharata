"""Non-LLM baselines for Fase IDEAHCI-2 (docs/FASE_IDEAHCI_2_SPEC.md 2.2-2.5).

Three proposal generators, all under the protocol the LLM designer uses
(spec section 1):

- ``rs``    random search: every parameter uniform within its bounds.
- ``rls``   random local search: the designer's interface without the LLM.
            From the best-so-far anchor (start included), change k parameters,
            k uniform in {1..max_changes}, each to a different value drawn
            uniformly within its bounds.
- ``nsga2`` NSGA-II on (max_cell_deviation_pp, parity_score): population of
            pop_size = SMART_START + random lore-feasible candidates, then
            generations of pop_size offspring; E9's operators (binary
            tournament on rank then crowding, uniform crossover, Gaussian
            mutation) and src.optim.nsga2's sorting and crowding functions.

Shared rules:
- One evaluation = ``evaluate(theta, n_feedback, run_seed)``, the same
  evaluation seed for every candidate of the run (common random numbers).
  The start is evaluated once and does not count toward the budget.
- Lore-infeasible candidates are redrawn, never simulated, never counted
  (spec decision 2). Redraws are recorded per candidate; at ``max_draws``
  redraws for one candidate the run stops with stop_reason
  ``draw_limit_reached`` -- no substitute value.
- Stop as soon as a candidate is lore-feasible and balanced (the designer's
  ``is_accepted``), or when the budget is used up.
- The output is picked among the candidates only (never the start) with the
  designer's ``select_best``; ``select_within_budget`` picks among the first
  ``budget`` candidates, which is the run a smaller budget would have made,
  because each candidate depends only on the RNG and on earlier candidates.
- Each run draws from its own ``random.Random(rng_seed)``. src.optim.ga's
  operators use the global ``random`` module, which the simulator re-seeds
  for every game (``seed_everything``), so they are re-implemented here on
  the run's own generator with the same logic.
- A candidate identical to an earlier one is evaluated again and counts, as
  a repeated LLM proposal does.
"""
from __future__ import annotations

import random

from src.agents_llm.balance_designer import (
    MAX_CHANGES,
    N_FEEDBACK,
    changed_parameters,
    is_accepted,
    select_best,
)
from src.constraints.lore import feasibility_report
from src.optim.nsga2 import crowding_distance, fast_non_dominated_sort
from src.simulator.fitness import BOUNDS

ARMS = ("rs", "rls", "nsga2")
NSGA2_POP_SIZE = 10            # spec 2.4
CROSSOVER_SWAP_PROB = 0.5      # src.optim.ga.crossover
MUTATION_RATE = 0.15           # src.optim.ga.mutate
MUTATION_STEP_FRACTION = 0.1   # src.optim.ga.mutate: sd = 10% of the parameter's range
DEFAULT_MAX_DRAWS = 100_000    # redraw limit per candidate (spec 2.5)
DEFAULT_LOG_EVERY = 10         # progress line every this many evaluations


class DrawLimitReached(Exception):
    """No lore-feasible candidate within max_draws redraws."""


# ---------------------------------------------------------------- operators

def _keys(bounds: dict) -> list:
    return sorted(bounds)


def random_theta(rng: random.Random, bounds: dict) -> dict:
    """Every parameter uniform (integer) within its bounds."""
    return {key: rng.randint(*bounds[key]) for key in _keys(bounds)}


def local_move(rng: random.Random, anchor: dict, bounds: dict, max_changes: int) -> dict:
    """Change k ~ U{1..max_changes} distinct parameters to different in-bounds values."""
    k = rng.randint(1, max_changes)
    theta = dict(anchor)
    for key in rng.sample(_keys(bounds), k):
        low, high = bounds[key]
        value = rng.randint(low, high - 1)
        if value >= anchor[key]:
            value += 1  # uniform over the other values of the range
        theta[key] = value
    return theta


def uniform_crossover(rng: random.Random, parent1: dict, parent2: dict, bounds: dict) -> tuple:
    """src.optim.ga.crossover on the run's own generator."""
    child1, child2 = {}, {}
    for key in _keys(bounds):
        if rng.random() < CROSSOVER_SWAP_PROB:
            child1[key], child2[key] = parent1[key], parent2[key]
        else:
            child1[key], child2[key] = parent2[key], parent1[key]
    return child1, child2


def gaussian_mutation(rng: random.Random, theta: dict, bounds: dict) -> dict:
    """src.optim.ga.mutate on the run's own generator."""
    mutated = dict(theta)
    for key in _keys(bounds):
        low, high = bounds[key]
        if rng.random() < MUTATION_RATE:
            step = int(rng.gauss(0, (high - low) * MUTATION_STEP_FRACTION))
            mutated[key] = max(low, min(high, mutated[key] + step))
    return mutated


def tournament_select(rng: random.Random, n: int, ranks: dict, crowding: dict) -> int:
    """src.optim.nsga2.tournament_select on the run's own generator."""
    a, b = rng.sample(range(n), 2)
    if ranks[a] != ranks[b]:
        return a if ranks[a] < ranks[b] else b
    return a if crowding[a] > crowding[b] else b


def _ranks_and_crowding(objs: list) -> tuple:
    ranks, crowding = {}, {}
    for rank, front in enumerate(fast_non_dominated_sort(objs)):
        distance = crowding_distance(front, objs)
        for idx in front:
            ranks[idx] = rank
            crowding[idx] = distance[idx]
    return ranks, crowding


def _survivors(objs: list, pop_size: int) -> list:
    """NSGA-II environmental selection (as in E9): whole fronts, last one by crowding."""
    chosen = []
    for front in fast_non_dominated_sort(objs):
        if len(chosen) + len(front) <= pop_size:
            chosen.extend(front)
        else:
            distance = crowding_distance(front, objs)
            chosen.extend(sorted(front, key=lambda idx: distance[idx], reverse=True)[:pop_size - len(chosen)])
            break
    return chosen


def objectives(record: dict) -> tuple:
    """NSGA-II objectives, both minimized."""
    evaluation = record["evaluation"]
    return (evaluation["max_cell_deviation_pp"], evaluation["parity_score"])


# ---------------------------------------------------------------- run

class _Run:
    """Bookkeeping shared by the three arms."""

    def __init__(self, evaluate, run_seed, n_feedback, budget, max_draws, lore_check, log, log_every):
        self.evaluate, self.run_seed, self.n_feedback = evaluate, run_seed, n_feedback
        self.budget, self.max_draws, self.lore_check, self.log = budget, max_draws, lore_check, log
        self.log_every = log_every
        self.candidates = []
        self.stop_reason = None

    def draw_feasible(self, propose) -> tuple:
        for draws in range(1, self.max_draws + 1):
            theta = propose()
            report = self.lore_check(theta)
            if report["feasible"]:
                return theta, report, draws
        raise DrawLimitReached

    def add(self, theta: dict, report: dict, draws: int, **extra) -> dict:
        record = {"iteration": len(self.candidates) + 1, "theta": theta, "draws": draws,
                  "lore": report, "evaluation": self.evaluate(theta, self.n_feedback, self.run_seed),
                  "usable": True, **extra}
        self.candidates.append(record)
        if is_accepted(record):
            self.stop_reason = "accepted"
        elif len(self.candidates) >= self.budget:
            self.stop_reason = "budget_exhausted"
        if self.log and (record["iteration"] % self.log_every == 0 or self.done):
            best = select_best(self.candidates)
            self.log(f"    eval {record['iteration']:>3}/{self.budget}: best so far "
                     f"{best['evaluation']['max_cell_deviation_pp']:.2f}pp (in-loop, n={self.n_feedback}/cell)")
        return record

    @property
    def done(self) -> bool:
        return self.stop_reason is not None


def _run_rs(run: _Run, rng: random.Random, bounds: dict, **_) -> None:
    while not run.done:
        theta, report, draws = run.draw_feasible(lambda: random_theta(rng, bounds))
        run.add(theta, report, draws)


def _run_rls(run: _Run, rng: random.Random, bounds: dict, start: dict, max_changes: int, **_) -> None:
    while not run.done:
        anchor = select_best([start] + run.candidates)
        theta, report, draws = run.draw_feasible(lambda: local_move(rng, anchor["theta"], bounds, max_changes))
        changes = changed_parameters(theta, anchor["theta"])
        run.add(theta, report, draws, anchor_iteration=anchor["iteration"],
                changes=changes, n_changes=len(changes))


def _run_nsga2(run: _Run, rng: random.Random, bounds: dict, start: dict, pop_size: int, **_) -> None:
    population = [start]  # its evaluation is the free start evaluation
    while len(population) < pop_size and not run.done:
        theta, report, draws = run.draw_feasible(lambda: random_theta(rng, bounds))
        population.append(run.add(theta, report, draws, generation=0))
    generation = 0
    while not run.done:
        generation += 1
        ranks, crowding = _ranks_and_crowding([objectives(r) for r in population])
        pending = []

        def child():
            if not pending:
                i1 = tournament_select(rng, len(population), ranks, crowding)
                i2 = tournament_select(rng, len(population), ranks, crowding)
                c1, c2 = uniform_crossover(rng, population[i1]["theta"], population[i2]["theta"], bounds)
                pending.extend([gaussian_mutation(rng, c1, bounds), gaussian_mutation(rng, c2, bounds)])
            return pending.pop(0)

        offspring = []
        while len(offspring) < pop_size and not run.done:
            theta, report, draws = run.draw_feasible(child)
            offspring.append(run.add(theta, report, draws, generation=generation))
        combined = population + offspring
        population = [combined[i] for i in _survivors([objectives(r) for r in combined], pop_size)]


_ARM_FUNCTIONS = {"rs": _run_rs, "rls": _run_rls, "nsga2": _run_nsga2}


def run_baseline(arm: str, theta_start: dict, evaluate, run_seed: int, rng_seed: int, budget: int,
                 n_feedback: int = N_FEEDBACK, max_changes: int = MAX_CHANGES,
                 pop_size: int = NSGA2_POP_SIZE, max_draws: int = DEFAULT_MAX_DRAWS,
                 bounds: dict = BOUNDS, lore_check=feasibility_report, log=None,
                 log_every: int = DEFAULT_LOG_EVERY) -> dict:
    """Run one baseline arm under the spec's protocol and return its full record.

    evaluate(theta, n_per_cell, base_seed) -> evaluate_theta-style dict (needs at
    least max_cell_deviation_pp, parity_score, balanced). Final validation of the
    pick is the runner's job (it differs between the @10 and @100 picks).
    """
    if arm not in _ARM_FUNCTIONS:
        raise ValueError(f"unknown arm {arm!r}; expected one of {ARMS}")
    if any(high <= low for low, high in bounds.values()):
        raise ValueError("every parameter needs at least two values")
    rng = random.Random(rng_seed)
    start_report = lore_check(theta_start)
    start = {"iteration": 0, "theta": dict(theta_start), "lore": start_report, "usable": True,
             "evaluation": evaluate(theta_start, n_feedback, run_seed)}
    run = _Run(evaluate, run_seed, n_feedback, budget, max_draws, lore_check, log, log_every)
    try:
        _ARM_FUNCTIONS[arm](run, rng, bounds, start=start, max_changes=max_changes, pop_size=pop_size)
    except DrawLimitReached:
        run.stop_reason = "draw_limit_reached"
    selected = select_best(run.candidates)
    return {
        "arm": arm, "budget": budget, "run_seed": run_seed, "eval_seed": run_seed, "rng_seed": rng_seed,
        "n_feedback": n_feedback, "max_changes": max_changes if arm == "rls" else None,
        "pop_size": pop_size if arm == "nsga2" else None, "max_draws": max_draws,
        "start": start, "candidates": run.candidates, "n_evaluations": len(run.candidates),
        "stop_reason": run.stop_reason,
        "selected_iteration": selected["iteration"] if selected else None,
        "selected_theta": selected["theta"] if selected else None,
    }


def select_within_budget(record: dict, budget: int):
    """The candidate a run with this smaller budget would have output (None if none)."""
    return select_best([c for c in record["candidates"] if c["iteration"] <= budget])
