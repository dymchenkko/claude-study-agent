"""Tests for voice.py (what the tutor's replies sound like, voice choice, transcripts).
Run: python3 .tools/test_voice.py"""

import io
import re
import tempfile
import unittest
import wave
from pathlib import Path

import voice

SAY_LIST = """Albert              en_US    # Hello! My name is Albert.
Daniel              en_GB    # Hello! My name is Daniel.
Samantha            en_US    # Hello! My name is Samantha.
Zoe (Premium)       en_US    # Hello! My name is Zoe.
Zosia               pl_PL    # Witaj, nazywam się Zosia.
Eddy (German (Germany)) de_DE    # Hallo! Ich heiße Eddy.
"""


class Speakable(unittest.TestCase):
    def test_citations_are_not_read(self):
        self.assertEqual(voice.speakable("NAND is universal (Lecture3.pdf p.12)."), "NAND is universal.")
        self.assertEqual(voice.speakable("Gray code changes one bit (Wykład2.mp4 [00:14:30]) each step."),
                         "Gray code changes one bit each step.")
        self.assertEqual(voice.speakable("See the slide (Week2.pptx slide 7)."), "See the slide.")

    def test_ordinary_parentheses_stay(self):
        self.assertEqual(voice.speakable("Use a NOR gate (or two NANDs) here."), "Use a NOR gate (or two NANDs) here.")

    def test_grade_emoji_becomes_a_word_once(self):
        self.assertEqual(voice.speakable("✅ The output is 1."), "Correct. The output is 1.")
        self.assertEqual(voice.speakable("❌ Not quite: it is 0."), "Not quite: it is 0.")
        self.assertEqual(voice.speakable("❌ Nie do końca — bramka daje 0."), "Nie do końca — bramka daje 0.")
        self.assertTrue(voice.speakable("⚠️ Połowa się zgadza, brakuje jednego przypadku.").startswith("Częściowo."))

    def test_markdown_and_markers_are_dropped(self):
        said = voice.speakable("## Step 1\n\n**Bold** and `code` and [a link](http://x).\n[[knew-or-guessed P1]]")
        self.assertEqual(said, "Step 1. Bold and code and a link.")

    def test_formulas_tables_and_code_stay_on_screen(self):
        self.assertIn("the formula on screen", voice.speakable("So $$F = \\overline{A}B + C$$ holds."))
        self.assertEqual(voice.speakable("If $x = 1$ then yes."), "If x = 1 then yes.")
        said = voice.speakable("Truth table:\n\n| a | b |\n|---|---|\n| 0 | 1 |\n| 1 | 0 |\n\nWhich row?")
        self.assertEqual(said.count("see the table on screen"), 1)
        self.assertNotIn("|", said)
        self.assertIn("see the screen", voice.speakable("Run:\n```\nprint(1)\n```\nWhat prints?"))

    def test_arrows_and_emoji(self):
        self.assertEqual(voice.speakable("Next? → think NOR 🙂"), "Next? think NOR")
        self.assertEqual(voice.speakable("A → B"), "A, B")

    def test_nothing_left(self):
        self.assertEqual(voice.speakable("[[knew-or-guessed]]"), "")
        self.assertEqual(voice.speakable("(Lecture3.pdf p.12)"), "")


class WhileWriting(unittest.TestCase):
    """The reply is spoken while it is still being written, so it arrives in pieces cut anywhere."""

    def said(self, pieces, **done):
        events = [{"type": "text", "text": p} for p in pieces] + [{"type": "done", **done}]
        return [voice.speakable(e["text"], "en") for e in voice.with_speech(events) if e["type"] == "say"]

    def test_a_citation_is_never_read_aloud_wherever_the_reply_pauses(self):
        replies = [
            "Gates are simple (Lecture3.pdf p. 12). Next one.",
            "Gray code changes one bit. (Wykład2.mp4 [00:14:30], slajd 4. ) What is next?",
            "See it here: [the page. Really](http://x.y/a). Then go on.",
            "Compare:\n\n| Gate | Why |\n|---|---|\n| NAND | Universal. Yes: done. |\n| OR | No. Never. |\n\nWhich one?",
            "Two steps:\n1. Find groups.\n2. Read them off.\n\nReady?",
            "Run:\n```\nprint(1). Then: (\n\nx\n```\nWhat prints? And $$a. b: c$$ holds. Good.",
        ]
        for reply in replies:
            whole = re.findall(r"\w+", voice.speakable(reply, "en"))
            splits = [[reply[:i], reply[i:]] for i in range(len(reply) + 1)] + [list(reply)]
            for pieces in splits:
                with self.subTest(pieces=pieces):
                    self.assertEqual(re.findall(r"\w+", " ".join(self.said(pieces))), whole)

    def test_starts_before_the_reply_is_finished(self):
        events = voice.with_speech(iter([{"type": "text", "text": "First one. Second"}, {"type": "done"}]))
        self.assertEqual([next(events)["type"], next(events)], ["text", {"type": "say", "text": "First one."}])

    def test_a_bracket_left_open_does_not_silence_the_rest(self):
        self.assertEqual(self.said(["Oops (no end. Still here.\n\nNext part. More"])[0], "Oops (no end. Still here. Next part.")

    def test_stopped_reply_says_nothing_more(self):
        self.assertEqual(self.said(["Half a sent"], stopped=True), [])


class Language(unittest.TestCase):
    def test_polish_and_english(self):
        self.assertEqual(voice.language("Czy wiesz, dlaczego to jest prawda?"), "pl")
        self.assertEqual(voice.language("Która bramka daje 1?"), "pl")
        self.assertEqual(voice.language("What does this gate output?"), "en")


class OneVoicePerReply(unittest.TestCase):
    def test_context_decides_a_short_sentence(self):
        sp = voice.Speaker()
        sp._render = lambda said, v: b"wav"
        sp.available = lambda: True
        self.assertEqual(sp.speak("NAND? OK.")[1], "en")
        self.assertEqual(sp.speak("NAND? OK.", context="Chyba to jest bramka NAND, nie wiem.")[1], "pl")
        self.assertEqual(sp.speak("What is NAND?", lang="pl")[1], "pl")  # the reply's voice is kept


class Voices(unittest.TestCase):
    def test_parse_and_pick(self):
        voices = voice.parse_voices(SAY_LIST)
        self.assertIn(("Eddy (German (Germany))", "de_DE"), voices)
        self.assertEqual(voice.pick_voice(voices, "en"), "Zoe (Premium)")
        self.assertEqual(voice.pick_voice(voices, "pl"), "Zosia")

    def test_never_a_novelty_voice(self):
        self.assertIsNone(voice.pick_voice([("Albert", "en_US"), ("Bad News", "en_US")], "en"))
        self.assertEqual(voice.pick_voice([("Albert", "en_US"), ("Fiona", "en_GB")], "en"), "Fiona")

    def test_missing_language(self):
        self.assertIsNone(voice.pick_voice([("Samantha", "en_US")], "pl"))


class Transcripts(unittest.TestCase):
    def test_whisper_noise_is_dropped(self):
        self.assertEqual(voice.clean_transcript(" [BLANK_AUDIO]\n"), "")
        self.assertEqual(voice.clean_transcript("Thank you."), "")
        self.assertEqual(voice.clean_transcript(voice.HINT), "")
        self.assertEqual(voice.clean_transcript(" Chyba NAND?\n (music)\n"), "Chyba NAND?")
        self.assertEqual(voice.clean_transcript("Maybe."), "Maybe.")  # a real one-word answer stays

    def test_prompt_puts_course_terms_first(self):
        self.assertEqual(voice.prompt(""), voice.HINT)
        self.assertTrue(voice.prompt("NOR gate,  Gray code").startswith("NOR gate, Gray code. "))
        self.assertLessEqual(len(voice.prompt("x" * 2000)), 500 + len(voice.HINT) + 2)

    def test_bad_clips(self):
        w = voice.Whisper(model="/nonexistent/model.bin")
        with self.assertRaises(ValueError):
            w.transcribe(b"")
        with self.assertRaises(ValueError):
            w.transcribe(b"x" * 10)  # no model: tells the student to run setup


class Install(unittest.TestCase):
    def test_empty_folder_is_not_installed(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(voice.tts_installed(tmp))
            self.assertIsNone(voice.tts_library(tmp))
            self.assertIsNone(voice.voice_files("pl", tmp))

    def test_a_voice_needs_all_its_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "voices" / voice.VOICES["pl"][0]
            folder.mkdir(parents=True)
            (folder / "pl_PL-gosia-medium.onnx").write_bytes(b"x")
            self.assertIsNone(voice.voice_files("pl", tmp))  # no tokens, no espeak data yet
            (folder / "tokens.txt").write_text("a 1")
            (folder / "espeak-ng-data").mkdir()
            self.assertEqual(voice.voice_files("pl", tmp)[0].name, "pl_PL-gosia-medium.onnx")

    def test_every_download_is_pinned_with_a_checksum(self):
        for suffix, sha in list(voice.SHERPA_ASSETS.values()) + list(voice.VOICES.values()):
            self.assertRegex(sha, r"^[0-9a-f]{64}$", suffix)


class Worker(unittest.TestCase):
    def test_a_bad_request_is_an_answer_not_a_crash(self):
        out = io.StringIO()
        voice.worker(io.StringIO("not json\n{\"lang\": \"pl\"}\n"), out)
        answers = out.getvalue().splitlines()
        self.assertEqual(len(answers), 2)
        self.assertTrue(all(a.startswith("error: ") for a in answers))

    def test_pcm_to_wav(self):
        with wave.open(io.BytesIO(voice.pcm_to_wav(b"\x00\x00\xff\x7f", 22050))) as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()), (1, 2, 22050, 2))

    @unittest.skipUnless(voice.tts_installed(), "voices not installed (study setup)")
    def test_real_voices_speak_both_languages(self):
        engine = voice.Engine()
        for lang, text in (("pl", "Dobrze."), ("en", "Correct.")):
            with wave.open(io.BytesIO(engine.wav(text, lang))) as w:
                self.assertGreater(w.getnframes() / w.getframerate(), 0.3, lang)


class SpokenTurns(unittest.TestCase):
    def test_speaking_rules_only_when_the_student_speaks(self):
        import agents
        self.assertNotIn(agents.VOICE, agents.note("PRI"))
        spoken = agents.note("PRI", voice=True)
        self.assertTrue(spoken.endswith(agents.VOICE))
        self.assertIn("exactly ONE question", spoken)


if __name__ == "__main__":
    unittest.main()
