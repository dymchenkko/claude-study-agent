"""Tests for the file readers behind `study gui`. Run: python3 .tools/test_gui.py"""

import http.client
import io
import json
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

import gui
import store


class SessionNotes(unittest.TestCase):
    def folder(self, **logs):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        sessions = Path(tmp.name) / "sessions"
        sessions.mkdir()
        for name, text in logs.items():
            (sessions / f"{name.replace('_', '-')}.md").write_text(text, encoding="utf-8")
        return Path(tmp.name)

    def test_no_sessions_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(gui.session_notes(Path(tmp)))

    def test_newest_log_without_its_title(self):
        folder = self.folder(**{"2026_10_01": "# PRI\n\n- old\n", "2026_10_25": "# PRI — 2026-10-25\n\n- new\n"})
        self.assertEqual(gui.session_notes(folder), {"date": "2026-10-25", "text": "- new"})

    def test_chat_transcripts_are_skipped(self):
        folder = self.folder(**{"2026_10_25": "- real\n", "2026_11_01_chat": "**You:** hi\n"})
        self.assertEqual(gui.session_notes(folder)["date"], "2026-10-25")

    def test_only_a_chat_transcript(self):
        self.assertIsNone(gui.session_notes(self.folder(**{"2026_11_01_chat": "**You:** hi\n"})))

    def test_title_only_log_is_empty(self):
        self.assertIsNone(gui.session_notes(self.folder(**{"2026_10_25": "# PRI\n"})))

    def test_log_without_a_title_stays_whole(self):
        self.assertEqual(gui.session_notes(self.folder(**{"2026_10_25": "- one\n- two\n"}))["text"], "- one\n- two")


class Upload(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "PRI").mkdir()

    def save(self, name, data=b"%PDF-1.4 hi"):
        return gui.save_upload(self.root, "PRI", name, io.BytesIO(data), len(data))

    def test_saves_into_materials(self):
        dest = self.save("Lecture 3.pdf")
        self.assertEqual(dest, self.root / "PRI/materials/Lecture 3.pdf")
        self.assertEqual(dest.read_bytes(), b"%PDF-1.4 hi")

    def test_never_overwrites(self):
        self.save("w1.pdf", b"one")
        self.assertEqual(self.save("w1.pdf", b"two").name, "w1 (2).pdf")
        self.assertEqual(self.save("w1.pdf", b"three").name, "w1 (3).pdf")
        self.assertEqual((self.root / "PRI/materials/w1.pdf").read_bytes(), b"one")

    def test_folders_in_the_name_are_dropped(self):
        self.assertEqual(self.save("../../etc/x.pdf").parent, self.root / "PRI/materials")
        self.assertEqual(self.save("C:\\Users\\me\\y.pdf").name, "y.pdf")

    def test_rejects_unsupported_hidden_and_empty(self):
        for name in ("virus.exe", ".secret.pdf", "noext", ""):
            with self.assertRaises(ValueError):
                self.save(name)
        with self.assertRaises(ValueError):
            self.save("empty.pdf", b"")

    def test_cut_off_upload_leaves_nothing(self):
        with self.assertRaises(ValueError):
            gui.save_upload(self.root, "PRI", "big.pdf", io.BytesIO(b"abc"), 10)
        self.assertEqual(list((self.root / "PRI/materials").iterdir()), [])

    def test_screenshots_go_to_screens_not_materials(self):
        data = b"\x89PNG fake"
        dest = gui.save_upload(self.root, "PRI", "Screenshot 2026-11-18.png", io.BytesIO(data), len(data), "screen")
        self.assertEqual(dest, self.root / "PRI/screens/Screenshot 2026-11-18.png")
        self.assertFalse((self.root / "PRI/materials").exists())
        self.assertEqual(gui.screen_file(self.root, "PRI", "Screenshot 2026-11-18.png"), dest)

    def test_screens_only_take_images(self):
        with self.assertRaises(ValueError):
            gui.save_upload(self.root, "PRI", "notes.pdf", io.BytesIO(b"x"), 1, "screen")
        with self.assertRaises(ValueError):
            gui.save_upload(self.root, "PRI", "huge.png", io.BytesIO(b"x"), gui.MAX_SCREEN + 1, "screen")

    @staticmethod
    def png(w, h):
        import struct, zlib
        chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
        rows = b"".join(b"\0" + b"\x80\x20\x20" * w for _ in range(h))
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))

    @unittest.skipUnless(gui.shutil.which("sips"), "needs macOS sips")
    def test_iphone_photo_is_saved_as_jpeg(self):
        src = self.root / "src.png"
        src.write_bytes(self.png(3000, 40))
        heic = self.root / "IMG_0042.HEIC"
        gui.subprocess.run(["sips", "-s", "format", "heic", str(src), "--out", str(heic)], capture_output=True, check=True)
        data = heic.read_bytes()
        dest = gui.save_upload(self.root, "PRI", "IMG_0042.HEIC", io.BytesIO(data), len(data), "screen")
        self.assertEqual(dest, self.root / "PRI/screens/IMG_0042.jpg")
        self.assertEqual(dest.read_bytes()[:2], b"\xff\xd8")  # a JPEG
        self.assertEqual(sorted(p.name for p in dest.parent.iterdir()), ["IMG_0042.jpg"])  # no HEIC or temp left
        width = gui.subprocess.run(["sips", "-g", "pixelWidth", str(dest)], capture_output=True, text=True).stdout
        self.assertIn(str(gui.PHOTO_MAX_SIDE), width)
        self.assertEqual(gui.screen_file(self.root, "PRI", "IMG_0042.jpg"), dest)
        again = gui.save_upload(self.root, "PRI", "IMG_0042.heic", io.BytesIO(data), len(data), "screen")
        self.assertEqual(again.name, "IMG_0042 (2).jpg")

    def test_broken_iphone_photo_leaves_nothing(self):
        with unittest.mock.patch.object(gui.shutil, "which", return_value=None), self.assertRaises(ValueError) as e:
            gui.save_upload(self.root, "PRI", "IMG_1.heic", io.BytesIO(b"x"), 1, "screen")
        self.assertIn("Most Compatible", str(e.exception))
        if gui.shutil.which("sips"):
            with self.assertRaises(ValueError):
                gui.save_upload(self.root, "PRI", "IMG_2.heic", io.BytesIO(b"not a photo"), 11, "screen")
        self.assertEqual(list((self.root / "PRI/screens").iterdir()), [])

    def test_screen_file_stays_in_screens(self):
        gui.save_upload(self.root, "PRI", "a.png", io.BytesIO(b"x"), 1, "screen")
        for bad in ("../progress.md", "../screens/a.png", ".hidden.png", "a.txt", "missing.png"):
            self.assertIsNone(gui.screen_file(self.root, "PRI", bad))


class Deadlines(unittest.TestCase):
    MD = ("# Deadlines\n\n| Item | Kind | Date | Points | Got | Need | Notes |\n|---|---|---|---|---|---|---|\n"
          "| Kolokwium 1 | test | 29.11.2026 | 40 | | 25 | |\n| Sprawdzian 2 | test | | 40 | | | zjazd 6 |\n"
          "| Lab 1 | quiz? | 2026-10-10 | 5 | done | | |\n")

    def test_parse(self):
        rows = gui.sd.parse_deadlines(self.MD, "2026-11-22")
        self.assertEqual([(r["item"], r["kind"], r["date"], r["days"], r["done"]) for r in rows],
                         [("Kolokwium 1", "test", "2026-11-29", 7, False), ("Sprawdzian 2", "test", None, None, False),
                          ("Lab 1", "homework", "2026-10-10", -43, True)])

    def test_set_date_changes_only_the_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "BSI").mkdir()
            (Path(tmp) / "BSI" / "CLAUDE.md").write_text("# BSI\n", encoding="utf-8")
            with store.opened(tmp) as m:
                m.set_deadline("BSI", "Sprawdzian 2", kind="test", points=40, notes="a | b")
            self.assertTrue(store.set_deadline_date(tmp, "BSI", "sprawdzian 2", "2026-12-13"))
            self.assertFalse(store.set_deadline_date(tmp, "BSI", "Nope", "2026-12-13"))
            with self.assertRaises(ValueError):
                store.set_deadline_date(tmp, "BSI", "Sprawdzian 2", "13.12.2026")
            with store.opened(tmp) as m:
                self.assertEqual([(d["item"], d["day"], d["points"], d["notes"]) for d in m.deadlines("BSI")],
                                 [("Sprawdzian 2", "2026-12-13", 40, "a | b")])


class Page(unittest.TestCase):
    def test_overview_and_detail_come_from_the_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Bio"
            folder.mkdir()
            (folder / "CLAUDE.md").write_text("# Bio\n", encoding="utf-8")
            (folder / "syllabus.md").write_text("| # | Topic | Sources | Exam weight |\n|---|---|---|---|\n| 1 | Osmosis | a.pdf | high |\n"
                                                "| 2 | Cells | a.pdf | low |\n", encoding="utf-8")
            with store.opened(tmp) as m:  # a new subject starts with its syllabus
                self.assertEqual([t["name"] for t in m.topics("Bio")], ["Osmosis", "Cells"])
                m.answer("Bio", "Osmosis", "quiz", "correct", "2026-12-01")
                m.add_mistake("Bio", "Osmosis", "q", "a", "w", day="2026-12-01")
            detail = gui.subject_detail(tmp, "Bio", "2026-12-05")
            self.assertEqual((detail["topics"][0]["overdue"], detail["topics"][0]["weight"], detail["warnings"]), (3, 3, []))
            s, = gui.overview(tmp, "2026-12-05")["subjects"]
            self.assertEqual((s["topics"], s["started"], s["due"], s["openMistakes"]), (2, 1, 1, 1))

    def test_a_folder_that_needs_the_switch_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Bio"
            folder.mkdir()
            (folder / "CLAUDE.md").write_text("# Bio\n", encoding="utf-8")
            (folder / "progress.md").write_text("x", encoding="utf-8")
            with self.assertRaisesRegex(store.NotSwitched, "study switch"):
                gui.serve(tmp, open_browser=False)
            self.assertFalse((Path(tmp) / store.FILE).exists())


class Scripts(unittest.TestCase):
    """The page's own scripts are served with the token, and nothing else next to them is."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.server = gui.ThreadingHTTPServer(("127.0.0.1", 0), gui.make_handler(Path(tmp.name), "tok"))
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        self.addCleanup(conn.close)
        conn.request("GET", path)
        r = conn.getresponse()
        return r.status, r.getheader("Content-Type"), r.read()

    def test_scripts_the_page_asks_for(self):
        page = gui.PAGE.read_text(encoding="utf-8")
        for name in gui.SCRIPTS:
            self.assertIn(f"'{name}'", page)
            status, ctype, body = self.get(f"/gui/{name}?t=tok")
            self.assertEqual((status, ctype), (200, "text/javascript; charset=utf-8"))
            self.assertEqual(body, (gui.PAGE.parent / name).read_bytes())

    def test_needs_the_token(self):
        self.assertEqual(self.get("/gui/motion.js")[0], 403)

    def test_other_files_stay_private(self):
        for path in ("/gui/index.html", "/gui/..%2Fgui.py", "/gui/../gui.py"):
            self.assertEqual(self.get(f"{path}?t=tok")[0], 404)


class TutorNote(unittest.TestCase):
    def test_note_names_the_subject_and_the_real_date(self):
        import agents
        from datetime import datetime
        text = agents.note("BSI", datetime(2026, 11, 23, 16, 39))
        self.assertIn("The subject open on the page is BSI", text)
        self.assertIn("Monday 2026-11-23 16:39", text)
        self.assertIn("rano", text)


class Handover(unittest.TestCase):
    def test_empty_or_junk_gives_nothing(self):
        for recent in (None, [], "text", [None, 3, {"role": "me", "text": "  "}]):
            self.assertEqual(gui.handover(recent), "")

    def test_keeps_last_messages_and_end_of_long_replies(self):
        recent = [{"role": "me", "text": f"q{i}"} for i in range(5)] + [{"role": "tutor", "text": "x" * 2000 + "TASK"}]
        out = gui.handover(recent)
        self.assertNotIn("q1", out)
        self.assertIn("Student: q4", out)
        self.assertIn("TASK", out)
        self.assertLess(len(out), 2000)


class Blocked(unittest.TestCase):
    def run_lines(self, *events):
        import agents

        class Proc:
            stdout = [json.dumps(e) + "\n" for e in events]
            returncode = 0
            def wait(self): pass
            def poll(self): return 0
        return [e["type"] for e in agents.Run(Proc()).events()]

    def test_refusal_is_reported_once(self):
        refusal = {"type": "stream_event", "event": {"type": "message_delta", "delta": {"stop_reason": "refusal"}}}
        assistant = {"type": "assistant", "message": {"stop_reason": "refusal", "content": []}}
        done = {"type": "result", "session_id": "s"}
        self.assertEqual(self.run_lines(refusal, assistant, done), ["blocked", "done"])

    def test_normal_reply_is_not_blocked(self):
        ok = {"type": "stream_event", "event": {"type": "message_delta", "delta": {"stop_reason": "end_turn"}}}
        self.assertEqual(self.run_lines(ok, {"type": "result"}), ["done"])


class LongSession(unittest.TestCase):
    @staticmethod
    def call(read, write=0, new=3):
        return json.dumps({"type": "assistant", "message": {"usage": {
            "input_tokens": new, "cache_read_input_tokens": read, "cache_creation_input_tokens": write}}})

    def test_size_check(self):
        import agents
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": d}):
            a = agents.ClaudeAdapter(d)
            f = a.session_file("abc-1")
            f.parent.mkdir(parents=True)
            f.write_bytes(b"x" * 10)
            self.assertFalse(a.too_long("abc-1"))
            with unittest.mock.patch.object(agents, "MAX_SESSION_BYTES", 5):
                self.assertTrue(a.too_long("abc-1"))
            self.assertFalse(a.too_long("missing"))
            self.assertIsNone(a.session_file("../etc"))

    def test_counts_tokens_not_bytes(self):
        import agents
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": d}):
            a = agents.ClaudeAdapter(d)
            f = a.session_file("s")
            f.parent.mkdir(parents=True)
            screenshot = json.dumps({"type": "user", "message": {"content": [{"type": "image", "data": "A" * 3_000_000}]}})
            f.write_text("\n".join([self.call(30_000, 4_000), screenshot, self.call(40_000, 2_000), "not json"]))
            self.assertEqual(agents.context_tokens(f), 42_003)
            self.assertFalse(a.too_long("s"))  # 3 MB on disk, but a small chat
            with f.open("a") as fh:
                fh.write("\n" + self.call(85_000, 6_000))
            self.assertTrue(a.too_long("s"))

    def test_runs_on_the_tutor_model(self):
        import agents
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(agents.subprocess, "Popen") as popen:
            a = agents.ClaudeAdapter(d)
            a.binary = "claude"
            a.start("hi", "BSI")
            cmd = popen.call_args[0][0]
            self.assertEqual(cmd[cmd.index("--model") + 1], agents.TUTOR_MODEL)
            self.assertIn("--strict-mcp-config", cmd)
            self.assertEqual(cmd[cmd.index("--setting-sources") + 1], "project,local")
            with unittest.mock.patch.object(agents, "TUTOR_MODEL", ""):
                a.start("hi", "BSI")
                self.assertNotIn("--model", popen.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
