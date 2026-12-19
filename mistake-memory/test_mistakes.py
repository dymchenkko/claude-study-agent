"""Tests for mistakes.md vs mistakes-archive.md (`study tidy`, `study mistakes`). Run: python3 mistake-memory/test_mistakes.py"""

import tempfile
import unittest
from pathlib import Path

import mistakes as mk
import studytable

TODAY = "2026-12-10"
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

    def test_archive_after_a_quiet_period(self):
        self.assertTrue(mk.archivable(row(checks="2026-11-03, 2026-11-20"), TODAY))     # 20 days quiet
        self.assertFalse(mk.archivable(row(checks="2026-11-03, 2026-12-01"), TODAY))    # 9 days

    def test_a_mistake_that_came_back_waits_longer(self):
        self.assertFalse(mk.archivable(row(checks="2026-11-03, 2026-11-20", back="1"), TODAY))
        self.assertTrue(mk.archivable(row(date="2026-10-01", checks="2026-10-12, 2026-11-01", back="1"), TODAY))


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "SYC"
        self.folder.mkdir()

    def write_old(self, *rows):
        (self.folder / "mistakes.md").write_text(
            OLD_HEAD + "".join(f"| {d} | {t} | q | a | why {t} | src | {f} |\n" for d, t, f in rows) + "\nNotes after.\n",
            encoding="utf-8")

    def test_old_format_needs_a_legacy_choice(self):
        self.write_old(("2026-11-01", "Gray code", "✅"))
        self.assertIn("legacy", mk.tidy(self.folder, TODAY)["error"])

    def test_dry_run_changes_nothing(self):
        self.write_old(("2026-11-01", "Gray code", "✅"))
        before = (self.folder / "mistakes.md").read_text(encoding="utf-8")
        r = mk.tidy(self.folder, TODAY, legacy="archive")
        self.assertEqual(r["archived"], 1)
        self.assertEqual((self.folder / "mistakes.md").read_text(encoding="utf-8"), before)
        self.assertFalse((self.folder / mk.ARCHIVE).exists())

    def test_legacy_archive_moves_old_fixed_rows_and_keeps_text(self):
        self.write_old(("2026-11-01", "Gray code", "✅ 2026-11-01"), ("2026-11-02", "K-maps", ""))
        r = mk.tidy(self.folder, TODAY, apply=True, legacy="archive")
        self.assertEqual((r["kept"], r["archived"]), (1, 1))
        active = (self.folder / "mistakes.md").read_text(encoding="utf-8")
        self.assertTrue(active.startswith("# X — Mistake log\n\nIntro.\n\n| Date | Topic"))
        self.assertIn("| Checks | Came back | Fixed? |", active)
        self.assertIn("K-maps", active)
        self.assertNotIn("Gray code", active)
        self.assertTrue(active.endswith("\nNotes after.\n"))
        self.assertIn("Gray code", (self.folder / mk.ARCHIVE).read_text(encoding="utf-8"))
        self.assertTrue((self.folder / "mistakes.md.bak").exists())

    def test_legacy_recheck_keeps_everything_active_and_counts_a_later_fix_as_a_check(self):
        self.write_old(("2026-11-01", "Gray code", "✅ 2026-11-05"), ("2026-11-02", "K-maps", "✅"))
        mk.tidy(self.folder, TODAY, apply=True, legacy="recheck")
        _, _, rows, _ = mk.read(self.folder / "mistakes.md")
        self.assertEqual([(r["Topic"], r["Checks"], r["Fixed?"]) for r in rows],
                         [("Gray code", "2026-11-05", ""), ("K-maps", "", "")])

    def test_second_run_moves_proven_rows_and_writes_fixed(self):
        self.write_old(("2026-11-01", "Gray code", ""))
        mk.tidy(self.folder, TODAY, apply=True, legacy="recheck")
        pre, head, rows, post = mk.read(self.folder / "mistakes.md")
        rows[0]["Checks"] = "2026-11-03, 2026-11-20"
        mk.write(self.folder / "mistakes.md", pre, rows, post, keep_backup=False)
        r = mk.tidy(self.folder, TODAY, apply=True)
        self.assertEqual(r["archived"], 1)
        _, _, arch, _ = mk.read(self.folder / mk.ARCHIVE)
        self.assertEqual(arch[0]["Fixed?"], "✅ 2026-11-20")

    def test_search_and_restore_bring_a_relapse_back(self):
        self.write_old(("2026-11-01", "Gray code", "✅"), ("2026-11-02", "Karnaugh maps", "✅"))
        mk.tidy(self.folder, TODAY, apply=True, legacy="archive")
        hits = mk.search(self.folder, "Karnaugh maps grouping")
        self.assertEqual([r["Topic"] for _, r in hits], ["Karnaugh maps"])
        self.assertEqual(mk.search(self.folder, "flip flops"), [])
        back = mk.restore(self.folder, hits[0][0], TODAY)
        self.assertEqual((back["Came back"], back["Checks"], back["Fixed?"]), ("1", "", ""))
        self.assertIn("came back 2026-12-10", back["Date"])
        _, _, active, _ = mk.read(self.folder / "mistakes.md")
        _, _, arch, _ = mk.read(self.folder / mk.ARCHIVE)
        self.assertEqual([r["Topic"] for r in active], ["Karnaugh maps"])
        self.assertEqual([r["Topic"] for r in arch], ["Gray code"])

    def test_leech_after_three_returns(self):
        self.write_old(("2026-11-01", "Gray code", ""))
        mk.tidy(self.folder, TODAY, apply=True, legacy="recheck")
        pre, head, rows, post = mk.read(self.folder / "mistakes.md")
        rows[0]["Came back"] = "3"
        mk.write(self.folder / "mistakes.md", pre, rows, post, keep_backup=False)
        self.assertEqual(mk.tidy(self.folder, TODAY)["leeches"], ["Gray code"])

    def test_pipes_in_cells_do_not_break_the_table(self):
        self.write_old(("2026-11-01", "Gray code", ""))
        mk.tidy(self.folder, TODAY, apply=True, legacy="recheck")
        pre, head, rows, post = mk.read(self.folder / "mistakes.md")
        rows[0]["My answer"] = "a | b"
        mk.write(self.folder / "mistakes.md", pre, rows, post, keep_backup=False)
        _, _, again, _ = mk.read(self.folder / "mistakes.md")
        self.assertEqual(len(again[0]), len(mk.COLUMNS))
        self.assertEqual(again[0]["Fixed?"], "")
        self.assertEqual(again[0]["My answer"], "a | b")

    def write_new(self, *lines):
        text = studytable.line(mk.COLUMNS) + "\n|" + "---|" * len(mk.COLUMNS) + "\n" + "".join(l + "\n" for l in lines)
        (self.folder / "mistakes.md").write_text(text, encoding="utf-8")

    PROVEN = "| 2026-10-01 | Venn | | q | a | w | src | 2026-10-05, 2026-10-12 | | |"

    def test_tidy_keeps_every_cell_of_a_row_with_escaped_pipes(self):
        self.write_new(r"| 2026-12-01 | Bayes | P1 | P(A\|B)? | P(B\|A) | swapped | L3.pdf p.4 | 2026-12-05 | 1 | |", self.PROVEN)
        self.assertEqual(mk.tidy(self.folder, TODAY, apply=True)["archived"], 1)
        r = mk.read(self.folder / "mistakes.md")[2][0]
        self.assertEqual((r["Question (short)"], r["My answer"], r["Why it was wrong"], r["Checks"], r["Came back"]),
                         ("P(A|B)?", "P(B|A)", "swapped", "2026-12-05", "1"))

    def test_tidy_keeps_an_unclear_row_word_for_word(self):
        bad = "| 2026-12-01 | Bayes | P1 | P(A|B)? | x | swapped | L3.pdf p.4 | 2026-12-05 | 1 | |"
        self.write_new(bad, self.PROVEN)
        self.assertEqual(mk.tidy(self.folder, TODAY, apply=True)["archived"], 1)
        self.assertIn(bad + "\n", (self.folder / "mistakes.md").read_text(encoding="utf-8"))

    def test_unclear_row_stops_a_change_of_columns_and_nothing_is_written(self):
        self.write_old(("2026-11-01", "Gray code", "✅"), ("2026-11-01", "a|b|c", ""))
        before = (self.folder / "mistakes.md").read_text(encoding="utf-8")
        self.assertIn("mistakes.md, line", mk.tidy(self.folder, TODAY, apply=True, legacy="archive")["error"])
        self.assertEqual((self.folder / "mistakes.md").read_text(encoding="utf-8"), before)
        self.assertFalse((self.folder / mk.ARCHIVE).exists())

    def test_a_row_without_a_topic_is_not_dropped(self):
        self.write_new("| 2026-12-01 | | | q | a | only a reason | s | | | |", self.PROVEN)
        mk.tidy(self.folder, TODAY, apply=True)
        self.assertIn("only a reason", (self.folder / "mistakes.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
