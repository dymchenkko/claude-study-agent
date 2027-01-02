"""Voice for `study gui`: talk to the tutor and hear it answer. Everything here runs on this computer.

Speech to text: tinyasr (listen.py) when it is set up, else this file's whisper.cpp with the model /ingest already uses. A `whisper-server` is started on the first
press of the mic and kept warm, so each answer takes about half a second instead of reloading the model;
if it can't start, `whisper-cli` does the same job a little slower.
Text to speech: two neural voices, Gosia (Polish) and Kristin (English), Piper voice models run by sherpa-onnx.
`study setup` downloads both from GitHub (~70 MB, checksummed, no Python packages) for macOS, Linux and
Windows. A worker process keeps them loaded (~0.1-0.3 s a sentence) and talks to sherpa-onnx's C library
through ctypes, so a crash in the engine can't take the page down. Without them, macOS falls back to `say`.
The reply is cleaned first: citations, markdown, formulas and tables stay on the screen, not in your ears.
"""

import contextlib
import ctypes
import io
import json
import os
import platform
import re
import sys
import secrets
import shutil
import socket
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.request
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = HERE / "models" / "ggml-large-v3-turbo-q5_0.bin"
# Text to speech: sherpa-onnx (Apache-2.0) at a pinned version, so the C structs below match its library.
# v1.13.8 is the last release that reads Piper voices on its own (v2 dropped its built-in espeak-ng).
SHERPA_VERSION = "v1.13.8"
SHERPA_URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/{SHERPA_VERSION}/sherpa-onnx-{SHERPA_VERSION}-"
SHERPA_ASSETS = {  # (os, arch) -> (file suffix, sha256)
    ("Darwin", "arm64"): ("osx-arm64-shared.tar.bz2", "b10e5c7e2c30ea03de9c442655d14860d9edc475c6251d58a8f5f06e913a1d56"),
    ("Darwin", "x86_64"): ("osx-x64-shared.tar.bz2", "54aad64acee9d2d596535a6080d6f22602a720af5460e1d50461b1e1b06bee40"),
    ("Linux", "x86_64"): ("linux-x64-shared.tar.bz2", "c0bdb7907d3a74bba1d55d22bf4d9fa75586cf1530614ebe88a27b9118e015c4"),
    ("Windows", "AMD64"): ("win-x64-shared-MD-Release.tar.bz2",
                           "3e971a04b2e0ba4dfa53d381a006367ce8c9f5f09b4ae00043e9845c2baded22"),
}
VOICE_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/"
VOICES = {  # lang -> (pack, sha256). Both voices are free to share: Gosia CC0, Kristin public domain.
    "pl": ("vits-piper-pl_PL-gosia-medium-int8", "72acac4c4b031725c41a61b3af0314a3d30e1ec2cd83ee410ea5f9e6d2d9d4fb"),
    "en": ("vits-piper-en_US-kristin-medium-int8", "16289d7ee8e6b2311a0a0af6531a55f498f82499644a1bb6fddb991fe6fa950c"),
}
TTS_DIR = HERE / "tts"  # engine/ and voices/<pack>/, not in git
MAX_CLIP = 25 * 1024 ** 2  # a few minutes of compressed speech
MAX_SPEAK = 4000  # characters per request: the page sends one or two sentences at a time
# Whisper drops hesitation words unless its prompt shows some. The tutor reads "chyba", "maybe" or
# "I think" as signs of a guess (the How sure I was rule), so keep them in the transcript.
HINT = "Hmm, I think it's... maybe. Yyy, chyba... może, nie wiem."
AUDIO_EXT = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/mpeg": ".mp3",
             "audio/wav": ".wav", "audio/x-wav": ".wav"}


# ---------- speech to text ----------

def check_clip(data):
    if not data:
        raise ValueError("the recording is empty")
    if len(data) > MAX_CLIP:
        raise ValueError("the recording is too long")


def to_wav(data, ctype, folder):
    """The recorded clip (any format ffmpeg reads) as a 16 kHz mono WAV file in `folder`."""
    check_clip(data)
    src = Path(folder) / ("clip" + AUDIO_EXT.get(ctype.split(";")[0].strip(), ".webm"))
    wav = Path(folder) / "speech16k.wav"  # never the name of the clip itself, which may be a .wav
    src.write_bytes(data)
    done = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-ar", "16000", "-ac", "1",
                           "-c:a", "pcm_s16le", str(wav)], capture_output=True, timeout=60)
    if done.returncode or not wav.is_file():
        raise ValueError("couldn't read the recording")
    return wav


class Whisper:
    def __init__(self, model=MODEL):
        self.model = Path(model)
        self.proc, self.port = None, None
        self.lock = threading.Lock()

    def available(self):
        return self.model.is_file() and bool(shutil.which("ffmpeg")) and \
            bool(shutil.which("whisper-server") or shutil.which("whisper-cli"))

    def warm(self):
        """Start the server in the background (called when the mic is pressed, so the model loads while
        the student speaks)."""
        if self.available():
            threading.Thread(target=self._server, daemon=True).start()

    def _server(self, wait=40):
        """The port of a running whisper-server, starting one if needed; None if it can't run."""
        with self.lock:
            if self.proc and self.proc.poll() is None:
                return self.port if _listening(self.port, wait) else None
            exe = shutil.which("whisper-server")
            if not exe or not self.model.is_file():
                return None
            self.port = _free_port()
            self.proc = subprocess.Popen([exe, "-m", str(self.model), "--host", "127.0.0.1", "--port", str(self.port),
                                          "-l", "auto", "-nt"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if _listening(self.port, wait, self.proc):
                return self.port
            self.close()
            return None

    def transcribe(self, data, ctype="", vocab=""):
        """Text of a recorded clip (any format ffmpeg reads). `vocab`: course terms (the subject's topics), so
        whisper writes "NOR gate", not "Norgate". Raises ValueError on a bad clip."""
        check_clip(data)
        if not self.available():
            raise ValueError("voice input needs ffmpeg, whisper.cpp and the whisper model: run study setup")
        with tempfile.TemporaryDirectory() as tmp:
            wav = to_wav(data, ctype, tmp)
            port = self._server()
            if port:
                try:
                    return clean_transcript(self._ask_server(port, wav.read_bytes(), prompt(vocab)))
                except OSError:
                    pass  # the server died: fall back to the CLI below
            return clean_transcript(self._cli(wav, prompt(vocab)))

    def _ask_server(self, port, wav, hint):
        fields = {"response_format": "json", "language": "auto", "prompt": hint, "temperature": "0"}
        body, ctype = _multipart(fields, "file", "clip.wav", wav)
        req = urllib.request.Request(f"http://127.0.0.1:{port}/inference", data=body, headers={"Content-Type": ctype})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode("utf-8")).get("text", "")

    def _cli(self, wav, hint):
        exe = shutil.which("whisper-cli")
        if not exe:
            raise ValueError("whisper.cpp is not installed: brew install whisper-cpp")
        done = subprocess.run([exe, "-m", str(self.model), "-f", str(wav), "-l", "auto", "-nt", "--prompt", hint],
                              capture_output=True, text=True, timeout=180)
        if done.returncode:
            raise ValueError("whisper couldn't transcribe the recording")
        return done.stdout

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


def prompt(vocab):
    """Whisper's prompt: course terms first, then the hesitation words. Whisper reads ~220 tokens of it."""
    vocab = re.sub(r"\s+", " ", str(vocab)).strip()[:500]
    return f"{vocab}. {HINT}" if vocab else HINT


# Whisper's habits on silence or noise: these are never what the student said.
NOISE = re.compile(r"^\s*(\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|♪+|thank you\.?|thanks for watching!?|"
                   r"dziękuję\.?|napisy[^\n]*|subtitles[^\n]*)\s*$", re.I)


def clean_transcript(text):
    lines = [ln.strip() for ln in str(text).splitlines()]
    lines = [ln for ln in lines if ln and not NOISE.match(ln)]
    out = re.sub(r"\s+", " ", " ".join(lines)).strip()
    return "" if HINT.strip(" .") in out else out  # whisper echoing its prompt on silence


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _listening(port, wait, proc=None):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if proc and proc.poll() is not None:
            return False
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.2)
    return False


def _multipart(fields, name, filename, data):
    b = "----study" + secrets.token_hex(8)
    parts = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                 f'Content-Type: audio/wav\r\n\r\n'.encode() + data + b"\r\n")
    return b"".join(parts) + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


# ---------- what the tutor's reply sounds like ----------

PL_LETTERS = re.compile(r"[ąćęłńśźż]", re.I)
PL_WORDS = re.compile(r"\b(się|jest|nie|że|czy|jak|to|co|dlaczego|bo|albo|oraz|jeśli|tak|więc|który|która)\b", re.I)
EN_WORDS = re.compile(r"\b(the|is|are|and|of|what|which|this|that|you|your|why|it)\b", re.I)


def language(text):
    """'pl' or 'en': which voice reads it."""
    pl = len(PL_LETTERS.findall(text)) * 2 + len(PL_WORDS.findall(text))
    return "pl" if pl > len(EN_WORDS.findall(text)) else "en"


GRADES = {"en": {"✅": "Correct.", "⚠️": "Partly.", "⚠": "Partly.", "❌": "Not quite."},
          "pl": {"✅": "Dobrze.", "⚠️": "Częściowo.", "⚠": "Częściowo.", "❌": "Nie do końca."}}
# words that already say the grade, so the emoji before them stays silent
SAID_GRADE = {"correct", "right", "yes", "exactly", "partly", "partially", "almost", "close", "not", "no", "wrong",
              "nope", "dobrze", "tak", "świetnie", "brawo", "częściowo", "prawie", "nie", "źle", "błąd"}
ON_SCREEN = {"en": {"formula": "the formula on screen", "code": "see the screen", "table": "see the table on screen"},
             "pl": {"formula": "wzór na ekranie", "code": "zobacz na ekranie", "table": "zobacz tabelę na ekranie"}}
MEDIA = r"pdf|pptx?|docx?|xlsx?|md|txt|mp4|mov|mkv|webm|m4a|mp3|wav|png|jpe?g|drawio"
CITE = re.compile(r"\s*\((?=[^()]*(?:\.(?:" + MEDIA + r")\b|\[\d{1,2}:\d{2}(?::\d{2})?\]|\bslide\s+\d|\bslajd\s+\d|\bp\.\s?\d|\bs\.\s?\d|§))[^()]*\)",
                  re.I)


def speakable(text, lang=None):
    """The reply as it should be heard: no citations, markdown, emoji or formulas read out symbol by symbol."""
    lang = lang or language(text)
    words = ON_SCREEN[lang]
    t = re.sub(r"\[\[[^\]]*\]\]", " ", text)  # the knew-or-guessed marker
    t = re.sub(r"```.*?(```|$)", f" ({words['code']}) ", t, flags=re.S)
    t = re.sub(r"\$\$.*?\$\$|\\\[.*?\\\]", f" ({words['formula']}) ", t, flags=re.S)
    t = re.sub(r"\$([^$\n]{1,200})\$", lambda m: m.group(1) if re.fullmatch(r"[\w\s=+\-<>.,]{1,14}", m.group(1))
               else words["formula"], t)
    lines, table = [], False
    for ln in t.splitlines():
        if ln.strip().startswith("|"):  # a markdown table: say it once
            if not table:
                lines.append(f"({words['table']})")
            table = True
            continue
        table = False
        ln = re.sub(r"^\s{0,3}(#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)", "", ln)
        lines.append(ln)
    t = "\n".join(lines)
    t = CITE.sub("", t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"<[^>\n]+>", "", t)
    t = re.sub(r"(\*\*|__|\*|`|~~)", "", t)
    for mark, word in GRADES[lang].items():  # "❌ Not quite, …" must not become "Not quite. Not quite, …"
        t = re.sub(re.escape(mark) + r"\s*(\S*)", lambda m: f" {m.group(1)}" if m.group(1).lower().strip(",.!—-:")
                   in SAID_GRADE else f" {word} {m.group(1)}", t)
    t = re.sub(r"([.!?:;,])\s*(→|⇒|->)\s*", r"\1 ", t)
    t = re.sub(r"\s*(→|⇒|->)\s*", ", ", t)
    t = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️‍]", "", t)
    t = re.sub(r"\s*\n\s*\n\s*", ". ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"([.!?:])\s*\.", r"\1", t)  # ". ." left by removed lines
    t = t.strip(" ,;")
    return t if t.strip(" .") else ""


_MARK = re.compile(r"```|\$\$|\n[ \t]*\n|[()\[\]]|[.!?…:](?=\s)")


def _ready(text):
    """How much of a half-written reply can be said now: up to its last finished sentence that is not inside
    a bracket (a citation like "(Lecture3.pdf p. 12)"), a table row, a code block or a formula."""
    cut, depth, inside = 0, 0, None
    for m in _MARK.finditer(text):
        mark = m.group()
        if inside:
            if mark == inside:
                inside = None
        elif mark in ("```", "$$"):
            inside = mark
        elif mark in "([":
            depth += 1
        elif mark in ")]":
            depth = max(0, depth - 1)
        elif mark[0] == "\n":  # a new paragraph: a bracket still open by now was a typo, not a citation
            cut, depth = m.end(), 0
        elif not depth:
            line = text[text.rfind("\n", 0, m.start()) + 1:m.start()].strip()
            if not line.startswith("|") and not (mark == "." and line.isdigit()):  # "1." only numbers a list item
                cut = m.end()
    return cut


def with_speech(events):
    """The events of a tutor run, plus {"type": "say", "text"} as soon as more of the reply is ready to be spoken."""
    waiting = ""
    for ev in events:
        if ev["type"] == "done":
            if waiting.strip() and not ev.get("stopped"):
                yield {"type": "say", "text": waiting}
            waiting = ""
        yield ev
        if ev["type"] == "text":
            waiting += ev["text"]
            cut = _ready(waiting)
            if waiting[:cut].strip():
                yield {"type": "say", "text": waiting[:cut]}
                waiting = waiting[cut:]


# ---------- text to speech ----------

def tts_library(tts_dir=TTS_DIR):
    """sherpa-onnx's C library, or None when `study setup` hasn't installed it."""
    hits = sorted((Path(tts_dir) / "engine").glob("*/lib/*sherpa-onnx-c-api*")) + \
        sorted((Path(tts_dir) / "engine").glob("*/bin/*sherpa-onnx-c-api*.dll"))
    return hits[0] if hits else None


def voice_files(lang, tts_dir=TTS_DIR):
    """(model, tokens, espeak data dir) of the language's voice, or None."""
    folder = Path(tts_dir) / "voices" / VOICES[lang][0]
    models = sorted(folder.glob("*.onnx"))
    if not models or not (folder / "tokens.txt").is_file() or not (folder / "espeak-ng-data").is_dir():
        return None
    return models[0], folder / "tokens.txt", folder / "espeak-ng-data"


def tts_installed(tts_dir=TTS_DIR):
    return tts_library(tts_dir) is not None and all(voice_files(lang, tts_dir) for lang in VOICES)


def install_tts(tts_dir=TTS_DIR, quiet=False):
    """Download sherpa-onnx and the two voices (~70 MB from GitHub). Raises RuntimeError when it can't."""
    import semantic  # its checksummed download, standard library only
    key = (platform.system(), platform.machine())
    if key not in SHERPA_ASSETS:
        raise RuntimeError(f"no prebuilt voice engine for {key[0]} {key[1]}")
    tts_dir = Path(tts_dir)
    jobs = []
    if not tts_library(tts_dir):
        suffix, sha = SHERPA_ASSETS[key]
        jobs.append((f"voice engine sherpa-onnx {SHERPA_VERSION}", SHERPA_URL + suffix, sha, tts_dir / "engine"))
    for lang, (pack, sha) in VOICES.items():
        if not voice_files(lang, tts_dir):
            jobs.append((f"voice {pack.split('-')[3].title()} ({lang})", f"{VOICE_URL}{pack}.tar.bz2", sha, tts_dir / "voices"))
    for label, url, sha, dest in jobs:
        if not quiet:
            print(f"-> downloading {label}", flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "pack.tar.bz2"
            try:
                semantic.download(url, archive, sha)
            except SystemExit as e:  # a checksum mismatch
                raise RuntimeError(str(e)) from None
            except OSError as e:
                raise RuntimeError(f"couldn't download {url}: {e}") from None
            dest.mkdir(parents=True, exist_ok=True)
            with tarfile.open(archive) as t:
                if hasattr(tarfile, "data_filter"):
                    t.extractall(dest, filter="data")  # no paths outside dest
                else:
                    t.extractall(dest)
    lib = tts_library(tts_dir)
    if lib and lib.parent.name == "lib":  # its command-line programs (~30 MB) are never used
        shutil.rmtree(lib.parent.parent / "bin", ignore_errors=True)
    if not tts_installed(tts_dir):
        raise RuntimeError("the voice files are incomplete after the download")


# The C structs of sherpa-onnx v1.13.8 (include/sherpa-onnx/c-api/c-api.h), in their exact field order.
_s, _f, _i = ctypes.c_char_p, ctypes.c_float, ctypes.c_int32


class _Vits(ctypes.Structure):
    _fields_ = [("model", _s), ("lexicon", _s), ("tokens", _s), ("data_dir", _s), ("noise_scale", _f),
                ("noise_scale_w", _f), ("length_scale", _f), ("dict_dir", _s)]


class _Matcha(ctypes.Structure):
    _fields_ = [("acoustic_model", _s), ("vocoder", _s), ("lexicon", _s), ("tokens", _s), ("data_dir", _s),
                ("noise_scale", _f), ("length_scale", _f), ("dict_dir", _s)]


class _Kokoro(ctypes.Structure):
    _fields_ = [("model", _s), ("voices", _s), ("tokens", _s), ("data_dir", _s), ("length_scale", _f),
                ("dict_dir", _s), ("lexicon", _s), ("lang", _s)]


class _Kitten(ctypes.Structure):
    _fields_ = [("model", _s), ("voices", _s), ("tokens", _s), ("data_dir", _s), ("length_scale", _f)]


class _Zipvoice(ctypes.Structure):
    _fields_ = [("tokens", _s), ("encoder", _s), ("decoder", _s), ("vocoder", _s), ("data_dir", _s),
                ("lexicon", _s), ("feat_scale", _f), ("t_shift", _f), ("target_rms", _f), ("guidance_scale", _f)]


class _Pocket(ctypes.Structure):
    _fields_ = [("lm_flow", _s), ("lm_main", _s), ("encoder", _s), ("decoder", _s), ("text_conditioner", _s),
                ("vocab_json", _s), ("token_scores_json", _s), ("voice_embedding_cache_capacity", _i)]


class _Supertonic(ctypes.Structure):
    _fields_ = [("duration_predictor", _s), ("text_encoder", _s), ("vector_estimator", _s), ("vocoder", _s),
                ("tts_json", _s), ("unicode_indexer", _s), ("voice_style", _s)]


class _Model(ctypes.Structure):
    _fields_ = [("vits", _Vits), ("num_threads", _i), ("debug", _i), ("provider", _s), ("matcha", _Matcha),
                ("kokoro", _Kokoro), ("kitten", _Kitten), ("zipvoice", _Zipvoice), ("pocket", _Pocket),
                ("supertonic", _Supertonic)]


class _Config(ctypes.Structure):
    _fields_ = [("model", _Model), ("rule_fsts", _s), ("max_num_sentences", _i), ("rule_fars", _s),
                ("silence_scale", _f)]


class _Audio(ctypes.Structure):
    _fields_ = [("samples", ctypes.POINTER(_f)), ("n", _i), ("sample_rate", _i)]


class Engine:
    """The two voices loaded in this process (the worker). One sentence in, WAV bytes out."""

    def __init__(self, tts_dir=TTS_DIR, threads=min(4, os.cpu_count() or 2)):
        lib_path = tts_library(tts_dir)
        if not lib_path:
            raise RuntimeError("the voice engine is not installed: run study setup")
        if platform.system() == "Windows":
            os.add_dll_directory(str(lib_path.parent))
        for dep in sorted(lib_path.parent.glob("*onnxruntime*")):  # its one dependency, loaded first
            if dep.suffix in (".dylib", ".so", ".dll") or ".so." in dep.name:
                ctypes.CDLL(str(dep), mode=getattr(ctypes, "RTLD_GLOBAL", 0))
                break
        self.lib = ctypes.CDLL(str(lib_path))
        self.lib.SherpaOnnxCreateOfflineTts.restype = ctypes.c_void_p
        self.lib.SherpaOnnxCreateOfflineTts.argtypes = [ctypes.POINTER(_Config)]
        self.lib.SherpaOnnxOfflineTtsGenerate.restype = ctypes.POINTER(_Audio)
        self.lib.SherpaOnnxOfflineTtsGenerate.argtypes = [ctypes.c_void_p, _s, _i, _f]
        self.lib.SherpaOnnxDestroyOfflineTtsGeneratedAudio.argtypes = [ctypes.POINTER(_Audio)]
        self.tts_dir, self.threads, self.voices = tts_dir, threads, {}

    def _voice(self, lang):
        if lang not in self.voices:
            files = voice_files(lang, self.tts_dir)
            if not files:
                raise RuntimeError(f"the {lang} voice is not installed: run study setup")
            model, tokens, data = (str(p).encode() for p in files)
            # the settings `sherpa-onnx-offline-tts` uses by default: what the samples were chosen by
            cfg = _Config(model=_Model(vits=_Vits(model=model, tokens=tokens, data_dir=data, noise_scale=0.667,
                                                  noise_scale_w=0.8, length_scale=1.0),
                                       num_threads=self.threads, provider=b"cpu"),
                          max_num_sentences=1, silence_scale=0.2)
            tts = self.lib.SherpaOnnxCreateOfflineTts(ctypes.byref(cfg))
            if not tts:
                raise RuntimeError(f"couldn't load the {lang} voice")
            self.voices[lang] = tts
        return self.voices[lang]

    def wav(self, text, lang):
        audio = self.lib.SherpaOnnxOfflineTtsGenerate(self._voice(lang), text.encode("utf-8"), 0, 1.0)
        if not audio:
            raise RuntimeError("couldn't make the speech")
        try:
            a = audio.contents
            pcm = bytearray()
            for x in a.samples[:a.n]:
                pcm += int(max(-1.0, min(1.0, x)) * 32767).to_bytes(2, "little", signed=True)
            return pcm_to_wav(bytes(pcm), a.sample_rate)
        finally:
            self.lib.SherpaOnnxDestroyOfflineTtsGeneratedAudio(audio)


def pcm_to_wav(pcm, rate):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return out.getvalue()


def worker(stdin=sys.stdin, stdout=sys.stdout):
    """`python3 voice.py tts-worker`: one JSON request per line {"lang", "text", "out"}; answers "ok" or "error: …"."""
    engine = None
    for line in stdin:
        try:
            req = json.loads(line)
            engine = engine or Engine()
            Path(req["out"]).write_bytes(engine.wav(req["text"], req["lang"]))
            answer = "ok"
        except Exception as e:  # noqa: BLE001  any failure is an answer, never a dead worker
            answer = f"error: {e}"
        stdout.write(answer.replace("\n", " ") + "\n")
        stdout.flush()


# Fallback without the voice engine (macOS only): `say` with the best installed system voice.
PREFER = {"en": ["Ava", "Zoe", "Evan", "Samantha", "Allison", "Susan", "Daniel", "Karen", "Moira"],
          "pl": ["Zosia", "Krzysztof", "Ewa"]}
# Novelty voices that ship with macOS: never chosen for teaching.
NOVELTY = {"Albert", "Bad News", "Bahh", "Bells", "Boing", "Bubbles", "Cellos", "Good News", "Jester", "Organ",
           "Superstar", "Trinoids", "Whisper", "Wobble", "Zarvox", "Junior", "Ralph", "Fred", "Kathy"}
LOCALE = {"en": ("en_US", "en_GB", "en_AU", "en_IE", "en_"), "pl": ("pl_PL",)}


class Speaker:
    def __init__(self, tts_dir=TTS_DIR):
        self.tts_dir = Path(tts_dir)
        self._voices, self.proc = None, None
        self.lock = threading.Lock()
        self.turn = threading.Lock()  # one request at a time: the page asks for the next sentence early

    def engine(self):
        """'voices' (Gosia and Kristin), 'say' (macOS fallback) or None."""
        if tts_installed(self.tts_dir):
            return "voices"
        return "say" if shutil.which("say") else None

    def available(self):
        return self.engine() is not None

    def warm(self):
        """Start the worker and load both voices while the student is still talking."""
        def run():
            for lang in VOICES:
                with contextlib.suppress(ValueError, OSError, subprocess.TimeoutExpired):
                    self._render(".", lang)
        if self.available():
            threading.Thread(target=run, daemon=True).start()

    def speak(self, text, lang=None, context=""):
        """(WAV bytes, lang) of the cleaned text; b'' when nothing is left to say. One reply keeps one voice:
        the page passes the `lang` of its first sentence, decided with `context` (what the student said),
        because a short sentence like "NAND? OK." alone looks English."""
        if not self.available():
            raise ValueError("spoken replies need the voices: run study setup")
        lang = lang if lang in ("en", "pl") else language(f"{context[:1000]} {text}")
        said = speakable(text[:MAX_SPEAK], lang)
        if not said:
            return b"", lang
        return self._render(said, lang), lang

    def _render(self, said, lang):
        if self.engine() == "voices":
            worker_proc = self._worker()
            with tempfile.TemporaryDirectory() as tmp, self.turn:
                out = Path(tmp) / "speech.wav"
                try:
                    worker_proc.stdin.write(json.dumps({"lang": lang, "text": said, "out": str(out)}) + "\n")
                    worker_proc.stdin.flush()
                    answer = worker_proc.stdout.readline().strip()
                except (OSError, ValueError):
                    answer = "error: the voice worker stopped"
                if answer == "ok" and out.is_file():
                    return out.read_bytes()
                self.close()  # restarted on the next sentence
                if not shutil.which("say"):
                    raise ValueError(answer.removeprefix("error: ") or "couldn't make the speech")
        return self._say(said, self.voice(lang))

    def _worker(self):
        with self.lock:
            if not (self.proc and self.proc.poll() is None):
                self.proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "tts-worker"],
                                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
            return self.proc

    def voices(self):
        """[(name, locale)] installed for `say`."""
        if self._voices is None:
            try:
                out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10).stdout
            except (OSError, subprocess.TimeoutExpired):
                out = ""
            self._voices = parse_voices(out)
        return self._voices

    def voice(self, lang):
        return pick_voice(self.voices(), lang)

    def _say(self, said, voice):
        with tempfile.TemporaryDirectory() as tmp:
            src, wav = Path(tmp) / "text.txt", Path(tmp) / "speech.wav"
            src.write_text(said, encoding="utf-8")
            cmd = ["say", "-f", str(src), "-o", str(wav), "--file-format=WAVE", "--data-format=LEI16@22050"]
            if voice:
                cmd[1:1] = ["-v", voice]
            done = subprocess.run(cmd, capture_output=True, timeout=60)
            if done.returncode or not wav.is_file():
                raise ValueError("couldn't make the speech")
            return wav.read_bytes()

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


def parse_voices(out):
    voices = []
    for ln in out.splitlines():
        m = re.match(r"^(.+?)\s+([a-z]{2}_[A-Z]{2}|[a-z]{2}_\d{3})\s+#", ln)
        if m:
            voices.append((m.group(1).strip(), m.group(2)))
    return voices


def pick_voice(voices, lang):
    """The best installed voice for 'en' or 'pl'; None leaves the system default."""
    mine = [(n, loc) for n, loc in voices if loc.startswith(LOCALE[lang]) and n not in NOVELTY]
    if not mine:
        return None

    def rank(v):
        name, loc = v
        base = re.sub(r"\s*\(.*\)$", "", name)
        quality = 0 if "Premium" in name else 1 if "Enhanced" in name else 2
        known = PREFER[lang].index(base) if base in PREFER[lang] else len(PREFER[lang])
        region = next(i for i, p in enumerate(LOCALE[lang]) if loc.startswith(p))
        return (known == len(PREFER[lang]), quality, known, region)
    return min(mine, key=rank)[0]


if __name__ == "__main__" and sys.argv[1:] == ["tts-worker"]:
    worker()
