"""Which habit is behind a mistake: the local model shortlists, the tutor decides. See README.md here.

  shortlist  EmbeddingGemma (local, the model `study search` uses) ranks the habits by how close their
             cause and their mistakes' reasons are to the new reason. Falls back to shared words when
             semantic search is off.
  decide     the tutor reads the 1-3 candidates and picks one, adds a new habit, or leaves the mistake
             without one (a one-off slip). Close in meaning is not the same cause, so the model never
             assigns on its own.

Habits and mistakes come from the student memory (Memory.habits, Memory.mistakes). The second half reads the
old patterns.md, for `study switch` and for checking `study export`.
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
        "\n")
ID = re.compile(r"\bP(\d+)\b")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
WORD = re.compile(r"\w{4,}")
PROMPT = "task: clustering | query: "  # EmbeddingGemma's prompt for comparing texts with each other
TRIED = re.compile(r"^(.*?)\s*\((\d{4}-\d{2}-\d{2})\)\s*([✓✗])?\s*$")
TOP = 0.90  # suggest: a pair must score in the top 10% of this subject's pairs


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


def text(m):
    """What a mistake is about, for the model: its topic and why it was wrong."""
    return f"{m['topic'] or m['topic_name']}: {m['why']}"


def describe(habits, mistakes):
    """Text per habit: its cause plus its first mistakes (what the habit looks like)."""
    return [h["cause"] + ". " + " ".join([text(m) for m in mistakes if m["habit"] == h["habit"]][:4]) for h in habits]


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))


def words(text):
    return {w.casefold() for w in WORD.findall(text)}


def candidates(habits, mistakes, reason, k=3, embed=None):
    """[(score, habit)] best first, and how they were ranked ('meaning' or 'words')."""
    if not habits:
        return [], "none"
    texts = describe(habits, mistakes)
    if embed:
        vecs = embed([reason] + texts)
        scored = [(cosine(vecs[0], v), p) for v, p in zip(vecs[1:], habits)]
        how = "meaning"
    else:
        want = words(reason)
        scored = [(len(want & words(t)) / (math.sqrt(len(want) * len(words(t))) or 1), p) for t, p in zip(texts, habits)]
        how = "words"
    return sorted(scored, key=lambda s: -s[0])[:k], how


def suggest(mistakes, embed, top=TOP):
    """Groups of 2+ mistakes without a habit that look alike: candidates for a first grouping, for the
    tutor to accept, split or drop.

    The model's raw scores are bunched (on a real UML course a typical pair scores 0.81 and a true
    same-habit pair 0.88), so there is no fixed cut-off. Two mistakes are linked when each is among the
    other's 2 nearest and their score is in the top 10% of the subject's pairs; linked mistakes form a group."""
    loose = [m for m in mistakes if not m["habit"] and m["why"].strip()]
    if len(loose) < 3:
        return []
    vecs = embed([text(m) for m in loose])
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


# ---------- the old file, patterns.md ----------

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
