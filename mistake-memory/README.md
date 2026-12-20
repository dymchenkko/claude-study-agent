# Mistake memory

**How Claude Study Agent remembers your mistakes, finds the habits behind them, learns which explanations work for you, and decides when a mistake is really fixed.** It runs on one local SQLite file and a small local embedding model, with no server and no API key.

Most AI tutors forget a mistake as soon as the chat ends. Flashcard apps remember a wrong card, not *why* you got it wrong. Most tutors also forget what they tried: they explain the same way every time, whether it worked last time or not. This folder is the part of [Claude Study Agent](../README.md) that keeps the reason, links mistakes that share it, remembers which of its own explanations worked, and keeps testing you until the habit is gone. It is memory that *learns*, not just memory that stores. The design borrows from agent-memory research (MemGPT, Generative Agents, memory consolidation), from spaced repetition (Anki, FSRS) and from learning research on errors that come back.

```mermaid
flowchart LR
    W["❌ a wrong answer"] --> M["a mistake<br>what, why, source"]
    M -->|"local model shortlists,<br>tutor decides"| P["the habit behind it<br>+ the dates that prove it"]
    P -->|"seen 2+ times"| T["🧑‍🏫 teach the root cause<br>with what worked before,<br>re-check with a fresh example"]
    T -->|"what it tried"| P
    T -->|"✅ on later days"| M
    M -->|"2 right answers on later days"| A["fixed<br>kept, no longer shown"]
    A -. "its dates still count" .-> P
```

## What you get

| Without it | With it |
|---|---|
| Three wrong diagrams are three separate corrections. | They're recognized as one habit: *"You put the multiplicity next to the wrong class. P1, seen 3× (22.10, 14.11, 28.11)."* |
| The tutor explains a returning mistake the same way it failed before. | It looks up what it tried on that habit: approaches marked ✓ are reused, ✗ never repeated. |
| The tutor re-asks the question you got wrong, and you remember *that* answer. | Re-checks use a new example with the same trap, so only understanding passes. |
| One right answer and the mistake counts as fixed, then it comes back a week later. | Fixed means 2 right answers on later days, the last a week or more after the mistake. |
| The mistake log grows forever, and every session pays to read it. | A session starts from a short summary: open habits and open mistakes. Fixed ones stay in the memory and cost nothing. |
| History is deleted or buried. | Nothing is deleted. Old mistakes still count as evidence for their habit, and quizzes use them for distractors. |

## Core concepts

### 1. Mistakes: the raw memory

Every ❌ is saved as one mistake with a number (`study memory PRI --habit P1` shows them):

```text
#12 · Multiplicities · open · wrong 2026-11-28 · right on 2026-12-03 · P1
   asked: Rybka–Koralowiec
   answered: 1 next to Rybka
   why wrong: The line counts fish in ONE coral: read the number at the other end
   source: W05.pdf p.18
```

*Why wrong* is the most valuable line. It is the misconception in words, not just "wrong". The same mistake again doesn't become a new one; it gets one more wrong day, and its checks start over.

### 2. Patterns: the habits behind the mistakes

A pattern, or habit, is one root cause in one sentence (`study memory PRI` shows the open ones):

```text
P1 · came back · seen 4×, last 2026-12-08 · Reads multiplicity from the wrong end: puts the number next to the class it describes · #12 #31
     tried: stated the rule ✗; read it aloud: "one Lekarz has * Pacjent" ✓
P3 · holding 1✓ · seen 3×, last 2026-12-08 · Replaces a stored attribute with a detail inside it (data urodzenia instead of dane osobowe) · #27
     tried: spot the difference against the text ✓
```

A pattern is a different kind of memory from a mistake. A mistake is an *event*; a pattern is a *belief about you*, backed by events. Agent-memory research calls this consolidation: many raw memories become one durable statement.

Two rules keep the belief honest:
- **The model writes only the sentence; a script counts the evidence.** State, times seen and the ✓/✗ marks are worked out from your answers every time they are shown, and never stored, so a pattern can't claim evidence it doesn't have. LLM-written summaries drifting from their sources is the main known failure of memory consolidation, and this design closes that gap.
- **The evidence outlives the mistake.** A fixed mistake is no longer shown, but its dates still count toward its pattern.

**Evidence goes both ways.** A belief that only ever gains evidence can't tell an old habit from a live one. Each pattern's **State** counts wrong answers *and* passed checks:

| State | Means |
|---|---|
| active | wrong, and not yet passed on a fresh example since |
| holding N✓ | passed N fresh checks since the last wrong answer |
| came back | passed before, then wrong again: the explanation didn't last |
| fixed | every mistake behind it is fixed |

### 3. What worked: the tutor learns from its own teaching

The patterns above describe *you*. The *tried* line records the tutor's own experience. Each time it teaches a habit, it notes the approach in a few words (`study habit tried PRI P1 "read it aloud"`). It is then marked by what happened next: **✓** if your next answer on that habit was right, **✗** if it was wrong.

The next time the habit shows up, the tutor reads that line first. It reuses what worked and never repeats what failed. Without this, a tutor restarts from scratch every session and explains a returning mistake the same way that already failed. With it, the tutor gets better at teaching *you* over time. The tutor writes only the approach, and the mark comes from your answers, so it can't claim a success that didn't happen.

### 4. Reading in layers: the short one first

The memory has three layers, each shorter and more settled than the one below. A session reads from the top and goes down only when it needs to:

| Layer | What | Read when |
|---|---|---|
| `study memory PRI` | topics and what's due, open habits with what worked, open one-off mistakes | at the start of every session |
| `study memory PRI "Multiplicities"`, `--habit P1` | newest notes and open mistakes of one topic, or the mistakes of one habit | when the tutor is about to teach or drill it |
| `study memory PRI --find "…"` | every mistake, also the fixed ones | to check whether a mistake is coming back, and for quiz distractors |

A mistake not yet linked to any habit appears in the summary as a one-off, so nothing is hidden.

### 5. Deciding: does this new mistake belong to an old habit?

This decision is split between a small local model and the tutor. Each does what it's good at:

| Step | Who | What |
|---|---|---|
| **Shortlist** | [EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2), run locally by llama.cpp (the same model as the course search) | Ranks the patterns by how close their text and mistakes are to the new reason. About 2 seconds, no tokens. Falls back to shared words when semantic search is off. |
| **Decide** | The tutor (Claude) | Reads the top 3 and picks one, adds a new pattern, or leaves the mistake without one (a one-off slip). |

Why not let the model decide alone? *Close in meaning is not the same cause.* "Numbers swapped between the ends" and "forgot `0..` for the optional end" are both about multiplicities and score as similar, but they are different habits. On a real UML course a typical pair of mistakes scores 0.81 and a true same-habit pair about 0.88, too bunched for any fixed cut-off. As a *ranker* the model is useful: in a test with 5 new mistakes on that course (10 patterns), the right pattern was in the top 3 every time and first 3 times. The two misses were near neighbours (minimum vs end of a multiplicity, two kinds of generalization constraint), which is exactly the call the tutor makes better. When the scores are close, the tutor reads all three more carefully.

This is the usual retrieve-then-judge split: a cheap search narrows the candidates, and a judge makes the decision. Here the judge is the tutor already in the conversation, so there is no second model to run.

### 6. Fresh-example checks: proving the habit, not the answer

If the tutor re-asks the question you got wrong, you may just remember its answer. Every check is therefore a **new question with the same trap**: other classes, other numbers, another scenario. Sometimes it is paired with a *near-miss* that looks alike but works differently, so you have to tell them apart. Learning research calls this a transfer check. The pattern, not the single question, is what you're proving you know.

### 7. Fixed: a decision made on evidence

A mistake counts as fixed only after **2 checks on different later days, the last ≥ 7 days after the last wrong answer**. A right answer on the day of the mistake doesn't count. Errors corrected right after feedback often come back a week later, usually as the *same* wrong answer ([Butler, Fazio & Marsh 2011](https://pubmed.ncbi.nlm.nih.gov/21989771/)). Spreading the checks over separate days is what makes a fix last: 68% later retention against 26% for the same 3 recalls done in one session ([Rawson & Dunlosky 2022](https://journals.sagepub.com/doi/full/10.1177/09637214221100484)).

### 8. Confident mistakes: corrected first (the hypercorrection effect)

A wrong answer you were **sure** about is a wrong belief: you have a way of thinking about it, it's just the wrong one. Research finds these are the errors most likely to be corrected after feedback, because the surprise draws attention to the correction ([Butterfield & Metcalfe 2001](https://doi.org/10.1037/0278-7393.27.6.1491); review: [Metcalfe 2017](https://doi.org/10.1146/annurev-psych-010416-044022)). A wrong answer you were **unsure** about is usually a gap: one missing piece. So the tutor treats them differently:

| Your answer | What it means | What the tutor does |
|---|---|---|
| Wrong, sounds sure | A wrong belief | Corrects it at once with a side-by-side contrast: what you thought, what's right, and why. |
| Wrong, sounds unsure | A gap | Teaches the missing piece, marks the mistake as a guess, and asks one more fresh question later. |
| Right, sounds unsure | Luck | Doesn't count it as a check. |
| Right, sounds sure | Known | Counts it normally. |

The tutor **never asks "how sure are you?"**: that would slow every answer down. An answer counts as sure unless it shows doubt, and doubt is caught three ways:

1. **Your words:** "I think", "maybe", "chyba", "nie wiem", two answers at once, or a trailing `?` (type `0..1?` to flag a guess).
2. **The dashboard:** a **Send as guess** button (or Alt+Enter) next to Send, and a quiet note when a short answer took long to type or was rewritten twice.
3. **One tap where it matters:** a lucky guess does harm only when it counts as proof that a habit is fixed. So when a right answer adds a check, the dashboard shows **Knew it · Guessed** under the reply. "Guessed" takes that check back.

### 9. Archive: forgetting without losing

Nothing is deleted and nothing has to be moved. A fixed mistake just isn't shown any more, so it costs nothing per session, but it still counts for its pattern, and `/quiz` and `/exam` can search it for real misconceptions to use as distractors.

If the same mistake returns after 14 quiet days (35 if it returned before), it counts as *came back*, and the tutor checks what it tried: it reuses an approach marked ✓, or, with none, explains it *another way* (a contrast task, a new example, a memory hook) instead of drilling the same explanation harder. Anki handles a "leech" card the same way.

## The loop, step by step

At the start of a session the tutor runs `study memory <Subject>`, a summary and not the whole history.

On each ❌ the tutor (rules in [`CLAUDE.md`](../CLAUDE.md)):

1. Saves it: `study mistake again <number>` for the same mistake, otherwise `study mistake add`, which answers with the closest habits.
2. Decides the habit: `study mistake link <number> --habit P1`, or `study habit add` for a new one.
3. If the habit was seen 2+ times, says so in one line, reads what it tried, and teaches the root cause with an approach marked ✓ (or a new one).
4. Notes what it tried: `study habit tried <Subject> P1 "<approach>"`.

On later days, reviews put open mistakes first (habits before one-offs) and ask a fresh example. A ✅ is saved with `study mistake check <number>`, which says when the mistake is fixed.

## Commands

```bash
study memory PRI                                    # what a session reads first: topics, habits, open mistakes
study memory PRI --habit P1                         # the mistakes behind one habit
study memory PRI --find multiplicity                # search all mistakes, also the fixed ones
study mistake add PRI "Multiplicities" --asked "Rybka–Koralowiec" --answered "1 next to Rybka" --why "read the wrong end"
study mistake again 12                              # the same mistake once more
study mistake check 12                              # right on a fresh example, on a later day
study mistake link 12 --habit P1                    # the habit behind it
study habit add PRI "Reads multiplicity from the wrong end"   # a new habit, prints its ID
study habit tried PRI P1 "read it aloud"            # note a teaching attempt; marked ✓/✗ by your next answer
study habit suggest PRI                             # first grouping: mistakes without a habit that look alike
study undo                                          # take back the last save
```

`study habit suggest` is for the first grouping of mistakes you already have. It links two mistakes only when each is among the other's 2 nearest and their score is in the subject's top 10%, then offers the groups for the tutor to accept, split or drop. On a real 42-mistake course it found the obvious habits (multiplicity ends, transition labels, association class vs normal class) and one mixed group that needed splitting by hand.

## Why it's built this way

| Choice | Instead of | Because |
|---|---|---|
| One local SQLite file | Markdown tables, a vector DB or a memory server | Rules and links can't be broken by a bad edit, nothing has to be installed, and `study export` writes it all out as Markdown to read. |
| A script counts the evidence | Model-written counts | Evidence can't be invented; summaries can't drift from their sources. |
| Model shortlists, tutor decides | Clustering by a fixed threshold | Embedding scores rank well but can't tell "same topic" from "same cause". |
| Record what the tutor tried, marked by your answers | Re-explaining from scratch | A returning habit gets the approach that worked, not the one that failed. |
| Brief first, rows on demand | Reading the whole log | Each session pays for a few lines, not every old mistake. |
| A fresh example for each check | Re-asking the old question | A remembered answer proves nothing. |
| Keep fixed mistakes | Deleting them | Lapse history predicts relapse, and old misconceptions make the best distractors. |
| Fixed after spaced checks | Fixed after one ✅ | Corrections fade within a week; spaced retrieval is what lasts. |
| Read confidence from the answer | Asking "how sure?" every time | Confident errors are corrected best at once (hypercorrection), and a question on every answer would slow studying down. |

The research behind the archive rules, with sources (spaced repetition, error-correction studies, agent memory, log compaction), is in [`research.md`](research.md).

## Files in this folder

| File | What it is |
|---|---|
| [`../student-memory/`](../student-memory/README.md) | Where mistakes, checks and habits are saved, and the rules for *fixed*, *came back* and ✓/✗ |
| `patterns.py` | The shortlist of habits for a new mistake, first-grouping suggestions, and reading the old `patterns.md` |
| `mistakes.py` | Reading the old `mistakes.md` and its archive, for `study switch` |
| `research.md` | The research the rules come from: options, tradeoffs, sources |
| `test_*.py` | Tests: `python3 mistake-memory/test_patterns.py` and `python3 mistake-memory/test_mistakes.py`; Python standard library only |

The code is standard-library Python, so the same memory could back a different tutor. To use the model, run `study setup` once; everything else works without it.
