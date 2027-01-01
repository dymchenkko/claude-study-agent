<h1 align="center">Claude Study Agent</h1>

<p align="center">
  <b>An open-source AI study tutor that learns from your own lecture PDFs, slides and recordings.</b><br>
  It teaches topic by topic with citations, quizzes you with spaced repetition,<br>
  and builds mock exams in your real exam format — all from a folder on your computer, no API key.<br>
  <sub>A local-first, open-source AI tutor for exam revision that teaches from your own lectures, tests you and schedules your reviews.</sub>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-2f7d32"></a>
  <a href="https://claude.com/claude-code"><img alt="Built for Claude Code" src="https://img.shields.io/badge/built%20for-Claude%20Code-c2410c"></a>
  <img alt="macOS and Linux" src="https://img.shields.io/badge/macOS%20%7C%20Linux-supported-555">
  <img alt="No API key" src="https://img.shields.io/badge/API%20key-not%20needed-555">
  <img alt="Local first" src="https://img.shields.io/badge/your%20files-stay%20local-555">
  <a href="CONTRIBUTING.md"><img alt="PRs welcome" src="https://img.shields.io/badge/PRs-welcome-2f7d32"></a>
</p>

<p align="center">
  <a href="https://dymchenkko.github.io/claude-study-agent/">Website</a> ·
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-what-it-does">Features</a> ·
  <a href="#-commands">Commands</a> ·
  <a href="#%EF%B8%8F-how-it-works">How it works</a> ·
  <a href="#-how-is-it-different">Vs NotebookLM / Anki</a> ·
  <a href="#-faq">FAQ</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <img alt="Your slides, scanned PDFs and lecture recordings become searchable text; the tutor teaches from them with citations and micro-tasks until you are exam-ready" src="docs/assets/banner-light.svg" width="100%">
  </picture>
</p>

## ✨ What it does

| Area | Feature | What it does |
|---|---|---|
| **Sources** | Teaches from your materials | Every explanation cites your own files, like `(Lecture3.pdf p.12)` or `(Lecture5.mp4 [00:14:30])`. No answers from thin air. |
| **Memory** | Remembers what you forgot | Spaced repetition per topic (1 → 3 → 7 → 16 → 35 days) and a log of every mistake, linked to the habit behind it and re-tested with fresh examples until it's fixed. It also remembers which of its explanations worked for you, and corrects mistakes you were sure about first ([the hypercorrection effect](mistake-memory/README.md#8-confident-mistakes-corrected-first-the-hypercorrection-effect)). [How the mistake memory works](mistake-memory/README.md). |
| **Method** | Tutors, doesn't lecture | One idea at a time (≤ 150 words), then a 2–5 minute task. Hints before answers, honest grading. |
| **Trust** | Checks its own questions | Every quiz and mock-exam question is re-answered from its cited page before you see it; wrong, ambiguous or give-away questions are dropped. Grades the content, not length or confidence, and doesn't give in when you just insist. |
| **Exams** | Mock exams in your format | Quizzes and full mock exams that match your course's real exam, with a weak-spot report and revision plan. |
| **Recordings** | Transcribes lectures locally | Video and audio become timestamped text with whisper.cpp, on your machine. Paste a lecture link and it downloads it. |
| **Voice** | Talk to it, it talks back | Click the mic in `study gui` and just speak: it notices when you stop, writes it down and the tutor answers out loud, in Polish or English. All on your machine (tinyasr or whisper.cpp + local voices). |
| **Dashboard** | A study notebook in your browser | `study gui`: chat with the tutor, today's 10-minute plan with focus mode for close tests. |
| **Search** | Finds things by meaning and exact words | Optional offline hybrid search (embeddings + BM25): a question in Polish finds the English slide, and an exact term or formula name still comes first. Scanned PDFs are read with OCR. |
| **Daily brief** | Tells you where you stand | Opening Claude Code shows your reviews due, weakest topic and next deadline, in one short block. |
| **Deadlines** | Knows what's at stake | List your tests, homework and labs with dates and points. A test within 14 days puts that course in focus: today's plan, reviews and mock questions all go to it, and the dashboard shows the points at stake. |
| **Diagrams** | Draws and grades UML / ER | For courses that need diagrams: you draw in draw.io (app or browser), and the tutor reads the saved file and grades it, e.g. a wrong arrowhead or swapped multiplicities. |

## 🎓 Who is this for

University and college students who learn from **their own course materials** and want a tutor grounded in those files rather than the open web — especially anyone revising for exams, taking several courses at once, or working with lecture recordings and scanned notes. If you have slides, PDFs and recordings but no time to turn them into flashcards, this builds the study loop for you.

It also works for anyone who has to learn a pile of documents for a test: PhD qualifying exams, professional certifications, or the docs of a new job. Make each one a "subject" and give it an exam date.

## 📸 Example session

<p align="center">
  <img alt="Example /learn session: the tutor explains osmosis with a citation, gives a micro-task, grades a wrong answer, logs the mistake and offers a simpler step" src="docs/assets/session.svg" width="820">
  <br><sub>A <code>/learn</code> session on the included demo course: explanation with a citation, a micro-task, honest grading, and the mistake logged for review.</sub>
</p>

## 🖥️ Study dashboard

<p align="center">
  <img alt="study gui: subjects on the left, today's 10-minute plan and the tutor chat on an ivory dot-grid page (subject names blurred)" src="docs/assets/study-gui.jpg" width="820">
  <br><sub><code>study gui</code>: the same tutor in a local web page. Subject and topic names are blurred in this screenshot.</sub>
</p>

`~/Study/.tools/study gui` opens a local page (only on your machine, with a private link):

- **Tutor chat** for the subject you pick, with citations from your lectures. Drop in lecture files to add them, or screenshots to ask about them. **New chat** starts fresh; long chats restart on their own and carry the last messages over.
- **Today:** about 10 minutes of picks across all subjects, the same list as `/today` and `study plan`.
- **Focus:** a test or exam within 14 days (homework 7, lab 3) puts that subject in focus: it gets today's picks and the others wait.
- **Voice:** click the mic once and talk. After a short pause it sends what you said; the tutor answers out loud and then listens again. Click the mic while it talks to cut in, or press Esc to stop. Speech recognition ([tinyasr](https://github.com/dkaraush/tinyasr), or whisper.cpp when it isn't installed) and the voices (Gosia for Polish, Kristin for English) run on your machine; `study setup` installs them.
- **Light on your plan limits:** the tutor here runs on Sonnet and loads only the study folder's own settings. `STUDY_TUTOR_MODEL=opus` changes the model.
- **Optional:** with [Claude in Chrome](https://claude.com/chrome) the tutor can look at a course page in your browser. It never submits anything unless you ask.

## 🚀 Quick start

```bash
git clone https://github.com/dymchenkko/claude-study-agent.git ~/Study   # the skills expect this path
cd ~/Study && claude                                                     # then type /setup
```

**`/setup`** checks your machine, tells you what is missing, picks the right search mode for your hardware and creates your first subject. Then:

1. Drop files into `<Subject>/materials/` (slides, PDFs, videos, notes).
2. Type **`/ingest <Subject>`**. It converts everything and builds a topic map.
3. Type **`/today`** every day. That's it. Each time you open Claude Code in `~/Study`, a short brief shows what's due, your weakest topic and the next deadline.

> **Try it first with no files of your own:** `/learn Example-Subject osmosis` uses the included demo course.

**Updating:** `~/Study/.tools/study update` pulls the newest tools, skills and tutor rules. Your subject folders are gitignored, so an update never touches materials, progress or sessions; if you edited a tool file it stops and lists it (`--force` backs it up to `.tools/backup/` first). Copied the folder instead of cloning it? Run `study update --link` once.

## 🧭 Commands

| Command | What it does |
|---|---|
| `/today` | **Start here.** A 15-minute session: due reviews → next topic with micro-tasks → one exam-style question |
| `/learn <topic>` | Tutor one topic step by step from your own materials |
| `/review` | Spaced-repetition recall of everything that is due, across all subjects |
| `/quiz <subject> weak 10` | Multiple-choice and practice questions. Add `html` for a clickable, self-grading quiz |
| `/exam <subject>` | A full mock exam in your exam format, graded, with a weak-spot report |
| `/ingest <subject>` | Convert new files (or a lecture video URL) to searchable text and update the topic map |
| `/status` | Dashboard: progress per subject, reviews due, days to each exam |
| `/setup` | First run or new computer: check the machine, install what's missing, create a subject |

Or just talk to it: *"explain the Krebs cycle using lecture 4"*, *"I have 10 minutes"*, *"my exam is in 5 days"*.

## ⚙️ How it works

```mermaid
flowchart LR
    A["📊 Slides · 📄 PDFs · 🎥 Lectures"] -->|"/ingest<br>pdftotext · OCR · whisper.cpp"| B["converted/<br>text with page, slide<br>and timestamp markers"]
    B -->|"optional, offline"| C["🔎 semantic index<br>EmbeddingGemma 2"]
    B --> D{{"🧑‍🏫 Tutor<br>Claude Code skills"}}
    C --> D
    D -->|"/learn · /quiz · /exam"| E["📝 you answer"]
    E --> F["study.db<br>levels, reviews,<br>mistakes, habits"]
    F -->|"what's due, what's weak"| D
```

Everything the tutor knows about you stays on your computer, in one SQLite file. `study memory <Subject>` shows it, and `study export <folder>` writes it all out as Markdown. Your original files are never changed.

<details>
<summary><b>Folder layout</b></summary>

```text
~/Study/
  CLAUDE.md               ← the tutor's rules (edit freely)
  .claude/skills/         ← the commands above
  .tools/study            ← helper: convert, search, doctor, setup
  .tools/semantic.py      ← optional local semantic search
  .tools/ocr.swift        ← OCR for scanned PDFs (macOS, Apple Vision)
  .tools/gui.py, gui/     ← `study gui`, the dashboard
  .tools/planner.py       ← today's picks and focus mode
  study.db                ← what the tutor knows about you: levels, reviews, answers, mistakes, habits, deadlines
  student-memory/         ← the code and rules behind study.db (see its README)
  mistake-memory/         ← how mistakes, habits and fixes work (see its README)
  _template/              ← blank subject skeleton
  <Subject>/
    CLAUDE.md             ← course facts: exam date, format, lecturer emphasis
    syllabus.md           ← topic map with sources
    links.json            ← which topic builds on which (topic links, plan order)
    materials/            ← your originals (never modified)
    converted/            ← searchable text with page / slide / [timestamp] markers
    exams/                ← generated quizzes and mock exams
    sessions/             ← one short log per study session (and the dashboard's chat log)
    screens/              ← screenshots you sent the tutor from the dashboard
    diagrams/             ← draw.io files, only for subjects that need diagrams
```
</details>

## 💻 Requirements

**Minimum:** [Claude Code](https://claude.com/claude-code) with a Claude Pro or Max plan, macOS or Linux (Windows: WSL), Python 3 (the built-in one works; semantic search needs 3.10+, and `/setup` offers to install it). Run `./.tools/study doctor` to see exactly what your machine has and what is missing.

<details>
<summary><b>Tools per file type</b></summary>

Each tool is only needed for its file type:

```bash
brew install poppler ffmpeg yt-dlp whisper-cpp    # PDF, video/audio, lecture links, transcription
pip install markitdown                            # PPTX / DOCX / XLSX
```

- **Linux:** `apt install poppler-utils ffmpeg`, `pip install yt-dlp`, and build whisper.cpp.
- **Diagrams (UML, ER…), only if a subject needs them:** `brew install --cask drawio`, or the VS Code "Draw.io Integration" extension, or nothing (the browser). The tutor asks once, when a subject first needs a diagram. `study draw <Subject> <name>` opens `<Subject>/diagrams/<name>.drawio`: you draw and save, and the tutor reads the file back and grades it.
- **OCR for scanned PDFs:** on macOS nothing to install beyond `xcode-select --install`. On Linux: `apt install tesseract-ocr` plus a language pack (e.g. `tesseract-ocr-pol`), and set `STUDY_OCR_LANGS=pol+eng`.
- **tinyasr**, optional, for talking to the tutor (≈70 MB, Polish and English): writes down an answer in about 0.1 s on an Apple chip, where Whisper takes about 1.5 s. `study setup` builds it from source, so it needs git and Rust (`brew install rust`). Without it, Whisper is used.
- **Whisper model** for recordings and voice (≈575 MB) and the **tutor's voices** (≈60 MB): `study setup` downloads both, checksum-verified (the model from Hugging Face, the voices from GitHub). The voices are Piper voices run by [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache 2.0): Gosia (CC0) and Kristin (public domain), on macOS, Linux and Windows. Without them a Mac falls back to its built-in `say`.
</details>

<details>
<summary><b>Optional semantic search: which mode fits your machine</b></summary>

Plain search only finds the exact words you type. Semantic search compares *meaning*: "how do I simplify a logic function" finds the Karnaugh-map slides. It uses [EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2) (Google, Apache 2.0), text-only, run by [llama.cpp](https://github.com/ggml-org/llama.cpp) on your own machine. No Python packages and no GPU needed. Each search also ranks passages by your exact words (BM25) and merges the two lists, so a name, code or term like `{xor}` still comes first; those passages are marked `· exact words`. Without it everything still works; the tutor just uses exact-word search.

| | Minimum |
|---|---|
| Hardware | any Mac, or Linux (x64 / arm64) |
| RAM | 4 GB (uses ~0.6 GB while it runs, nothing between searches) |
| Free disk | ~1 GB (it takes ~330 MB: llama.cpp ~30 MB + model 310 MB) |
| Python | 3.10+ (standard library only; `/setup` installs it if yours is older) |
| Network | once, to download llama.cpp and the model |

| Your machine | Mode | Indexing new files | Each search |
|---|---|---|---|
| Mac with Apple Silicon (M1–M4) | `auto` | ~0.03 s per passage (Apple GPU) | ~1.5 s |
| Any other Mac or Linux, 4 GB+ RAM | `cpu` | ~0.1 s per passage (a lecture ≈ 10 s, once) | ~1.5 s |
| < 4 GB RAM, < 1 GB free disk, or "keep it light" | `off` | – | exact-word search only |

Measured on an M2 Pro with a real 24-file course (432 passages). Each search starts llama.cpp, embeds your one question (~0.02 s) and stops it again, so it holds no memory while you study. Downloads are pinned and checked by SHA-256.

**When does the local model run?**
- **`/setup`:** downloads llama.cpp and the model once (~330 MB) and indexes existing subjects.
- **`/ingest`:** embeds only new or changed files.
- **Search:** the tutor calls `study search` in `/learn`, `/quiz`, `/exam`, `/review` and when you ask about a topic. It embeds your one question and returns the best passages with citations.
- **Topic links:** `study links <Subject>` averages each topic's page embeddings, already in the index, and links every topic from its most similar earlier topics into `links.json`. No LLM: similar material is a hint, not proof, so delete links you disagree with. The daily plan (`study plan`, `/today`, the gui's Today card) uses them: a shaky topic whose prerequisite is weaker sends you to the prerequisite first ("Fix Gray code first: Karnaugh maps builds on it"), and the next new topic is one whose prerequisites are solid.
- **Never:** for exact terms or formulas (those use exact-word search), for transcription (whisper.cpp), or for the teaching itself (Claude).

**Upgrading from the PyTorch version:** run `study setup` once. Old indexes are rebuilt automatically on the first search, and `.tools/.venv` (~1 GB) plus the old model in `~/.cache/huggingface` (~1.5 GB) can be deleted.

`study setup --mode auto|cpu|off` saves the choice in `.tools/config.json`. To override once: `STUDY_DEVICE=cpu ./.tools/study search …`.
</details>

<details>
<summary><b>Setup by hand, without Claude</b></summary>

```bash
./.tools/study doctor                      # what this machine has, and the recommended mode
./.tools/study setup                       # install semantic search, the whisper model and the voices (or --mode auto|cpu|off)
./.tools/study new "Biology"
./.tools/study ingest "Biology"            # or: --url <video-link> for a recorded lecture
./.tools/study links "Biology"             # suggest topic links from the local model (--write saves them)
./.tools/study draw "Biology" cell-cycle     # open a diagram in draw.io (--show prints its contents)
./.tools/study gui                         # the dashboard: tutor chat, today's plan
                                           # tutor runs on Sonnet to save your limit; STUDY_TUTOR_MODEL=opus (or empty = your default) to change
./.tools/study update                      # newest tools and skills (never touches your subjects)
./.tools/study plan                        # today's picks, the same list as the dashboard and /today
./.tools/study brief                       # focus, due reviews, weakest topic, next deadline (shown when Claude Code starts)
./.tools/study memory "Biology"            # what the tutor knows about you (add a topic for its notes and mistakes)
./.tools/study undo                        # take back the last save
./.tools/study export ~/Desktop/my-study   # everything as readable Markdown
./.tools/study list                        # your subjects
./.tools/study answer "Biology" "Osmosis" --kind recall --verdict correct   # sets the next review
```

**Upgrading from Markdown progress files** (`progress.md`, `mistakes.md`, …): run `study switch` once to see a trial, then `study switch --apply`. It checks that every row arrived and keeps the old files in `.tools/backup/`.

Optional: `alias study=~/Study/.tools/study`.
</details>

## 🆚 How is it different?

| | General AI chatbot | NotebookLM | Anki | **Claude Study Agent** |
|---|:---:|:---:|:---:|:---:|
| Answers from *your* materials, with citations | partly | ✅ | ✗ | ✅ |
| Writes the questions for you | ✅ | ✅ | add-ons / shared decks | ✅ |
| Spaced repetition | ✗ | ✗ | ✅ per card (FSRS) | ✅ per topic |
| Remembers *why* you got it wrong | ✗ | ✗ | ✗ | ✅ |
| Spots the habit behind repeated mistakes | ✗ | ✗ | ✗ | ✅ |
| Checks generated questions against your source | ✗ | ✗ | – | ✅ |
| Decides what to study today | ✗ | ✗ | due cards | ✅ |
| Mock exams in your real exam format | ✗ | ✗ | ✗ | ✅ |
| Lecture recordings | partly | ✅ | ✗ | ✅ transcribed locally |
| Free, with a phone app | partly | ✅ | ✅ (iOS app is paid) | ✗ (needs Claude Code on a computer) |

## ❓ FAQ

<details>
<summary><b>What is Claude Study Agent?</b></summary>

An open-source AI tutor for university courses, built as a set of [Claude Code](https://claude.com/claude-code) skills. You put your lecture slides, PDFs and recordings in a folder; it converts them to searchable text, teaches you topic by topic with short tasks, schedules reviews with spaced repetition, logs your mistakes and builds mock exams in your course's exam format.
</details>

<details>
<summary><b>Can I talk to the tutor instead of typing?</b></summary>

Yes. In `study gui`, click the mic once and speak. It detects when you stop talking, transcribes your answer locally with tinyasr (or whisper.cpp) and sends it; the tutor's reply is read aloud sentence by sentence while it is still being written, then it listens again. Citations, formulas and tables stay on the screen instead of being read out. It speaks Polish (Gosia) and English (Kristin); a hesitant answer ("chyba", "I think") still counts as a guess. Speech never leaves your computer: only the text goes to the tutor.
</details>

<details>
<summary><b>How is it different from NotebookLM, ChatGPT or Anki?</b></summary>

NotebookLM is great for asking questions about your sources and generating quizzes, but each session starts fresh: it doesn't keep a review schedule, remember which ideas you keep getting wrong, or decide what you should study today. Anki is the best tool for memorising facts card by card, but you write or import the cards yourself, and it can't explain a lecture or test whether you understood it. Claude Study Agent runs the whole loop from your own files: it teaches one idea at a time, grades you, logs why you got something wrong, schedules topic reviews and builds mock exams in your real exam format. It works well alongside Anki: use it to understand, Anki to memorise. See the [comparison table](#-how-is-it-different) above.
</details>

<details>
<summary><b>How is it different from other Claude Code tutor skills?</b></summary>

Most Claude Code tutor skills turn a document into notes and quiz you on it. Claude Study Agent is built around a whole course and its exam. It handles several courses at once, each with its own exam date, deadlines and exam format, and plans each day around whichever test is closest. It transcribes lecture recordings locally and reads scanned PDFs with OCR, so it teaches from what was actually said in class. Every explanation cites the page, slide or timestamp. It logs *why* each answer was wrong and re-tests it until it's fixed. It builds mock exams in your course's real format, grades diagrams you draw in draw.io, and gives you a local dashboard with today's plan and the points at stake.
</details>

<details>
<summary><b>Is this a RAG (retrieval-augmented generation) app?</b></summary>

Yes, at its core. RAG means the AI first searches a set of documents, then answers from the passages it found instead of from memory alone. Here, `/ingest` turns your lectures into searchable text, the tutor finds the relevant passages, and Claude teaches from them, citing the page, slide or timestamp.

More precisely, it is *agentic* RAG: instead of one fixed search per question, the tutor decides when to search, looks up exact terms and formulas directly, and opens the original page when the text isn't enough. Embeddings are optional; without them it uses exact-word search.

It also goes beyond RAG: it remembers your levels, mistakes and habits, schedules reviews, and builds and grades quizzes and mock exams. In short, it is an AI tutor agent that uses RAG over your own course materials, with a long-term memory of what you know.
</details>

<details>
<summary><b>Do I need an API key? What does it cost?</b></summary>

No API key. It runs on your existing Claude Pro or Max subscription through Claude Code, and sessions count towards your normal plan limits. Every other part (conversion, OCR, transcription, semantic search) is free and open-source and runs on your machine.
</details>

<details>
<summary><b>Do my lecture files get uploaded anywhere?</b></summary>

Your files stay on your computer. Conversion, OCR, transcription and the search index all run locally. When the tutor teaches, the passages it reads are sent to Claude as part of the conversation, like any Claude Code session.
</details>

<details>
<summary><b>Which file types and languages does it support?</b></summary>

PDF (including scanned PDFs via OCR), PPTX, DOCX, XLSX, Markdown and text, plus video and audio (MP4, MOV, MKV, WEBM, M4A, MP3, WAV) and lecture links via yt-dlp. Materials can be in any language Claude reads; Whisper detects the spoken language, macOS OCR reads 30+ languages (including Japanese, Chinese, Korean and Polish), and semantic search works across languages.
</details>

<details>
<summary><b>Does it work on Windows?</b></summary>

Yes, through WSL (Windows Subsystem for Linux). Native Windows is not supported.
</details>

<details>
<summary><b>Can I use it for several courses at once?</b></summary>

Yes. Each course is its own folder with its own exam date, topic map, progress and mistakes. `/review` and `/status` cover all of them.
</details>

<details>
<summary><b>Can I trust the questions and the grading?</b></summary>

AI-written quiz questions are often wrong or give the answer away, and AI tutors tend to agree when you push back. Claude Study Agent guards against both. Before you see a quiz or mock exam, it answers each question again using only the cited page of your lecture, and drops questions where the answer doesn't match, more than one option fits, or the wording gives it away. Open exam questions get a marking rubric before you answer. When you dispute a grade, it re-checks the source and changes the grade only if the source supports you. Every question and explanation cites the page, slide or timestamp, so you can check it yourself.
</details>

<details>
<summary><b>How does the spaced repetition work?</b></summary>

Each topic has a level and a review interval on the ladder 1 → 3 → 7 → 16 → 35 days. A correct recall moves it one step up; a miss sends it back to 1 day. `/today` and `/review` start with whatever is due.

Mistakes have their own rules, because a corrected mistake often comes back a week later. Each mistake is linked to the habit behind it (e.g. "reads multiplicity from the wrong end, seen 3×"), so the tutor teaches the root cause rather than one answer. Re-checks use a fresh example with the same trap, never the old question. A mistake counts as fixed only after 2 correct answers on different later days, the last one at least a week after the mistake. From then on the tutor no longer reads it, so each session starts with only what you still need to work on. If it returns, it is recognised. The full design is in [mistake-memory/README.md](mistake-memory/README.md).
</details>

## 🗺️ Roadmap

Ideas we're considering, based on what students ask for in study tools:

- **Anki export:** send the topics you keep missing to Anki as cards.
- **One-line install:** install the skills without cloning into `~/Study`.
- **Obsidian:** use an existing Obsidian vault as a subject's materials.

**What do you want from it?** [Open an issue](https://github.com/dymchenkko/claude-study-agent/issues/new) with what you study and what's missing. It shapes what gets built next.

## 💡 Tips

- Use `/ingest` inside Claude rather than the plain `study ingest`: it also updates the topic map.
- Long lecture transcripts use more of your plan. The tutor searches first and reads only the relevant parts.
- New computer? Clone, copy your subject folders over, and run `/setup`. The search index is rebuilt automatically.
- Your own subjects are excluded by `.gitignore`, so your materials and progress stay private even if you push your copy.

## 🤝 Contributing

Ideas, issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). The commands are plain Markdown skills in `.claude/skills/`, so a new command is a good first contribution.

## 📄 License

MIT. See [LICENSE](LICENSE). The dashboard's animations use [GSAP](https://gsap.com) (`.tools/gui/gsap.min.js`), which is free under its own [standard license](https://gsap.com/standard-license).

<p align="center"><sub>If this helped you study, a ⭐ helps other students find it.</sub></p>
