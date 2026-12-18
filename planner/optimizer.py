"""Local search that rebalances a valid plan: simulated annealing and hill climbing (baseline).

State:     an assignment (list of course lists, one per term slot)
Neighbors: move one course to another term, or swap two courses between terms
Validity:  every accepted neighbor must pass structural_errors() (prereqs, offerings, caps, standing)
Cost:      weighted sum of workload penalties (lower is better)
"""
import math
import random
from statistics import pvariance

from .validator import structural_errors

DEFAULT_WEIGHTS = {
    "variance": 1.0,   # uneven difficulty between regular semesters
    "overflow": 2.0,   # units above the student's preferred load
    "hard": 3.0,       # more than 2 hard (difficulty >= 4) courses in one term
    "unmixed": 1.0,    # 3+ course semesters that are all-major or all-GE
    "terms": 5.0,      # each term slot used (graduating later)
    "short": 0.5,      # each course placed in summer/winter
}
HARD_DIFFICULTY = 4
MAX_HARD_PER_TERM = 2


def weights_for(student, overrides=None):
    w = dict(DEFAULT_WEIGHTS)
    if student.work_hours >= 20:  # working students care more about load
        w["overflow"] = 4.0
        w["hard"] = 4.0
    if overrides:
        w.update(overrides)
    return w


def terms_used(assign):
    return max((i + 1 for i, t in enumerate(assign) if t), default=0)


def cost(assign, terms, student, catalog, weights):
    used = terms_used(assign)
    regular = [i for i in range(used) if not terms[i]["short"]]
    diffs = [sum(catalog.difficulty(c) for c in assign[i]) for i in regular]

    parts = {
        "variance": pvariance(diffs) if len(diffs) > 1 else 0.0,
        "overflow": sum(max(0, sum(catalog.units(c) for c in assign[i]) - student.preferred_units)
                        for i in regular),
        "hard": sum(max(0, sum(1 for c in t if catalog.difficulty(c) >= HARD_DIFFICULTY) - MAX_HARD_PER_TERM)
                    for t in assign),
        "unmixed": sum(1 for i in regular if len(assign[i]) >= 3 and
                       len({catalog.is_ge(c) for c in assign[i]}) == 1),
        "terms": used,
        "short": sum(len(assign[i]) for i in range(len(assign)) if terms[i]["short"]),
    }
    total = sum(weights[k] * v for k, v in parts.items())
    return total, {k: round(v, 3) for k, v in parts.items()}


def random_neighbor(assign, rng):
    nonempty = [i for i, t in enumerate(assign) if t]
    if not nonempty or len(assign) < 2:
        return None
    i = rng.choice(nonempty)
    j = rng.randrange(len(assign) - 1)
    if j >= i:
        j += 1
    new = [list(t) for t in assign]
    a = rng.randrange(len(new[i]))
    if not new[j] or rng.random() < 0.5:
        new[j].append(new[i].pop(a))                       # move
    else:
        b = rng.randrange(len(new[j]))
        new[i][a], new[j][b] = new[j][b], new[i][a]        # swap
    return new


def _is_valid(assign, terms, student, catalog):
    return not structural_errors(assign, terms, student, catalog)


def simulated_annealing(assign, terms, student, catalog, weights=None, iterations=6000,
                        t_start=10.0, t_end=0.01, seed=0):
    rng = random.Random(seed)
    w = weights or weights_for(student)
    current = [list(t) for t in assign]
    cur_cost, _ = cost(current, terms, student, catalog, w)
    best, best_cost = current, cur_cost
    alpha = (t_end / t_start) ** (1 / iterations)
    temp, accepted, valid_neighbors = t_start, 0, 0

    for _ in range(iterations):
        nb = random_neighbor(current, rng)
        if nb is not None and _is_valid(nb, terms, student, catalog):
            valid_neighbors += 1
            nb_cost, _ = cost(nb, terms, student, catalog, w)
            delta = nb_cost - cur_cost
            if delta <= 0 or rng.random() < math.exp(-delta / temp):
                current, cur_cost = nb, nb_cost
                accepted += 1
                if cur_cost < best_cost:
                    best, best_cost = current, cur_cost
        temp *= alpha

    return best, {"method": "simulated_annealing", "iterations": iterations,
                  "valid_neighbors": valid_neighbors, "accepted": accepted, "best_cost": round(best_cost, 3)}


def hill_climbing(assign, terms, student, catalog, weights=None, restarts=5, patience=800,
                  walk_steps=15, seed=0):
    """First-improvement hill climbing with random restarts (random valid walks from the start plan)."""
    rng = random.Random(seed)
    w = weights or weights_for(student)
    start = [list(t) for t in assign]
    best, (best_cost, _) = start, cost(start, terms, student, catalog, w)
    evaluations = 0

    for r in range(restarts):
        current = [list(t) for t in start]
        if r > 0:
            steps = 0
            for _ in range(walk_steps * 10):
                nb = random_neighbor(current, rng)
                if nb is not None and _is_valid(nb, terms, student, catalog):
                    current, steps = nb, steps + 1
                    if steps >= walk_steps:
                        break
        cur_cost, _ = cost(current, terms, student, catalog, w)
        stale = 0
        while stale < patience:
            nb = random_neighbor(current, rng)
            stale += 1
            if nb is None or not _is_valid(nb, terms, student, catalog):
                continue
            evaluations += 1
            nb_cost, _ = cost(nb, terms, student, catalog, w)
            if nb_cost < cur_cost:
                current, cur_cost, stale = nb, nb_cost, 0
        if cur_cost < best_cost:
            best, best_cost = current, cur_cost

    return best, {"method": "hill_climbing", "restarts": restarts,
                  "evaluations": evaluations, "best_cost": round(best_cost, 3)}


def optimize(assign, terms, student, catalog, method="sa", seed=0, weights=None):
    if method in (None, "", "none"):
        return [list(t) for t in assign], {"method": "none"}
    if method in ("sa", "simulated_annealing"):
        return simulated_annealing(assign, terms, student, catalog, weights=weights, seed=seed)
    if method in ("hc", "hill_climbing"):
        return hill_climbing(assign, terms, student, catalog, weights=weights, seed=seed)
    raise ValueError(f"Unknown optimizer {method!r}; use 'sa', 'hc' or 'none'.")
