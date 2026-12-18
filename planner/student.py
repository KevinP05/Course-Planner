"""Student profile and the list of terms they can schedule courses in."""
from dataclasses import dataclass, field, asdict

SEASON_NAMES = {"F": "Fall", "W": "Winter", "S": "Spring", "Su": "Summer"}
NAME_TO_SEASON = {v: k for k, v in SEASON_NAMES.items()}
SHORT_SEASONS = {"W", "Su"}
CYCLE = ["F", "W", "S", "Su"]  # academic-year order; Fall Y -> Winter Y+1


@dataclass
class Student:
    concentration: str = "general"
    completed: list = field(default_factory=list)
    start_term: str = "Fall 2027"
    target_years: int = 4
    max_units: int = 16
    preferred_units: int = 15
    include_short_terms: bool = False
    short_term_max_units: int = 6
    work_hours: int = 0
    transfer_units: int = 0
    elective_preferences: list = field(default_factory=list)
    name: str = ""

    @classmethod
    def from_dict(cls, data):
        known = set(cls.__dataclass_fields__)
        student = cls(**{k: v for k, v in (data or {}).items() if k in known})
        student.normalize()
        return student

    def normalize(self):
        self.completed = [str(c).strip() for c in self.completed if str(c).strip()]
        self.elective_preferences = [str(c).strip() for c in self.elective_preferences]
        for name in ("target_years", "max_units", "preferred_units", "short_term_max_units",
                     "work_hours", "transfer_units"):
            setattr(self, name, int(getattr(self, name)))
        self.include_short_terms = bool(self.include_short_terms)
        if self.target_years < 1:
            raise ValueError("target_years must be at least 1")
        if self.max_units < 3:
            raise ValueError("max_units must be at least 3")
        self.preferred_units = max(3, min(self.preferred_units, self.max_units))
        self.terms()  # raises ValueError on a bad start_term

    def terms(self):
        """Ordered term slots: [{name, season, max_units, short}]."""
        try:
            season_name, year_text = self.start_term.strip().split()
            season = NAME_TO_SEASON[season_name.title()]
            year = int(year_text)
        except (ValueError, KeyError):
            raise ValueError(f"start_term must look like 'Fall 2027', got {self.start_term!r}")

        terms, regular, idx = [], 0, CYCLE.index(season)
        while regular < self.target_years * 2:
            s = CYCLE[idx]
            short = s in SHORT_SEASONS
            if not short or self.include_short_terms:
                terms.append({
                    "name": f"{SEASON_NAMES[s]} {year}",
                    "season": s,
                    "max_units": self.short_term_max_units if short else self.max_units,
                    "short": short,
                })
            if not short:
                regular += 1
            idx = (idx + 1) % len(CYCLE)
            if CYCLE[idx] == "W":
                year += 1
        return terms

    def to_dict(self):
        return asdict(self)
