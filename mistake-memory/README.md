# Mistake memory

**How Claude Study Agent remembers your mistakes, finds the habits behind them, learns which explanations work for you, and decides when a mistake is really fixed.** It runs on plain Markdown files and a small local embedding model, with no database and no API key.

Most AI tutors forget a mistake as soon as the chat ends. Flashcard apps remember a wrong card, not *why* you got it wrong. Most tutors also forget what they tried: they explain the same way every time, whether it worked last time or not. This folder is the part of [Claude Study Agent](../README.md) that keeps the reason, links mistakes that share it, remembers which of its own explanations worked, and keeps testing you until the habit is gone. It is memory that *learns*, not just memory that stores. The design borrows from agent-memory research (MemGPT, Generative Agents, memory consolidation), from spaced repetition (Anki, FSRS) and from learning research on errors that come back.

```mermaid
flowchart LR
    W["❌ a wrong answer"] --> M["mistakes.md<br>one row: what, why, source"]
    M -->|"study patterns --match<br>local model shortlists,<br>tutor decides"| P["patterns.md<br>the habit behind it<br>+ the dates that prove it"]
    P -->|"seen 2+ times"| T["🧑‍🏫 teach the root cause<br>with what worked before,<br>re-check with a fresh example"]
    T -->|"what it tried"| P
    T -->|"✅ on later days"| M
    M -->|"study tidy: fixed + quiet 2 weeks"| A["mistakes-archive.md<br>kept, never read whole"]
    A -. "its dates still count" .-> P
```

## What you get

| Without it | With it |
|---|---|
| Three wrong diagrams are three separate corrections. | They're recognized as one habit: *"You put the multiplicity next to the wrong class. P1, seen 3× (22.10, 14.11, 28.11)."* |
| The tutor explains a returning mistake the same way it failed before. | It looks up what it tried on that habit: approaches marked ✓ are reused, ✗ never repeated. |
| The tutor re-asks the question you got wrong, and you remember *that* answer. | Re-checks use a new example with the same trap, so only understanding passes. |
| One right answer and the mistake counts as fixed, then it comes back a week later. | Fixed means 2 right answers on later days, the last a week or more after the mistake. |
| The mistake log grows forever, and every session pays to read it. | Fixed mistakes move to an archive, and a session starts from a short brief instead of the log. On one real course: 15.5 KB of mistakes became a 2 KB brief. |
| History is deleted or buried. | Nothing is deleted. Old mistakes still count as evidence for their habit, and quizzes use them for distractors. |

## Core concepts

### 1. Mistakes: the raw memory

Every ❌ becomes a row in `<Subject>/mistakes.md`:

```markdown
| Date | Topic | Pattern | Question (short) | My answer | Why it was wrong | Source | Checks | Came back | Fixed? |
|---|---|---|---|---|---|---|---|---|---|
| 2026-11-28 | Multiplicities | P1 | Rybka–Koralowiec | 1 next to Rybka | The line counts fish in ONE coral: read the number at the other end | W05.pdf p.18 | 2026-12-03 |  |  |
```

*Why it was wrong* is the most valuable cell. It is the misconception in words, not just "wrong". The same mistake again doesn't get a new row; its Date grows (`2026-11-28, wrong again 2026-12-02`).

### 2. Patterns: the habits behind the mistakes

`<Subject>/patterns.md` lists root causes, one sentence each:

```markdown
| ID | Pattern | State | Seen | Mistakes | What worked |
|---|---|---|---|---|---|
| P1 | Reads multiplicity from the wrong end: puts the number next to the class it describes | came back | 4 | 2026-10-22, 2026-11-14, 2026-11-28, 2026-12-08 | stated the rule (2026-11-14) ✗; read it aloud: "one Lekarz has * Pacjent" (2026-12-08) ✓ |
| P3 | Replaces a stored attribute with a detail inside it (data urodzenia instead of dane osobowe) | holding 1✓ | 3 | 2026-10-25, 2026-11-14, 2026-12-08 | spot the difference against the text (2026-12-08) ✓ |
```

A pattern is a different kind of memory from a mistake. A mistake is an *event*; a pattern is a *belief about you*, backed by events. Agent-memory research calls this consolidation: many raw memories become one durable statement.

Two rules keep the belief honest:
- **The model writes only the sentence; a script counts the evidence.** `study patterns` recomputes State, Seen, Mistakes and the ✓/✗ marks from both mistake files on every run, so a pattern can't claim evidence it doesn't have. LLM-written summaries drifting from their sources is the main known failure of memory consolidation, and this design closes that gap.
- **The evidence survives archiving.** When a mistake moves to the archive, its dates still count toward its pattern. Forgetting the row never means forgetting the habit.

**Evidence goes both ways.** A belief that only ever gains evidence can't tell an old habit from a live one. Each pattern's **State** counts wrong answers *and* passed checks:

| State | Means |
|---|---|
| active | wrong, and not yet passed on a fresh example since |
| holding N✓ | passed N fresh checks since the last wrong answer |
| came back | passed before, then wrong again: the explanation didn't last |
| fixed | every mistake behind it is fixed or archived |

### 3. What worked: the tutor learns from its own teaching

The patterns above describe *you*. This column records the tutor's own experience. Each time it teaches a habit, it notes the approach in a few words (`study patterns PRI --tried P1 "read it aloud"`). The script then marks it by what happened next: **✓** if your next answer on that habit was right, **✗** if it was wrong.

The next time the habit shows up, the tutor reads that line first. It reuses what worked and never repeats what failed. Without this, a tutor restarts from scratch every session and explains a returning mistake the same way that already failed. With it, the tutor gets better at teaching *you* over time. The tutor writes only the approach, and the mark comes from your answers, so it can't claim a success that didn't happen.

### 4. Reading in layers: the short one first

The memory has three layers, each shorter and more settled than the one below. A session reads from the top and goes down only when it needs to:

| Layer | What | Read when |
|---|---|---|
| `study patterns --brief` | open habits with their state and what worked, plus open one-off mistakes | at the start of every session |
| `study patterns --rows P1` | the mistake rows of one habit | when the tutor is about to drill that habit |
| `mistakes.md`, the archive | every row | only to write to it |

On a real course the brief is about 2 KB, against 6 KB for the open mistakes and 15.5 KB for the full log before archiving. A mistake not yet linked to any habit appears in the brief as a one-off, so a summary that is behind never hides it.

### 5. Deciding: does this new mistake belong to an old habit?

This decision is split between a small local model and the tutor. Each does what it's good at:

| Step | Who | What |
|---|---|---|
| **Shortlist** | [EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2), run locally by llama.cpp (the same model as the course search) | Ranks the patterns by how close their text and mistakes are to the new reason. About 2 seconds, no tokens. Falls back to shared words when semantic search is off. |
| **Decide** | The tutor (Claude) | Reads the top 3 and picks one, adds a new pattern, or leaves the row without one (a one-off slip). |

Why not let the model decide alone? *Close in meaning is not the same cause.* "Numbers swapped between the ends" and "forgot `0..` for the optional end" are both about multiplicities and score as similar, but they are different habits. On a real UML course a typical pair of mistakes scores 0.81 and a true same-habit pair about 0.88, too bunched for any fixed cut-off. As a *ranker* the model is useful: in a test with 5 new mistakes on that course (10 patterns), the right pattern was in the top 3 every time and first 3 times. The two misses were near neighbours (minimum vs end of a multiplicity, two kinds of generalization constraint), which is exactly the call the tutor makes better. When the scores are close, the tool says so, and the tutor reads all three more carefully.

This is the usual retrieve-then-judge split: a cheap search narrows the candidates, and a judge makes the decision. Here the judge is the tutor already in the conversation, so there is no second model to run.

### 6. Fresh-example checks: proving the habit, not the answer

If the tutor re-asks the question you got wrong, you may just remember its answer. Every check is therefore a **new question with the same trap**: other classes, other numbers, another scenario. Sometimes it is paired with a *near-miss* that looks alike but works differently, so you have to tell them apart. Learning research calls this a transfer check. The pattern, not the single question, is what you're proving you know.

### 7. Fixed: a decision made on evidence

A mistake counts as fixed only when `study tidy` sees **2 checks on different later days, the last ≥ 7 days after the last wrong answer**. A right answer on the day of the mistake doesn't count. Errors corrected right after feedback often come back a week later, usually as the *same* wrong answer ([Butler, Fazio & Marsh 2011](https://pubmed.ncbi.nlm.nih.gov/21989771/)). Spreading the checks over separate days is what makes a fix last: 68% later retention against 26% for the same 3 recalls done in one session ([Rawson & Dunlosky 2022](https://journals.sagepub.com/doi/full/10.1177/09637214221100484)).

### 8. Confident mistakes: corrected first (the hypercorrection effect)

A wrong answer you were **sure** about is a wrong belief: you have a way of thinking about it, it's just the wrong one. Research finds these are the errors most likely to be corrected after feedback, because the surprise draws attention to the correction ([Butterfield & Metcalfe 2001](https://doi.org/10.1037/0278-7393.27.6.1491); review: [Metcalfe 2017](https://doi.org/10.1146/annurev-psych-010416-044022)). A wrong answer you were **unsure** about is usually a gap: one missing piece. So the tutor treats them differently:

| Your answer | What it means | What the tutor does |
|---|---|---|
| Wrong, sounds sure | A wrong belief | Corrects it at once with a side-by-side contrast: what you thought, what's right, and why. |
| Wrong, sounds unsure | A gap | Teaches the missing piece, marks the mistake `· guessed`, and asks one more fresh question later. |
| Right, sounds unsure | Luck | Doesn't count it as a check. |
| Right, sounds sure | Known | Counts it normally. |

The tutor **never asks "how sure are you?"**: that would slow every answer down. An answer counts as sure unless it shows doubt, and doubt is caught three ways:

1. **Your words:** "I think", "maybe", "chyba", "nie wiem", two answers at once, or a trailing `?` (type `0..1?` to flag a guess).
2. **The dashboard:** a **Send as guess** button (or Alt+Enter) next to Send, and a quiet note when a short answer took long to type or was rewritten twice.
3. **One tap where it matters:** a lucky guess does harm only when it counts as proof that a habit is fixed. So when a right answer adds a check, the dashboard shows **Knew it · Guessed** under the reply. "Guessed" removes that check.

### 9. Archive: forgetting without losing

A fixed mistake that stays quiet for 14 days (35 if it ever came back) moves to `mistakes-archive.md`. The archive is plain storage. The tutor never reads it in full, so it costs nothing per session, but its rows still count for patterns, and `/quiz` and `/exam` can search it for real misconceptions to use as distractors. It works like a database log with a small hot view on top: the log keeps everything, and only what's still live is read every time.

If an archived habit comes back, the new mistake lands in the same pattern. Its state turns to *came back*, and the tutor checks What worked: it reuses an approach marked ✓, or, with none, explains it *another way* (a contrast task, a new example, a memory hook) instead of drilling the same explanation harder. Anki handles a "leech" card the same way.

## The loop, step by step

At the start of a session the tutor runs `study patterns <Subject> --brief`, not the whole log.

On each ❌ the tutor (rules in [`CLAUDE.md`](../CLAUDE.md)):

1. Updates the row if the same mistake is already in `mistakes.md`, otherwise adds one.
2. Runs `study patterns <Subject> --match "<topic>: <why it was wrong>"`, decides the pattern, and writes its ID in the row (or `--new "<root cause>"` for a new habit).
3. Runs `study patterns <Subject>` to recompute states and marks.
4. If the pattern was seen 2+ times, says so in one line, reads What worked, and teaches the root cause with an approach marked ✓ (or a new one).
5. Notes what it tried: `study patterns <Subject> --tried P1 "<approach>"`.

On later days, reviews put open mistakes first (habits before one-offs) and ask a fresh example. A ✅ appends that day to Checks. At the end of `/today`, `study tidy all --apply --quiet` marks fixed rows and moves the quiet ones to the archive.

## Commands

```bash
study patterns PRI --brief                          # what a session reads first: open habits, one-offs
study patterns PRI                                  # recompute states and marks, list patterns
study patterns PRI --rows P1                        # the mistakes behind one habit
study patterns PRI --tried P1 "read it aloud"       # note a teaching attempt; marked ✓/✗ by your next answer
study patterns PRI --match "Multiplicities: wrote 1 next to Zamówienie"   # shortlist patterns for a new mistake
study patterns PRI --new "Reads multiplicity from the wrong end"   # add one, prints its ID
study patterns PRI --suggest                        # first grouping: mistakes without a pattern that look alike
study tidy all                                      # what would be marked fixed / archived (add --apply)
study mistakes PRI multiplicity                     # search the archive (quizzes, or by hand)
```

`--suggest` is for the first grouping of an existing log. It links two mistakes only when each is among the other's 2 nearest and their score is in the subject's top 10%, then offers the groups for the tutor to accept, split or drop. On a real 42-mistake course it found the obvious habits (multiplicity ends, transition labels, association class vs normal class) and one mixed group that needed splitting by hand.

## Why it's built this way

| Choice | Instead of | Because |
|---|---|---|
| Markdown files | A vector DB or a memory server | You can read and edit what the tutor believes about you, and git can diff it. |
| A script counts the evidence | Model-written counts | Evidence can't be invented; summaries can't drift from their sources. |
| Model shortlists, tutor decides | Clustering by a fixed threshold | Embedding scores rank well but can't tell "same topic" from "same cause". |
| Record what the tutor tried, marked by your answers | Re-explaining from scratch | A returning habit gets the approach that worked, not the one that failed. |
| Brief first, rows on demand | Reading the whole log | Each session pays for a few lines, not every old mistake. |
| A fresh example for each check | Re-asking the old question | A remembered answer proves nothing. |
| Archive, never delete | Deleting fixed rows | Lapse history predicts relapse, and old misconceptions make the best distractors. |
| Fixed after spaced checks | Fixed after one ✅ | Corrections fade within a week; spaced retrieval is what lasts. |
| Read confidence from the answer | Asking "how sure?" every time | Confident errors are corrected best at once (hypercorrection), and a question on every answer would slow studying down. |

The research behind the archive rules, with sources (spaced repetition, error-correction studies, agent memory, log compaction), is in [`research.md`](research.md).

## Files in this folder

| File | What it is |
|---|---|
| `mistakes.py` | `study tidy` and `study mistakes`: the fixed/archive rules, migration of older logs, archive search |
| `patterns.py` | `study patterns`: the patterns file, evidence counting, the shortlist, first-grouping suggestions |
| `research.md` | The research the rules come from: options, tradeoffs, sources |
| `test_*.py` | Tests: `python3 mistake-memory/test_patterns.py` and `python3 mistake-memory/test_mistakes.py`; Python standard library only |

The code is standard-library Python and works on any folder of subject files, so the same memory could back a different tutor. To use the model, run `study setup` once; everything else works without it.
