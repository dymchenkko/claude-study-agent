"""Study tables: the Markdown tables in a subject's files (progress.md, mistakes.md and its archive,
patterns.md, deadlines.md, syllabus.md). The one place that reads and writes them. Standard library only.

A `|` inside a cell is written `\\|`, as in any Markdown table. Hand edits forget that, so a row can have
more cells than its table has columns:
  - the extra ones belong to a last free-text column (Notes, What worked) when every other cell still
    fits its column: they are put back together
  - otherwise the row is unclear. It is never guessed at: callers skip it, writers keep its line exactly
    as it is, and `unclear` names it so somebody can fix it.
"""

import re

_PIPE = re.compile(r"(?<!\\)\|")
_FREE_TEXT = ("notes", "what worked")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4}")
_BLANK = re.compile(r"[-–—?\s]*")
_NUMBER = re.compile(r"~?\d+(?:[.,]\d+)?\s*\w{0,4}")
_DATES = ("date", "last studied", "next review")
_NUMBERS = ("level", "interval", "points", "got", "need", "seen")


def _pieces(line):
    """The raw text between the column separators of one table line."""
    out = _PIPE.split(line.strip())
    if out and not out[0].strip():
        out = out[1:]
    if len(out) > 1 and not out[-1].strip():
        out = out[:-1]
    return out


def _clean(piece):
    return piece.replace("\\|", "|").strip()


def cells(line):
    """The cells of one table line, with `\\|` read as `|`."""
    return [_clean(p) for p in _pieces(line)]


def line(values):
    """One table line. A `|` in a value is escaped and a line break becomes a space."""
    return "| " + " | ".join(" ".join(str(v).splitlines()).replace("|", "\\|") for v in values) + " |"


def _fits(column, value):
    if _BLANK.fullmatch(value):
        return True
    if column.startswith(_DATES):
        return bool(_DATE.match(value))
    if column.startswith(_NUMBERS):
        return bool(_NUMBER.fullmatch(value))
    return True


class Row:
    """values: one per column (None when unclear) · raw: the line as written · number: its line in the file."""

    def __init__(self, raw, number, head):
        self.raw, self.number = raw, number
        pieces, n = _pieces(raw), len(head)
        values = [_clean(p) for p in pieces] + [""] * (n - len(pieces))
        if len(values) > n:
            low = [h.lower() for h in head]
            joined = values[:n - 1] + [_clean("|".join(pieces[n - 1:]))]
            ok = low[-1].startswith(_FREE_TEXT) and all(_fits(h, v) for h, v in zip(low[:-1], joined))
            values = joined if ok else None
        self.values = values

    @property
    def unclear(self):
        return self.values is None


class Table:
    """before / after: the text around the table, untouched · head: column names · rows: the readable
    ones · unclear: the rows that can't be read for sure."""

    def __init__(self, lines, start):
        self.head, end = cells(lines[start]), start + 2
        every = []
        while end < len(lines) and lines[end].strip().startswith("|"):
            every.append(Row(lines[end].rstrip("\r\n"), end + 1, self.head))
            end += 1
        self.start, self.end = start, end
        self.rows = [r for r in every if not r.unclear]
        self.unclear = [r for r in every if r.unclear]
        self.before, self.after = "".join(lines[:start]), "".join(lines[end:])

    def records(self, lower=False):
        """The readable rows as dicts keyed by column name."""
        head = [h.lower() for h in self.head] if lower else self.head
        return [dict(zip(head, r.values)) for r in self.rows]


def find_all(md, wanted):
    """Every table whose lower-cased column names satisfy `wanted`, in order."""
    lines, out, i = md.splitlines(keepends=True), [], 0
    while i < len(lines) - 1:
        if lines[i].strip().startswith("|") and wanted([c.lower() for c in cells(lines[i])]):
            out.append(Table(lines, i))
            i = out[-1].end
        else:
            i += 1
    return out


def find(md, wanted):
    """The first such table, or None."""
    return next(iter(find_all(md, wanted)), None)


def has(*prefixes):
    """A `wanted` for find: every prefix starts some column name."""
    return lambda head: all(any(h.startswith(p) for h in head) for p in prefixes)


def render(columns, records, old=None):
    """The table as text. Unclear rows of `old`, the table being replaced, are kept word for word at the
    end. That only works while the columns stay the same, so ValueError when they would change."""
    check(old, columns)
    out = [line(columns), "|" + "|".join("---" for _ in columns) + "|"]
    out += [line(r.get(c, "") for c in columns) for r in records]
    out += [r.raw for r in old.unclear] if old else []
    return "\n".join(out) + "\n"


def check(old, columns, name="the table"):
    """ValueError when `old` has unclear rows that a rewrite with these columns would misplace."""
    if old and old.unclear and [h.lower() for h in old.head] != [c.lower() for c in columns]:
        raise ValueError(f"{name}, line {old.unclear[0].number}: this row has more cells than the table has columns. "
                         "Write a | inside a cell as \\| and try again; nothing was changed")
