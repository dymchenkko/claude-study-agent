"""Tests for the study tables every other part reads and writes. Run: python3 .tools/test_studytable.py"""

import sys
import tempfile
import unittest
from pathlib import Path

import planner
import studydata as sd
import studytable as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "mistake-memory"))
import patterns as pt  # noqa: E402

COLUMNS = {
    "progress.md": ["Topic", "Level", "Last studied", "Next review", "Interval (d)", "Notes"],
    "mistakes.md": pt.mk.COLUMNS, "mistakes-archive.md": pt.mk.COLUMNS, "patterns.md": pt.COLUMNS,
    "deadlines.md": ["Item", "Kind", "Date", "Points", "Got", "Need", "Notes"],
    "syllabus.md": ["#", "Topic", "Sources", "Exam weight"],
}


def table(columns, *lines):
    return st.line(columns) + "\n|" + "---|" * len(columns) + "\n" + "".join(l + "\n" for l in lines)


class Cells(unittest.TestCase):
    def test_round_trip(self):
        for v in ("P(A|B)", "Σ|X|²", "|", "a || b", r"C:\dir", r"a\|b", "", "`x | sudo tee`"):
            self.assertEqual(st.cells(st.line(["before", v, "after"])), ["before", v, "after"], v)

    def test_empty_edges_and_a_missing_last_pipe(self):
        self.assertEqual(st.cells("| | a | |"), ["", "a", ""])
        self.assertEqual(st.cells("| a | b"), ["a", "b"])

    def test_line_breaks_become_spaces(self):
        self.assertEqual(st.line(["a\nb"]), "| a b |")


class EveryFile(unittest.TestCase):
    def test_a_pipe_survives_read_and_write_in_every_kind_of_table(self):
        for name, columns in COLUMNS.items():
            rec = {c: f"{c} a|b" for c in columns}
            text = "Intro\n\n" + st.render(columns, [rec]) + "\nAfter\n"
            t = st.find(text, sd.TABLES[name])
            self.assertEqual(t.records(), [rec], name)
            self.assertEqual(t.before + st.render(columns, t.records(), t) + t.after, text, name)

    def test_templates_are_recognised(self):
        template = Path(__file__).resolve().parent.parent / "_template"
        for name in ("progress.md", "mistakes.md", "patterns.md", "deadlines.md", "syllabus.md"):
            self.assertIsNotNone(st.find((template / name).read_text(encoding="utf-8"), sd.TABLES[name]), name)


class BarePipes(unittest.TestCase):
    def test_in_the_last_notes_column_is_put_back(self):
        md = table(COLUMNS["progress.md"], "| FFT | 2 | 2026-11-11 | 2026-11-12 | 1 | energy Σ|X|², `echo x | sudo tee` |")
        t = sd.parse_progress(md, "2026-11-12")[0]
        self.assertEqual((t["level"], t["notes"]), (2, "energy Σ|X|², `echo x | sudo tee`"))

    def test_anywhere_else_is_unclear(self):
        md = table(COLUMNS["progress.md"], "| P(A|B) | 2 | 2026-11-11 | 2026-11-12 | 1 | note |",
                   "| Fine | 1 | 2026-11-11 | 2026-11-12 | 1 | |")
        self.assertEqual([t["topic"] for t in sd.parse_progress(md, "2026-11-12")], ["Fine"])
        self.assertEqual([r.number for r in st.find(md, sd.TABLES["progress.md"]).unclear], [3])

    def test_the_brief_names_the_skipped_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Prob"
            folder.mkdir()
            (folder / "progress.md").write_text(table(COLUMNS["progress.md"], "| A|B | 2 | 2026-11-11 | 2026-11-12 | 1 | n |"), encoding="utf-8")
            lines = planner.brief([planner.subject_state(tmp, "Prob", "2026-11-12")])
            self.assertTrue(any("Prob/progress.md line 3" in l for l in lines), lines)
            self.assertTrue(any("Prob/progress.md line 3" in l for l in pt.brief(folder)))


class Deadline(unittest.TestCase):
    ROW = "| Lab | lab | | 5 | | | a | b |"

    def test_date_change_keeps_the_pipe_and_the_other_rows(self):
        other = "|Test|test|2026-12-01|10||5|  odd   spacing |"
        out = sd.set_deadline_date(table(COLUMNS["deadlines.md"], self.ROW, other) + "\nAfter", "lab", "2026-12-20")
        self.assertIn(other + "\n\nAfter", out)
        d = sd.parse_deadlines(out, "2026-12-19")[0]
        self.assertEqual((d["date"], d["points"], d["notes"]), ("2026-12-20", 5, "a | b"))

    def test_unclear_row_is_refused(self):
        with self.assertRaises(ValueError):
            sd.set_deadline_date(table(COLUMNS["deadlines.md"], "| Lab|2 | lab | | 5 | | | |"), "Lab", "2026-12-20")


class Patterns(unittest.TestCase):
    def test_refresh_keeps_pipes_unclear_rows_and_rows_without_an_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad, odd = "| P2 | mixes a|b | new | 0 | | |", "| ? | a thought for later |  |  |  |  |"
            path = Path(tmp) / pt.FILE
            path.write_text(table(pt.COLUMNS, r"| P1 | reads P(A\|B) backwards | new | 0 | | |", bad, odd), encoding="utf-8")
            pt.refresh(tmp)
            text = path.read_text(encoding="utf-8")
            self.assertIn(r"P(A\|B)", text)
            self.assertIn(bad, text)
            self.assertIn("a thought for later", text)


if __name__ == "__main__":
    unittest.main()
