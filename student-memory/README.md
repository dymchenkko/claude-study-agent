# Student memory

What a tutor knows about one student, in one local SQLite file: topics and their review schedule, graded answers,
mistakes and what became of them, the habits behind them, dated notes and deadlines. Python standard library only:
no server, no account, no packages.

**Status:** being built. The app still uses the Markdown files in each subject folder.

```python
from memory import Memory

with Memory("study.db") as m:
    m.add_subject("Biology")
    m.add_topic("Biology", "Osmosis")
    m.answer("Biology", "Osmosis", "recall", "correct")   # saves the answer and sets the next review
    n = m.add_mistake("Biology", "Osmosis", "Which way does water move?", "to the dilute side", "swapped the sides")
    m.passed_check(n)                                      # refused: too soon after the mistake
```

## What it guarantees

- **Rules live in code.** Reviews follow 1 → 3 → 7 → 16 → 35 days. A topic moves at most one step a day, and several
  answers on one day count as the worst of them.
- **A mistake is fixed only by evidence:** 2 checks on different later days, the last at least 7 days after the last
  wrong answer. ([Why](../mistake-memory/README.md#7-fixed-a-decision-made-on-evidence))
- **Conclusions are worked out, never stored:** whether a mistake is fixed, a habit's state, which explanations worked.
- **Unknown names are refused,** with the closest known ones suggested.
- **A save happens completely or not at all,** and `undo()` takes the last one back.

## Moving existing files in, and out again

`.tools/memory_files.py` translates between the Markdown study files and a memory. It never changes the files it reads.

```
study import-memory --suggest matches.json            # mistakes whose topic name matches no topic: check this list
study import-memory trial.db --matches matches.json   # fill a new memory, read everything back, report differences
study export-memory trial.db some-folder              # the same data as Markdown again
```

## Boundaries

This folder knows nothing about the dashboard, the study files or any AI model, and callers never write SQL.

| File | What |
|---|---|
| `memory.py` | the `Memory` class, the rules and the tables |
| `test_memory.py` | `python3 student-memory/test_memory.py` |
