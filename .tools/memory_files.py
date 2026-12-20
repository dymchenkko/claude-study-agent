"""Between the Markdown study files and the SQLite student memory (student-memory/).

  switch          moves a study folder over: import, check, back up the old files. Once per subject.
  import_files    progress, mistakes + archive, patterns, deadlines and events.jsonl -> a memory. Then it
                  exports them to a temporary folder, reads both sides with the same readers and lists
                  every difference, so a silent loss can't pass.
  export_files    a memory -> the same Markdown files
  suggest_topics  mistakes whose topic name matches no topic: the closest topics, for a person to check

Only `switch` with apply changes a study folder. Standard library only.
"""

import json
import os
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

import planner
import store
import studydata as sd
import studytable

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "mistake-memory"))
import mistakes as mk  # noqa: E402
import patterns as pt  # noqa: E402
from memory import DEADLINE_KINDS, Memory, key  # noqa: E402

GUESSED = " · guessed"
PROGRESS = ["Topic", "Level", "Last studied", "Next review", "Interval (d)", "Notes"]
DEADLINES = ["Item", "Kind", "Date", "Points", "Got", "Need", "Notes"]
# a dated entry inside a long note: a new sentence that starts with 24.11, maybe bold
_ENTRY = re.compile(r"(?<=[.;:)—✅❌️] )(?=(?:\*\*)?(\d{1,2})\.(0[1-9]|1[0-2])(?![\d.]*\d))|\A(?=(?:\*\*)?(\d{1,2})\.(0[1-9]|1[0-2])(?![\d.]*\d))")
_LEADING_ID = re.compile(r"([a-z]{1,3}\d+)\b", re.I)


# ---------- reading the files ----------

def split_notes(text, last):
    """A long note as dated entries [{day, text}], in the order written. Years are missing in the notes: an
    entry gets the latest such date not after `last` (Last studied). Joined with spaces, the entries are the
    original text; what comes before the first date has day None."""
    cuts = []
    for m in _ENTRY.finditer(text) if last else ():
        d, month = (int(x) for x in (m.group(1, 2) if m.group(1) else m.group(3, 4)))
        for year in (int(last[:4]), int(last[:4]) - 1):
            try:
                day = date(year, month, d).isoformat()
            except ValueError:
                continue
            if day <= last:
                cuts.append((m.start(), day))
                break
    edges = ([] if cuts and cuts[0][0] == 0 else [(0, None)]) + cuts + [(len(text), None)]
    parts = [{"day": day, "text": text[a:b].strip()} for (a, day), (b, _) in zip(edges, edges[1:])]
    return [p for p in parts if p["text"]]


def _for_storage(parts):
    """The memory lists notes of one day newest (last added) first, so add them in that order."""
    days = [p["day"] for p in parts if p["day"]]
    return parts if days == sorted(days) and len(set(days)) > 1 else parts[::-1]


def _mistake_rows(folder, name):
    """[(row, put away)] of one mistake file. In the first format, without Checks, a ✅ counts as put away."""
    _, head, rows, _ = mk.read(folder / name)
    if mk.is_old(head):
        return [(mk.migrate(r), "✅" in r["Fixed?"]) for r in rows]
    return [(r, name == mk.ARCHIVE) for r in rows]


def _mistake(row, archived, rename):
    """A mistake row as a memory record, and what its Date cell says that a date can't hold."""
    events, rest, at = [], [], 0
    for m in mk.DATE.finditer(row["Date"]):
        before = row["Date"][at:m.start()]
        events.append({"day": m.group(), "what": "came back" if "came back" in before.lower() else "wrong"})
        rest.append(before)
        at = m.end()
    rest = re.sub(r"came back|wrong again|[,;\s]", "", "".join(rest) + row["Date"][at:], flags=re.I)
    events += [{"day": d, "what": "check"} for d in mk.DATE.findall(row["Checks"])]
    if archived:
        events.append({"day": sd._date(row["Fixed?"]), "what": "archived"})
    guessed = row["My answer"].endswith(GUESSED)
    return {"topic": rename(row["Topic"]), "habit": pt.pattern_of(row), "question": row["Question (short)"],
            "answer": row["My answer"][:-len(GUESSED)] if guessed else row["My answer"], "guessed": guessed,
            "why": row["Why it was wrong"], "source": row["Source"], "events": events}, rest


def _attempts(text):
    out = []
    for part in filter(None, (p.strip() for p in text.split(";"))):
        m = pt.TRIED.match(part)
        out.append({"approach": m.group(1), "day": m.group(2)} if m else {"approach": part, "day": None})
    return out


def _renamer(folder, topics, matches):
    """topic name in a mistake -> the topic's own name: the same name, the only one sharing a beginning, or
    the checked suggestion. Anything else stays as written."""
    known = {key(t["topic"]): t["topic"] for t in topics}
    chosen = {}
    for m in matches:
        if m["subject"] == folder.name and m["topic"]:
            if key(m["topic"]) not in known:
                raise ValueError(f"{m['topic']} in the matches file is not a topic of {folder.name}")
            chosen[key(m["mistakes_say"])] = known[key(m["topic"])]

    def rename(name):
        if key(name) in known:
            return known[key(name)]
        if key(name) in chosen:
            return chosen[key(name)]
        near = [t["topic"] for t in topics if sd.same_topic(name, t["topic"])]
        return near[0] if len(near) == 1 else name
    return rename


# how the old templates' own lines start: no need to mention those
_TEMPLATE = ("Maintained by the tutor.", "Review ladder", "Mistakes still being", "with a fresh example", "one-off slip)",
             "mistake) `study tidy`", "Every wrong answer lands", "The habits behind", "The tutor writes ID", "✓/✗ marks",
             "example, and a habit", "Everything graded", "`study gui` ranks", "14 days (homework", "- **Kind:**", "- **Date:**",
             "- **Points:**")


def _extra_text(folder):
    """Lines a person wrote outside the tables: the memory doesn't take them over."""
    out = []
    for name in ("progress.md", "mistakes.md", "patterns.md", "deadlines.md"):
        md = sd._read(folder / name)
        t = studytable.find(md, sd.TABLES[name])
        outside = (t.before + t.after if t else md).splitlines()
        extra = [l for l in outside if l.strip() and not l.startswith("# ") and not l.strip().startswith(_TEMPLATE)]
        if extra:
            out.append(f"{folder.name}/{name}: {len(extra)} line(s) of text outside the table stay only in the old file")
    return out


def read_subject(folder, today, matches=()):
    """(the subject as Memory.load takes it, remarks about what doesn't carry over as it is)."""
    folder, remarks = Path(folder), []
    topics = sd.parse_progress(sd._read(folder / "progress.md"), today)
    rename = _renamer(folder, topics, matches)
    remarks += _extra_text(folder)
    found = []
    for name in ("mistakes.md", mk.ARCHIVE):
        for r, put_away in _mistake_rows(folder, name):
            m, rest = _mistake(r, put_away, rename)
            found.append(m)
            if rest:
                remarks.append(f"{folder.name}/{name}: the Date cell \"{r['Date']}\" has more than dates; only the dates are kept")
            if not put_away and "✅" in r["Fixed?"] and not mk.is_fixed(r):
                remarks.append(f"{folder.name}/{name}: \"{r['Topic']}\" is marked fixed without 2 checks: it counts as open again")
    habits = [{"number": int(p["ID"].strip()[1:]), "cause": p["Pattern"] or "(no description)",
               "attempts": _attempts(p["What worked"])} for p in pt.read(folder)[1]]
    for pid in sorted({m["habit"] for m in found if m["habit"]} - {f"P{h['number']}" for h in habits}):
        habits.append({"number": int(pid[1:]), "cause": "(missing from patterns.md)", "attempts": []})
        remarks.append(f"{folder.name}: habit {pid} is used by a mistake but missing from patterns.md")
    events, bad = sd.read_events(folder)
    if bad:
        remarks.append(f"{folder.name}/events.jsonl: {bad} unreadable line(s) skipped")
    missed = sd.unlogged(topics, events)
    if missed:
        remarks.append(f"{folder.name}: {missed} topic(s) were studied after their last logged answer; their level and dates are kept")
    deadlines = []
    table = studytable.find(sd._read(folder / "deadlines.md"), sd.TABLES["deadlines.md"])
    raw = {key(sd._col(r, "item")): r for r in (table.records(lower=True) if table else [])}
    for d in sd.parse_deadlines(sd._read(folder / "deadlines.md"), today):
        cell = raw[key(d["item"])]
        if sd._col(cell, "date") and not d["date"]:
            remarks.append(f"{folder.name}/deadlines.md: \"{d['item']}\" has a date that can't be read: {sd._col(cell, 'date')}")
        if sd._col(cell, "kind").lower() not in DEADLINE_KINDS:
            remarks.append(f"{folder.name}/deadlines.md: \"{d['item']}\" has no known kind, so it counts as homework")
        deadlines.append({"item": d["item"], "kind": d["kind"], "day": d["date"], "points": d["points"], "got": d["got"],
                          "need": d["need"], "done": d["done"], "notes": d["notes"]})
    return {
        "name": folder.name,
        "topics": [{"name": t["topic"], "level": t["level"], "interval": t["interval"] or None, "last": t["last"],
                    "next": t["next"], "notes": _for_storage(split_notes(t["notes"], t["last"]))} for t in topics],
        "answers": [{"topic": e["topic"], "at": e["ts"][:19].replace("T", " "), "kind": e["kind"], "verdict": e["verdict"],
                     "level": e.get("level_after"), "interval": e.get("interval_after")} for e in events],
        "habits": habits, "mistakes": found, "deadlines": deadlines}, remarks


# ---------- writing the files ----------

def _number(x):
    return "" if x is None else f"{x:g}"


def export_subject(memory, name, folder):
    """Write one subject's files. Conclusions (Fixed?, State, Seen, ✓/✗) are written as the memory sees them."""
    folder.mkdir(parents=True)
    topics, title = memory.topics(name), f"# {name} — "
    rows = [dict(zip(PROGRESS, (t["name"], t["level"], t["last"] or "–", t["next"] or "–", t["interval"] or "–",
                                " ".join(n["text"] for n in memory.notes(name, t["name"]))))) for t in topics]
    (folder / "progress.md").write_text(title + "Progress\n\n" + studytable.render(PROGRESS, rows), encoding="utf-8")

    files = {"mistakes.md": [], mk.ARCHIVE: []}
    for m in memory.mistakes(name):
        days = [(e["day"], e["what"]) for e in m["events"] if e["what"] in ("wrong", "came back")]
        dated = ", ".join((day or "") if n == 0 else f"{'came back' if what == 'came back' else 'wrong again'} {day}"
                          for n, (day, what) in enumerate(days))
        gone = next((e["day"] for e in reversed(m["events"]) if e["what"] == "archived"), None)
        fixed = f"✅ {m['checks'][-1]}" if m["fixed"] else f"✅ {gone or '(before checks)'}" if m["archived"] else ""
        files[mk.ARCHIVE if m["archived"] else "mistakes.md"].append(dict(zip(mk.COLUMNS, (
            dated, m["topic"] or m["topic_name"], m["habit"] or "", m["question"], m["answer"] + (GUESSED if m["guessed"] else ""),
            m["why"], m["source"], ", ".join(e["day"] for e in m["events"] if e["what"] == "check" and e["day"]),
            m["returned"] or "", fixed))))
    (folder / "mistakes.md").write_text(title + "Mistake log\n\n" + studytable.render(mk.COLUMNS, files["mistakes.md"]), encoding="utf-8")
    if files[mk.ARCHIVE]:
        (folder / mk.ARCHIVE).write_text(mk.ARCHIVE_HEAD.format(name=name) + studytable.render(mk.COLUMNS, files[mk.ARCHIVE]), encoding="utf-8")

    if habits := memory.habits(name):
        mark = {True: " ✓", False: " ✗", None: ""}
        rows = [dict(zip(pt.COLUMNS, (h["habit"], h["cause"], h["state"], h["seen"], ", ".join(h["wrong"]), "; ".join(
            a["approach"] + (f" ({a['day']}){mark[a['worked']]}" if a["day"] else "") for a in h["attempts"])))) for h in habits]
        (folder / pt.FILE).write_text(pt.HEAD.format(name=name) + studytable.render(pt.COLUMNS, rows), encoding="utf-8")

    if deadlines := memory.deadlines(name):
        rows = [dict(zip(DEADLINES, (d["item"], d["kind"], d["day"] or "", _number(d["points"]),
                                     "done" if d["done"] and d["got"] is None else _number(d["got"]), _number(d["need"]), d["notes"])))
                for d in deadlines]
        (folder / "deadlines.md").write_text("# Deadlines\n\n" + studytable.render(DEADLINES, rows), encoding="utf-8")

    if answers := memory.answers(name):
        lines = []
        for a in answers:
            e = {"ts": a["at"].replace(" ", "T"), "topic": a["topic"], "kind": a["kind"], "verdict": a["verdict"],
                 "level_after": a["level"], "interval_after": a["interval"]}
            lines.append(json.dumps(e if a["known"] else dict(e, unmatched=True), ensure_ascii=False))
        (folder / "events.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_files(memory, folder):
    """Write every subject of a memory below `folder`, which must be empty or new. Returns their names."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder} is not empty: export into a new folder, so nothing is overwritten")
    for name in memory.subjects():
        export_subject(memory, name, folder / name)
    return memory.subjects()


# ---------- the proof: read both sides with the app's readers and compare ----------

def _readable(folder, today, rename=lambda name: name):
    """A subject's data as comparable rows, per kind."""
    def words(text):
        return tuple(sorted(str(text).split()))  # dated notes are stored newest first, so the order may change
    topics = sd.parse_progress(sd._read(folder / "progress.md"), today)
    out = {"topics": [(t["topic"], t["level"], t["last"], t["next"], t["interval"], words(t["notes"])) for t in topics]}
    out.update({"open mistakes": [], "archived mistakes": []})
    for name in ("mistakes.md", mk.ARCHIVE):
        for r, put_away in _mistake_rows(folder, name):
            out["archived mistakes" if put_away else "open mistakes"].append((
                rename(r["Topic"]), tuple(mk.DATE.findall(r["Date"])), tuple(mk.checks(r)), mk.came_back(r), mk.is_fixed(r),
                pt.pattern_of(r), r["Question (short)"], r["My answer"], r["Why it was wrong"], r["Source"]))
    evidence = pt.evidence(folder)
    none = {"wrong": [], "checks": [], "open": 0}
    out["habits"] = [(p["ID"].strip(), p["Pattern"], pt.state(evidence.get(p["ID"].strip(), none)),
                      pt.marks(p["What worked"], evidence.get(p["ID"].strip(), none))) for p in pt.read(folder)[1]]
    out["deadlines"] = [tuple(d.items()) for d in sd.parse_deadlines(sd._read(folder / "deadlines.md"), today)]
    out["answers"] = [(e["ts"][:19], e["topic"], e["kind"], e["verdict"], e.get("level_after"), e.get("interval_after"))
                      for e in sd.read_events(folder)[0]]
    return out


def _picks(root, names, today, data):
    """Today's picks, from what data(name, resumed) says about each subject."""
    def resumed(n):
        return sd.parse_reviews(sd._read(Path(root) / n / "CLAUDE.md"))["resumed"]
    return [(p["subject"], p["topic"], p["kind"]) for p in
            planner.build_picks([planner.subject_state(root, n, today, data(n, resumed(n))) for n in names])]


def _from_files(folder, today, resumed):
    """What store.read says about a subject, as the app worked it out from the files before the switch."""
    topics = sd.parse_progress(sd._read(folder / "progress.md"), today, resumed)
    wrong = [m["topic"] for m in sd.parse_mistakes(sd._read(folder / "mistakes.md")) if not m["fixed"]]
    return {"topics": [dict(t, open=sum(sd.same_topic(w, t["topic"]) for w in wrong)) for t in topics],
            "events": sd.read_events(folder)[0], "warnings": [],
            "deadlines": sd.parse_deadlines(sd._read(folder / "deadlines.md"), today)}


def import_files(root, database, matches=(), today=None, names=None):
    """Add the subjects `names` (default: all) from their files to the memory at `database`, created when it
    is missing, and check them. Returns (report lines, whether everything matches)."""
    root, database, today = Path(root), Path(database), today or date.today().isoformat()
    names = sd.subject_names(root) if names is None else names
    subjects, remarks, problems = [], [], []
    for n in names:
        problems += [f"  ✗ {u}" for u in sd.unclear_rows(root / n)]  # a row must not get lost: fix it first
        s, r = read_subject(root / n, today, matches)
        subjects.append(s)
        remarks += r
    with Memory(database) as m:
        try:
            m.load(subjects)
        except (KeyError, sqlite3.Error) as e:
            raise ValueError(f"a value the memory doesn't accept ({e})") from e
        lost = [x for n in names for x in m.mistakes(n) if x["topic"] is None]
        before = _picks(root, names, today, lambda n, resumed: _from_files(root / n, today, resumed))
        after = _picks(root, names, today, lambda n, resumed: store.read(m, n, today, resumed))
        report, total = [f"{'':<20}{'files':>7}{'memory':>8}"], Counter()
        with tempfile.TemporaryDirectory() as tmp:
            for n in names:
                export_subject(m, n, Path(tmp) / n)
                topics = sd.parse_progress(sd._read(root / n / "progress.md"), today)
                a, b = _readable(root / n, today, _renamer(root / n, topics, matches)), _readable(Path(tmp) / n, today)
                for kind in a:
                    total[kind, 0] += len(a[kind])
                    total[kind, 1] += len(b[kind])
                    gone, new = Counter(a[kind]) - Counter(b[kind]), Counter(b[kind]) - Counter(a[kind])
                    problems += [f"  ✗ {n}, {kind}: only in the files: {str(x)[:200]}" for x in gone]
                    problems += [f"  ✗ {n}, {kind}: only in the memory: {str(x)[:200]}" for x in new]
    for kind in dict.fromkeys(k for k, _ in total):
        report.append(f"{kind:<20}{total[kind, 0]:>7}{total[kind, 1]:>8}")
    report += ["", "Every row reads back the same." if not problems else "Differences:"] + problems
    if sorted(before) == sorted(after):
        report.append("Today's picks are the same.")
    else:
        report += ["Today's picks change:"] + [f"  {mark} {' · '.join(p)}" for mark, side, other in
                                               (("before", before, after), ("after ", after, before))
                                               for p in side if p not in other]
    if lost:
        report.append(f"Mistakes without a topic: {len(lost)}, of which open: {sum(x['open'] for x in lost)}")
    if remarks:
        report += ["", "Worth knowing:"] + [f"  · {r}" for r in remarks]
    return report, not problems


def switch(root, matches=(), apply=False, today=None):
    """Move the progress of every subject still in the old files into the study folder's memory. Without
    apply, only try it. With it: everything is checked first, the old files go to a dated backup folder, and a
    failure before that leaves the folder as it was. Returns (report lines, whether everything matches)."""
    root, today = Path(root), today or date.today().isoformat()
    live, new = root / store.FILE, root / (store.FILE + "-new")
    known = []
    if live.is_file():
        with Memory(live) as m:
            known = m.subjects()
    names = store.waiting(root, known)
    if not names:
        return ["Nothing to switch: no subject keeps its progress in the old files."], True
    if not apply:
        with tempfile.TemporaryDirectory() as tmp:
            return import_files(root, Path(tmp) / "trial.db", matches, today, names)

    old = [p for n in names for p in store.old_files(root / n)]
    old += [b for p in old if (b := p.with_name(p.name + ".bak")).is_file()]  # copies the earlier versions made
    files = {p: p.read_bytes() for p in old}
    new.unlink(missing_ok=True)
    try:
        if known:
            with Memory(live) as m:
                m.backup(new)
        report, ok = import_files(root, new, matches, today, names)
        if not ok:
            return report, False
        base = root / ".tools" / "backup" / f"before-database-{today}"
        backup = next(p for p in [base] + [base.with_name(f"{base.name}-{i}") for i in range(2, 1000)] if not p.exists())
        for p, content in files.items():
            copy = backup / p.relative_to(root)
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(content)
        if known:
            with Memory(live) as m:
                m.backup(backup / store.FILE)
        if any(not p.is_file() or p.read_bytes() != content for p, content in files.items()):
            raise ValueError("a study file changed during the switch: close the dashboard and other chats, then run it again")
        os.replace(new, live)
    finally:
        new.unlink(missing_ok=True)
    for p in files:
        p.unlink()
    return report + ["", f"Done: your progress is now in {live}", f"The old files are in {backup}"], True


# ---------- mistakes whose topic name matches no topic ----------

def first_word(name):
    return next(iter(re.findall(r"[^\W\d_]{4,}", name.casefold())), None)


def suggest_topics(root, embed=None, k=3, names=None):
    """[{subject, mistakes_say, count, topic, others}] for a person to check. A shared leading number ("L1")
    comes first, then the same first word; within that, the local model ranks by meaning, or shared words without it."""
    out = []
    for n in sd.subject_names(root) if names is None else names:
        folder = Path(root) / n
        topics = [t["topic"] for t in sd.parse_progress(sd._read(folder / "progress.md"), date.today().isoformat())]
        rename, groups = _renamer(folder, [{"topic": t} for t in topics], ()), {}
        for r, _ in pt.mistake_rows(folder):
            if topics and key(rename(r["Topic"])) not in {key(t) for t in topics}:
                groups.setdefault(r["Topic"], []).append(f"{r['Topic']}: {r['Why it was wrong']}")
        if not groups:
            continue
        asked = [f"{topic}. {' '.join(texts)}" for topic, texts in groups.items()]
        if embed:
            vecs = embed(asked + topics)
            near = [[pt.cosine(q, t) for t in vecs[len(asked):]] for q in vecs[:len(asked)]]
        else:
            near = [[len(pt.words(q) & pt.words(t)) / (len(pt.words(t)) or 1) for t in topics] for q in asked]
        for (topic, texts), scores in zip(groups.items(), near):
            lead = _LEADING_ID.match(topic)

            def rank(i):
                other = _LEADING_ID.match(topics[i])
                return (bool(lead and other and lead.group(1).lower() == other.group(1).lower()),
                        first_word(topic) == first_word(topics[i]), scores[i])
            best = sorted(range(len(topics)), key=rank, reverse=True)[:k]
            out.append({"subject": n, "mistakes_say": topic, "count": len(texts), "topic": topics[best[0]],
                        "others": [topics[i] for i in best[1:]]})
    return out
