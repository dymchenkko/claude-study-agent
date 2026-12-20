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

    def test_state_uses_both_sides_of_the_evidence(self):
        st = pt.state
        self.assertEqual(st({"wrong": [], "checks": [], "open": 0}), "new")
        self.assertEqual(st({"wrong": ["2026-11-01"], "checks": [], "open": 1}), "active")
        self.assertEqual(st({"wrong": ["2026-11-01"], "checks": ["2026-11-03", "2026-11-09"], "open": 1}), "holding 2✓")
        # passed before, wrong again since: it came back
        self.assertEqual(st({"wrong": ["2026-11-01", "2026-12-01"], "checks": ["2026-11-09"], "open": 1}), "came back")
        self.assertEqual(st({"wrong": ["2026-11-01"], "checks": ["2026-11-09"], "open": 0}), "fixed")

    def test_state_counts_archived_and_fixed_rows_as_closed(self):
        self.files(row("2026-11-01", "X", "P1", "why", "2026-11-03, 2026-11-10", "✅ 2026-11-10"),
                   row("2026-10-01", "X", "P1", "why", "2026-10-03, 2026-10-10"))
        self.assertEqual(pt.state(pt.evidence(self.dir)["P1"]), "fixed")

    def test_what_worked_is_marked_by_the_next_answer(self):
        e = {"wrong": ["2026-11-01", "2026-11-20"], "checks": ["2026-12-05"], "open": 1}
        text = "the rule (2026-11-01); read it aloud (2026-11-20); a hook (2026-12-06); my own note"
        self.assertEqual(pt.marks(text, e),
                         "the rule (2026-11-01) ✗; read it aloud (2026-11-20) ✓; a hook (2026-12-06); my own note")
        # marks are recomputed, not trusted: a wrong old mark is corrected
        self.assertEqual(pt.marks("the rule (2026-11-01) ✓", e), "the rule (2026-11-01) ✗")

    def test_pattern_cell_accepts_loose_writing(self):
        self.assertEqual(pt.pattern_of({"Pattern": " p1 "}), None)
        self.assertEqual(pt.pattern_of({"Pattern": "P12 (habit)"}), "P12")
        self.assertEqual(pt.pattern_of({"Pattern": ""}), None)


def mistake(n, topic, habit, why):
    return {"id": n, "topic": topic, "topic_name": topic, "habit": habit, "why": why}


class Shortlist(unittest.TestCase):
    HABITS = [{"habit": "P1", "cause": "Reads multiplicity from the wrong end of the association"},
              {"habit": "P2", "cause": "Puts the target state inside the transition label"}]

    def test_candidates_rank_by_meaning_and_by_words(self):
        mistakes = [mistake(1, "State label", "P2", "target state belongs at the arrowhead")]
        for embed in (fake_embed, None):
            found, how = pt.candidates(self.HABITS, mistakes, "wrote the target state in the transition label", embed=embed)
            self.assertEqual(found[0][1]["habit"], "P2", how)
        self.assertEqual(how, "words")

    def test_candidates_without_habits(self):
        self.assertEqual(pt.candidates([], [], "anything"), ([], "none"))

    def test_suggest_groups_mutual_neighbours_only(self):
        groups = pt.suggest([
            mistake(1, "Multiplicities", None, "multiplicity placed reversed at the association ends"),
            mistake(2, "Multiplicities", None, "multiplicity reversed again at the association ends"),
            mistake(3, "Inheritance", None, "forgot disjoint constraint next to complete"),
            mistake(4, "State label", None, "target state written inside the transition label"),
            mistake(5, "Grouped", "P1", "multiplicity reversed at the association ends"),
            mistake(6, "Visibility", None, "visibility omitted on analytical diagrams")], fake_embed)
        self.assertEqual([sorted(m["id"] for m in g) for g in groups], [[1, 2]])

    def test_suggest_needs_three_loose_mistakes(self):
        self.assertEqual(pt.suggest([mistake(n, "A", None, "same words here") for n in (1, 2)], fake_embed), [])


if __name__ == "__main__":
    unittest.main()
