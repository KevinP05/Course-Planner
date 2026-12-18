"""Rule-based validator. The LLM proposes; this module decides whether a plan is legal.

A plan is {"terms": [{"term": "Fall 2027", "courses": ["CPSC 120", ...]}, ...]}.
Internally we use an "assignment": a list of course lists aligned with student.terms().
"""


def _err(kind, term, course, message):
    return {"type": kind, "term": term, "course": course, "message": message}


def assignment_from_plan(plan, terms):
    """Convert plan JSON to an assignment aligned with `terms`. Returns (assign, errors)."""
    index = {t["name"].lower(): i for i, t in enumerate(terms)}
    assign = [[] for _ in terms]
    errors = []
    for entry in (plan or {}).get("terms", []) or []:
        name = str(entry.get("term", "")).strip()
        courses = [str(c).strip() for c in entry.get("courses", []) or [] if str(c).strip()]
        i = index.get(name.lower())
        if i is None:
            if courses:
                allowed = ", ".join(t["name"] for t in terms)
                errors.append(_err("UNKNOWN_TERM", name, None,
                                   f"'{name}' is not an allowed term. Use only: {allowed}."))
            continue
        assign[i].extend(courses)
    return assign, errors


def plan_from_assignment(assign, terms):
    return {"terms": [{"term": t["name"], "courses": list(cs)} for t, cs in zip(terms, assign) if cs]}


def structural_errors(assign, terms, student, catalog):
    """Prerequisites, offerings, unit caps, class standing, duplicates, unknown codes."""
    errors = []
    done = set(student.completed)
    seen = set(student.completed)
    units_done = catalog.completed_units(student)

    for term, courses in zip(terms, assign):
        name, term_units, added = term["name"], 0, []
        for code in courses:
            course = catalog.get(code)
            if course is None:
                errors.append(_err("UNKNOWN_COURSE", name, code, f"{code} is not in the catalog."))
                continue
            if code in seen:
                where = "already completed" if code in student.completed else "scheduled more than once"
                errors.append(_err("DUPLICATE", name, code, f"{code} is {where}."))
                continue
            seen.add(code)
            added.append(code)
            term_units += course["units"]

            if term["season"] not in course["offered"]:
                errors.append(_err("NOT_OFFERED", name, code,
                                   f"{code} is not offered in {name.split()[0]} (offered: {', '.join(course['offered'])})."))
            for group in catalog.prereq_groups(code):
                if not any(p in done for p in group):
                    need = " or ".join(group)
                    errors.append(_err("PREREQ", name, code,
                                       f"{code} requires {need} to be completed in an EARLIER term."))
            min_units = course.get("min_units_completed", 0)
            if units_done < min_units:
                errors.append(_err("STANDING", name, code,
                                   f"{code} needs {min_units} completed units; only {units_done} done before {name}."))

        if term_units > term["max_units"]:
            errors.append(_err("UNIT_CAP", name, None,
                               f"{name} has {term_units} units; the limit is {term['max_units']}."))
        done.update(added)
        units_done += term_units
    return errors


def requirement_errors(assign, student, catalog):
    """Degree requirements: required courses, elective count, total units."""
    errors = []
    planned = {c for term in assign for c in term if catalog.get(c)}
    have = set(student.completed) | planned

    for group in catalog.unmet_groups(student.concentration, have):
        what = group[0] if len(group) == 1 else "one of " + " / ".join(group)
        errors.append(_err("MISSING_REQUIREMENT", None, group[0], f"Required course {what} is not in the plan."))

    for g, got in catalog.match_electives(student.concentration, have):
        if len(got) < g["choose"]:
            errors.append(_err("ELECTIVES_SHORT", None, None,
                               f"{g['name']}: need {g['choose']} from {', '.join(g['options'])}; plan has {len(got)}."))

    total = catalog.completed_units(student) + sum(catalog.units(c) for c in planned - set(student.completed))
    need = catalog.total_units_required()
    if total < need:
        errors.append(_err("TOTAL_UNITS", None, None, f"Plan reaches {total} units; {need} are required."))
    return errors


def validate_assignment(assign, student, catalog, terms=None):
    terms = terms or student.terms()
    return structural_errors(assign, terms, student, catalog) + requirement_errors(assign, student, catalog)


def validate(plan, student, catalog):
    terms = student.terms()
    assign, errors = assignment_from_plan(plan, terms)
    return errors + validate_assignment(assign, student, catalog, terms)
