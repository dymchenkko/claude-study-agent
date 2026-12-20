"""Tests for reading the old mistakes.md and mistakes-archive.md. Run: python3 mistake-memory/test_mistakes.py"""

import tempfile
import unittest
from pathlib import Path

import mistakes as mk

OLD_HEAD = ("# X — Mistake log\n\nIntro.\n\n| Date | Topic | Question (short) | My answer | Why it was wrong | Source | Fixed? |\n"
            "|------|-------|------------------|-----------|------------------|--------|--------|\n")


def row(date="2026-11-01", topic="Gray code", checks="", back="", fixed=""):
    return {"Date": date, "Topic": topic, "Question (short)": "q", "My answer": "a", "Why it was wrong": "w",
            "Source": "s", "Checks": checks, "Came back": back, "Fixed?": fixed}


class Rules(unittest.TestCase):
    def test_one_check_is_not_fixed(self):
        self.assertFalse(mk.is_fixed(row(checks="2026-11-20")))

    def test_two_checks_on_later_days_a_week_out_is_fixed(self):
        self.assertTrue(mk.is_fixed(row(checks="2026-11-03, 2026-11-09")))

    def test_same_day_correction_does_not_count(self):
        self.assertFalse(mk.is_fixed(row(checks="2026-11-01, 2026-11-09")))

    def test_last_check_must_be_a_week_after_the_mistake(self):
        self.assertFalse(mk.is_fixed(row(checks="2026-11-02, 2026-11-05")))

    def test_checks_count_from_the_latest_wrong_answer(self):
        r = row(date="2026-11-01, wrong again 2026-11-15", checks="2026-11-03, 2026-11-09, 2026-11-20")
        self.assertEqual(mk.checks(r), ["2026-11-20"])
        self.assertFalse(mk.is_fixed(r))



class Files(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mistakes.md"
            path.write_text(text, encoding="utf-8")
            return mk.read(path)

    def test_old_format_is_recognised_and_its_fix_becomes_a_check(self):
        _, head, rows, _ = self.read(OLD_HEAD + "| 2026-11-01 | K-maps | P(A\\|B) | a | w | s | ✅ 2026-11-04 |\n"
                                     "| 2026-11-01 | Gates | q | a | w | s | ✅ 2026-11-01 |\n")
        self.assertTrue(mk.is_old(head))
        self.assertEqual(rows[0]["Question (short)"], "P(A|B)")
        self.assertEqual([mk.migrate(r)["Checks"] for r in rows], ["2026-11-04", ""])  # the same day is no check

    def test_no_table(self):
        self.assertEqual(self.read("just text"), ("just text", None, [], ""))


if __name__ == "__main__":
    unittest.main()
