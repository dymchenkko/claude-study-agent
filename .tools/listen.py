"""What the student says, written down: tinyasr (https://github.com/dkaraush/tinyasr, Apache-2.0) for `study gui`.

About 0.1 s an answer on an Apple chip, where whisper.cpp takes 1.5 s. `study setup` builds the library from a pinned
commit (needs git and Rust) and downloads its Polish and English models (~70 MB, checksummed) into .tools/asr/.
A worker process keeps them loaded and talks to the library through ctypes, so a crash in it can't take the page down.
Without it, or when it fails, voice.Whisper does the job. Lecture recordings (/ingest) always use whisper.cpp.
"""

import array
import ctypes
import gzip
import json
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

import voice

ASR_DIR = Path(__file__).resolve().parent / "asr"  # not in git
REPO = "https://github.com/dkaraush/tinyasr.git"
COMMIT = "82df8aaa266baacd80f54f80459028dd24e55b31"
MODELS_URL = ("https://huggingface.co/TelegramMessenger/TinyASR/resolve/"
              "688bb321efd4609a4ff1378647faba0a6ce4e48e/models/")
MODELS = {  # file -> sha256 of its .gz
    "pl-cs-sk.tzf": "66ecf9a7b787e9dc77e8b1eb56357e38f309101ea8c531825b34961f8da891fd",
    "en-ru-uk.tzf": "5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53",
    "silero_vad.onnx": "4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13",  # finds the speech
    "tinylid.bin": "40237963d6012b31ac8a62a3efe887f0a1a1a07ed6dd99bf0b3e48b739029876",  # Polish or English?
}
SPEECH = {"pl": "pl-cs-sk.tzf", "en": "en-ru-uk.tzf"}
LIB = {"Darwin": "libtinyasr.dylib", "Windows": "tinyasr.dll"}.get(platform.system(), "libtinyasr.so")
# Below this the language guess is a coin toss: keep the language of the last answer. It is low on purpose. On short
# answers that mix Polish with English terms the guess is usually right at 0.2-0.6, and the wrong model writes nonsense.
SURE = 0.1
WAIT = 60  # seconds for one answer


def installed(asr_dir=ASR_DIR):
    return all((Path(asr_dir) / f).is_file() for f in (LIB, *MODELS))


def install(asr_dir=ASR_DIR):
    """Build the library and download the models. Raises RuntimeError when it can't."""
    import semantic  # its checksummed download, standard library only
    asr_dir = Path(asr_dir)
    asr_dir.mkdir(parents=True, exist_ok=True)
    if not (asr_dir / LIB).is_file():
        for tool, fix in (("git", "install git"), ("cargo", "install Rust: brew install rust  |  https://rustup.rs")):
            if not shutil.which(tool):
                raise RuntimeError(f"{tool} is missing, {fix}")
        print("-> building tinyasr (speech recognition, under a minute)", flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            # only the source: the repo also carries 1.5 GB of models for 75 languages
            for cmd in (["git", "init", "-q"], ["git", "sparse-checkout", "set", "src", "include"],
                        ["git", "fetch", "-q", "--depth", "1", "--filter=blob:none", REPO, COMMIT],
                        ["git", "-c", f"remote.origin.url={REPO}", "-c", "remote.origin.promisor=true",
                         "checkout", "-q", COMMIT],
                        ["cargo", "rustc", "--release", "--features", "c-api", "--crate-type", "cdylib"]):
                done = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True)
                if done.returncode:
                    raise RuntimeError(f"`{' '.join(cmd[:2])}` failed: {done.stderr.strip()[-300:]}")
            built = Path(tmp) / "target" / "release" / LIB
            if not built.is_file():
                raise RuntimeError("the build made no library")
            shutil.copyfile(built, asr_dir / LIB)
    for name, sha in MODELS.items():
        if (asr_dir / name).is_file():
            continue
        packed, part = asr_dir / f"{name}.gz", asr_dir / f"{name}.unpacked"
        try:
            semantic.download(f"{MODELS_URL}{name}.gz", packed, sha)
            with gzip.open(packed) as src, open(part, "wb") as out:
                shutil.copyfileobj(src, out)
            part.replace(asr_dir / name)
        except (OSError, SystemExit) as e:
            raise RuntimeError(f"couldn't download {name}: {e}") from None
        finally:
            packed.unlink(missing_ok=True)
            part.unlink(missing_ok=True)


class Engine:
    """The models loaded in this process (the worker). Declarations follow include/tinyasr.h and tinylid.h."""

    def __init__(self, asr_dir=ASR_DIR):
        p, s, z, f = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_float
        self.dir, self.models, self.last = Path(asr_dir), {}, "en"
        self.lib = ctypes.CDLL(str(self.dir / LIB))
        for name, result, args in (
                ("tinyasr_load_file", p, [s, s, s, z]), ("tinyasr_set_threads", None, [p, ctypes.c_uint32]),
                ("tinyasr_file_new", p, [p, s, ctypes.c_uint32, s, z]),
                ("tinyasr_file_set_context", None, [p, s, s, s, f]), ("tinyasr_file_push", None, [p, p, z]),
                ("tinyasr_file_finish", None, [p]), ("tinyasr_file_next", s, [p]), ("tinyasr_file_free", None, [p]),
                ("tinylid_load", p, [s, z]), ("tinylid_set_vad", ctypes.c_int32, [p, s, z]),
                ("tinylid_detect", ctypes.c_int32, [p, p, z, s, s, z, ctypes.POINTER(f)])):
            fn = getattr(self.lib, name)
            fn.restype, fn.argtypes = result, args
        lid, vad = (self.dir / "tinylid.bin").read_bytes(), (self.dir / "silero_vad.onnx").read_bytes()
        self.lid = self.lib.tinylid_load(lid, len(lid))
        if not self.lid or self.lib.tinylid_set_vad(self.lid, vad, len(vad)):
            raise RuntimeError("couldn't load the language detector")
        for lang, file in SPEECH.items():
            err = ctypes.create_string_buffer(512)
            model = self.lib.tinyasr_load_file(str(self.dir / file).encode(), str(self.dir / "silero_vad.onnx").encode(),
                                               err, len(err))
            if not model:
                raise RuntimeError(err.value.decode("utf-8", "replace"))
            self.lib.tinyasr_set_threads(model, 4)
            self.models[lang] = model

    def language(self, pcm, n):
        """'pl' or 'en'; None when nobody speaks."""
        out, sure = ctypes.create_string_buffer(32), ctypes.c_float()
        if self.lib.tinylid_detect(self.lid, pcm, n, b"pl,en", out, len(out), ctypes.byref(sure)) != 1:
            return None
        if sure.value >= SURE:
            self.last = out.value.decode()
        return self.last

    def text(self, wav, vocab=""):
        pcm = samples(wav)
        buf, n = (ctypes.c_float * len(pcm)).from_buffer(pcm) if pcm else None, len(pcm)
        lang = self.language(buf, n) if n else None
        if not lang:
            return ""
        err = ctypes.create_string_buffer(512)
        f = self.lib.tinyasr_file_new(self.models[lang], lang.encode(), 0, err, len(err))
        if not f:
            raise RuntimeError(err.value.decode("utf-8", "replace"))
        try:
            if vocab:
                self.lib.tinyasr_file_set_context(f, None, vocab[:500].encode("utf-8"), None, 0.0)
            self.lib.tinyasr_file_push(f, buf, n)
            self.lib.tinyasr_file_finish(f)
            words = []
            while piece := self.lib.tinyasr_file_next(f):
                words += json.loads(piece)
            return join(words)
        finally:
            self.lib.tinyasr_file_free(f)


def samples(wav):
    """A 16 kHz mono 16-bit WAV file as floats in [-1, 1]."""
    with wave.open(str(wav), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (16000, 1, 2):
            raise ValueError("expected 16 kHz mono 16-bit audio")
        pcm = array.array("h", w.readframes(w.getnframes()))
    if sys.byteorder == "big":
        pcm.byteswap()
    return array.array("f", (x / 32768 for x in pcm))


def join(words):
    """tinyasr's words as text: a space between them, except before a word marked "join"."""
    out = ""
    for w in words:
        out += ("" if not out or w.get("join") else " ") + w["text"]
    return " ".join(out.split())


def worker(asr_dir, stdin=sys.stdin, stdout=sys.stdout):
    """One JSON request per line {"wav", "vocab"}; answers {"text"} or {"error"}."""
    engine = None
    for line in stdin:
        try:
            req = json.loads(line)
            engine = engine or Engine(asr_dir)
            answer = {"text": engine.text(req["wav"], req.get("vocab", "")) if req.get("wav") else ""}
        except Exception as e:  # noqa: BLE001  any failure is an answer, never a dead worker
            answer = {"error": str(e) or type(e).__name__}
        stdout.write(json.dumps(answer) + "\n")
        stdout.flush()


class Listener:
    """Speech to text for the page: tinyasr when it is set up, else (or when it fails) whisper.cpp."""

    def __init__(self, whisper, asr_dir=ASR_DIR):
        self.whisper, self.asr_dir = whisper, Path(asr_dir)
        self.proc, self.turn = None, threading.Lock()

    def engine(self):
        """'tinyasr', 'whisper' or None."""
        if installed(self.asr_dir) and shutil.which("ffmpeg"):
            return "tinyasr"
        return "whisper" if self.whisper.available() else None

    def available(self):
        return self.engine() is not None

    def warm(self):
        """Load the models while the student is still talking."""
        if self.engine() == "tinyasr":
            threading.Thread(target=self._ask, args=({},), daemon=True).start()
        else:
            self.whisper.warm()

    def transcribe(self, data, ctype="", vocab=""):
        """Text of a recorded clip; raises ValueError on a bad one. `vocab`: course terms to listen for."""
        if self.engine() != "tinyasr":
            return self.whisper.transcribe(data, ctype, vocab)
        with tempfile.TemporaryDirectory() as tmp:
            answer = self._ask({"wav": str(voice.to_wav(data, ctype, tmp)), "vocab": vocab})
        if "text" in answer:
            return answer["text"]
        if self.whisper.available():
            return self.whisper.transcribe(data, ctype, vocab)
        raise ValueError("couldn't transcribe the recording")

    def _ask(self, request):
        with self.turn:  # one request at a time
            try:
                if not (self.proc and self.proc.poll() is None):
                    self.proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), str(self.asr_dir)],
                                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                 stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
                stuck = threading.Timer(WAIT, self.proc.kill)  # a hung worker ends, and its readline with it
                stuck.start()
                try:
                    self.proc.stdin.write(json.dumps(request) + "\n")
                    self.proc.stdin.flush()
                    return json.loads(self.proc.stdout.readline())
                finally:
                    stuck.cancel()
            except (OSError, ValueError):
                return {"error": "the speech worker stopped"}  # restarted on the next answer

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        self.whisper.close()


if __name__ == "__main__":
    worker(sys.argv[1])
