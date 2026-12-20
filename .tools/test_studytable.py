"""Tests for the study tables every other part reads and writes. Run: python3 .tools/test_studytable.py"""

import sys
import tempfile
import unittest
from pathlib import Path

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

    def test_the_skipped_row_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "progress.md").write_text(table(COLUMNS["progress.md"], "| A|B | 2 | 2026-11-11 | 2026-11-12 | 1 | n |"), encoding="utf-8")
            row, = sd.unclear_rows(tmp)
            self.assertIn("progress.md line 3", row)


if __name__ == "__main__":
    unittest.main()
