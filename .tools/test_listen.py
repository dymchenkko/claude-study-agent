"""Tests for listen.py (tinyasr for what the student says, whisper.cpp behind it).
Run: python3 .tools/test_listen.py"""

import io
import json
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

import listen
import voice


def wav(seconds=0.1, rate=16000):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x40" * int(seconds * rate))
    return out.getvalue()


class FakeWhisper:
    def __init__(self, there=True):
        self.there, self.warmed, self.closed = there, False, False

    def available(self):
        return self.there

    def warm(self):
        self.warmed = True

    def transcribe(self, data, ctype="", vocab=""):
        return f"whisper heard {vocab}"

    def close(self):
        self.closed = True


class Words(unittest.TestCase):
    def test_join(self):
        self.assertEqual(listen.join([]), "")
        self.assertEqual(listen.join([{"text": "klucz"}, {"text": "obcy"}, {"text": ".", "join": True}]), "klucz obcy.")
        self.assertEqual(listen.join([{"text": "a"}, {"text": "\n\n", "join": True}, {"text": "b", "join": True}]), "a b")

    def test_samples(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "a.wav"
            f.write_bytes(wav())
            pcm = listen.samples(f)
            self.assertEqual((len(pcm), pcm[0]), (1600, 0.5))
            f.write_bytes(wav(rate=8000))
            with self.assertRaises(ValueError):
                listen.samples(f)


class Fallback(unittest.TestCase):
    def test_not_installed_uses_whisper(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(listen.installed(tmp))
            x = listen.Listener(FakeWhisper(), tmp)
            self.assertEqual(x.engine(), "whisper")
            x.warm()
            self.assertTrue(x.whisper.warmed)
            self.assertEqual(x.transcribe(b"x", "", "NAND"), "whisper heard NAND")
            self.assertIsNone(listen.Listener(FakeWhisper(False), tmp).engine())

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_a_broken_engine_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in (listen.LIB, *listen.MODELS):
                (Path(tmp) / name).write_bytes(b"not a model")
            x = listen.Listener(FakeWhisper(), tmp)
            self.assertEqual(x.engine(), "tinyasr")
            self.assertEqual(x.transcribe(wav(), "audio/wav", "NOR"), "whisper heard NOR")
            with self.assertRaises(ValueError):  # a bad clip is the clip's fault: no second try
                x.transcribe(b"")
            x.whisper.there = False
            with self.assertRaises(ValueError):
                x.transcribe(wav(), "audio/wav")
            x.close()
            self.assertTrue(x.whisper.closed)

    def test_worker_answers_every_line(self):
        out = io.StringIO()
        with mock.patch.object(listen, "Engine", side_effect=RuntimeError("no library")):
            listen.worker("nowhere", io.StringIO('{}\nnot json\n'), out)
        self.assertEqual([list(json.loads(x)) for x in out.getvalue().splitlines()], [["error"], ["error"]])


@unittest.skipUnless(listen.installed() and voice.tts_installed() and shutil.which("ffmpeg"), "needs study setup")
class RealSpeech(unittest.TestCase):
    """The app's own voices read a sentence; tinyasr writes it down."""

    @classmethod
    def setUpClass(cls):
        cls.voices, cls.x = voice.Engine(), listen.Listener(FakeWhisper(False))

    @classmethod
    def tearDownClass(cls):
        cls.x.close()

    def heard(self, text, lang):
        return self.x.transcribe(self.voices.wav(text, lang), "audio/wav").lower()

    def test_both_languages(self):
        self.assertIn("klucz obcy", self.heard("Hmm, chyba chodzi o klucz obcy, ale nie wiem.", "pl"))
        self.assertIn("primary key must be unique", self.heard("The primary key must be unique.", "en"))

    def test_polish_with_english_terms_stays_polish(self):
        self.assertIn("wybiera wejście", self.heard("Bramka NAND daje zero, a multiplexer wybiera wejście.", "pl"))

    def test_silence(self):
        self.assertEqual(self.x.transcribe(voice.pcm_to_wav(bytes(64000), 16000), "audio/wav"), "")


if __name__ == "__main__":
    unittest.main()
