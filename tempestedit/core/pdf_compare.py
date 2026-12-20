"""Find the differences between two versions of a PDF, word by word, and in pictures."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable

import numpy
from PIL import Image, ImageChops

from tempestedit.core import pdf as pdfs
from tempestedit.core import pdf_text
from tempestedit.core.errors import ProcessingError

MAX_PAGES = 1500
_SIDE = 900  # pixels of the pictures that are compared
_CELL = 12
_LISTED = 2000

Step = Callable[[float], None]
Part = list[float]  # [left, top, right, bottom]


@dataclass
class Word:
    text: str
    page: int
    line: int
    box: Part


@dataclass
class Result:
    pairs: list[tuple[int | None, int | None]] = field(default_factory=list)  # pages that belong together
    old: dict[int, list[Part]] = field(default_factory=dict)  # page -> marked places
    new: dict[int, list[Part]] = field(default_factory=dict)
    changes: list[dict[str, Any]] = field(default_factory=list)

    def view(self) -> dict[str, Any]:
        return {"pairs": self.pairs, "old": {str(page): boxes for page, boxes in self.old.items()},
                "new": {str(page): boxes for page, boxes in self.new.items()}, "changes": self.changes[:_LISTED],
                "count": len(self.changes)}


def _read(pages: pdfs.Pages, step: Step) -> list[Word]:
    result = []
    for index in range(len(pages)):
        step(index / len(pages))
        result += [Word(text, index, line, box) for text, *box, line in pdf_text.words(pages, index)]
    return result


def _lines(words: list[Word]) -> list[tuple[int, int]]:
    """Where every line starts and ends."""
    result, start = [], 0
    for index in range(1, len(words) + 1):
        if index == len(words) or (words[index].page, words[index].line) != (words[start].page, words[start].line):
            result.append((start, index))
            start = index
    return result


def _differences(old: list[Word], new: list[Word], step: Step) -> tuple[list[tuple[int, int, int, int]], list[tuple[int, int, int]]]:
    """Changed parts (from, to, from, to), and equal parts (from, from, how many).

    Lines are compared first, words only where lines differ. That keeps long documents quick.
    """
    lines = [_lines(words) for words in (old, new)]
    keys = [[" ".join(word.text for word in words[a:b]) for a, b in part] for words, part in zip((old, new), lines)]
    changed, equal = [], []

    def start(side: int, line: int) -> int:
        return lines[side][line][0] if line < len(lines[side]) else len((old, new)[side])

    blocks = SequenceMatcher(None, *keys, autojunk=max(map(len, keys)) > 20000).get_opcodes()
    for done, (kind, a0, a1, b0, b1) in enumerate(blocks):
        step(done / len(blocks))
        a0, a1, b0, b1 = start(0, a0), start(0, a1), start(1, b0), start(1, b1)
        if kind == "equal":
            equal.append((a0, b0, a1 - a0))
        elif a0 == a1 or b0 == b1:
            changed.append((a0, a1, b0, b1))
        else:
            texts = [word.text for word in old[a0:a1]], [word.text for word in new[b0:b1]]
            for inner, c0, c1, d0, d1 in SequenceMatcher(None, *texts, autojunk=len(texts[0]) > 4000).get_opcodes():
                if inner == "equal":
                    equal.append((a0 + c0, b0 + d0, c1 - c0))
                else:
                    changed.append((a0 + c0, a0 + c1, b0 + d0, b0 + d1))
    return changed, equal


def _boxes(words: list[Word]) -> dict[int, list[Part]]:
    """One box for every line."""
    found: dict[tuple[int, int], Part] = {}
    for word in words:
        box = found.setdefault((word.page, word.line), list(word.box))
        box[:] = [min(box[0], word.box[0]), min(box[1], word.box[1]), max(box[2], word.box[2]), max(box[3], word.box[3])]
    result: dict[int, list[Part]] = {}
    for (page, _), box in found.items():
        result.setdefault(page, []).append(box)
    return result


def _text(words: list[Word]) -> str:
    return " ".join(word.text for word in words)


def _around(words: list[Word]) -> Part:
    return [min(word.box[0] for word in words), min(word.box[1] for word in words),
            max(word.box[2] for word in words), max(word.box[3] for word in words)]


def _matched(changes: list[tuple[list[Word], list[Word]]], partner: dict[int | None, int | None]) -> list[tuple[list[Word], list[Word]]]:
    """Bring together what is at the same place but at different positions in the files: programs like to add new text at the end."""
    result = [change for change in changes if change[0] and change[1]]
    gone = [change[0] for change in changes if change[0] and not change[1]]
    came: dict[int, list[list[Word]]] = {}
    for old, new in changes:
        if new and not old:
            came.setdefault(new[0].page, []).append(new)
    for old in gone:
        box = _around(old)
        found = None
        for new in came.get(partner.get(old[0].page, -1), []):
            other = _around(new)
            width, height = (min(box[side + 2], other[side + 2]) - max(box[side], other[side]) for side in (0, 1))
            if width > 0 and height > 0.5 * max(box[3] - box[1], other[3] - other[1]):
                found = new
                break
        if found:
            came[found[0].page].remove(found)
        if not found or _text(found) != _text(old):
            result.append((old, found or []))
    return result + [([], new) for entries in came.values() for new in entries]


def _pairs(old: list[Word], new: list[Word], equal: list[tuple[int, int, int]], counts: tuple[int, int]) -> list[tuple[int | None, int | None]]:
    """The pages of both files next to each other, both in their order."""
    votes: Counter[tuple[int, int]] = Counter()
    for a, b, size in equal:
        votes.update((old[a + offset].page, new[b + offset].page) for offset in range(size))
    partner: dict[int, int] = {}
    last = -1
    for page in range(counts[1]):
        options = [(number, first) for (first, second), number in votes.items() if second == page and first > last]
        if options:
            last = partner[page] = max(options)[1]
    result: list[tuple[int | None, int | None]] = []
    waiting = 0  # the next old page without a place
    for page in range(counts[1]):
        if page in partner:
            result += [(first, None) for first in range(waiting, partner[page])]
            result.append((partner[page], page))
            waiting = partner[page] + 1
            continue
        # Without common text, pages are expected at the same place.
        following = next((partner[later] for later in range(page + 1, counts[1]) if later in partner), counts[0])
        gap = sum(later not in partner for later in range(page, next((later for later in range(page, counts[1]) if later in partner), counts[1])))
        if waiting < following and following - waiting >= gap:
            result.append((waiting, page))
            waiting += 1
        else:
            result.append((None, page))
    return result + [(first, None) for first in range(waiting, counts[0])]


def _looks(old: Image.Image, new: Image.Image) -> list[Part]:
    """Areas where two pictures differ."""
    if old.size != new.size:
        new = new.resize(old.size, Image.Resampling.BILINEAR)
    far = numpy.asarray(ImageChops.difference(old, new).convert("L")) > 40
    rows, columns = (side // _CELL + 1 for side in far.shape)
    cells = numpy.pad(far, ((0, rows * _CELL - far.shape[0]), (0, columns * _CELL - far.shape[1])))
    cells = cells.reshape(rows, _CELL, columns, _CELL).sum(axis=(1, 3)) > 4
    boxes: list[Part] = []
    waiting = {(int(row), int(column)) for row, column in zip(*cells.nonzero())}
    while waiting:
        group = [waiting.pop()]
        for row, column in group:  # grows while it is walked through
            for near in ((row + a, column + b) for a in (-1, 0, 1) for b in (-1, 0, 1)):
                if near in waiting:
                    waiting.remove(near)
                    group.append(near)
        top, bottom = min(row for row, _ in group), max(row for row, _ in group) + 1
        left, right = min(column for _, column in group), max(column for _, column in group) + 1
        boxes.append([min(1.0, value * _CELL / side) for value, side in (
            (left, old.width), (top, old.height), (right, old.width), (bottom, old.height))])
    return boxes


def compare(first: Path, second: Path, step: Step = lambda _: None) -> Result:
    for path in (first, second):
        pdfs.open_pdf(path).close()  # respects what the author allows
    with pdfs.Pages(first) as left, pdfs.Pages(second) as right:
        counts = len(left), len(right)
        if max(counts) > MAX_PAGES:
            raise ProcessingError(f"At most {MAX_PAGES} pages can be compared")
        old = _read(left, lambda part: step(0.2 * part))
        new = _read(right, lambda part: step(0.2 + 0.2 * part))
        changed, equal = _differences(old, new, lambda part: step(0.4 + 0.2 * part))
        result = Result(_pairs(old, new, equal, counts))
        alone = [{pair[side] for pair in result.pairs if pair[1 - side] is None} for side in (0, 1)]
        for words, others in _matched([([word for word in old[a0:a1] if word.page not in alone[0]],
                                        [word for word in new[b0:b1] if word.page not in alone[1]])
                                       for a0, a1, b0, b1 in changed], dict(result.pairs)):
            for target, part in ((result.old, words), (result.new, others)):
                for page, found in _boxes(part).items():
                    target.setdefault(page, []).extend(found)
            result.changes.append({"old": _text(words)[:300], "new": _text(others)[:300],
                                   "page_old": words[0].page if words else None, "page_new": others[0].page if others else None})
        for done, (a, b) in enumerate(result.pairs):
            step(0.6 + 0.4 * done / len(result.pairs))
            if a is None or b is None:
                result.changes.append({"old": "" if a is None else "Page removed", "new": "" if b is None else "Page added",
                                       "page_old": a, "page_new": b, "whole": True})
            elif a not in result.old and b not in result.new:
                # With other text everything below would have moved, so only pages with the same text are compared as pictures.
                found = _looks(left.picture(a, side=_SIDE), right.picture(b, side=_SIDE))
                if found:
                    result.old[a], result.new[b] = found, [list(box) for box in found]
                    result.changes.append({"old": "", "new": "", "page_old": a, "page_new": b, "looks": len(found)})
    order = {(side, pair[side]): place for place, pair in enumerate(result.pairs) for side in (0, 1)}
    result.changes.sort(key=lambda change: order[(1, change["page_new"]) if change["page_new"] is not None else (0, change["page_old"])])
    return result
