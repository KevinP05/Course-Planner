"""Greedy planner: used when no LLM is configured, as a fallback, and as an evaluation baseline.

Each term it takes every course whose prerequisites are met, longest prerequisite chain first,
until the unit cap is reached. Valid by construction, but makes no effort to balance workload.
"""
from functools import lru_cache


def chain_lengths(courses, catalog):
    remaining = set(courses)

    @lru_cache(maxsize=None)
    def depth(code):
        later = [d for d in catalog.dependents(code) if d in remaining]
        return 1 + max((depth(d) for d in later), default=0)

    return {c: depth(c) for c in remaining}


def greedy_plan(student, catalog, terms=None):
    """Returns (assignment aligned with terms, list of courses that could not be placed)."""
    terms = terms or student.terms()
    remaining = set(catalog.needed_courses(student))
    depth = chain_lengths(remaining, catalog)
    done = set(student.completed)
    units_done = catalog.completed_units(student)
    assign = []

    for term in terms:
        def available(code):
            c = catalog.get(code)
            return (c is not None
                    and term["season"] in c["offered"]
                    and units_done >= c.get("min_units_completed", 0)
                    and all(any(p in done for p in g) for g in catalog.prereq_groups(code)))

        candidates = sorted((c for c in remaining if available(c)),
                            key=lambda c: (-depth[c], catalog.is_ge(c), c))
        chosen, used = [], 0
        for code in candidates:
            u = catalog.units(code)
            if used + u <= term["max_units"]:
                chosen.append(code)
                used += u
        assign.append(chosen)
        done.update(chosen)
        units_done += used
        remaining -= set(chosen)

    return assign, sorted(remaining)
