"""End-to-end planning: LLM draft -> validate -> repair (<=3) -> optimize -> re-validate -> explain."""
import time
from collections import Counter

from .baseline import greedy_plan
from .llm import LLMError, parse_json
from .optimizer import cost, optimize, terms_used, weights_for
from .prompts import build_explain_messages, build_plan_messages, build_repair_message
from .validator import assignment_from_plan, structural_errors, validate_assignment


def _attempt_record(n, errors):
    return {"attempt": n, "valid": not errors, "counts": dict(Counter(e["type"] for e in errors)),
            "errors": errors[:10]}


def draft_with_llm(student, catalog, llm, style="detailed", max_repairs=3):
    """Returns (assignment or None, info dict)."""
    terms = student.terms()
    messages = build_plan_messages(student, catalog, style)
    info = {"enabled": True, "prompt_style": style, "attempts": 0, "first_try_valid": None,
            "history": [], "error": None, "model": getattr(llm, "model", None)}

    for attempt in range(1, max_repairs + 2):
        info["attempts"] = attempt
        try:
            reply = llm.chat(messages)
        except LLMError as e:
            info["error"] = str(e)
            return None, info
        try:
            plan = parse_json(reply)
            assign, errors = assignment_from_plan(plan, terms)
            errors += validate_assignment(assign, student, catalog, terms)
        except (ValueError, TypeError, AttributeError) as e:
            assign, errors = None, [{"type": "BAD_JSON", "term": None, "course": None,
                                     "message": f"Reply was not valid JSON in the required format ({e})."}]
        info["history"].append(_attempt_record(attempt, errors))
        if attempt == 1:
            info["first_try_valid"] = not errors
        if not errors:
            return assign, info
        messages += [{"role": "assistant", "content": reply or ""}, build_repair_message(errors)]

    info["error"] = f"Plan still invalid after {max_repairs} repair attempts."
    return None, info


def rule_based_reason(i, terms, assign, catalog):
    courses = assign[i]
    later = {c for t in assign[i + 1:] for c in t}
    unlocks = sorted({d for c in courses for d in catalog.dependents(c) if d in later})
    majors = [c for c in courses if not catalog.is_ge(c)]
    ges = [c for c in courses if catalog.is_ge(c)]
    hard = [c for c in courses if catalog.difficulty(c) >= 4]
    parts = [f"{len(majors)} major/math and {len(ges)} GE course(s)"]
    parts.append(f"{len(hard)} hard course(s)" if hard else "no hard courses")
    if unlocks:
        parts.append("unlocks " + ", ".join(unlocks[:4]) + ("…" if len(unlocks) > 4 else ""))
    return "; ".join(parts) + "."


def explain(plan_terms, assign, terms, student, catalog, llm=None):
    reasons = {}
    if llm is not None and getattr(llm, "enabled", False):
        try:
            reasons = parse_json(llm.chat(build_explain_messages(plan_terms, student, catalog), temperature=0.3))
        except (LLMError, ValueError, TypeError):
            reasons = {}
    for i, t in enumerate(plan_terms):
        if t["courses"]:
            t["reason"] = str(reasons.get(t["name"]) or rule_based_reason(i, terms, assign, catalog))
            t["reason_source"] = "llm" if reasons.get(t["name"]) else "rules"


def describe(assign, terms, catalog):
    used = terms_used(assign)
    out = []
    for t, codes in zip(terms[:used], assign[:used]):
        courses = sorted(({"code": c, "title": catalog.get(c)["title"] if catalog.get(c) else "?",
                           "units": catalog.units(c), "difficulty": catalog.difficulty(c),
                           "type": catalog.get(c)["type"] if catalog.get(c) else "?"} for c in codes),
                         key=lambda x: (x["type"] == "ge", x["code"]))
        out.append({**t, "courses": courses, "units": sum(c["units"] for c in courses),
                    "difficulty": sum(c["difficulty"] for c in courses)})
    return out


def generate_plan(student, catalog, llm=None, prompt_style="detailed", optimizer="sa",
                  max_repairs=3, seed=0, do_explain=True, weights=None):
    started = time.perf_counter()
    terms = student.terms()
    w = weights or weights_for(student)
    notes = []

    llm_info = {"enabled": False}
    assign = None
    if llm is not None and getattr(llm, "enabled", False):
        assign, llm_info = draft_with_llm(student, catalog, llm, prompt_style, max_repairs)
    if assign is not None:
        source = "llm"
    else:
        assign, unplaced = greedy_plan(student, catalog, terms)
        source = "baseline_fallback" if llm_info.get("enabled") else "baseline"
        if llm_info.get("enabled"):
            notes.append("The LLM plan could not be validated, so the greedy planner was used instead.")
        if unplaced:
            notes.append("Could not fit: " + ", ".join(unplaced) +
                         ". Try more years, a higher unit limit, or summer/winter terms.")

    before_cost, before_parts = cost(assign, terms, student, catalog, w)
    if structural_errors(assign, terms, student, catalog):
        final, opt_stats = assign, {"method": "skipped (initial plan invalid)"}
    else:
        final, opt_stats = optimize(assign, terms, student, catalog, optimizer, seed=seed, weights=w)
    after_cost, after_parts = cost(final, terms, student, catalog, w)

    errors = validate_assignment(final, student, catalog, terms)
    plan_terms = describe(final, terms, catalog)
    if do_explain:
        explain(plan_terms, final, terms, student, catalog, llm if source == "llm" else None)

    return {
        "student": student.to_dict(),
        "source": source,
        "llm": llm_info,
        "optimizer": {**opt_stats, "weights": w,
                      "cost_before": round(before_cost, 3), "cost_after": round(after_cost, 3),
                      "breakdown_before": before_parts, "breakdown_after": after_parts},
        "valid": not errors,
        "errors": errors,
        "notes": notes,
        "terms": plan_terms,
        "summary": {
            "terms_used": len(plan_terms),
            "planned_units": sum(t["units"] for t in plan_terms),
            "total_units": catalog.completed_units(student) + sum(t["units"] for t in plan_terms),
            "graduation_term": plan_terms[-1]["name"] if plan_terms else None,
        },
        "runtime_ms": round((time.perf_counter() - started) * 1000, 1),
    }
