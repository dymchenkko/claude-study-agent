"""A whole study session through the `study` commands, as the tutor runs them.
Run: python3 .tools/test_memory_cli.py"""

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import store

STUDY = Path(__file__).resolve().parent / "study"
SYLLABUS = "| # | Topic | Sources | Exam weight |\n|---|---|---|---|\n| 1 | Osmosis | a.pdf | high |\n| 2 | Cells | a.pdf | low |\n"


class Session(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "Biology"
        self.folder.mkdir()
        (self.folder / "CLAUDE.md").write_text("# Biology\n", encoding="utf-8")
        (self.folder / "syllabus.md").write_text(SYLLABUS, encoding="utf-8")

    def study(self, *args, stdin="", fails=False):
        r = subprocess.run([sys.executable, str(STUDY), *args, "--root", str(self.root)], input=stdin, capture_output=True, text=True)
        self.assertEqual(r.returncode != 0, fails, r.stdout + r.stderr)
        return r.stderr if fails else r.stdout

    def test_a_session_saves_everything_and_writes_no_study_file(self):
        before = sorted(p.name for p in self.folder.iterdir())
        self.assertIn("Not started (2): Osmosis; Cells", self.study("memory", "biology"))
        out = self.study("answer", "Biology", "osmosis", "--kind", "lesson", "--verdict", "correct", "--note", "knows the direction")
        self.assertIn("level 3", out)
        self.study("answer", "Biology", "Osmosis", "--kind", "quiz", "--verdict", "wrong")
        why = "thinks `x | y` costs $5 and isn't \"free\""
        out = self.study("mistake", "add", "Biology", "Osmosis", "--asked", "P(A|B)?", "--answered", "A", "--why", "-", "--guessed", stdin=why + "\n")
        self.assertIn("mistake #1", out)
        self.assertIn("P1", self.study("habit", "add", "Biology", "Swaps the two sides", "--mistakes", "1"))
        self.study("habit", "tried", "Biology", "P1", "a table")
        self.assertIn("P1", self.study("habit", "match", "Biology", "Osmosis: swaps sides"))
        self.assertIn("after", self.study("mistake", "check", "1", fails=True))  # the same day proves nothing
        self.study("deadline", "Biology", "Test 1", "--kind", "test", "--date", "2030-01-02", "--points", "40")
        self.study("topic", "add", "Biology", "Cells", "Enzymes")

        out = self.study("memory", "Biology")
        self.assertIn("Osmosis · level 1", out)  # the worst answer of the day counts
        self.assertIn("open mistakes #1", out)
        self.assertIn("P1 · active · seen 1×", out)
        self.assertIn("tried: a table", out)
        self.assertIn("Test 1 (test) · 2030-01-02 · 40 points", out)
        self.assertIn("Enzymes", out)
        topic = self.study("memory", "Biology", "Osmosis")
        self.assertIn(why, topic)
        self.assertIn("knows the direction", topic)
        self.assertIn("#1", self.study("memory", "Biology", "--habit", "p1"))
        self.assertIn("#1", self.study("memory", "Biology", "--find", "costs"))
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), before)

    def test_checks_on_later_days(self):
        day = (date.today() - timedelta(days=9)).isoformat()
        with store.opened(self.root) as m:
            m.add_mistake("Biology", "Osmosis", "q", "a", "w", day=day)
            m.passed_check(1, (date.today() - timedelta(days=5)).isoformat())
        self.assertIn("is fixed", self.study("mistake", "check", "#1"))
        self.study("mistake", "guessed", "1")
        self.assertIn("One-off mistakes still open", self.study("memory", "Biology"))
        self.assertIn("wrong again", self.study("mistake", "again", "1"))
        self.assertIn("Taken back", self.study("undo"))

    def test_an_unknown_topic_is_refused_with_the_closest(self):
        err = self.study("answer", "Biology", "Osmoses", "--kind", "quiz", "--verdict", "correct", fails=True)
        self.assertIn("Not saved", err)
        self.assertIn("Osmosis", err)

    def test_rename_follows_into_the_links(self):
        (self.folder / "links.json").write_text('[{"from": "Cells", "to": "Osmosis"}]', encoding="utf-8")
        self.study("topic", "rename", "Biology", "Cells", "Cell parts")
        self.assertEqual(json.loads((self.folder / "links.json").read_text()), [{"from": "Cell parts", "to": "Osmosis"}])

    def test_switch_shows_the_topics_to_check_first(self):
        row = "| 2026-11-01 | Osmo in plants | | q | a | w | s | | | |\n"
        (self.folder / "progress.md").write_text("| Topic | Level | Last studied | Next review | Interval (d) | Notes |\n|---|---|---|---|---|---|\n"
                                                 "| Osmosis | 2 | 2026-11-01 | 2026-11-02 | 1 | |\n", encoding="utf-8")
        (self.folder / "mistakes.md").write_text("| Date | Topic | Pattern | Question (short) | My answer | Why it was wrong | Source | Checks "
                                                 "| Came back | Fixed? |\n" + "|---" * 10 + "|\n" + row, encoding="utf-8")
        self.assertIn("study switch", self.study("memory", "Biology", fails=True))
        hook = json.loads(self.study("brief", "--hook"))
        self.assertIn("study switch", hook["systemMessage"])
        self.assertIn("check the topics", self.study("switch", "--apply", fails=True))
        self.assertIn("Osmo in plants → Osmosis", self.study("switch"))
        self.assertTrue((self.folder / "progress.md").exists())
        self.assertIn("Done", self.study("switch", "--apply"))
        self.assertFalse((self.folder / "progress.md").exists())
        self.assertIn("open mistakes #1", self.study("memory", "Biology"))
        out = self.root / "out"
        self.study("export", str(out))
        self.assertIn("| Osmosis | 2 | 2026-11-01 |", (out / "Biology" / "progress.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
