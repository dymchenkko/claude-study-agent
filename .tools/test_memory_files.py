"""Tests for moving the Markdown study files into the student memory and back.
Run: python3 .tools/test_memory_files.py"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import memory_files as mf
import store
import studytable
from memory import Memory

TODAY = "2026-12-20"


def table(columns, *rows):
    return studytable.render(columns, [dict(zip(columns, r)) for r in rows])


class Base(unittest.TestCase):
    """A small subject with every kind of record the real files have."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root, self.db = self.tmp / "study", self.tmp / "trial.db"
        f = self.folder = self.root / "Net"
        (f / "sessions").mkdir(parents=True)
        self.put("CLAUDE.md", "# Subject: Net\n\n- **Exam date:** 2027-01-30\n")
        self.put("syllabus.md", table(["#", "Topic", "Sources", "Exam weight"], ["1", "L1 Linux basics", "a.pdf", "high"]))
        self.put("progress.md", "# Net — Progress\n\n" + table(
            mf.PROGRESS,
            ["L1 Linux basics", 3, "2026-12-10", "2026-12-13", 3, "Intro. **10.12 evening**: `echo x | sudo tee`. 08.12 first try."],
            ["L2 Nmap", 2, "2026-12-01", "2026-12-02", 1, ""],
            ["L3 Web", 0, "–", "–", "–", ""]))
        self.put("mistakes.md", table(
            mf.mk.COLUMNS,
            ["2026-11-02, wrong again 2026-11-20", "L2 Nmap", "P1", "P(A|B)?", "x · guessed", "swapped", "p.1", "2026-11-25", "", ""],
            ["2026-11-01, came back 2026-12-01", "L1 SSH", "", "q2", "a2", "wrong port", "p.2", "", "1", ""]))
        self.put(mf.mk.ARCHIVE, table(
            mf.mk.COLUMNS,
            ["2026-10-01", "L1 Linux basics", "P1", "q3", "a3", "w3", "p.3", "", "", "✅ (before checks)"],
            ["2026-10-01", "L2 Nmap", "", "q4", "a4", "w4", "p.4", "2026-10-03, 2026-10-12", "", "✅ 2026-10-12"]))
        self.put("patterns.md", table(mf.pt.COLUMNS, ["P1", "reads it backwards", "", "", "", "a table (2026-11-21); a story"]))
        self.put("deadlines.md", table(mf.DEADLINES, ["Test 1", "test", "2026-12-01", "40", "31,5", "20", "a | b"],
                                       ["Lab 2", "lab", "", "5", "", "", ""]))
        self.put("events.jsonl", "".join(json.dumps(e) + "\n" for e in (
            {"ts": "2026-12-01T10:00:00", "topic": "L2 Nmap", "kind": "quiz", "verdict": "partly", "level_after": 2, "interval_after": 1},
            {"ts": "2026-12-01T11:00:00", "topic": "Old name", "kind": "recall", "verdict": "wrong", "level_after": 1,
             "interval_after": 1, "unmatched": True})))

    def put(self, name, text):
        (self.folder / name).write_text(text, encoding="utf-8")

    def files(self):
        return {p.name: p.read_bytes() for p in self.folder.iterdir() if p.is_file()}

    def load(self, matches=()):
        return mf.import_files(self.root, self.db, matches, TODAY)

    def export(self, folder):
        with Memory(self.db) as m:
            return mf.export_files(m, folder)


class Import(Base):
    def test_everything_arrives_and_the_files_stay_untouched(self):
        before = self.files()
        report, ok = self.load()
        self.assertTrue(ok, report)
        self.assertEqual(self.files(), before)
        with Memory(self.db) as m:
            self.assertEqual([t["level"] for t in m.topics("Net")], [3, 2, 0])
            a, b, c, d = m.mistakes("Net")
            self.assertEqual((a["wrong"], a["checks"], a["habit"], a["guessed"], a["answer"], a["question"]),
                             (["2026-11-02", "2026-11-20"], ["2026-11-25"], "P1", True, "x", "P(A|B)?"))
            self.assertEqual((b["topic"], b["topic_name"], b["returned"], b["open"]), (None, "L1 SSH", 1, True))
            self.assertEqual([(x["archived"], x["fixed"]) for x in (c, d)], [(True, False), (True, True)])
            h, = m.habits("Net")
            self.assertEqual((h["state"], [t["worked"] for t in h["attempts"]]), ("holding 1✓", [True, None]))
            self.assertEqual([(x["done"], x["got"], x["notes"]) for x in m.deadlines("Net")], [(True, 31.5, "a | b"), (False, None, "")])
            self.assertEqual([x["known"] for x in m.answers("Net")], [True, False])
            self.assertIsNone(m.undo())

    def test_notes_are_split_by_date_newest_first(self):
        self.load()
        with Memory(self.db) as m:
            self.assertEqual([(n["day"], n["text"]) for n in m.notes("Net", "L1 Linux basics")], [
                ("2026-12-10", "**10.12 evening**: `echo x | sudo tee`."), ("2026-12-08", "08.12 first try."), (None, "Intro.")])

    def test_a_loss_is_noticed(self):
        real = mf.read_subject

        def forgetful(*args):
            s, remarks = real(*args)
            s["mistakes"].pop()
            s["topics"][0]["level"] = 1
            return s, remarks
        with mock.patch.object(mf, "read_subject", forgetful):
            report, ok = self.load()
        self.assertFalse(ok)
        self.assertTrue(any("archived mistakes: only in the files" in l for l in report))
        self.assertTrue(any("topics: only in the memory" in l for l in report))

    def test_a_checked_match_gives_the_mistake_its_topic(self):
        found = mf.suggest_topics(self.root)
        self.assertEqual([(f["mistakes_say"], f["topic"]) for f in found], [("L1 SSH", "L1 Linux basics")])
        report, ok = self.load(found)
        self.assertTrue(ok, report)
        with Memory(self.db) as m:
            self.assertEqual([x["topic"] for x in m.mistakes("Net")].count(None), 0)

    def test_a_match_to_an_unknown_topic_stops_the_import(self):
        with self.assertRaises(ValueError):
            self.load([{"subject": "Net", "mistakes_say": "L1 SSH", "topic": "Nope"}])

    def test_never_loads_a_subject_twice(self):
        self.load()
        with self.assertRaises(ValueError):
            self.load()

    def test_remarks_name_what_does_not_carry_over(self):
        self.put("progress.md", (self.folder / "progress.md").read_text(encoding="utf-8")
                 + "| L4 a|b | 1 | 2026-12-01 | 2026-12-02 | 1 | x |\n\nRemember the lab coat.\n")
        report, ok = self.load()
        self.assertFalse(ok)  # a row that can't be read for sure must be fixed first
        self.assertIn("is skipped", "\n".join(report))
        self.assertIn("text outside the table", "\n".join(report))

    def test_the_first_mistakes_format(self):
        self.put("mistakes.md", table(["Date", "Topic", "Question (short)", "My answer", "Why it was wrong", "Source", "Fixed?"],
                                      ["2026-11-01", "L2 Nmap", "q", "a", "w", "s", "✅ 2026-11-04"],
                                      ["2026-11-01", "L3 Web", "q", "a", "w", "s", ""]))
        report, ok = self.load()
        self.assertTrue(ok, report)
        with Memory(self.db) as m:
            self.assertEqual([x["topic"] for x in m.mistakes("Net", only_open=True)], ["L3 Web"])


class Export(Base):
    def test_a_second_trip_gives_the_same_memory(self):
        self.load()
        out = self.tmp / "out"
        self.export(out)
        (out / "Net" / "CLAUDE.md").write_text("x", encoding="utf-8")
        again = self.tmp / "again.db"
        self.assertTrue(mf.import_files(out, again, (), TODAY)[1])
        with Memory(self.db) as a, Memory(again) as b:
            for read in ("topics", "habits", "deadlines", "answers"):
                self.assertEqual(getattr(a, read)("Net"), getattr(b, read)("Net"), read)
            strip = lambda m: [{k: v for k, v in x.items() if k not in ("id", "events")} for x in m.mistakes("Net")]  # noqa: E731
            self.assertEqual(strip(a), strip(b))

    def test_never_writes_into_a_used_folder(self):
        self.load()
        with self.assertRaises(ValueError):
            self.export(self.root)


class Switch(Base):
    def switch(self, **kw):
        return mf.switch(self.root, (), today=TODAY, **kw)

    def tree(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_the_trial_changes_nothing(self):
        before = self.tree()
        self.assertTrue(self.switch()[1])
        self.assertEqual(self.tree(), before)

    def test_apply_moves_everything_and_keeps_a_backup(self):
        old = {n: t for n, t in self.files().items() if n in store.OLD_FILES}
        with self.assertRaises(store.NotSwitched):
            store.load(self.root, "Net", TODAY)
        report, ok = self.switch(apply=True)
        self.assertTrue(ok, report)
        backup = self.root / ".tools/backup/before-database-2026-12-20/Net"
        self.assertEqual({p.name: p.read_bytes() for p in backup.iterdir()}, old)
        self.assertEqual(store.old_files(self.folder), [])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [".tools", "Net", store.FILE])
        data = store.load(self.root, "Net", TODAY)
        self.assertEqual([(t["level"], t["open"]) for t in data["topics"]], [(3, 0), (2, 1), (0, 0)])
        self.assertIn("Nothing to switch", self.switch(apply=True)[0][0])

    def test_a_problem_leaves_everything_as_it_was(self):
        before = self.tree()
        with mock.patch.object(mf, "import_files", return_value=(["bad"], False)):
            self.assertFalse(self.switch(apply=True)[1])
        with mock.patch.object(mf.os, "replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.switch(apply=True)
        self.assertEqual({k: v for k, v in self.tree().items() if not k.startswith(".tools")}, before)

    def test_a_file_changed_meanwhile_stops_it(self):
        real = mf.import_files

        def slow(*args):
            out = real(*args)
            self.put("progress.md", "something new")
            return out
        with mock.patch.object(mf, "import_files", slow), self.assertRaisesRegex(ValueError, "changed during"):
            self.switch(apply=True)
        self.assertFalse((self.root / store.FILE).exists())
        self.assertEqual((self.folder / "progress.md").read_text(), "something new")

    def test_a_subject_that_arrives_later_joins_the_others(self):
        self.switch(apply=True)
        with store.opened(self.root) as m:
            m.note("Net", "L3 Web", "after the switch")
        shutil.copytree(self.folder, self.root / "Old")
        self.folder = self.root / "Old"
        self.put("progress.md", table(mf.PROGRESS, ["Kana", 1, "2026-12-01", "2026-12-02", 1, ""]))
        self.assertTrue(self.switch(apply=True)[1])
        with store.opened(self.root) as m:
            self.assertEqual(m.subjects(), ["Net", "Old"])
            self.assertEqual(m.notes("Net", "L3 Web")[0]["text"], "after the switch")
            self.assertEqual([t["name"] for t in m.topics("Old")], ["Kana"])

    def test_old_files_written_afterwards_are_reported(self):
        self.switch(apply=True)
        self.put("mistakes.md", "by an old chat")
        self.assertIn("mistakes.md", store.load(self.root, "Net", TODAY)["warnings"][0])


class SplitNotes(unittest.TestCase):
    def test_only_dates_that_start_an_entry_split(self):
        for text in ("Task 4.5 done, see 2.10 and 192.168.10.12.", "Score (12.11) ok", "plain"):
            self.assertEqual(mf.split_notes(text, "2026-12-01"), [{"day": None, "text": text}])

    def test_the_year_before(self):
        self.assertEqual([p["day"] for p in mf.split_notes("03.01: a. 28.12: b.", "2027-01-04")], ["2027-01-03", "2026-12-28"])

    def test_nothing_is_lost(self):
        text = "Intro. 24.11 one. — **25.11: two** x. 31.02 not a day."
        self.assertEqual(" ".join(p["text"] for p in mf.split_notes(text, "2026-12-01")), text)


if __name__ == "__main__":
    unittest.main()
