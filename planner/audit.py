"""Import a CSUF Titan Degree Audit (TDA) so the planner continues from where the student is.

Privacy: the PDF is parsed in memory and never written to disk. The student ID / job ID are never read.

Steps
1. extract_text(pdf)          -> plain text (pypdf)
2. parse_audit_text(text)     -> header info, requirement blocks ([TAG] sections), course attempts
3. audit_to_profile(audit)    -> Student fields for the planner + a readable report for the UI
"""
import io
import math
import re

from .student import SEASON_NAMES, Student

TERM_PREFIX = {"FA": "F", "SP": "S", "SS": "Su", "SU": "Su", "WI": "W"}
FLAGS = {"IP", "PL", "RP", ">X", ">D", ">R", ">S", ">-"}
GRADE_RE = re.compile(r"^(?:[A-DF][+-]?|CR|NC|WU|W|IC|I|RD|AU)$")
PASS_RE = re.compile(r"^(?:[A-D][+-]?|CR)$")
COURSE_RE = re.compile(r"^\s*(FA|SP|SS|SU|WI)(\d{2})\s+([A-Z]{2,5})\s+(\d{3}[A-Z]{0,2})\s+(\d+\.\d)\s*(.*)$")
TAKE_CONT_RE = re.compile(r"^\s*[A-Z]{2,5}\s+\d{3}[A-Z]{0,2}\s*(?:[,(]|\s|$)")
TAG_RE = re.compile(r"\[([^\]]+)\]")

# Section headings that have no [TAG] of their own.
KEYWORD_BLOCKS = [
    ("CULTURAL DIVERSITY REQUIREMENT", "Z"),
    ("GENERAL EDUCATION UPPER DIVISION", "GE-UD"),
    ("GENERAL EDUCATION UNITS", "GE-UNITS"),
    ("COURSES NOT SPECIFICALLY APPLIED", "UNAPPLIED"),
    ("UPPER-DIVISION BACCALAUREATE WRITING", "UDWR"),
    ("GRADE POINT AVERAGE REQUIREMENTS", "GPA"),
    ("UNIT / GPA ADJUSTMENTS", "ADJUSTMENTS"),
    ("SUMMARY OF UNITS", "SUMMARY"),
]

# Audit requirement tag -> planner placeholder slot.
TAG_TO_SLOT = {
    "ORAL COMM": "GE A1", "WRITTEN COMM": "GE A2", "PHY SCI": "GE B1", "LAB": "GE B3",
    "ARTS": "GE C1", "HUMS": "GE C2", "EXPA": "GE C3", "SOC SCI": "GE D1", "HIST1": "GE D2",
    "ETHNIC STUDIES": "GE F", "Z": "GE Z", "POLSC1": "GE GOV",
}
SCIENCE_TAG, SCIENCE_UNITS = "CPSCSCIENCE", 12
FRIENDLY = {
    "CPSCLD": "Lower-division core", "CPSCUD": "Upper-division core", "CPSCMATH": "Math",
    "CPSCSCIENCE": "Science & math electives", "CPCYREQ": "Concentration required courses",
    "CPSC-ELECT": "Concentration elective (pick from)",
}


# ---------------------------------------------------------------- extraction / parsing
def extract_text(pdf):
    """pdf: path or bytes."""
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(pdf) if isinstance(pdf, (bytes, bytearray)) else pdf)
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def parse_course_line(line):
    m = COURSE_RE.match(line)
    if not m:
        return None
    prefix, yy, subject, number, units, rest = m.groups()
    tokens = rest.split()
    grade, flags, i = None, [], 0
    if tokens and tokens[0] not in FLAGS and GRADE_RE.match(tokens[0]):
        grade, i = tokens[0], 1
    while i < len(tokens) and tokens[i] in FLAGS:
        flags.append(tokens[i])
        i += 1

    if ">X" in flags:
        status = "forgiven"          # grade forgiveness: attempt removed from units/GPA
    elif "IP" in flags:
        status = "in_progress"
    elif "PL" in flags:
        status = "planned"
    elif grade and PASS_RE.match(grade):
        status = "passed"
    elif grade:
        status = "failed"
    else:
        status = "unknown"

    season, year = TERM_PREFIX[prefix], 2000 + int(yy)
    return {"code": f"{subject} {number}", "season": season, "year": year,
            "term": f"{SEASON_NAMES[season]} {year}", "units": float(units), "grade": grade,
            "flags": flags, "status": status, "title": " ".join(tokens[i:])}


def parse_take(text):
    """'CPSC 315,332,471(FA06 or after),481 MATH 335' -> ['CPSC 315', 'CPSC 332', ...]"""
    text = re.sub(r"\([^)]*\)", "", text)
    subject, codes = None, []
    for tok in re.findall(r"\b[A-Z]{2,5}\b|\b\d{3}[A-Z]{0,2}\b", text):
        if tok[0].isdigit():
            if subject:
                codes.append(f"{subject} {tok}")
        else:
            subject = tok
    return list(dict.fromkeys(codes))


def _is_page_chrome(line):
    return "My Audit - Audit Results Tab" in line or line.strip().startswith("https://")


def parse_audit_text(text):
    lines = [l for l in text.splitlines() if not _is_page_chrome(l)]
    audit = {"name": None, "program": None, "catalog_year": None, "expected_graduation": None,
             "units_earned": None, "blocks": [], "attempts": []}

    for line in lines[:15]:
        s = line.strip()
        if audit["name"] is None and re.fullmatch(r"[A-Za-z'\- ]+,\s*[A-Za-z'\- .]+", s):
            audit["name"] = s
        if audit["program"] is None and "BACHELOR OF" in s.upper():
            audit["program"] = s
        if audit["catalog_year"] is None:
            m = re.search(r"\b(Fall|Spring|Summer|Winter) (\d{4})\b", s)
            if m and re.search(r"\d{2}/\d{2}/\d{4}", s):
                audit["catalog_year"] = m.group(0)
                g = re.search(r"\b(\d{2}/\d{2}/\d{2})(?!\d)", s)   # 2-digit-year date = graduation date
                audit["expected_graduation"] = g.group(1) if g else None
    m = re.search(r"EARNED:\s*([\d.]+)\s*UNITS", text)
    audit["units_earned"] = float(m.group(1)) if m else None

    # --- requirement blocks (everything before the chronological course history)
    history_start = next((i for i, l in enumerate(lines) if "COURSEWORK FROM" in l.upper()), len(lines))
    block, in_take = None, False

    def new_block(tag):
        b = {"tag": tag, "waived": False, "courses": [], "take": []}
        audit["blocks"].append(b)
        return b

    for line in lines[:history_start]:
        upper = line.upper()
        course = parse_course_line(line)
        if in_take and block is not None and not course and TAKE_CONT_RE.match(line):
            block["take"] += parse_take(line)
            continue
        in_take = False

        keyword = next((tag for kw, tag in KEYWORD_BLOCKS if kw in upper), None)
        tags = TAG_RE.findall(line)
        if keyword:
            block = new_block(keyword)
        elif tags and not course:
            block = new_block(tags[-1].strip())
        if block is None:
            continue
        if "WAIVED" in upper:
            block["waived"] = True
        if course:
            block["courses"].append(course)
        elif "TAKE==>" in line:
            block["take"] += parse_take(line.split("TAKE==>", 1)[1])
            in_take = True

    # --- chronological history: one line per attempt
    for line in lines[history_start:]:
        course = parse_course_line(line)
        if course:
            audit["attempts"].append(course)
    if not audit["attempts"]:   # fall back to courses listed under requirements
        seen = set()
        for b in audit["blocks"]:
            for c in b["courses"]:
                key = (c["code"], c["term"])
                if key not in seen:
                    seen.add(key)
                    audit["attempts"].append(c)
    return audit


def looks_like_audit(audit):
    return bool(audit["attempts"]) and (audit["program"] is not None or audit["units_earned"] is not None)


# ---------------------------------------------------------------- audit -> planner profile
RANK = {"passed": 4, "in_progress": 3, "planned": 2, "failed": 1, "unknown": 0}


def _term_key(c):
    return (c["year"], {"W": 0, "S": 1, "Su": 2, "F": 3}[c["season"]])


def next_regular_term(season, year):
    if season == "F":
        return f"Spring {year + 1}"
    return f"Fall {year}"     # after Winter/Spring/Summer of year Y comes Fall Y


def estimate_units(code, catalog, attempt_units=0.0):
    if attempt_units:
        return attempt_units
    if catalog.get(code):
        return catalog.units(code)
    return 1.0 if code.endswith("L") else 3.0      # labs are usually 1 unit


def audit_to_profile(audit, catalog, count_in_progress=True, preferred_units=15):
    done_statuses = {"passed", "in_progress"} if count_in_progress else {"passed"}

    # Best outcome per course across all attempts (a retake that passes wins over an F).
    best = {}
    for a in audit["attempts"]:
        if a["status"] == "forgiven":
            continue
        cur = best.get(a["code"])
        if cur is None or RANK[a["status"]] > RANK[cur["status"]]:
            best[a["code"]] = a
    done = {c for c, a in best.items() if a["status"] in done_statuses}

    completed = sorted(c for c in done if catalog.get(c))
    slots_used = {}

    # GE / graduation slots from requirement blocks
    for b in audit["blocks"]:
        slot = TAG_TO_SLOT.get(b["tag"])
        if not slot:
            continue
        used = [c for c in b["courses"] if c["status"] in done_statuses]
        if b["waived"] or used:
            slots_used[slot] = "waived" if b["waived"] and not used else ", ".join(c["code"] for c in used)

    # Science & math electives: 12 units; two 4-unit planner slots (GE B1/B3 usually cover the rest)
    sci_block = next((b for b in audit["blocks"] if b["tag"] == SCIENCE_TAG), None)
    sci_units = None
    if sci_block is not None:
        counted = [c for c in sci_block["courses"] if c["status"] in done_statuses]
        sci_units = sum(estimate_units(c["code"], catalog, c["units"]) for c in counted)
        remaining = 0 if not sci_block["take"] else max(0, SCIENCE_UNITS - sci_units)
        needed = min(2, math.ceil(remaining / 4))
        for i in range(2 - needed):
            slots_used[f"SCI ELEC {i + 1}"] = f"{sci_units:g} science/math units"

    completed = sorted(set(completed) | set(slots_used))

    # Units: audit's earned units (+ in-progress units) minus what the catalog codes already account for
    ip = sorted((a for a in best.values() if a["status"] == "in_progress"), key=_term_key)
    ip_units = sum(estimate_units(a["code"], catalog) for a in ip) if count_in_progress else 0
    earned = audit["units_earned"] or sum(a["units"] for a in best.values() if a["status"] == "passed")
    catalog_units = sum(catalog.units(c) for c in completed)
    other_units = max(0, int(round(earned + ip_units - catalog_units)))

    # Start the plan the term after the last counted term
    counted_terms = [a for a in best.values() if a["status"] in done_statuses | {"failed"}]
    if counted_terms:
        last = max(counted_terms, key=_term_key)
        start_term = next_regular_term(last["season"], last["year"])
    else:
        start_term = "Fall 2027"

    concentration = "general"
    program = (audit["program"] or "").upper()
    if "CYBERSECURITY" in program:
        concentration = "cybersecurity"
    elif "ARTIFICIAL INTELLIGENCE" in program or "MACHINE LEARNING" in program:
        concentration = "ai_ml"
    elif "GAME" in program:
        concentration = "game_development"

    profile = Student(concentration=concentration, completed=completed, start_term=start_term,
                      transfer_units=other_units, preferred_units=preferred_units)
    needed = catalog.needed_courses(profile)
    needed_units = sum(catalog.units(c) for c in needed)
    profile.target_years = max(1, math.ceil(math.ceil(needed_units / preferred_units) / 2)) if needed else 1

    # ---- report for the UI
    failed = []
    for code in sorted({a["code"] for a in audit["attempts"] if a["status"] == "failed"} - done):
        last_fail = max((a for a in audit["attempts"] if a["code"] == code and a["status"] == "failed"), key=_term_key)
        failed.append({"code": code, "term": last_fail["term"]})
    retakes = sorted({a["code"] for a in audit["attempts"] if a["status"] == "failed"} & done)
    unapplied = [c["code"] for b in audit["blocks"] if b["tag"] == "UNAPPLIED" for c in b["courses"]]
    audit_still_lists = []
    for b in audit["blocks"]:
        if b["tag"] in FRIENDLY and b["take"]:
            if b["tag"] == SCIENCE_TAG and "SCI ELEC 2" in slots_used:
                continue
            left = [c for c in b["take"] if c not in done]
            if left:
                audit_still_lists.append({"requirement": FRIENDLY[b["tag"]], "courses": left,
                                          "in_planner": [c for c in left if catalog.get(c)]})

    warnings = []
    for code in retakes:
        tries = [a for a in audit["attempts"] if a["code"] == code]
        warnings.append(f"{code}: " + ", ".join(f"{a['term']} {a['grade'] or a['status'].replace('_', ' ')}"
                                                 for a in sorted(tries, key=_term_key)))
    for code in unapplied:
        warnings.append(f"{code} is listed under 'courses not applied to any requirement' "
                        "- it does not count toward a major requirement on this audit.")
    if not count_in_progress and ip:
        warnings.append("In-progress courses are NOT counted; the plan may schedule them again.")

    report = {
        "name": audit["name"], "program": audit["program"], "catalog_year": audit["catalog_year"],
        "expected_graduation": audit["expected_graduation"], "units_earned": audit["units_earned"],
        "in_progress_units": ip_units, "concentration": concentration,
        "completed_courses": [c for c in completed if c not in slots_used],
        "slots": slots_used, "science_units": sci_units,
        "in_progress": [{"code": a["code"], "term": a["term"], "title": a["title"]} for a in ip],
        "failed_not_retaken": failed, "audit_still_lists": audit_still_lists,
        "needed_by_planner": needed, "warnings": warnings,
        "not_in_catalog": sorted(c for c in done if not catalog.get(c)),
    }
    return {"student": profile.to_dict(), "report": report}


def import_audit(pdf, catalog):
    """Convenience: PDF bytes/path -> both variants (counting in-progress courses or not)."""
    audit = parse_audit_text(extract_text(pdf))
    if not looks_like_audit(audit):
        raise ValueError("This PDF doesn't look like a Titan Degree Audit (no course history found).")
    return {"with_in_progress": audit_to_profile(audit, catalog, True),
            "without_in_progress": audit_to_profile(audit, catalog, False)}
