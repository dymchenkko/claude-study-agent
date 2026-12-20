"""The old mistake files, mistakes.md and mistakes-archive.md: how to read one, for `study switch` and for
checking `study export`. The app itself keeps mistakes in the student memory (student-memory/), which has the
rules; the same rules are here only to understand what the old files say.

  Date       the wrong answers: "2026-11-02, wrong again 2026-11-20, came back 2026-12-10"
  Pattern    the habit behind it (P3), or empty for a one-off slip
  Checks     days of right answers on a fresh example · Came back: how often it returned · Fixed?: ✅ when proven
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".tools"))
import studydata as sd  # noqa: E402
import studytable  # noqa: E402

COLUMNS = ["Date", "Topic", "Pattern", "Question (short)", "My answer", "Why it was wrong", "Source",
           "Checks", "Came back", "Fixed?"]
FIXED_CHECKS, FIXED_MIN_DAYS = 2, 7
ARCHIVE = "mistakes-archive.md"
ARCHIVE_HEAD = ("# {name} — Mistake archive\n\n"
                "Mistakes that stayed fixed.\n\n")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


# ---------- one table, kept as text around it ----------

def table(path):
    return studytable.find(sd._read(path), studytable.has("topic", "fixed"))


def get(row, prefix):
    return next((v for k, v in row.items() if k.lower().startswith(prefix)), "")


def normalize(row):
    """A row in the current columns. Old rows (no Checks / Came back) keep their text; see migrate."""
    return {c: get(row, c.lower().split(" (")[0].rstrip("?")) for c in COLUMNS}


# ---------- the rules ----------

def last_wrong(row):
    """The latest wrong answer: the Date cell lists the first one and any later ones
    ("2026-11-02, wrong again 2026-11-20", "…, came back 2026-12-10")."""
    return max(DATE.findall(row["Date"]), default=None)


def checks(row):
    """Distinct check dates after the latest wrong answer, oldest first."""
    day = last_wrong(row)
    return sorted({d for d in DATE.findall(row["Checks"]) if not day or d > day})


def came_back(row):
    return sd._int(row["Came back"]) or 0


def is_fixed(row):
    cs, day = checks(row), last_wrong(row)
    return len(cs) >= FIXED_CHECKS and (not day or sd.days_between(day, cs[-1]) >= FIXED_MIN_DAYS)


def migrate(row):
    """A row from before Checks existed. Its ✅ was set after one right answer, so it counts as put away (and
    can come back), not as proven. A ✅ dated after the mistake is one check."""
    fixed_on, day = sd._date(row["Fixed?"]), last_wrong(row)
    return dict(row, **{"Checks": fixed_on if fixed_on and (not day or fixed_on > day) else "", "Came back": ""})


# ---------- files ----------

def read(path):
    """(text before the table, header cells, rows in the current columns, text after the table);
    (all the text, None, [], '') when there is no table. Unclear rows are left out (studydata.unclear_rows names them)."""
    t = table(path)
    if not t:
        return sd._read(path), None, [], ""
    return t.before, t.head, [normalize(r) for r in t.records() if any(r.values())], t.after


def is_old(head):
    return head is not None and not any(h.lower().startswith("checks") for h in head)


