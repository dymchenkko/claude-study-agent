"""The `study` commands that read and save the student memory. The tutor uses only these.

Every text argument may be `-`: it is then read from standard input, for text with quotes or $ in it.
"""

import json
import sys
from datetime import date
from pathlib import Path

import memory_files
import store
import studydata as sd
from memory import DEADLINE_KINDS, KINDS, VERDICTS, key

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "mistake-memory"))
import patterns  # noqa: E402

LEECH = 3  # a mistake that came back this often needs another explanation
NOTES = 3  # how many notes on a topic to show


# ---------- showing ----------

def _many(n, word):
    return f"{n} {word}{'s' if n != 1 else ''}"


def _topic_line(t, today):
    late = sd.overdue(t["next"], today)
    due = "due today" if late == 0 else f"{_many(late, 'day')} overdue" if late else f"next {t['next']}" if t["next"] else "no review set"
    return f"level {t['level']} · last {t['last'] or '–'} · {due}"


def _mistake_lines(m):
    """One mistake in full."""
    what = "put away" if m["archived"] else "fixed" if m["fixed"] else "open"
    line = f"#{m['id']} · {m['topic'] or m['topic_name']} · {what} · wrong {', '.join(m['wrong']) or '–'}"
    line += f" · right on {', '.join(m['checks'])}" if m["checks"] else ""
    line += f" · came back {m['returned']}×" if m["returned"] else ""
    line += f" · {m['habit']}" if m["habit"] else ""
    return [line, f"   asked: {m['question']}", f"   answered: {m['answer']}{' (a guess)' if m['guessed'] else ''}",
            f"   why wrong: {m['why']}"] + ([f"   source: {m['source']}"] if m["source"] else [])


def _tried(h):
    mark = {True: " ✓", False: " ✗", None: ""}
    return "; ".join(f"{a['approach']}{mark[a['worked']]}" for a in h["attempts"])


def _numbers(mistakes):
    return " ".join(f"#{m['id']}" for m in mistakes)


def summary(memory, subject, today):
    """What a tutor reads before teaching: short, the details are one command away."""
    topics, mistakes = memory.topics(subject), memory.mistakes(subject)
    wrong = [m for m in mistakes if m["open"]]
    lines = [f"{subject} on {today}", "", "Topics (level 0-5):"]
    for t in (t for t in topics if t["level"] or t["last"]):
        mine = [m for m in wrong if m["topic"] == t["name"]]
        lines.append(f"  {t['name']} · {_topic_line(t, today)}" + (f" · open mistakes {_numbers(mine)}" if mine else ""))
    new = [t["name"] for t in topics if not (t["level"] or t["last"])]
    if new:
        lines.append(f"  Not started ({len(new)}): {'; '.join(new)}")
    if not topics:
        lines.append("  none yet: add them with study topic add")

    habits = memory.habits(subject)
    shown = [h for h in habits if h["state"] != "fixed"]
    if shown:
        lines += ["", "Habits behind the mistakes:"]
    for h in shown:
        mine = [m for m in wrong if m["habit"] == h["habit"]]
        last = f", last {h['wrong'][-1]}" if h["wrong"] else ""
        lines.append(f"  {h['habit']} · {h['state']} · seen {h['seen']}×{last} · {h['cause']}" + (f" · {_numbers(mine)}" if mine else ""))
        if h["attempts"]:
            lines.append(f"     tried: {_tried(h)}")
    if len(habits) > len(shown):
        lines.append(f"  ({_many(len(habits) - len(shown), 'habit')} fixed, not shown)")

    single = [m for m in wrong if not m["habit"]]
    if single:
        lines += ["", "One-off mistakes still open:"]
    for m in single:
        checks = f" · right on {', '.join(m['checks'])}" if m["checks"] else ""
        lines.append(f"  #{m['id']} · {m['last_wrong'] or '–'} · {m['topic'] or m['topic_name']} · {m['why']}{checks}")
    for m in wrong:
        if m["returned"] >= LEECH:
            lines.append(f"  ⚠ #{m['id']} came back {m['returned']}×: teach it another way")

    deadlines = [d for d in memory.deadlines(subject) if not d["done"]]
    if deadlines:
        lines += ["", "Deadlines:"]
    for d in deadlines:
        points = f" · {d['points']:g} points" if d["points"] is not None else ""
        points += f", {d['need']:g} to pass" if d["need"] is not None else ""
        lines.append(f"  {d['item']} ({d['kind']}) · {d['day'] or 'no date yet'}{points}" + (f" · {d['notes']}" if d["notes"] else ""))
    return lines


def topic_details(memory, subject, topic, today, every=False):
    t = memory.topic(subject, topic)
    notes = memory.notes(subject, t["name"])
    lines = [f"{t['name']} · {_topic_line(t, today)}"]
    for n in notes if every else notes[:NOTES]:
        lines.append(f"  {n['day'] or 'undated'}: {n['text']}")
    if len(notes) > NOTES and not every:
        lines.append(f"  ({_many(len(notes) - NOTES, 'older note')}: --all)")
    mine = [m for m in memory.mistakes(subject) if m["topic"] == t["name"] and (every or m["open"])]
    return lines + [line for m in mine for line in _mistake_lines(m)]


def find(mistakes, words, k):
    """Mistakes sharing words (4+ letters) with the query, put away ones too, best first."""
    want = patterns.words(words)
    scored = [(2 * len(want & patterns.words(m["topic"] or m["topic_name"])) + len(want & patterns.words(f"{m['question']} {m['why']}")), m)
              for m in mistakes]
    return [m for score, m in sorted(scored, key=lambda x: -x[0]) if score][:k]


def _shortlist(memory, subject, reason, k=3):
    found, how = patterns.candidates(memory.habits(subject), memory.mistakes(subject), reason, k, patterns.embedder())
    if not found:
        return []
    lines = [f"Closest habits (by {how}; you decide: one of these, a new one, or none):"]
    return lines + [f"  {h['habit']}  {score:.2f}  {h['cause']} · {h['state']}, seen {h['seen']}×" for score, h in found]


# ---------- the commands ----------

def _subject(memory, name):
    """The subject's own spelling, whatever the case."""
    return next((n for n in memory.subjects() if key(n) == key(name)), name)


def run_memory(memory, a):
    subject, today = _subject(memory, a.subject), date.today().isoformat()
    if a.habit:
        rows = memory.mistakes(subject, habit=a.habit)
        return [line for m in rows for line in _mistake_lines(m)] or [f"No mistakes with habit {a.habit}."]
    if a.find:
        rows = find(memory.mistakes(subject), a.find, a.k)
        return [line for m in rows for line in _mistake_lines(m)] or ["No mistake like this."]
    return topic_details(memory, subject, a.topic, today, a.all) if a.topic else summary(memory, subject, today)


def run_answer(memory, a):
    with memory.saving(f"{a.verdict} {a.kind} on {a.topic}"):
        t = memory.answer(a.subject, a.topic, a.kind, a.verdict)
        if a.note:
            memory.note(a.subject, a.topic, a.note)
    return [f"Saved: {t['name']} · {a.kind} {a.verdict} · level {t['level']} · next review {t['next']} (in {_many(t['interval'], 'day')})"]


def add_mistake(memory, a):
    n = memory.add_mistake(a.subject, a.topic, a.asked, a.answered, a.why, a.source, a.habit, a.guessed)
    lines = [f"Saved: mistake #{n}"]
    if a.habit:
        return lines + _seen(memory, a.subject, a.habit)
    near = _shortlist(memory, a.subject, f"{a.topic}: {a.why}")
    return lines + near + ([f"Same cause? study mistake link {n} --habit <ID>"] if near else [])


def _seen(memory, subject, habit):
    h = next(h for h in memory.habits(subject) if h["habit"] == f"P{str(habit).upper().lstrip('P')}")
    lines = [f"{h['habit']} now seen {h['seen']}×: {h['cause']}"]
    return lines + ([f"   tried: {_tried(h)}"] if h["attempts"] else [])


def again(memory, a):
    back = memory.wrong_again(a.number)
    return [f"Saved: #{a.number} {'came back after being fixed' if back else 'wrong again'}, its checks start over"]


def check(memory, a):
    memory.passed_check(a.number)
    m = next(m for s in memory.subjects() for m in memory.mistakes(s) if m["id"] == a.number)
    return [f"Saved: #{a.number} is fixed" if m["fixed"] else
            f"Saved: check on #{a.number}, right on {', '.join(m['checks'])}. Fixed after 2 days of right answers, the last at "
            f"least 7 days after {m['last_wrong'] or 'the mistake'}"]


def guessed(memory, a):
    memory.only_guessed(a.number)
    return [f"Saved: today's right answer on #{a.number} was a guess and doesn't count"]


def link(memory, a):
    memory.link_mistake(a.number, a.topic, a.habit)
    return [f"Saved: mistake #{a.number}"]


def add_habit(memory, a):
    with memory.saving("new habit"):
        habit = memory.add_habit(a.subject, a.cause)
        for n in a.mistakes or []:
            memory.link_mistake(n, habit=habit)
    return [f"Saved: habit {habit}"]


def tried(memory, a):
    memory.tried(a.subject, a.habit, a.approach)
    return [f"Saved. It gets ✓ when the next answer on {a.habit} is right, ✗ when it is wrong."]


def match(memory, a):
    return _shortlist(memory, a.subject, a.reason, a.k) or ["No habits yet."]


def suggest(memory, a):
    embed = patterns.embedder()
    if not embed:
        raise ValueError("needs semantic search (study setup). Without it, group the mistakes by reading them.")
    groups = patterns.suggest(memory.mistakes(a.subject), embed)
    return [line for n, g in enumerate(groups, 1) for line in
            [f"Group {n}:"] + [f"   #{m['id']} · {m['topic'] or m['topic_name']} · {m['why'][:150]}" for m in g]] or [
        "No close groups among mistakes without a habit."]


def run_note(memory, a):
    memory.note(a.subject, a.topic, a.text)
    return ["Saved: the note"]


def add_topics(memory, a):
    before = len(memory.topics(a.subject))
    with memory.saving(f"new topics in {a.subject}"):
        for name in a.names:
            memory.add_topic(a.subject, name)
    return [f"Saved: {_many(len(memory.topics(a.subject)) - before, 'new topic')}"]


def rename_topic(memory, a):
    a.old = memory.topic(a.subject, a.old)["name"]
    memory.rename_topic(a.subject, a.old, a.new)
    path = a.folder / _subject(memory, a.subject) / "links.json"
    if path.exists():  # topic links name their topics
        try:
            links = [{k: a.new if key(v) == key(a.old) else v for k, v in item.items()} for item in json.loads(path.read_text(encoding="utf-8"))]
        except (ValueError, AttributeError):
            return ["Saved: the new name. links.json can't be read, so links still use the old one"]
        path.write_text(json.dumps(links, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ["Saved: the new name"]


def run_deadline(memory, a):
    fields = {k: v for k, v in (("kind", a.kind), ("day", a.date), ("points", a.points), ("got", a.got), ("need", a.need),
                                ("notes", a.notes), ("done", a.done or None)) if v is not None}
    memory.set_deadline(a.subject, a.item, **fields)
    d = next(d for d in memory.deadlines(a.subject) if key(d["item"]) == key(a.item))
    return [f"Saved: {d['item']} ({d['kind']}) · {d['day'] or 'no date yet'}" + (" · done" if d["done"] else "")]


def run_undo(memory, a):
    label = memory.undo()
    return [f"Taken back: {label}" if label else "Nothing to take back."]


def run_export(memory, a):
    names = memory_files.export_files(memory, Path(a.to))
    return [f"Exported {', '.join(names)} to {a.to}"]


def run_switch(a):
    """Trial by default. Mistakes that name no topic get suggestions, saved for the student to check."""
    root = a.folder
    path = Path(a.matches).expanduser() if a.matches else root / ".tools" / "backup" / "topic-matches.json"
    try:
        if path.is_file():
            matches = json.loads(path.read_text(encoding="utf-8"))
        else:
            if a.matches:
                raise ValueError(f"no file {path}")
            matches = memory_files.suggest_topics(root, patterns.embedder(), names=store.waiting(root))
            if matches and a.apply:
                raise ValueError("some mistakes name no topic. Run study switch first and check the topics it suggests")
            if matches:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(matches, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report, ok = memory_files.switch(root, matches, a.apply)
    except (OSError, ValueError, KeyError, TypeError) as e:
        sys.exit(f"Nothing was switched: {e}")
    print("\n".join(report))
    if not ok:
        sys.exit("The memory would not match the files, see above. Nothing was changed.")
    if not a.apply and store.waiting(root):
        if matches:
            print(f"\nThese mistakes name no topic. Their suggested topics are in {path}\n"
                  "Change a \"topic\" there if it is wrong (null = leave it without one):")
            print("\n".join(f"  {m['subject']} · {m['mistakes_say']} → {m['topic']}" for m in matches))
        print("\nThis was a trial, nothing changed. Close the dashboard, then: study switch --apply"
              + (f" --matches '{path}'" if a.matches else ""))


# ---------- the command line ----------

def add_commands(command, default_root):
    """Register everything above. command(name, run, help) is the study script's own."""
    def saved(run):
        """Open the study folder's memory, run, print. A refused save changes nothing and says why."""
        def go(a):
            a.folder = Path(a.root).expanduser() if a.root else default_root
            for name, value in vars(a).items():
                if value == "-":
                    setattr(a, name, sys.stdin.read().strip())
            try:
                with store.opened(a.folder) as memory:
                    print("\n".join(run(memory, a)))
            except ValueError as e:
                sys.exit(f"Not saved: {e}" if run not in (run_memory, match, suggest, run_export) else str(e))
        return go

    def root(s):
        s.add_argument("--root", help="study folder (default: this one)")
        return s

    def several(name, text):
        """A command with actions: study mistake add, study mistake check, …"""
        actions = command(name, None, text).add_subparsers(dest="action", required=True, metavar="<action>")

        def action(word, run, help):
            s = root(actions.add_parser(word, help=help, description=help))
            s.set_defaults(run=saved(run))
            return s
        return action

    s = root(command("memory", saved(run_memory), "what the tutor knows about you in a subject: read this before teaching"))
    s.add_argument("subject")
    s.add_argument("topic", nargs="?", help="one topic: its newest notes and open mistakes in full")
    s.add_argument("--all", action="store_true", help="with a topic: every note and mistake")
    s.add_argument("--habit", metavar="ID", help="the mistakes behind one habit, e.g. P1")
    s.add_argument("--find", metavar="WORDS", help="search all mistakes, also the fixed ones")
    s.add_argument("-k", type=int, default=5, help="how many to find (default 5)")

    s = root(command("answer", saved(run_answer), "save a graded answer: sets the level and the next review"))
    s.add_argument("subject")
    s.add_argument("topic")
    s.add_argument("--kind", required=True, choices=KINDS)
    s.add_argument("--verdict", required=True, choices=VERDICTS)
    s.add_argument("--note", help="also save a dated note on the topic")

    act = several("mistake", "save a mistake and what becomes of it")
    s = act("add", add_mistake, "a new mistake; prints its number and the closest habits")
    s.add_argument("subject")
    s.add_argument("topic")
    s.add_argument("--asked", required=True, help="the question, short")
    s.add_argument("--answered", required=True, help="what the student said")
    s.add_argument("--why", required=True, help="why it was wrong: the misconception")
    s.add_argument("--source", default="", help="where the right answer is, e.g. \"Lecture3.pdf p.12\"")
    s.add_argument("--habit", metavar="ID", help="the habit behind it, e.g. P1")
    s.add_argument("--guessed", action="store_true", help="the student was unsure")
    for word, run, text in (("again", again, "the same mistake once more, also when it was fixed"),
                            ("check", check, "right on a fresh example, on a later day"),
                            ("guessed", guessed, "today's check was only a guess"),
                            ("link", link, "put a mistake under a topic or a habit")):
        s = act(word, run, text)
        s.add_argument("number", type=lambda x: int(x.lstrip("#")), help="the mistake's number")
        if word == "link":
            s.add_argument("--topic")
            s.add_argument("--habit", metavar="ID")

    act = several("habit", "the root causes behind mistakes, and which explanations worked")
    s = act("add", add_habit, "a new root cause; prints its ID")
    s.add_argument("subject")
    s.add_argument("cause", help="one sentence")
    s.add_argument("--mistakes", nargs="+", type=int, metavar="N", help="mistakes it explains")
    s = act("tried", tried, "note a way of teaching it")
    s.add_argument("subject")
    s.add_argument("habit", help="e.g. P1")
    s.add_argument("approach", help="8 words or fewer")
    s = act("match", match, "the habits closest to a mistake")
    s.add_argument("subject")
    s.add_argument("reason", help="\"<topic>: <why it was wrong>\"")
    s.add_argument("-k", type=int, default=3)
    s = act("suggest", suggest, "groups of mistakes without a habit that look alike")
    s.add_argument("subject")

    s = root(command("note", saved(run_note), "save a dated note on a topic"))
    s.add_argument("subject")
    s.add_argument("topic")
    s.add_argument("text")

    act = several("topic", "add or rename topics")
    s = act("add", add_topics, "add topics in course order; known ones are skipped")
    s.add_argument("subject")
    s.add_argument("names", nargs="+")
    s = act("rename", rename_topic, "rename a topic; its history stays")
    s.add_argument("subject")
    s.add_argument("old")
    s.add_argument("new")

    s = root(command("deadline", saved(run_deadline), "add a deadline or change the given fields"))
    s.add_argument("subject")
    s.add_argument("item")
    s.add_argument("--kind", choices=DEADLINE_KINDS)
    s.add_argument("--date", help="YYYY-MM-DD")
    s.add_argument("--points", type=float, help="the most you can get")
    s.add_argument("--got", type=float, help="what you got (marks it done)")
    s.add_argument("--need", type=float, help="the pass mark")
    s.add_argument("--notes")
    s.add_argument("--done", action="store_true", help="done, without points")

    root(command("undo", saved(run_undo), "take back the last save"))
    s = root(command("export", saved(run_export), "write everything as readable Markdown into a new folder"))
    s.add_argument("to", metavar="folder")

    def switch(a):
        a.folder = Path(a.root).expanduser() if a.root else default_root
        run_switch(a)
    s = root(command("switch", switch, "once: move progress from the old Markdown files into the student memory (a trial unless --apply)"))
    s.add_argument("--apply", action="store_true", help="really do it; the old files go to .tools/backup/")
    s.add_argument("--matches", metavar="FILE", help="a checked list of topics for mistakes that name none")
