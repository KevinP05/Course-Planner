"""Prompt construction. 'detailed' is our prompt; 'basic' is the comparison baseline for evaluation."""
import json

SYSTEM = ("You are an academic planning assistant for the Computer Science department at "
          "California State University, Fullerton. You produce semester-by-semester course plans "
          "and always reply with a single JSON object and nothing else.")

OUTPUT_FORMAT = ('{"terms": [{"term": "<exact term name>", "courses": ["<course code>", ...]}, ...]}')


def relevant_courses(student, catalog):
    """Only send what matters: remaining requirements plus elective options (keeps the prompt small)."""
    done = set(student.completed)
    options = catalog.elective_options(student.concentration)
    codes = [c for g in catalog.unmet_groups(student.concentration, done) for c in g]
    codes += [c for c in options if c not in done]
    return list(dict.fromkeys(codes))


def _course_line(code, catalog):
    c = catalog.get(code)
    groups = catalog.prereq_groups(code)
    prereq = " AND ".join("(" + " OR ".join(g) + ")" if len(g) > 1 else g[0] for g in groups) or "none"
    extra = f" | needs {c['min_units_completed']}+ units completed first" if c.get("min_units_completed") else ""
    return (f"{code} | {c['title']} | {c['units']} units | difficulty {c.get('difficulty', 3)}/5 | "
            f"type {c['type']} | offered {','.join(c['offered'])} | prereqs: {prereq}{extra}")


def _term_lines(terms):
    return "\n".join(f"- {t['name']} (max {t['max_units']} units{', short term' if t['short'] else ''})"
                     for t in terms)


def build_plan_messages(student, catalog, style="detailed"):
    terms = student.terms()
    conc = catalog.concentration(student.concentration)
    completed = ", ".join(student.completed) or "none"

    if style == "basic":
        user = (f"Make a semester-by-semester plan for a CSUF Computer Science student "
                f"({conc['name']} concentration) who has completed: {completed}.\n"
                f"Use these term names:\n{_term_lines(terms)}\n\n"
                f"Reply with JSON only in this format: {OUTPUT_FORMAT}")
        return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]

    elective_text = "\n".join(
        f"- {g['name']}: the student needs {g['choose']} in total from: {', '.join(g['options'])}"
        f" (already has: {', '.join(got) or 'none'})"
        for g, got in catalog.match_electives(student.concentration, set(student.completed)))
    required =[g[0] if len(g) == 1 else "one of (" + " or ".join(g) + ")"
                for g in catalog.unmet_groups(student.concentration, set(student.completed))]
    catalog_text = "\n".join(_course_line(c, catalog) for c in relevant_courses(student, catalog))
    prefs = ", ".join(student.elective_preferences) or "none stated"

    user = f"""Create a course plan for this student.

STUDENT
- Concentration: {conc['name']}
- Completed courses: {completed}
- Units already completed (incl. transfer): {catalog.completed_units(student)}
- Preferred units per regular semester: {student.preferred_units} (hard maximum {student.max_units})
- Works {student.work_hours} hours per week
- Elective interests: {prefs}

AVAILABLE TERMS (use these exact names; you may leave terms empty)
{_term_lines(terms)}

COURSES (code | title | units | difficulty | type | seasons offered F=Fall S=Spring W=Winter Su=Summer | prerequisites)
{catalog_text}

REQUIREMENTS
- Schedule ALL of these remaining required courses: {', '.join(required)}
- Also schedule enough electives to meet each elective requirement (a course counts toward only one):
{elective_text}
- Total units (completed + planned) must reach at least {catalog.total_units_required()}.

HARD RULES
1. A course may only be scheduled in a term AFTER every prerequisite is completed (never in the same term).
2. Never exceed a term's max units.
3. Only schedule a course in a season listed in its "offered" field.
4. Respect "needs N+ units completed first" (count units from completed and earlier terms).
5. Do not repeat a completed course or schedule any course twice.
6. Use only course codes from the list above.

WORKLOAD GOALS
- Mix GE and major courses each semester instead of all-GE or all-major terms.
- At most 2 courses with difficulty 4 or 5 per term.
- Keep each regular semester near {student.preferred_units} units and spread difficulty evenly.
- Start long prerequisite chains early so graduation is not delayed.

Reply with JSON only, in exactly this format:
{OUTPUT_FORMAT}"""
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def build_repair_message(errors, limit=25):
    lines = "\n".join(f"- [{e['type']}] {e['message']}" for e in errors[:limit])
    more = f"\n(and {len(errors) - limit} more)" if len(errors) > limit else ""
    return {"role": "user", "content": (
        "Your plan breaks these rules:\n" + lines + more +
        "\n\nFix every problem and return the COMPLETE corrected plan as JSON only, same format.")}


def build_explain_messages(plan_terms, student, catalog):
    summary = [{"term": t["name"], "courses": [f"{c['code']} ({c['title']}, difficulty {c['difficulty']})"
                                                for c in t["courses"]], "units": t["units"]}
               for t in plan_terms if t["courses"]]
    user = (f"Here is a validated course plan for a CSUF CS student "
            f"({catalog.concentration(student.concentration)['name']}, works {student.work_hours} hrs/week):\n"
            f"{json.dumps(summary, indent=1)}\n\n"
            "For each term write ONE short sentence (max 30 words) explaining why this set of courses makes "
            "sense: prerequisites it unlocks and how the workload is balanced. Do not suggest changes. "
            'Reply with JSON only: {"<term name>": "<sentence>", ...}')
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]
