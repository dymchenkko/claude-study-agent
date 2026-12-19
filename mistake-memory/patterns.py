"""Mistake patterns: the habits behind mistakes, kept in <Subject>/patterns.md. See README.md in this folder.

  | ID | Pattern | State | Seen | Mistakes | What worked |
  ID           P1, P2, …: what mistake rows put in their Pattern column
  Pattern      the root cause in one sentence, written by the tutor ("Reads multiplicity from the wrong side")
  State        from both sides of the evidence: active · came back · holding N✓ · fixed      } computed by
  Seen         wrong answers with this pattern, in mistakes.md and the archive              } `study patterns`,
  Mistakes     the dates of those wrong answers                                              } never by the model
  What worked  the tutor's own experience: "<what it tried> (date)", marked ✓ when the next answer on the
               habit was right, ✗ when it was wrong. The tutor writes the attempt; the script writes the mark.

Layers, read top-down (the short one first, so a session doesn't pay for every old row):
  `study patterns --brief`   open habits + open one-off mistakes, a few lines   ← read at session start
  `study patterns --rows P1` that habit's mistake rows                          ← only when drilling it
  mistakes.md / archive      every row                                           ← only to write to it

Deciding which pattern a new mistake belongs to is split in two:
  shortlist  EmbeddingGemma (local, the model `study search` uses) ranks the patterns by how close their
             text and their mistakes' reasons are to the new reason. Falls back to shared words when
             semantic search is off.
  decide     the tutor reads the 1–3 candidates and picks one, adds a new pattern, or leaves the row
             without one (a one-off slip). Close in meaning is not the same cause, so the model never
             assigns on its own.
"""

import math
import re
import sys
from pathlib import Path

import mistakes as mk

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".tools"))
import studydata as sd  # noqa: E402
import studytable  # noqa: E402

FILE = "patterns.md"
COLUMNS = ["ID", "Pattern", "State", "Seen", "Mistakes", "What worked"]
HEAD = ("# {name} — Mistake patterns\n\n"
        "The habits behind your mistakes. Each pattern is one root cause; its mistakes are the evidence.\n"
        "The tutor writes ID, Pattern and what it tried; `study patterns` computes State, Seen, Mistakes and the\n"
        "✓/✗ marks from mistakes.md and the archive. A pattern seen 2+ times is a habit: re-checks use a fresh\n"
        "example, and a habit that comes back is taught with what worked before.\n\n")
ID = re.compile(r"\bP(\d+)\b")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
WORD = re.compile(r"\w{4,}")
PROMPT = "task: clustering | query: "  # EmbeddingGemma's prompt for comparing texts with each other
TRIED = re.compile(r"^(.*?)\s*\((\d{4}-\d{2}-\d{2})\)\s*([✓✗])?\s*$")
TOP = 0.90  # suggest: a pair must score in the top 10% of this subject's pairs


# ---------- the file ----------

def table(folder):
    return studytable.find(sd._read(Path(folder) / FILE), lambda h: "id" in h and studytable.has("pattern")(h))


def read(folder):
    """(text before the table, pattern rows, text after). A missing file is an empty table."""
    path = Path(folder) / FILE
    if not path.exists():
        return HEAD.format(name=Path(folder).name), [], ""
    t = table(folder)
    if not t:
        return sd._read(path).rstrip() + "\n\n", [], ""
    rows = [{c: next((v for h, v in rec.items() if h.startswith(c.lower())), "") for c in COLUMNS}
            for rec in t.records(lower=True) if ID.fullmatch(rec.get("id", ""))]
    return t.before, rows, t.after


def write(folder, pre, rows, post):
    old = table(folder)
    studytable.check(old, COLUMNS, FILE)
    # rows whose ID isn't P1, P2, … are no patterns to count, but somebody wrote them: keep them
    other = [{c: next((v for h, v in rec.items() if h.startswith(c.lower())), "") for c in COLUMNS}
             for rec in (old.records(lower=True) if old else []) if not ID.fullmatch(rec["id"]) and any(rec.values())]
    text = pre + studytable.render(COLUMNS, rows + other, old) + post
    (Path(folder) / FILE).write_text(text, encoding="utf-8")


def mistake_rows(folder):
    """[(row, 'active' | 'archive')] from both mistake files."""
    folder, out = Path(folder), []
    for name, where in (("mistakes.md", "active"), (mk.ARCHIVE, "archive")):
        if (folder / name).exists():
            out += [(r, where) for r in mk.read(folder / name)[2]]
    return out


def pattern_of(row):
    m = ID.search(row.get("Pattern", ""))
    return f"P{m.group(1)}" if m else None


# ---------- counting: the evidence ----------

def is_open(row, where):
    return where == "active" and not row.get("Fixed?", "").strip().startswith("✅")


def evidence(folder):
    """{pattern ID: {"wrong": [dates], "checks": [dates], "open": n}} from both mistake files."""
    out = {}
    for r, where in mistake_rows(folder):
        if (pid := pattern_of(r)):
            e = out.setdefault(pid, {"wrong": [], "checks": [], "open": 0})
            e["wrong"] += DATE.findall(r["Date"])
            e["checks"] += DATE.findall(r.get("Checks", ""))
            e["open"] += is_open(r, where)
    return out


def state(e):
    """active · came back · holding N✓ · fixed, from wrong answers AND passed checks."""
    if not e["wrong"]:
        return "new"
    if not e["open"]:
        return "fixed"
    last = max(e["wrong"])
    held = [c for c in e["checks"] if c > last]
    if held:
        return f"holding {len(held)}✓"
    return "came back" if any(c < last for c in e["checks"]) else "active"


def marks(text, e):
    """Mark each "<attempt> (date)" ✓ or ✗ by the next answer on the habit after that date: a passed check
    or a wrong answer, whichever came first (a tie counts as wrong). No answer yet: no mark."""
    out = []
    for part in [p.strip() for p in text.split(";") if p.strip()]:
        m = TRIED.match(part)
        if not m:
            out.append(part)
            continue
        what, day = m.group(1), m.group(2)
        wrong = min((d for d in e["wrong"] if d > day), default=None)
        check = min((d for d in e["checks"] if d > day), default=None)
        mark = "" if not (wrong or check) else "✗" if wrong and (not check or wrong <= check) else "✓"
        out.append(f"{what} ({day}){' ' + mark if mark else ''}")
    return "; ".join(out)


def refresh(folder):
    """Recompute State, Seen, Mistakes and the What worked marks for every pattern. Returns (rows, IDs used
    by mistakes but missing from patterns.md). Writes patterns.md only when it exists."""
    pre, rows, post = read(folder)
    found = evidence(folder)
    for p in rows:
        e = found.get(p["ID"].strip(), {"wrong": [], "checks": [], "open": 0})
        p.update({"State": state(e), "Seen": str(len(e["wrong"])), "Mistakes": ", ".join(sorted(e["wrong"])),
                  "What worked": marks(p.get("What worked", ""), e)})
    unknown = sorted(set(found) - {p["ID"].strip() for p in rows}, key=lambda x: int(x[1:]))
    if (Path(folder) / FILE).exists():
        try:
            write(folder, pre, rows, post)
        except ValueError:
            pass  # an unclear row blocks the rewrite: the counts are still right, and brief names the row
    return rows, unknown


def tried(folder, pid, what, today):
    """Record a teaching attempt on a habit: "<what> (today)" in What worked."""
    pre, rows, post = read(folder)
    p = next((p for p in rows if p["ID"].strip() == pid), None)
    if not p:
        raise KeyError(pid)
    entry = f"{' '.join(what.replace(';', ',').split())} ({today})"
    p["What worked"] = f"{p['What worked']}; {entry}" if p.get("What worked", "").strip() else entry
    write(folder, pre, rows, post)
    return refresh(folder)


# ---------- the short layer: what a session reads first ----------

def brief(folder):
    """Lines for the start of a session: open habits (with what worked) and open one-off mistakes."""
    rows, unknown = refresh(folder)
    lines, fixed = [], 0
    for p in rows:
        if p["State"] in ("fixed", "new"):
            fixed += p["State"] == "fixed"
            continue
        last = p["Mistakes"].split(", ")[-1] if p["Mistakes"] else ""
        line = f"{p['ID']} · {p['State']} · seen {p['Seen']}×, last {last} · {p['Pattern']}"
        if p["What worked"].strip():
            line += f"\n     tried: {p['What worked']}"
        lines.append(line)
    if fixed:
        lines.append(f"({fixed} habit{'s' if fixed > 1 else ''} fixed, not shown)")
    loose = [r for r, w in mistake_rows(folder) if is_open(r, w) and not pattern_of(r)]
    if loose:
        lines.append("One-off mistakes still open:")
        for r in loose:
            checks = f" · checks {r['Checks']}" if r.get("Checks", "").strip() else ""
            lines.append(f"  {r['Date']} · {r['Topic']} · {r['Why it was wrong']}{checks}")
    lines += [f"⚠ {w}" for w in sd.unclear_rows(folder)]
    lines += [f"⚠ {pid} is used in mistakes.md but missing from {FILE}" for pid in unknown]
    return lines


def rows_of(folder, pid):
    """[(row, where)] of one habit: what the tutor opens when it drills that habit."""
    return [(r, w) for r, w in mistake_rows(folder) if pattern_of(r) == pid]


def add(folder, text):
    """Append a new pattern; returns its ID."""
    pre, rows, post = read(folder)
    n = max((int(p["ID"].strip()[1:]) for p in rows), default=0) + 1
    rows.append({"ID": f"P{n}", "Pattern": " ".join(text.split()), "State": "new", "Seen": "0", "Mistakes": "",
                 "What worked": ""})
    write(folder, pre, rows, post)
    return f"P{n}"


# ---------- the shortlist: which patterns is a new mistake closest to ----------

def embedder():
    """A function texts -> unit vectors using the local EmbeddingGemma, or None when it isn't usable."""
    try:
        import semantic
        if not semantic.installed():
            return None
        semantic.pick_device("search")  # exits when semantic search is set to off
    except SystemExit:
        return None
    except Exception:
        return None

    def embed(texts):
        with semantic.Engine("search") as eng:
            return eng.embed([PROMPT + t[:1500] for t in texts])
    return embed


def text(row):
    """What a mistake is about, for the model: its topic and why it was wrong."""
    return f"{row['Topic']}: {row['Why it was wrong']}"


def describe(folder, rows):
    """Text per pattern: its sentence plus its mistakes (what the habit looks like)."""
    reasons = {}
    for r, _ in mistake_rows(folder):
        if (pid := pattern_of(r)):
            reasons.setdefault(pid, []).append(text(r))
    return [p["Pattern"] + ". " + " ".join(reasons.get(p["ID"].strip(), [])[:4]) for p in rows]


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))


def words(text):
    return {w.casefold() for w in WORD.findall(text)}


def candidates(folder, reason, k=3, embed=None):
    """[(score, pattern row)] best first, and how they were ranked ('meaning' or 'words')."""
    _, rows, _ = read(folder)
    if not rows:
        return [], "none"
    texts = describe(folder, rows)
    if embed:
        vecs = embed([reason] + texts)
        scored = [(cosine(vecs[0], v), p) for v, p in zip(vecs[1:], rows)]
        how = "meaning"
    else:
        want = words(reason)
        scored = [(len(want & words(t)) / (math.sqrt(len(want) * len(words(t))) or 1), p) for t, p in zip(texts, rows)]
        how = "words"
    return sorted(scored, key=lambda s: -s[0])[:k], how


def suggest(folder, embed, top=TOP):
    """Groups of 2+ mistakes without a pattern that look alike: candidates for a first grouping, for the
    tutor to accept, split or drop. Each group: [(row, where)].

    The model's raw scores are bunched (on a real UML course a typical pair scores 0.81 and a true
    same-habit pair 0.88), so there is no fixed cut-off. Two mistakes are linked when each is among the
    other's 2 nearest and their score is in the top 10% of the subject's pairs; linked mistakes form a group."""
    loose = [(r, w) for r, w in mistake_rows(folder) if not pattern_of(r) and r["Why it was wrong"].strip()]
    if len(loose) < 3:
        return []
    vecs = embed([text(r) for r, _ in loose])
    n = len(vecs)
    sim = [[cosine(vecs[i], vecs[j]) for j in range(n)] for i in range(n)]
    pairs = sorted(sim[i][j] for i in range(n) for j in range(i + 1, n))
    cut = pairs[min(len(pairs) - 1, int(top * len(pairs)))]
    near = [set(sorted((j for j in range(n) if j != i), key=lambda j: -sim[i][j])[:2]) for i in range(n)]
    parent = list(range(n))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i
    for i in range(n):
        for j in near[i]:
            if i in near[j] and sim[i][j] >= cut:
                parent[root(i)] = root(j)
    groups = {}
    for i in range(n):
        groups.setdefault(root(i), []).append(i)
    return [[loose[i] for i in g] for g in groups.values() if len(g) >= 2]
