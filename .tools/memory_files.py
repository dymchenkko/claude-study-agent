"""Between the Markdown study files and the SQLite student memory (student-memory/).

  import_files    progress, mistakes + archive, patterns, deadlines and events.jsonl -> a new memory. Then it
                  exports that memory to a temporary folder, reads both with the app's own readers and lists
                  every difference, so a silent loss can't pass.
  export_files    a memory -> the same Markdown files
  suggest_topics  mistakes whose topic name matches no topic: the closest topics, for a person to check

The study files are only ever read. Standard library only.
"""

import json
import re
import shutil
import sqlite3
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

import planner
import studydata as sd
import studytable

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "mistake-memory"), str(REPO / "student-memory")]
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


def _extra_text(folder):
    """Lines outside the tables that the template doesn't have: the memory doesn't take them over."""
    out = []
    for name in ("progress.md", "mistakes.md", "patterns.md", "deadlines.md"):
        md, template = sd._read(folder / name), sd._read(REPO / "_template" / name).replace("{{SUBJECT}}", folder.name)
        t = studytable.find(md, sd.TABLES[name])
        outside = (t.before + t.after if t else md).splitlines()
        known = {l.strip() for l in template.splitlines()}
        extra = [l for l in outside if l.strip() and l.strip() not in known and not l.startswith("# ")]
        if extra:
            out.append(f"{folder.name}/{name}: {len(extra)} line(s) of text outside the table stay only in the file")
    return out


def read_subject(folder, today, matches=()):
    """(the subject as Memory.load takes it, remarks about what doesn't carry over as it is)."""
    folder, remarks = Path(folder), []
    topics = sd.parse_progress(sd._read(folder / "progress.md"), today)
    rename = _renamer(folder, topics, matches)
    remarks += sd.unclear_rows(folder) + _extra_text(folder)
    found = []
    for name, archived in (("mistakes.md", False), (mk.ARCHIVE, True)):
        for r in mk.read(folder / name)[2]:
            m, rest = _mistake(r, archived, rename)
            found.append(m)
            if rest:
                remarks.append(f"{folder.name}/{name}: the Date cell \"{r['Date']}\" has more than dates; only the dates are kept")
            if not archived and "✅" in r["Fixed?"] and not mk.is_fixed(r):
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


def export_files(database, folder):
    """Write every subject of a memory below `folder`, which must be empty or new. Returns their names."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder} is not empty: export into a new folder, so nothing is overwritten")
    with Memory(database) as m:
        names = m.subjects()
        for name in names:
            export_subject(m, name, folder / name)
    return names


# ---------- the proof: read both sides with the app's readers and compare ----------

def _readable(folder, today, rename=lambda name: name):
    """A subject's data as comparable rows, per kind."""
    def words(text):
        return tuple(sorted(str(text).split()))  # dated notes are stored newest first, so the order may change
    topics = sd.parse_progress(sd._read(folder / "progress.md"), today)
    out = {"topics": [(t["topic"], t["level"], t["last"], t["next"], t["interval"], words(t["notes"])) for t in topics]}
    for kind, name in (("open mistakes", "mistakes.md"), ("archived mistakes", mk.ARCHIVE)):
        out[kind] = [(rename(r["Topic"]), tuple(mk.DATE.findall(r["Date"])), tuple(mk.checks(r)), mk.came_back(r), mk.is_fixed(r),
                      pt.pattern_of(r), r["Question (short)"], r["My answer"], r["Why it was wrong"], r["Source"])
                     for r in mk.read(folder / name)[2]]
    evidence = pt.evidence(folder)
    none = {"wrong": [], "checks": [], "open": 0}
    out["habits"] = [(p["ID"].strip(), p["Pattern"], pt.state(evidence.get(p["ID"].strip(), none)),
                      pt.marks(p["What worked"], evidence.get(p["ID"].strip(), none))) for p in pt.read(folder)[1]]
    out["deadlines"] = [tuple(d.items()) for d in sd.parse_deadlines(sd._read(folder / "deadlines.md"), today)]
    out["answers"] = [(e["ts"][:19], e["topic"], e["kind"], e["verdict"], e.get("level_after"), e.get("interval_after"))
                      for e in sd.read_events(folder)[0]]
    return out


def _picks(root, names, today):
    return [(p["subject"], p["topic"], p["kind"]) for p in
            planner.build_picks([planner.subject_state(root, n, today) for n in names])]


def import_files(root, database, matches=(), today=None):
    """Fill a new memory from a study folder and check it. Returns (report lines, whether everything matches)."""
    root, database, today = Path(root), Path(database), today or date.today().isoformat()
    if database.exists():
        raise ValueError(f"{database} already exists: choose a new file")
    names = sd.subject_names(root)
    if not names:
        raise ValueError(f"no subjects in {root}")
    subjects, remarks = [], []
    for n in names:
        s, r = read_subject(root / n, today, matches)
        subjects.append(s)
        remarks += r
    try:
        with Memory(database) as m:
            m.load(subjects)
            lost = {n: sum(x["topic"] is None for x in m.mistakes(n)) for n in names}
            loose = {n: sum(x["topic"] is None for x in m.mistakes(n, only_open=True)) for n in names}
    except BaseException as e:
        database.unlink(missing_ok=True)
        if isinstance(e, (KeyError, sqlite3.Error)):
            raise ValueError(f"a value the memory doesn't accept ({e})") from e
        raise

    report, ok = [f"{'':<20}{'files':>7}{'memory':>8}"], True
    with tempfile.TemporaryDirectory() as tmp:
        back = Path(tmp) / "back"
        export_files(database, back)
        total, problems = Counter(), []
        for n in names:
            topics = sd.parse_progress(sd._read(root / n / "progress.md"), today)
            a, b = _readable(root / n, today, _renamer(root / n, topics, matches)), _readable(back / n, today)
            for kind in a:
                total[kind, 0] += len(a[kind])
                total[kind, 1] += len(b[kind])
                gone, new = Counter(a[kind]) - Counter(b[kind]), Counter(b[kind]) - Counter(a[kind])
                problems += [f"  ✗ {n}, {kind}: only in the files: {str(x)[:200]}" for x in gone]
                problems += [f"  ✗ {n}, {kind}: only in the memory: {str(x)[:200]}" for x in new]
            for extra in ("CLAUDE.md", "syllabus.md", "links.json"):
                if (root / n / extra).exists():
                    shutil.copyfile(root / n / extra, back / n / extra)
            (back / n / "sessions").mkdir()
            for d in sd.session_dates(root / n):
                (back / n / "sessions" / f"{d}.md").touch()
        for kind in a:
            report.append(f"{kind:<20}{total[kind, 0]:>7}{total[kind, 1]:>8}")
        ok = not problems
        report += ["", "Every row reads back the same." if ok else "Differences:"] + problems
        before, after = _picks(root, names, today), _picks(back, names, today)
    if before == after:
        report.append("Today's picks are the same.")
    else:
        report += ["Today's picks change:"] + [f"  {mark} {' · '.join(p)}" for mark, side, other in
                                               (("before", before, after), ("after ", after, before))
                                               for p in side if p not in other]
        if sorted(before) == sorted(after):
            report.append("  only their order")
    if any(lost.values()):
        report.append(f"Mistakes without a topic: {sum(lost.values())}, of which open: {sum(loose.values())} "
                      f"({', '.join(f'{n} {k}' for n, k in loose.items() if k) or 'none'})")
    if remarks:
        report += ["", "Worth knowing:"] + [f"  · {r}" for r in remarks]
    return report, ok


# ---------- mistakes whose topic name matches no topic ----------

def first_word(name):
    return next(iter(re.findall(r"[^\W\d_]{4,}", name.casefold())), None)


def suggest_topics(root, embed=None, k=3):
    """[{subject, mistakes_say, count, topic, others}] for a person to check. A shared leading number ("L1")
    comes first, then the same first word; within that, the local model ranks by meaning, or shared words without it."""
    out = []
    for n in sd.subject_names(root):
        folder = Path(root) / n
        names = [t["topic"] for t in sd.parse_progress(sd._read(folder / "progress.md"), date.today().isoformat())]
        rename, groups = _renamer(folder, [{"topic": t} for t in names], ()), {}
        for r, _ in pt.mistake_rows(folder):
            if names and key(rename(r["Topic"])) not in {key(t) for t in names}:
                groups.setdefault(r["Topic"], []).append(pt.text(r))
        if not groups:
            continue
        asked = [f"{topic}. {' '.join(texts)}" for topic, texts in groups.items()]
        if embed:
            vecs = embed(asked + names)
            near = [[pt.cosine(q, t) for t in vecs[len(asked):]] for q in vecs[:len(asked)]]
        else:
            near = [[len(pt.words(q) & pt.words(t)) / (len(pt.words(t)) or 1) for t in names] for q in asked]
        for (topic, texts), scores in zip(groups.items(), near):
            lead = _LEADING_ID.match(topic)

            def rank(i):
                other = _LEADING_ID.match(names[i])
                return (bool(lead and other and lead.group(1).lower() == other.group(1).lower()),
                        first_word(topic) == first_word(names[i]), scores[i])
            best = sorted(range(len(names)), key=rank, reverse=True)[:k]
            out.append({"subject": n, "mistakes_say": topic, "count": len(texts), "topic": names[best[0]],
                        "others": [names[i] for i in best[1:]]})
    return out
