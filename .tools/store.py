"""Where a study folder keeps its student memory (study.db), and what the planner and the dashboard read from it.

The memory itself (student-memory/) knows nothing about folders. This module does: every folder with a
CLAUDE.md is a subject, and a new one starts with the topics of its syllabus. Standard library only.
"""

import sys
from contextlib import contextmanager
from pathlib import Path

import studydata as sd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "student-memory"))
from memory import Memory, key  # noqa: E402

FILE = "study.db"
# what the study folder used before the memory: `study switch` moves their content over
OLD_FILES = ("progress.md", "mistakes.md", "mistakes-archive.md", "patterns.md", "deadlines.md", "events.jsonl")


class NotSwitched(Exception):
    """Some subjects still keep their progress in the old files, and the memory doesn't have them yet."""

    def __init__(self, names):
        self.names = names
        super().__init__(f"Your progress in {', '.join(names)} is still in the old Markdown files. Move it once into the "
                         "student memory:\n  study switch           (a trial: shows what will happen, changes nothing)"
                         "\n  study switch --apply   (does it, and keeps a backup)")


def old_files(folder):
    return [folder / n for n in OLD_FILES if (folder / n).is_file()]


def waiting(root, known=()):
    """Subjects with old files that aren't in the memory yet."""
    have = {key(n) for n in known}
    return [n for n in sd.subject_names(root) if key(n) not in have and old_files(Path(root) / n)]


@contextmanager
def opened(root):
    """The study folder's Memory, with every subject folder in it. Raises NotSwitched rather than show an
    empty subject whose progress is still in the old files."""
    root, names = Path(root), sd.subject_names(root)
    exists = (root / FILE).is_file()
    if not exists and (left := waiting(root)):
        raise NotSwitched(left)
    with Memory(root / FILE if exists or names else ":memory:") as m:
        if left := waiting(root, m.subjects()):
            raise NotSwitched(left)
        known = {key(n) for n in m.subjects()}
        for name in names:
            if key(name) not in known:
                with m.saving(f"new subject {name}"):
                    m.add_subject(name)
                    for row in sd.syllabus_rows(sd._read(root / name / "syllabus.md")):
                        m.add_topic(name, row["topic"])
        yield m


def read(memory, name, today, resumed=None):
    """One subject for the planner and the dashboard: {topics, mistakes, events, deadlines, warnings}."""
    mistakes = memory.mistakes(name)
    return {
        "topics": [{"topic": t["name"], "level": t["level"], "last": t["last"], "next": t["next"], "interval": t["interval"],
                    "overdue": sd.overdue(t["next"], today, resumed),
                    "open": sum(m["open"] and m["topic"] == t["name"] for m in mistakes)} for t in memory.topics(name)],
        "mistakes": [{"id": m["id"], "topic": m["topic"] or m["topic_name"], "why": m["why"], "open": m["open"]} for m in mistakes],
        "events": [{"ts": a["at"].replace(" ", "T"), "topic": a["topic"], "kind": a["kind"], "verdict": a["verdict"],
                    "level_after": a["level"], "interval_after": a["interval"]} for a in memory.answers(name)],
        "deadlines": [{"item": d["item"], "kind": d["kind"], "date": d["day"],
                       "days": sd.days_between(today, d["day"]) if d["day"] else None, "points": d["points"], "got": d["got"],
                       "need": d["need"], "done": bool(d["done"]), "notes": d["notes"]} for d in memory.deadlines(name)],
        "warnings": []}


def load(root, name, today, resumed=None):
    with opened(root) as m:
        data = read(m, name, today, resumed)
    if left := old_files(Path(root) / name):  # written by hand or by an old chat after the switch
        data["warnings"] = [f"{name}/{', '.join(p.name for p in left)}: not used any more, nothing written there counts"]
    return data


def set_deadline_date(root, subject, item, day):
    """False when the subject has no such deadline."""
    if not sd._valid_date(day):
        raise ValueError("date must be YYYY-MM-DD")
    with opened(root) as m:
        if key(item) not in {key(d["item"]) for d in m.deadlines(subject)}:
            return False
        m.set_deadline(subject, item, day=day)
    return True
