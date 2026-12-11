"""Tests for patterns.py. Run: python3 mistake-memory/test_patterns.py"""

import tempfile
import unittest
from pathlib import Path

import patterns as pt

HEAD = ("| Date | Topic | Pattern | Question (short) | My answer | Why it was wrong | Source | Checks | Came back | Fixed? |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n")


def row(date, topic, pattern, why, checks="", fixed=""):
    return f"| {date} | {topic} | {pattern} | q | a | {why} | s | {checks} |  | {fixed} |\n"


def fake_embed(texts):
    """Words to a bag-of-words unit vector: close in words = close in 'meaning'."""
    vocab = sorted({w for t in texts for w in pt.words(t)})
    out = []
    for t in texts:
        v = [1.0 if w in pt.words(t) else 0.0 for w in vocab]
        n = sum(x * x for x in v) ** 0.5 or 1
        out.append([x / n for x in v])
    return out


class Patterns(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "PRI"
        self.dir.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def files(self, active, archive=""):
        (self.dir / "mistakes.md").write_text("# PRI — Mistake log\n\n" + HEAD + active)
        if archive:
            (self.dir / "mistakes-archive.md").write_text("# PRI — Mistake archive\n\n" + HEAD + archive)

    def test_add_creates_file_and_numbers_ids(self):
        self.assertEqual(pt.add(self.dir, "Reads multiplicity from the wrong end"), "P1")
        self.assertEqual(pt.add(self.dir, "Puts the target state in the label"), "P2")
        _, rows, _ = pt.read(self.dir)
        self.assertEqual([r["ID"] for r in rows], ["P1", "P2"])
        self.assertIn("Mistake patterns", (self.dir / pt.FILE).read_text())

    def test_refresh_counts_both_files_and_every_wrong_date(self):
        pt.add(self.dir, "Reads multiplicity from the wrong end")
        pt.add(self.dir, "Never used")
        self.files(row("2026-11-28, wrong again 2026-12-02", "Multiplicities", "P1", "swapped ends"),
                   row("2026-10-22", "Multiplicities", "P1", "placed reversed"))
        rows, unknown = pt.refresh(self.dir)
        p1, p2 = rows
        self.assertEqual((p1["Seen"], p1["State"]), ("3", "active"))
        self.assertEqual(p1["Mistakes"], "2026-10-22, 2026-11-28, 2026-12-02")
        self.assertEqual((p2["Seen"], p2["State"], p2["Mistakes"]), ("0", "new", ""))
        self.assertEqual(unknown, [])
        self.assertIn("| P1 | Reads multiplicity from the wrong end | active | 3 |", (self.dir / pt.FILE).read_text())

    def test_state_uses_both_sides_of_the_evidence(self):
        st = pt.state
        self.assertEqual(st({"wrong": [], "checks": [], "open": 0}), "new")
        self.assertEqual(st({"wrong": ["2026-11-01"], "checks": [], "open": 1}), "active")
        self.assertEqual(st({"wrong": ["2026-11-01"], "checks": ["2026-11-03", "2026-11-09"], "open": 1}), "holding 2✓")
        # passed before, wrong again since: it came back
        self.assertEqual(st({"wrong": ["2026-11-01", "2026-12-01"], "checks": ["2026-11-09"], "open": 1}), "came back")
        self.assertEqual(st({"wrong": ["2026-11-01"], "checks": ["2026-11-09"], "open": 0}), "fixed")

    def test_state_counts_archived_and_fixed_rows_as_closed(self):
        pt.add(self.dir, "Habit")
        self.files(row("2026-11-01", "X", "P1", "why", "2026-11-03, 2026-11-10", "✅ 2026-11-10"),
                   row("2026-10-01", "X", "P1", "why", "2026-10-03, 2026-10-10"))
        self.assertEqual(pt.refresh(self.dir)[0][0]["State"], "fixed")

    def test_what_worked_is_marked_by_the_next_answer(self):
        e = {"wrong": ["2026-11-01", "2026-11-20"], "checks": ["2026-12-05"], "open": 1}
        text = "the rule (2026-11-01); read it aloud (2026-11-20); a hook (2026-12-06); my own note"
        self.assertEqual(pt.marks(text, e),
                         "the rule (2026-11-01) ✗; read it aloud (2026-11-20) ✓; a hook (2026-12-06); my own note")
        # marks are recomputed, not trusted: a wrong old mark is corrected
        self.assertEqual(pt.marks("the rule (2026-11-01) ✓", e), "the rule (2026-11-01) ✗")

    def test_tried_appends_and_marks(self):
        pt.add(self.dir, "Habit")
        self.files(row("2026-11-01", "X", "P1", "why", "2026-11-05"))
        pt.tried(self.dir, "P1", "contrast task; with pairs", "2026-11-02")
        p = pt.read(self.dir)[1][0]
        self.assertEqual(p["What worked"], "contrast task, with pairs (2026-11-02) ✓")
        self.assertEqual(p["State"], "holding 1✓")
        with self.assertRaises(KeyError):
            pt.tried(self.dir, "P9", "x", "2026-11-02")

    def test_brief_shows_open_habits_and_one_offs_only(self):
        pt.add(self.dir, "Open habit")
        pt.add(self.dir, "Fixed habit")
        self.files(row("2026-12-01", "Multiplicities", "P1", "reversed ends")
                   + row("2026-12-02", "Visibility", "", "omit it on analytical diagrams")
                   + row("2026-11-02", "Old slip", "", "fixed already", "2026-11-04, 2026-11-12", "✅ 2026-11-12"),
                   row("2026-10-01", "X", "P2", "why", "2026-10-03, 2026-10-10"))
        text = "\n".join(pt.brief(self.dir))
        self.assertIn("P1 · active · seen 1×, last 2026-12-01 · Open habit", text)
        self.assertNotIn("Fixed habit", text)
        self.assertIn("(1 habit fixed, not shown)", text)
        self.assertIn("2026-12-02 · Visibility", text)
        self.assertNotIn("Old slip", text)
        self.assertEqual([r["Topic"] for r, _ in pt.rows_of(self.dir, "P2")], ["X"])

    def test_refresh_reports_ids_missing_from_patterns(self):
        pt.add(self.dir, "One")
        self.files(row("2026-12-01", "X", "P7", "why"))
        self.assertEqual(pt.refresh(self.dir)[1], ["P7"])

    def test_refresh_keeps_text_around_the_table(self):
        pt.add(self.dir, "One")
        path = self.dir / pt.FILE
        path.write_text(path.read_text() + "\nMy own note under the table.\n")
        self.files(row("2026-12-01", "X", "P1", "why"))
        pt.refresh(self.dir)
        self.assertIn("My own note under the table.", path.read_text())
        self.assertIn("Mistake patterns", path.read_text())

    def test_refresh_without_file_writes_nothing(self):
        self.files(row("2026-12-01", "X", "", "why"))
        self.assertEqual(pt.refresh(self.dir), ([], []))
        self.assertFalse((self.dir / pt.FILE).exists())

    def test_pattern_cell_accepts_loose_writing(self):
        self.assertEqual(pt.pattern_of({"Pattern": " p1 "}), None)
        self.assertEqual(pt.pattern_of({"Pattern": "P12 (habit)"}), "P12")
        self.assertEqual(pt.pattern_of({"Pattern": ""}), None)

    def test_candidates_rank_by_meaning_and_by_words(self):
        pt.add(self.dir, "Reads multiplicity from the wrong end of the association")
        pt.add(self.dir, "Puts the target state inside the transition label")
        self.files(row("2026-12-10", "State label", "P2", "target state belongs at the arrowhead"))
        for embed in (fake_embed, None):
            found, how = pt.candidates(self.dir, "wrote the target state in the transition label", embed=embed)
            self.assertEqual(found[0][1]["ID"], "P2", how)
        self.assertEqual(pt.candidates(self.dir, "x", embed=None)[1], "words")

    def test_candidates_without_patterns(self):
        self.assertEqual(pt.candidates(self.dir, "anything"), ([], "none"))

    def test_suggest_groups_mutual_neighbours_only(self):
        self.files(row("2026-10-22", "Multiplicities", "", "multiplicity placed reversed at the association ends")
                   + row("2026-11-14", "Multiplicities", "", "multiplicity reversed again at the association ends")
                   + row("2026-11-13", "Inheritance", "", "forgot disjoint constraint next to complete")
                   + row("2026-12-10", "State label", "", "target state written inside the transition label")
                   + row("2026-12-01", "Grouped", "P1", "multiplicity reversed at the association ends"),
                   row("2026-10-11", "Visibility", "", "visibility omitted on analytical diagrams"))
        groups = pt.suggest(self.dir, fake_embed)
        self.assertEqual(len(groups), 1)
        self.assertEqual(sorted(r["Date"] for r, _ in groups[0]), ["2026-10-22", "2026-11-14"])

    def test_suggest_needs_three_loose_mistakes(self):
        self.files(row("2026-10-22", "A", "", "same words here") + row("2026-10-23", "A", "", "same words here"))
        self.assertEqual(pt.suggest(self.dir, fake_embed), [])


if __name__ == "__main__":
    unittest.main()
