"""Student memory: what a tutor knows about one student, in one local SQLite file.

Topics with their review schedule, every graded answer, mistakes and what became of them, the habits behind
mistakes, dated notes and deadlines. Standard library only. It knows nothing about the study app, its files
or the AI that tutors: callers use the methods of `Memory` and never write SQL. See README.md here.

What can be worked out is never stored: whether a mistake is fixed, a habit's state, what worked.
Each saving method saves everything or nothing, and `undo` takes the last one back.
"""

import difflib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

VERSION = 1
LADDER = (1, 3, 7, 16, 35)  # days until the next review
KINDS = ("lesson", "recall", "quiz", "exam", "drawing")
VERDICTS = ("wrong", "partly", "correct")  # worst first
DEADLINE_KINDS = ("exam", "test", "homework", "lab")
FIRST_LEVEL = {"wrong": 1, "partly": 2, "correct": 3}
# research behind these: mistake-memory/research.md
FIXED_CHECKS, FIXED_DAYS = 2, 7     # 2 checks on different days, the last a week or more after the mistake
QUIET_DAYS, QUIET_RETURNED = 14, 35  # then this long without trouble: after that it counts as coming back

SCHEMA = """
CREATE TABLE subject (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, key TEXT NOT NULL UNIQUE);
CREATE TABLE topic (
  id INTEGER PRIMARY KEY, subject_id INTEGER NOT NULL REFERENCES subject(id),
  name TEXT NOT NULL CHECK (name <> ''), key TEXT NOT NULL,
  level INTEGER NOT NULL DEFAULT 0 CHECK (level BETWEEN 0 AND 5),
  interval INTEGER CHECK (interval > 0), last TEXT CHECK (last IS date(last)), next TEXT CHECK (next IS date(next)),
  UNIQUE (subject_id, key));
CREATE TABLE topic_note (
  id INTEGER PRIMARY KEY, topic_id INTEGER NOT NULL REFERENCES topic(id),
  day TEXT CHECK (day IS date(day)), text TEXT NOT NULL);
CREATE TABLE answer (
  id INTEGER PRIMARY KEY, subject_id INTEGER NOT NULL REFERENCES subject(id),
  topic_id INTEGER REFERENCES topic(id), topic_name TEXT NOT NULL,
  at TEXT NOT NULL CHECK (datetime(at) IS NOT NULL),
  kind TEXT NOT NULL CHECK (kind IN ('lesson','recall','quiz','exam','drawing','import')),
  verdict TEXT NOT NULL CHECK (verdict IN ('wrong','partly','correct','imported')),
  level_before INTEGER, interval_before INTEGER, level INTEGER, interval INTEGER);
CREATE TABLE habit (
  id INTEGER PRIMARY KEY, subject_id INTEGER NOT NULL REFERENCES subject(id),
  number INTEGER NOT NULL CHECK (number > 0), cause TEXT NOT NULL CHECK (cause <> ''),
  UNIQUE (subject_id, number));
CREATE TABLE habit_attempt (
  id INTEGER PRIMARY KEY, habit_id INTEGER NOT NULL REFERENCES habit(id),
  day TEXT CHECK (day IS date(day)), approach TEXT NOT NULL);
CREATE TABLE mistake (
  id INTEGER PRIMARY KEY, subject_id INTEGER NOT NULL REFERENCES subject(id),
  topic_id INTEGER REFERENCES topic(id), topic_name TEXT NOT NULL,
  habit_id INTEGER REFERENCES habit(id),
  question TEXT NOT NULL, answer TEXT NOT NULL, why TEXT NOT NULL, source TEXT NOT NULL,
  guessed INTEGER NOT NULL DEFAULT 0 CHECK (guessed IN (0, 1)));
CREATE TABLE mistake_event (
  id INTEGER PRIMARY KEY, mistake_id INTEGER NOT NULL REFERENCES mistake(id),
  day TEXT CHECK (day IS date(day)),
  what TEXT NOT NULL CHECK (what IN ('wrong','check','guess','archived','came back')));
CREATE TABLE deadline (
  id INTEGER PRIMARY KEY, subject_id INTEGER NOT NULL REFERENCES subject(id),
  item TEXT NOT NULL CHECK (item <> ''), key TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('exam','test','homework','lab')),
  day TEXT CHECK (day IS date(day)), points REAL, got REAL, need REAL,
  done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)), notes TEXT NOT NULL DEFAULT '',
  UNIQUE (subject_id, key));
CREATE TABLE change (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, label TEXT NOT NULL, reverse TEXT NOT NULL);
CREATE INDEX answer_topic ON answer(topic_id, at);
CREATE INDEX note_topic ON topic_note(topic_id);
CREATE INDEX event_mistake ON mistake_event(mistake_id);
"""


class UnknownName(ValueError):
    """A subject, topic, habit or mistake that isn't in the memory. `close`: the nearest known names."""

    def __init__(self, what, name, close=()):
        self.close = list(close)
        hint = f" Closest: {' · '.join(self.close)}" if self.close else ""
        super().__init__(f"no {what} '{name}'.{hint}")


def key(name):
    return " ".join(str(name or "").split()).casefold()


def _day(day):
    """A date, datetime or YYYY-MM-DD string as YYYY-MM-DD. None: today."""
    if day is None:
        return date.today().isoformat()
    if isinstance(day, datetime):
        return day.date().isoformat()
    if isinstance(day, date):
        return day.isoformat()
    return datetime.strptime(str(day), "%Y-%m-%d").date().isoformat()


def _gap(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


# ---------- the rules, as plain functions ----------

def schedule(level, interval, verdict):
    """(level, interval in days) after an answer. The first answer on a new topic sets its level."""
    if not level:
        return FIRST_LEVEL[verdict], LADDER[0]
    if verdict == "wrong":
        return max(level - 1, 1), LADDER[0]
    if verdict == "partly":
        return level, interval or LADDER[0]
    return min(level + 1, 5), next((d for d in LADDER if d > (interval or 0)), LADDER[-1])


def _mistake_state(events):
    """Everything worked out from a mistake's events, oldest first."""
    wrong = [e["day"] for e in events if e["what"] in ("wrong", "came back") and e["day"]]
    last = max(wrong, default=None)
    checks = sorted({e["day"] for e in events if e["what"] == "check" and e["day"] and (not last or e["day"] > last)})
    returned = sum(e["what"] == "came back" for e in events)
    fixed = len(checks) >= FIXED_CHECKS and (not last or _gap(last, checks[-1]) >= FIXED_DAYS)
    archived = next((e["what"] == "archived" for e in reversed(events) if e["what"] not in ("check", "guess")), False)
    return {"wrong": sorted(wrong), "last_wrong": last, "checks": checks, "returned": returned, "fixed": fixed,
            "archived": archived, "open": not archived and not fixed}


def _stayed_fixed(state, day):
    """Fixed, and then quiet long enough that the same mistake now is a return, not one more try."""
    return state["archived"] or state["fixed"] and _gap(state["checks"][-1], day) >= (
        QUIET_RETURNED if state["returned"] else QUIET_DAYS)


def _habit_state(wrong, checks, open_count):
    if not wrong:
        return "new"
    if not open_count:
        return "fixed"
    held = sum(c > max(wrong) for c in checks)
    if held:
        return f"holding {held}✓"
    return "came back" if any(c < max(wrong) for c in checks) else "active"


def _worked(day, wrong, checks):
    """True or False by the next answer on the habit after an attempt, None when there is none yet.
    A wrong answer and a check on the same day count as wrong."""
    if not day:
        return None
    bad, good = (min((d for d in days if d > day), default=None) for days in (wrong, checks))
    if not bad and not good:
        return None
    return not bad or bool(good and good < bad)


class Memory:
    """One student's memory. `Memory(path)` opens it, or creates it. Days are YYYY-MM-DD or dates; left
    out, they mean today. Use one Memory per thread, and `with` to close it."""

    def __init__(self, path):
        self.db = sqlite3.connect(str(path), isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self._reverse = None
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0 and not self._all("SELECT name FROM sqlite_master"):
            self.db.executescript(f"BEGIN; {SCHEMA} PRAGMA user_version = {VERSION}; COMMIT;")
        elif version != VERSION:
            self.db.close()
            raise ValueError(f"{path} is not a student memory this version can read (version {version}, needs {VERSION})")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.db.close()

    def backup(self, path):
        """A complete copy, safe while the memory is in use. Never overwrites a file."""
        if Path(path).exists():
            raise FileExistsError(path)
        copy = sqlite3.connect(str(path))
        try:
            self.db.backup(copy)
        finally:
            copy.close()

    # ---------- saving: all or nothing, and remembered for undo ----------

    def _all(self, sql, *args):
        return [dict(r) for r in self.db.execute(sql, args)]

    @contextmanager
    def saving(self, label):
        """Group several saves into one: they succeed, fail and are undone together."""
        if self._reverse is not None:  # already inside a group
            yield
            return
        self.db.execute("BEGIN IMMEDIATE")
        self._reverse = []
        try:
            yield
            if self._reverse:
                self.db.execute("INSERT INTO change (at, label, reverse) VALUES (?, ?, ?)",
                                (datetime.now().isoformat(" ", "seconds"), label,
                                 json.dumps(self._reverse[::-1], ensure_ascii=False)))
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        finally:
            self._reverse = None

    def _insert(self, table, **values):
        marks = ", ".join("?" for _ in values)
        row = self.db.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})", tuple(values.values())).lastrowid
        self._reverse.append([table, row, None])
        return row

    def _update(self, table, row, **values):
        old = self._all(f"SELECT {', '.join(values)} FROM {table} WHERE id = ?", row)[0]
        self._reverse.append([table, row, old])
        self.db.execute(f"UPDATE {table} SET {', '.join(f'{c} = ?' for c in values)} WHERE id = ?", (*values.values(), row))

    def undo(self):
        """Take back the last save. Returns what it was, or None when there is nothing to undo."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            last = self._all("SELECT * FROM change ORDER BY id DESC LIMIT 1")
            for table, row, old in json.loads(last[0]["reverse"]) if last else []:
                if old is None:
                    self.db.execute(f"DELETE FROM {table} WHERE id = ?", (row,))
                else:
                    self.db.execute(f"UPDATE {table} SET {', '.join(f'{c} = ?' for c in old)} WHERE id = ?", (*old.values(), row))
            if last:
                self.db.execute("DELETE FROM change WHERE id = ?", (last[0]["id"],))
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return last[0]["label"] if last else None

    def load(self, subjects):
        """Add whole subjects with their history: what another store already knows. Not undoable.

        Each subject: {name, topics, answers, habits, mistakes, deadlines}, with the fields the reading methods
        return, plus `notes` [{day, text}] on a topic and `number` on a habit. A topic name that isn't among the
        subject's topics is kept as text, and the mistake or answer stays without a topic."""
        known = {key(n) for n in self.subjects()}
        if clash := [s["name"] for s in subjects if key(s["name"]) in known]:
            raise ValueError(f"already in this memory: {', '.join(clash)}")
        with self.saving("load"):
            for s in subjects:
                sid = self._insert("subject", name=s["name"], key=key(s["name"]))
                topics, habits = {}, {}
                for t in s["topics"]:
                    topics[key(t["name"])] = tid = self._insert(
                        "topic", subject_id=sid, name=t["name"], key=key(t["name"]), level=t["level"],
                        interval=t["interval"], last=t["last"], next=t["next"])
                    for n in t["notes"]:
                        self._insert("topic_note", topic_id=tid, **n)
                for a in s["answers"]:
                    self._insert("answer", subject_id=sid, topic_id=topics.get(key(a["topic"])), topic_name=a["topic"],
                                 at=a["at"], kind=a["kind"], verdict=a["verdict"], level=a["level"], interval=a["interval"])
                for h in s["habits"]:
                    habits[f"P{h['number']}"] = hid = self._insert("habit", subject_id=sid, number=h["number"], cause=h["cause"])
                    for a in h["attempts"]:
                        self._insert("habit_attempt", habit_id=hid, **a)
                for m in s["mistakes"]:
                    mid = self._insert("mistake", subject_id=sid, topic_id=topics.get(key(m["topic"])), topic_name=m["topic"],
                                       habit_id=habits[m["habit"]] if m["habit"] else None, guessed=int(m["guessed"]),
                                       **{k: m[k] for k in ("question", "answer", "why", "source")})
                    for e in m["events"]:
                        self._insert("mistake_event", mistake_id=mid, **e)
                for d in s["deadlines"]:
                    self._insert("deadline", subject_id=sid, key=key(d["item"]), **dict(d, done=int(d["done"])))
            self._reverse.clear()

    # ---------- finding things by name ----------

    def _subject(self, name):
        found = self._all("SELECT id FROM subject WHERE key = ?", key(name))
        if not found:
            raise UnknownName("subject", name, self.subjects())
        return found[0]["id"]

    def _topic(self, subject_id, name):
        rows = self._all("SELECT * FROM topic WHERE subject_id = ?", subject_id)
        # the name itself, or whole words that only one topic starts with
        found = [r for r in rows if r["key"] == key(name)] or [
            r for r in rows if key(name) and re.match(re.escape(key(name)) + r"\b", r["key"])]
        if len(found) != 1:
            raise UnknownName("topic", name, _closest(name, [r["name"] for r in rows]))
        return found[0]

    def _habit(self, subject_id, habit):
        number = str(habit).upper().lstrip("P")
        found = self._all("SELECT * FROM habit WHERE subject_id = ? AND number = ?", subject_id, number)
        if not found:
            raise UnknownName("habit", habit)
        return found[0]

    def _events(self, mistake):
        if not self._all("SELECT id FROM mistake WHERE id = ?", mistake):
            raise UnknownName("mistake", mistake)
        return self._all("SELECT day, what FROM mistake_event WHERE mistake_id = ? ORDER BY id", mistake)

    # ---------- subjects and topics ----------

    def subjects(self):
        return [r["name"] for r in self._all("SELECT name FROM subject ORDER BY name")]

    def add_subject(self, name):
        name = " ".join(name.split())
        if not name:
            raise ValueError("a subject needs a name")
        if not self._all("SELECT id FROM subject WHERE key = ?", key(name)):
            with self.saving(f"new subject {name}"):
                self._insert("subject", name=name, key=key(name))

    def add_topic(self, subject, name):
        """Add a topic that hasn't been studied yet. Does nothing when it is already there."""
        sid, name = self._subject(subject), " ".join(name.split())
        if not self._all("SELECT id FROM topic WHERE subject_id = ? AND key = ?", sid, key(name)):
            with self.saving(f"new topic {name}"):
                self._insert("topic", subject_id=sid, name=name, key=key(name))

    def rename_topic(self, subject, old, new):
        sid, new = self._subject(subject), " ".join(new.split())
        t = self._topic(sid, old)
        if any(r["key"] == key(new) and r["id"] != t["id"] for r in self._all("SELECT id, key FROM topic WHERE subject_id = ?", sid)):
            raise ValueError(f"there is already a topic '{new}'")
        with self.saving(f"rename topic {t['name']}"):
            self._update("topic", t["id"], name=new, key=key(new))

    def topics(self, subject):
        """[{name, level, interval, last, next}] in course order."""
        return self._all("SELECT name, level, interval, last, next FROM topic WHERE subject_id = ? ORDER BY id",
                         self._subject(subject))

    def topic(self, subject, name):
        """One topic, like in `topics`. The beginning of its name is enough when no other topic starts the same."""
        t = self._topic(self._subject(subject), name)
        return {k: t[k] for k in ("name", "level", "interval", "last", "next")}

    def note(self, subject, topic, text, day=None):
        if not text.strip():
            raise ValueError("an empty note")
        t = self._topic(self._subject(subject), topic)
        with self.saving(f"note on {t['name']}"):
            self._insert("topic_note", topic_id=t["id"], day=_day(day), text=text.strip())

    def notes(self, subject, topic, limit=None):
        """[{day, text}], newest first; undated ones last."""
        t = self._topic(self._subject(subject), topic)
        return self._all("SELECT day, text FROM topic_note WHERE topic_id = ? ORDER BY day IS NULL, day DESC, id DESC LIMIT ?",
                         t["id"], -1 if limit is None else limit)

    # ---------- answers and the schedule ----------

    def answer(self, subject, topic, kind, verdict, at=None):
        """Record a graded answer and reschedule its topic. Returns the topic as saved.

        A topic moves at most one step a day: several answers on one day count as the worst of them, so a
        ten-question quiz can't push a topic to the top of the ladder."""
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")
        if verdict not in VERDICTS:
            raise ValueError(f"verdict must be one of {', '.join(VERDICTS)}")
        at = at or datetime.now()
        sid, day = self._subject(subject), _day(at)
        with self.saving(f"{verdict} {kind} on {topic}"):
            t = self._topic(sid, topic)
            if t["last"] and t["last"] > day:
                raise ValueError(f"{t['name']} was already studied later, on {t['last']}")
            today = self._all("SELECT * FROM answer WHERE topic_id = ? AND date(at) = ? AND kind <> 'import' "
                              "AND level_before IS NOT NULL ORDER BY id", t["id"], day)
            before = (today[0]["level_before"], today[0]["interval_before"]) if today else (t["level"], t["interval"])
            worst = min([verdict] + [a["verdict"] for a in today], key=VERDICTS.index)
            level, interval = schedule(*before, worst)
            due = (date.fromisoformat(day) + timedelta(days=interval)).isoformat()
            self._insert("answer", subject_id=sid, topic_id=t["id"], topic_name=t["name"],
                         at=at.isoformat(" ", "seconds") if isinstance(at, datetime) else f"{day} 00:00:00",
                         kind=kind, verdict=verdict, level_before=before[0], interval_before=before[1],
                         level=level, interval=interval)
            self._update("topic", t["id"], level=level, interval=interval, last=day, next=due)
        return {"name": t["name"], "level": level, "interval": interval, "last": day, "next": due}

    def answers(self, subject):
        """[{at, topic, known, kind, verdict, level, interval}], oldest first. known: the topic exists."""
        return [dict(r, known=bool(r["known"])) for r in self._all(
            "SELECT a.at, coalesce(t.name, a.topic_name) AS topic, t.id IS NOT NULL AS known, a.kind, a.verdict, "
            "a.level, a.interval FROM answer a LEFT JOIN topic t ON t.id = a.topic_id WHERE a.subject_id = ? "
            "ORDER BY a.at, a.id", self._subject(subject))]

    # ---------- mistakes ----------

    def add_mistake(self, subject, topic, question, answer, why, source="", habit=None, guessed=False, day=None):
        """Record a new mistake; returns its number. habit: "P3", or None for a one-off slip."""
        sid, day = self._subject(subject), _day(day)
        if not why.strip():
            raise ValueError("a mistake needs the reason it was wrong")
        t, h = self._topic(sid, topic), self._habit(sid, habit) if habit else None
        with self.saving(f"mistake on {t['name']}"):
            n = self._insert("mistake", subject_id=sid, topic_id=t["id"], topic_name=t["name"],
                             habit_id=h and h["id"], question=question, answer=answer, why=why, source=source,
                             guessed=int(guessed))
            self._insert("mistake_event", mistake_id=n, day=day, what="wrong")
        return n

    def wrong_again(self, mistake, day=None):
        """The same mistake once more: it is open again and its checks start over. After a long quiet time it
        counts as coming back, and then has to stay quiet longer. Returns whether it came back."""
        day = _day(day)
        back = _stayed_fixed(_mistake_state(self._events(mistake)), day)
        with self.saving(f"mistake {mistake} {'came back' if back else 'wrong again'}"):
            self._insert("mistake_event", mistake_id=mistake, day=day, what="came back" if back else "wrong")
        return back

    def passed_check(self, mistake, day=None):
        """A right answer on a fresh example. It counts only on a later day than the last wrong answer."""
        day, state = _day(day), _mistake_state(self._events(mistake))
        if state["archived"]:
            raise ValueError(f"mistake {mistake} is already archived")
        if state["last_wrong"] and day <= state["last_wrong"]:
            raise ValueError(f"a check counts only after {state['last_wrong']}, the day of the last wrong answer")
        if day not in state["checks"]:
            with self.saving(f"check passed on mistake {mistake}"):
                self._insert("mistake_event", mistake_id=mistake, day=day, what="check")

    def only_guessed(self, mistake, day=None):
        """The right answer of that day was a guess: it no longer counts as a check."""
        day = _day(day)
        self._events(mistake)
        found = self._all("SELECT id FROM mistake_event WHERE mistake_id = ? AND day = ? AND what = 'check'", mistake, day)
        if not found:
            raise ValueError(f"mistake {mistake} has no check on {day}")
        with self.saving(f"check on mistake {mistake} was a guess"):
            for e in found:
                self._update("mistake_event", e["id"], what="guess")

    def link_mistake(self, mistake, topic=None, habit=None):
        """Put a mistake under a topic, a habit, or both."""
        self._events(mistake)
        sid = self._all("SELECT subject_id FROM mistake WHERE id = ?", mistake)[0]["subject_id"]
        new = {}
        if topic is not None:
            t = self._topic(sid, topic)
            new.update(topic_id=t["id"], topic_name=t["name"])
        if habit is not None:
            new["habit_id"] = self._habit(sid, habit)["id"]
        if new:
            with self.saving(f"link mistake {mistake}"):
                self._update("mistake", mistake, **new)

    def mistakes(self, subject, habit=None, only_open=False):
        """Mistakes with what became of them: {id, topic (None when it matches none), topic_name, habit,
        question, answer, why, source, guessed, wrong, last_wrong, checks, returned, fixed, archived, open, events}."""
        sid = self._subject(subject)
        number = self._habit(sid, habit)["number"] if habit else None
        events = {}
        for e in self._all("SELECT e.mistake_id, e.day, e.what FROM mistake_event e JOIN mistake m ON m.id = e.mistake_id "
                           "WHERE m.subject_id = ? ORDER BY e.id", sid):
            events.setdefault(e.pop("mistake_id"), []).append(e)
        out = []
        for m in self._all("SELECT m.id, t.name AS topic, m.topic_name, h.number AS habit, m.question, m.answer, m.why, "
                           "m.source, m.guessed FROM mistake m LEFT JOIN topic t ON t.id = m.topic_id "
                           "LEFT JOIN habit h ON h.id = m.habit_id WHERE m.subject_id = ? ORDER BY m.id", sid):
            if number and m["habit"] != number:
                continue
            mine = events.get(m["id"], [])
            m.update(_mistake_state(mine), guessed=bool(m["guessed"]), events=mine,
                     habit=f"P{m['habit']}" if m["habit"] else None)
            if m["open"] or not only_open:
                out.append(m)
        return out

    # ---------- habits ----------

    def add_habit(self, subject, cause):
        """Record a root cause behind mistakes; returns its ID, like "P3"."""
        sid = self._subject(subject)
        with self.saving("new habit"):
            number = self._all("SELECT coalesce(max(number), 0) + 1 AS n FROM habit WHERE subject_id = ?", sid)[0]["n"]
            self._insert("habit", subject_id=sid, number=number, cause=" ".join(cause.split()))
        return f"P{number}"

    def tried(self, subject, habit, approach, day=None):
        """Record a way of teaching a habit. Whether it worked follows from the next answer on it."""
        h = self._habit(self._subject(subject), habit)
        with self.saving(f"attempt on P{h['number']}"):
            self._insert("habit_attempt", habit_id=h["id"], day=_day(day), approach=" ".join(approach.split()))

    def habits(self, subject):
        """[{habit, cause, state, seen, wrong, attempts: [{day, approach, worked: True | False | None}]}]
        state: new · active · came back · holding N✓ · fixed."""
        sid, out, rows = self._subject(subject), [], self.mistakes(subject)
        for h in self._all("SELECT * FROM habit WHERE subject_id = ? ORDER BY number", sid):
            mine = [m for m in rows if m["habit"] == f"P{h['number']}"]
            wrong = sorted(d for m in mine for d in m["wrong"])
            checks = [e["day"] for m in mine for e in m["events"] if e["what"] == "check" and e["day"]]
            tries = self._all("SELECT day, approach FROM habit_attempt WHERE habit_id = ? ORDER BY id", h["id"])
            out.append({"habit": f"P{h['number']}", "cause": h["cause"], "seen": len(wrong), "wrong": wrong,
                        "state": _habit_state(wrong, checks, sum(m["open"] for m in mine)),
                        "attempts": [dict(a, worked=_worked(a["day"], wrong, checks)) for a in tries]})
        return out

    # ---------- deadlines ----------

    def set_deadline(self, subject, item, **fields):
        """Add a deadline or change the given fields: kind, day, points, got, need, done, notes."""
        allowed = {"kind", "day", "points", "got", "need", "done", "notes"}
        if set(fields) - allowed:
            raise ValueError(f"unknown deadline field: {', '.join(sorted(set(fields) - allowed))}")
        sid = self._subject(subject)
        if fields.get("day") is not None:
            fields["day"] = _day(fields["day"])
        if fields.get("got") is not None:
            fields["done"] = 1  # the points are in
        if "done" in fields:
            fields["done"] = int(fields["done"])
        old = self._all("SELECT id FROM deadline WHERE subject_id = ? AND key = ?", sid, key(item))
        if old and not fields:
            return
        with self.saving(f"deadline {item}"):
            if old:
                self._update("deadline", old[0]["id"], **fields)
            else:
                self._insert("deadline", subject_id=sid, item=" ".join(item.split()), key=key(item),
                             **dict({"kind": "homework"}, **fields))

    def deadlines(self, subject):
        return [dict(d, done=bool(d["done"])) for d in self._all(
            "SELECT item, kind, day, points, got, need, done, notes FROM deadline WHERE subject_id = ? ORDER BY id",
            self._subject(subject))]


def _closest(name, names, k=3):
    """The known names most like this one: shared words first, then similar spelling."""
    want = set(key(name).split())

    def score(other):
        return (len(want & set(key(other).split())) / (len(want) or 1)
                + difflib.SequenceMatcher(None, key(name), key(other)).ratio())
    return [n for n in sorted(names, key=score, reverse=True)[:k] if score(n) >= 0.5]
