"""Active mistakes vs the archive: `study tidy`, `study mistakes`. See README.md in this folder.

mistakes.md holds only mistakes still being worked on; it is read at the start of every session.
mistakes-archive.md holds mistakes proven fixed: plain storage, never read whole (patterns.md counts
its rows, quizzes may search it).

Columns (both files):
  | Date | Topic | Pattern | Question (short) | My answer | Why it was wrong | Source | Checks | Came back | Fixed? |
  Date       the wrong answer, plus later ones: "2026-11-02, wrong again 2026-11-20"
  Pattern    the habit behind it, an ID from patterns.md (P3), or empty for a one-off slip
  Checks     dates of correct answers on later days, each on a fresh example (the tutor appends)
  Came back  how many times it returned after being archived (`--restore`)
  Fixed?     written by `study tidy`: "✅ <date>" once the rule below holds, else empty

Rules (research: research.md in this folder):
  fixed     >= 2 checks on different days after the last wrong answer, the last >= 7 days after it.
  archive   fixed, and the last check >= 14 days ago (>= 35 days when it ever came back).
Nothing is ever deleted: rows only move between the two files, and --apply keeps a .bak of each.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".tools"))
import studydata as sd  # noqa: E402

COLUMNS = ["Date", "Topic", "Pattern", "Question (short)", "My answer", "Why it was wrong", "Source",
           "Checks", "Came back", "Fixed?"]
FIXED_CHECKS, FIXED_MIN_DAYS, QUIET_DAYS, QUIET_DAYS_RELAPSED, LEECH = 2, 7, 14, 35, 3
ARCHIVE = "mistakes-archive.md"
ARCHIVE_HEAD = ("# {name} — Mistake archive\n\n"
                "Mistakes proven fixed (2+ correct answers on later days). Never read whole: `study mistakes "
                "{name} \"<topic>\"` finds the rows for one topic, and `--restore` brings one back when it returns.\n\n")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
WORD = re.compile(r"\w{4,}")


# ---------- one table, kept as text around it ----------

def split(md):
    """(text before the table, header cells, row dicts keyed by header, text after the table).
    The table is the first one with a Topic and a Fixed column; (md, None, [], '') when there is none."""
    lines = md.splitlines(keepends=True)
    for i, line in enumerate(lines[:-1]):
        s = line.strip()
        if not s.startswith("|"):
            continue
        head = sd._cells(s)
        low = [h.lower() for h in head]
        if not (any(h.startswith("topic") for h in low) and any(h.startswith("fixed") for h in low)):
            continue
        j = i + 2
        rows = []
        while j < len(lines) and lines[j].strip().startswith("|"):
            cells = sd._cells(lines[j].strip())
            rows.append({h: (cells[k] if k < len(cells) else "") for k, h in enumerate(head)})
            j += 1
        return "".join(lines[:i]), head, rows, "".join(lines[j:])
    return md, None, [], ""


def get(row, prefix):
    return next((v for k, v in row.items() if k.lower().startswith(prefix)), "")


def normalize(row):
    """A row in the current columns. Old rows (no Checks / Came back) keep their text; see migrate."""
    return {c: get(row, c.lower().split(" (")[0].rstrip("?")) for c in COLUMNS}


def render(rows):
    out = "| " + " | ".join(COLUMNS) + " |\n|" + "|".join("---" for _ in COLUMNS) + "|\n"
    for r in rows:
        out += "| " + " | ".join(str(r.get(c, "")).replace("|", "/").replace("\n", " ") for c in COLUMNS) + " |\n"
    return out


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


def archivable(row, today):
    if not is_fixed(row):
        return False
    quiet = QUIET_DAYS_RELAPSED if came_back(row) else QUIET_DAYS
    return sd.days_between(checks(row)[-1], today) >= quiet


def with_fixed(row):
    """The Fixed? cell as the rule says: '✅ <last check>' or empty."""
    return dict(row, **{"Fixed?": f"✅ {checks(row)[-1]}" if is_fixed(row) else ""})


def migrate(row, legacy):
    """An old-format row (written before Checks existed). Its ✅ was set after one correct answer, often
    on the same day, which the research counts as no proof. legacy decides what that old ✅ means:
      'archive'  it counts as fixed: the row goes to the archive now; a relapse still brings it back
      'recheck'  it doesn't: the row stays active and needs its 2 checks like any other
    A ✅ dated after the mistake becomes one check either way."""
    old = row["Fixed?"]
    day, fixed_on = last_wrong(row), sd._date(old)
    new = dict(row, **{"Checks": fixed_on if fixed_on and (not day or fixed_on > day) else "",
                       "Came back": "", "Fixed?": ""})
    new["_legacy_fixed"] = "✅" in old and legacy == "archive"
    return new


# ---------- files ----------

def read(path):
    pre, head, rows, post = split(sd._read(path))
    return pre, head, [normalize(r) for r in rows if get(r, "topic")], post


def is_old(head):
    return head is not None and not any(h.lower().startswith("checks") for h in head)


def write(path, pre, rows, post, keep_backup=True):
    path = Path(path)
    if keep_backup and path.exists():
        path.with_name(path.name + ".bak").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    path.write_text(pre + render(rows) + post, encoding="utf-8")


def tidy(folder, today, apply=False, legacy=None):
    """Recompute Fixed?, move archivable rows to the archive. Returns a report dict; writes only with apply."""
    folder = Path(folder)
    active_path, archive_path = folder / "mistakes.md", folder / ARCHIVE
    pre, head, rows, post = read(active_path)
    if head is None:
        return {"subject": folder.name, "error": "no mistakes table"}
    old = is_old(head)
    missing = any(c.lower().split(" (")[0].rstrip("?") not in [h.lower() for h in head] and
                  not any(h.lower().startswith(c.lower().split(" (")[0].rstrip("?")) for h in head) for c in COLUMNS)
    if old and legacy not in ("archive", "recheck"):
        return {"subject": folder.name, "error": "old format: run with --legacy archive or --legacy recheck"}
    if old:
        rows = [migrate(r, legacy) for r in rows]
    keep, move, changed = [], [], old or missing
    for r in rows:
        legacy_fixed = r.pop("_legacy_fixed", False)
        before, r = r["Fixed?"], with_fixed(r)
        changed |= r["Fixed?"] != before
        if legacy_fixed:
            r["Fixed?"] = r["Fixed?"] or "✅ (before checks)"
            move.append(r)
        elif archivable(r, today):
            move.append(r)
        else:
            keep.append(r)
    report = {"subject": folder.name, "migrated": old, "before": len(rows), "kept": len(keep),
              "archived": len(move), "leeches": [r["Topic"] for r in keep if came_back(r) >= LEECH],
              "moved": [f"{r['Date']} · {r['Topic']}" for r in move]}
    if apply and (changed or move):
        if move:
            apre, ahead, arows, apost = read(archive_path) if archive_path.exists() else (
                ARCHIVE_HEAD.format(name=folder.name), None, [], "")
            write(archive_path, apre, arows + move, apost)
        write(active_path, pre, keep, post)
    return report


def search(folder, words):
    """Archived rows whose topic, question or reason shares a word (4+ letters) with the query, best first,
    numbered by their place in the archive (for --restore)."""
    _, _, rows, _ = read(Path(folder) / ARCHIVE)
    want = {w.casefold() for w in WORD.findall(words)}
    scored = []
    for n, r in enumerate(rows, 1):
        topic = {w.casefold() for w in WORD.findall(r["Topic"])}
        text = {w.casefold() for w in WORD.findall(" ".join([r["Question (short)"], r["Why it was wrong"]]))}
        score = 2 * len(want & topic) + len(want & text)
        if score:
            scored.append((score, n, r))
    return [(n, r) for _, n, r in sorted(scored, key=lambda x: (-x[0], x[1]))]


def restore(folder, n, today):
    """Bring archived row n back into mistakes.md as a relapse. Returns the row."""
    folder = Path(folder)
    apre, ahead, arows, apost = read(folder / ARCHIVE)
    if not 1 <= n <= len(arows):
        raise ValueError(f"no archived mistake #{n} (the archive has {len(arows)})")
    row = arows.pop(n - 1)
    row = dict(row, **{"Checks": "", "Came back": str(came_back(row) + 1), "Fixed?": "",
                       "Date": f"{row['Date']}, came back {today}"})
    pre, head, rows, post = read(folder / "mistakes.md")
    if head is not None and is_old(head):
        raise ValueError("mistakes.md is in the old format: run study tidy first")
    write(folder / "mistakes.md", pre, rows + [row], post)
    write(folder / ARCHIVE, apre, arows, apost)
    return row
