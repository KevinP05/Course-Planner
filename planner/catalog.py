"""Course catalog and degree requirements (ground truth for prompts and the validator)."""
import json
import os

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


class Catalog:
    def __init__(self, courses, requirements):
        self.courses = {c["code"]: c for c in courses}
        self.req = requirements
        self._dependents = {}
        for code in self.courses:
            for group in self.prereq_groups(code):
                for p in group:
                    self._dependents.setdefault(p, set()).add(code)

    @classmethod
    def load(cls, data_dir=DATA_DIR):
        with open(os.path.join(data_dir, "catalog.json")) as f:
            courses = json.load(f)["courses"]
        with open(os.path.join(data_dir, "requirements.json")) as f:
            requirements = json.load(f)
        return cls(courses, requirements)

    # ---- single-course lookups -------------------------------------------
    def get(self, code):
        return self.courses.get(code)

    def units(self, code):
        c = self.get(code)
        return c["units"] if c else 0

    def difficulty(self, code):
        c = self.get(code)
        return c.get("difficulty", 3) if c else 0

    def is_ge(self, code):
        c = self.get(code)
        return bool(c) and c["type"] == "ge"

    def prereq_groups(self, code):
        """AND of OR-groups. ["A", ["B", "C"]] means A and (B or C)."""
        c = self.get(code)
        if not c:
            return []
        return [[p] if isinstance(p, str) else list(p) for p in c.get("prereqs", [])]

    def dependents(self, code):
        return self._dependents.get(code, set())

    # ---- requirements -----------------------------------------------------
    def concentrations(self):
        return {k: v["name"] for k, v in self.req["concentrations"].items()}

    def concentration(self, name):
        try:
            return self.req["concentrations"][name]
        except KeyError:
            raise ValueError(f"Unknown concentration {name!r}. Options: {list(self.req['concentrations'])}")

    def requirement_groups(self, concentration):
        """Each requirement is a list of acceptable courses (usually one; e.g. CPSC 223P/J/C is 'one of')."""
        conc = self.concentration(concentration)
        items = (self.req["core"] + self.req["math"] + self.req.get("science", []) +
                 self.req["ge"] + conc["required"])
        groups, seen = [], set()
        for item in items:
            group = [item] if isinstance(item, str) else list(item)
            if tuple(group) not in seen:
                seen.add(tuple(group))
                groups.append(group)
        return groups

    def unmet_groups(self, concentration, have):
        return [g for g in self.requirement_groups(concentration) if not any(c in have for c in g)]

    def required_courses(self, concentration):
        """Every course code that can satisfy a requirement (flattened)."""
        return list(dict.fromkeys(c for g in self.requirement_groups(concentration) for c in g))

    def elective_groups(self, concentration):
        """Elective requirements: [{name, choose, options}]. A concentration may have several
        (e.g. AI/ML: 1 AI/ML elective + 2 CS electives). Most specific group first."""
        e = self.concentration(concentration)["electives"]
        groups = e if isinstance(e, list) else [e]
        return [{"name": g.get("name", "Concentration electives"), "choose": g["choose"],
                 "options": list(g["options"])} for g in groups]

    def elective_options(self, concentration):
        return list(dict.fromkeys(c for g in self.elective_groups(concentration) for c in g["options"]))

    def match_electives(self, concentration, have):
        """Which courses in `have` fill each elective group. Each course counts toward one group only."""
        used, out = set(), []
        for g in self.elective_groups(concentration):
            got = [c for c in g["options"] if c in have and c not in used][:g["choose"]]
            used.update(got)
            out.append((g, got))
        return out

    def choose_electives(self, student):
        """Pick electives still needed: student's preferences first, then catalog order."""
        done = set(student.completed)
        required = set(self.required_courses(student.concentration))
        prefs = student.elective_preferences
        used, picks = set(), []
        for g, got in self.match_electives(student.concentration, done):
            used.update(got)
            ordered = list(dict.fromkeys([c for c in prefs if c in g["options"]] + g["options"]))
            new = [c for c in ordered if c not in done and c not in required and c not in used][:g["choose"] - len(got)]
            picks += new
            used.update(new)
        return picks

    def needed_courses(self, student):
        prefs = student.elective_preferences
        needed = []
        for group in self.unmet_groups(student.concentration, set(student.completed)):
            preferred = [c for c in prefs if c in group]
            needed.append(preferred[0] if preferred else group[0])
        return needed + self.choose_electives(student)

    def completed_units(self, student):
        return sum(self.units(c) for c in set(student.completed)) + student.transfer_units

    def total_units_required(self):
        return self.req["total_units"]
