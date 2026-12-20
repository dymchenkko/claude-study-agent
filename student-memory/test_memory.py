"""Tests for the student memory. Run: python3 student-memory/test_memory.py"""

import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import memory as sm


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "study.db"
        self.m = sm.Memory(self.path)
        self.addCleanup(self.m.close)
        self.m.add_subject("Biology")
        for t in ("Osmosis", "Osmosis in plants", "Łańcuch oddechowy"):
            self.m.add_topic("Biology", t)

    def topic(self, name="Osmosis"):
        return next(t for t in self.m.topics("Biology") if t["name"] == name)

    def mistake(self, day="2026-11-01", **kw):
        return self.m.add_mistake("Biology", kw.pop("topic", "Osmosis"), "q", "a", "why", day=day, **kw)

    def only(self):
        return self.m.mistakes("Biology")[0]


class Schedule(Base):
    def test_ladder_up_to_the_top(self):
        self.assertEqual([sm.schedule(3, d, "correct")[1] for d in (1, 3, 7, 16, 35)], [3, 7, 16, 35, 35])
        self.assertEqual(sm.schedule(5, 35, "correct"), (5, 35))

    def test_partly_stays_and_wrong_drops_to_a_day(self):
        self.assertEqual(sm.schedule(3, 7, "partly"), (3, 7))
        self.assertEqual(sm.schedule(3, 7, "wrong"), (2, 1))
        self.assertEqual(sm.schedule(1, 3, "wrong"), (1, 1))

    def test_first_answer_sets_the_level(self):
        self.assertEqual([sm.schedule(0, None, v) for v in sm.VERDICTS], [(1, 1), (2, 1), (3, 1)])

    def test_answer_saves_topic_and_history(self):
        self.m.answer("biology", "osmosis", "lesson", "correct", datetime(2026, 11, 1, 10))
        self.m.answer("Biology", "Osmosis", "recall", "correct", datetime(2026, 11, 2, 10))
        self.assertEqual(self.topic(), {"name": "Osmosis", "level": 4, "interval": 3, "last": "2026-11-02", "next": "2026-11-05"})
        self.assertEqual([(a["kind"], a["level"]) for a in self.m.answers("Biology")], [("lesson", 3), ("recall", 4)])

    def test_one_step_a_day_and_the_worst_answer_counts(self):
        self.m.answer("Biology", "Osmosis", "lesson", "correct", datetime(2026, 11, 1))
        for _ in range(5):
            self.m.answer("Biology", "Osmosis", "quiz", "correct", datetime(2026, 11, 2))
        self.assertEqual((self.topic()["level"], self.topic()["interval"]), (4, 3))
        self.m.answer("Biology", "Osmosis", "quiz", "wrong", datetime(2026, 11, 2))
        self.m.answer("Biology", "Osmosis", "quiz", "correct", datetime(2026, 11, 2))
        self.assertEqual((self.topic()["level"], self.topic()["interval"]), (2, 1))

    def test_refuses_bad_values_and_the_past(self):
        for kind, verdict in (("chat", "correct"), ("quiz", "ok")):
            with self.assertRaises(ValueError):
                self.m.answer("Biology", "Osmosis", kind, verdict)
        self.m.answer("Biology", "Osmosis", "quiz", "correct", datetime(2026, 11, 2))
        with self.assertRaises(ValueError):
            self.m.answer("Biology", "Osmosis", "quiz", "correct", datetime(2026, 11, 1))
        self.assertEqual(len(self.m.answers("Biology")), 1)


class Names(Base):
    def test_unknown_topic_is_refused_with_the_closest(self):
        with self.assertRaises(sm.UnknownName) as e:
            self.m.answer("Biology", "Osmoza", "quiz", "correct")
        self.assertEqual(e.exception.close[0], "Osmosis")
        with self.assertRaises(sm.UnknownName):
            self.mistake(topic="L1 SSH")
        self.assertEqual(self.m.mistakes("Biology"), [])

    def test_polish_letters_ignore_case(self):
        self.assertEqual(self.m.answer("Biology", "ŁAŃCUCH  oddechowy", "quiz", "correct")["name"], "Łańcuch oddechowy")

    def test_the_beginning_of_one_topic_is_enough(self):
        self.m.add_topic("Biology", "Krebs cycle (mitochondria)")
        self.assertEqual(self.m.topic("Biology", "krebs cycle")["name"], "Krebs cycle (mitochondria)")
        self.assertEqual(self.m.topic("Biology", "Osmosis")["name"], "Osmosis")  # the full name wins over a longer one
        for name in ("Kre", "", "Cycle"):
            with self.assertRaises(sm.UnknownName):
                self.m.topic("Biology", name)

    def test_adding_twice_changes_nothing(self):
        self.m.add_subject("BIOLOGY")
        self.m.add_topic("Biology", "osmosis")
        self.assertEqual((len(self.m.subjects()), len(self.m.topics("Biology"))), (1, 3))

    def test_a_mistake_counts_for_its_own_topic_only(self):
        self.mistake()
        self.assertEqual([m["topic"] for m in self.m.mistakes("Biology")], ["Osmosis"])


class Mistakes(Base):
    def test_fixed_needs_two_later_days_a_week_out(self):
        n = self.mistake()
        with self.assertRaises(ValueError):
            self.m.passed_check(n, "2026-11-01")
        self.m.passed_check(n, "2026-11-03")
        self.m.passed_check(n, "2026-11-03")
        self.assertEqual((self.only()["checks"], self.only()["fixed"]), (["2026-11-03"], False))
        self.m.passed_check(n, "2026-11-08")
        self.assertTrue(self.only()["fixed"])

    def test_wrong_again_starts_over(self):
        n = self.mistake()
        self.m.passed_check(n, "2026-11-03")
        self.m.passed_check(n, "2026-11-09")
        self.m.wrong_again(n, "2026-11-15")
        self.assertEqual((self.only()["checks"], self.only()["open"]), ([], True))

    def test_a_return_after_a_quiet_time_counts_and_then_waits_longer(self):
        n = self.mistake()
        self.m.passed_check(n, "2026-11-03")
        self.m.passed_check(n, "2026-11-08")
        self.assertEqual(self.m.mistakes("Biology", only_open=True), [])
        self.assertFalse(self.m.wrong_again(n, "2026-11-21"))  # 13 quiet days: one more try, not a return
        self.m.undo()
        self.assertTrue(self.m.wrong_again(n, "2026-11-22"))
        self.assertEqual((self.only()["returned"], self.only()["open"], self.only()["checks"]), (1, True, []))
        self.m.passed_check(n, "2026-11-24")
        self.m.passed_check(n, "2026-11-29")
        self.assertFalse(self.m.wrong_again(n, "2027-01-02"))
        self.m.undo()
        self.assertTrue(self.m.wrong_again(n, "2027-01-03"))  # 35 days

    def test_a_guess_is_no_check(self):
        n = self.mistake()
        self.m.passed_check(n, "2026-11-08")
        self.m.only_guessed(n, "2026-11-08")
        self.assertEqual(self.only()["checks"], [])
        with self.assertRaises(ValueError):
            self.m.only_guessed(n, "2026-11-08")
        self.m.passed_check(n, "2026-11-09")
        self.assertEqual(self.only()["checks"], ["2026-11-09"])

    def test_a_renamed_topic_keeps_its_history(self):
        self.mistake()
        self.m.rename_topic("Biology", "osmosis", "Osmosis and tonicity")
        self.assertEqual(self.only()["topic"], "Osmosis and tonicity")
        with self.assertRaises(ValueError):
            self.m.rename_topic("Biology", "Osmosis and tonicity", "Osmosis in plants")

    def test_text_is_kept_as_it_is(self):
        text = "P(A|B) \\| `x | y`\nnext 'line' \"x\"; DROP TABLE topic;--"
        self.m.add_mistake("Biology", "Osmosis", text, text, text, text)
        self.assertEqual({self.only()[k] for k in ("question", "answer", "why", "source")}, {text})


class Habits(Base):
    def test_state_follows_the_evidence(self):
        self.assertEqual(self.m.add_habit("Biology", "swaps the sides"), "P1")
        state = lambda: self.m.habits("Biology")[0]["state"]  # noqa: E731
        self.assertEqual(state(), "new")
        n = self.mistake(habit="P1")
        self.assertEqual(state(), "active")
        self.m.passed_check(n, "2026-11-03")
        self.assertEqual(state(), "holding 1✓")
        self.m.wrong_again(n, "2026-11-05")
        self.assertEqual((state(), self.m.habits("Biology")[0]["seen"]), ("came back", 2))
        self.m.passed_check(n, "2026-11-06")
        self.m.passed_check(n, "2026-11-12")
        self.assertEqual(state(), "fixed")

    def test_what_worked_is_judged_by_the_next_answer(self):
        self.m.add_habit("Biology", "x")
        n = self.mistake(habit="p1")
        for approach, day in (("table", "2026-11-01"), ("story", "2026-11-05"), ("drawing", "2026-11-09")):
            self.m.tried("Biology", "P1", approach, day)
        self.m.wrong_again(n, "2026-11-04")
        self.m.passed_check(n, "2026-11-08")
        self.assertEqual([a["worked"] for a in self.m.habits("Biology")[0]["attempts"]], [False, True, None])

    def test_unknown_habit_is_refused(self):
        with self.assertRaises(sm.UnknownName):
            self.mistake(habit="P9")


class NotesAndDeadlines(Base):
    def test_newest_notes_first(self):
        self.m.note("Biology", "Osmosis", "old", "2026-11-01")
        self.m.note("Biology", "Osmosis", "new", "2026-11-03")
        self.m.note("Biology", "Osmosis", "middle", "2026-11-02")
        self.assertEqual([n["text"] for n in self.m.notes("Biology", "Osmosis", 2)], ["new", "middle"])

    def test_deadline_is_added_then_changed(self):
        self.m.set_deadline("Biology", "Test 1", kind="test", day="2026-12-01", points=40)
        self.m.set_deadline("Biology", "test 1", got=31.5)
        d, = self.m.deadlines("Biology")
        self.assertEqual((d["day"], d["points"], d["got"], d["done"]), ("2026-12-01", 40, 31.5, True))
        for bad in ({"day": "01.12.2026"}, {"kind": "party"}, {"pionts": 3}):
            with self.assertRaises((ValueError, sqlite3.IntegrityError)):
                self.m.set_deadline("Biology", "Test 2", **bad)
        self.assertEqual(len(self.m.deadlines("Biology")), 1)


class Saving(Base):
    def dump(self):
        return [l for l in self.m.db.iterdump() if 'INTO "change"' not in l]

    def test_undo_takes_back_every_kind_of_save(self):
        self.m.add_habit("Biology", "x")
        n = self.mistake()
        steps = [lambda: self.m.answer("Biology", "Osmosis", "quiz", "correct"),
                 lambda: self.mistake(topic="Osmosis in plants"),
                 lambda: self.m.wrong_again(n, "2026-11-02"),
                 lambda: self.m.passed_check(n, "2026-11-03"),
                 lambda: self.m.only_guessed(n, "2026-11-03"),
                 lambda: self.m.rename_topic("Biology", "Osmosis", "Osmosis, again"),
                 lambda: self.m.rename_topic("Biology", "Osmosis, again", "Osmosis"),
                 lambda: self.m.link_mistake(n, "Osmosis in plants", "P1"),
                 lambda: self.m.tried("Biology", "P1", "table"),
                 lambda: self.m.note("Biology", "Osmosis", "hello"),
                 lambda: self.m.set_deadline("Biology", "Test", kind="test"),
                 lambda: self.m.set_deadline("Biology", "Test", got=3)]
        seen = []
        for step in steps:
            seen.append(self.dump())
            step()
        for before in reversed(seen):
            self.assertTrue(self.m.undo())
            self.assertEqual(self.dump(), before)

    def test_nothing_to_undo(self):
        while self.m.undo():
            pass
        self.assertIsNone(self.m.undo())
        self.assertEqual(self.m.subjects(), [])

    def test_a_group_fails_as_one(self):
        before = self.dump()
        with self.assertRaises(sm.UnknownName):
            with self.m.saving("two things"):
                self.m.note("Biology", "Osmosis", "kept?")
                self.m.note("Biology", "Nope", "x")
        self.assertEqual(self.dump(), before)

    def test_backup_opens_and_never_overwrites(self):
        self.mistake()
        copy = self.path.with_name("copy.db")
        self.m.backup(copy)
        with sm.Memory(copy) as other:
            self.assertEqual(other.mistakes("Biology"), self.m.mistakes("Biology"))
        with self.assertRaises(FileExistsError):
            self.m.backup(copy)

    def test_survives_reopening_and_refuses_other_databases(self):
        self.mistake()
        with sm.Memory(self.path) as again:
            self.assertEqual(len(again.mistakes("Biology")), 1)
        other = self.path.with_name("other.db")
        db = sqlite3.connect(other)
        db.execute("CREATE TABLE x (y)")
        db.commit()
        db.close()
        with self.assertRaises(ValueError):
            sm.Memory(other)


if __name__ == "__main__":
    unittest.main()
