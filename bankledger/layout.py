"""A bank's layout: where its columns are and what each one holds. Found by rules from the headings and the
numbers on the page, shown to the person on the real page, and saved once they approve it.

Saved layouts are small YAML files (templates/<id>.yaml in the data folder). They hold positions and headings
only, never statement text or amounts, so they can be shared.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from .amounts import looks_like_amount
from .dates import looks_like_date
from .pdfread import Doc, Page, Word

ROLES = ["date", "value_date", "description", "reference", "debit", "credit", "amount", "drcr", "balance", "ignore"]
ROLE_WORDS = {
    "date": "Date", "value_date": "Value date (not used)", "description": "Description", "reference": "Reference",
    "debit": "Debit (money out)", "credit": "Credit (money in)", "amount": "Amount (one column, Dr/Cr or brackets)",
    "drcr": "Dr/Cr marker", "balance": "Balance", "ignore": "Not used",
}
MONEY = ("debit", "credit", "amount", "balance")
TEXTY = ("description", "reference", "value_date", "ignore")

# Order matters: the first rule that matches a heading wins.
_RULES = [
    ("value_date", r"value\s*(date|dt)"),
    ("drcr", r"^(dr|cr)\s*/\s*(cr|dr)$|^type$|^cr/dr$|^dr/cr$"),
    ("balance", r"balance|\bbal\b"),
    ("debit", r"withdraw|debit|^dr\.?$|paid\s*out|payments?\b|^debits?$"),
    ("credit", r"deposit|credit|^cr\.?$|paid\s*in|receipts?\b"),
    ("amount", r"amount|\bamt\b"),
    ("reference", r"chq|cheque|\bref|instrument|utr|\bno\.?$"),
    ("date", r"date|\bdt\b"),
    ("description", r"narration|description|particulars|details|remarks|transaction"),
]


_FILLER = re.compile(r"^\(?(inr|rs\.?|\u20b9|no\.?|amt\.?|amount|date|dt\.?|\(?inr\)?)\)?\.?$", re.I)


def role_of(label: str) -> str:
    t = re.sub(r"\s+", " ", label.lower()).strip()
    for role, rx in _RULES:
        if re.search(rx, t):
            return role
    return "ignore"


def norm(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", label.lower())


@dataclass
class Line:
    words: list[Word]

    @property
    def top(self) -> float:
        return min(w.top for w in self.words)

    @property
    def bottom(self) -> float:
        return max(w.bottom for w in self.words)

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


def lines_of(words: list[Word], tol: float = 2.5) -> list[Line]:
    """Words that sit on the same baseline, left to right, top to bottom."""
    out: list[Line] = []
    for w in sorted(words, key=lambda w: (round(w.cy, 1), w.x0)):
        if out and abs(out[-1].cy - w.cy) <= tol:
            out[-1].words.append(w)
        else:
            out.append(Line([w]))
    for ln in out:
        ln.words.sort(key=lambda w: w.x0)
    out.sort(key=lambda ln: ln.top)
    return out


@dataclass
class Cell:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Header:
    page: int
    cells: list[Cell]
    top: float
    bottom: float

    @property
    def labels(self) -> list[str]:
        return [c.text for c in self.cells]

    @property
    def fingerprint(self) -> str:
        return "|".join(norm(c.text) for c in self.cells)


def _cells(line: Line, gap: float = 6.0) -> list[Cell]:
    cells: list[Cell] = []
    for w in line.words:
        if cells and w.x0 - cells[-1].x1 <= gap:
            c = cells[-1]
            c.text, c.x1, c.bottom = c.text + " " + w.text, w.x1, max(c.bottom, w.bottom)
            c.top = min(c.top, w.top)
        else:
            cells.append(Cell(w.text, w.x0, w.x1, w.top, w.bottom))
    return cells


def _is_heading_words(line: Line) -> bool:
    return all(not any(ch.isdigit() for ch in w.text) for w in line.words)


def find_header(page: Page, lines: list[Line] | None = None) -> Header | None:
    """The line of column headings: it must name a date, a balance and an amount column."""
    lines = lines if lines is not None else lines_of(page.words)
    best, best_score = None, 0
    for k, ln in enumerate(lines):
        if not _is_heading_words(ln) or len(ln.words) < 3:
            continue
        cells = _cells(ln)
        roles = [role_of(c.text) for c in cells]
        if "date" not in roles or "balance" not in roles or not ({"debit", "credit", "amount"} & set(roles)):
            continue
        score = sum(r != "ignore" for r in roles)
        if score > best_score:
            best, best_score = (k, cells), score
    if not best:
        return None
    k, cells = best
    h = statistics.median([w.bottom - w.top for w in lines[k].words]) or 8
    top, bottom = lines[k].top, lines[k].bottom
    # headings written on two lines ("Withdrawal" over "Amt."): join the line just above or below
    for j in (k - 1, k + 1):
        if 0 <= j < len(lines):
            other = lines[j]
            gap = (lines[k].top - other.bottom) if j < k else (other.top - lines[k].bottom)
            if gap > 0.9 * h or not _is_heading_words(other):
                continue
            if any(looks_like_date(w.text) or looks_like_amount(w.text) for w in other.words):
                continue
            if not all((role_of(oc.text) != "ignore" or _FILLER.match(oc.text)) and len(oc.text.split()) <= 2
                       and len(oc.text) <= 16 for oc in _cells(other)):
                continue      # a description line under the headings, not more of the headings
            span0, span1 = cells[0].x0 - 10, cells[-1].x1 + 10
            if not all(span0 <= w.cx <= span1 for w in other.words):
                continue
            for oc in _cells(other):
                hit = [c for c in cells if c.x0 - 4 <= oc.cx <= c.x1 + 4] or \
                      [min(cells, key=lambda c: abs(c.cx - oc.cx))]
                c = hit[0]
                c.text = (oc.text + " " + c.text) if j < k else (c.text + " " + oc.text)
                c.x0, c.x1 = min(c.x0, oc.x0), max(c.x1, oc.x1)
            top, bottom = min(top, other.top), max(bottom, other.bottom)
    return Header(page.n, cells, top, bottom)


@dataclass
class Template:
    """A saved bank layout."""
    id: str
    name: str
    fingerprint: str
    labels: list[str]
    label_cx: list[float]
    columns: list[dict]                 # {"role", "x0", "x1", "label"}
    date_format: str | None = None
    date_fill: str = "previous"         # "previous": a row with no date has the date above it; "cells": merged cells
    approved: str = ""
    desc_above: bool = False            # True: a row's description starts above the line with its amounts
    wrap_seen: bool | None = None       # what the rules saw on the statement this layout was approved on
    notes: list[str] = field(default_factory=list)

    def role_cols(self) -> dict[str, dict]:
        return {c["role"]: c for c in self.columns if c["role"] != "ignore"}

    @property
    def x0(self) -> float:
        return min(c["x0"] for c in self.columns)

    @property
    def x1(self) -> float:
        return max(c["x1"] for c in self.columns)

    def problems(self) -> list[str]:
        """Plain reasons this layout cannot be used, or []."""
        roles = [c["role"] for c in self.columns if c["role"] != "ignore"]
        out = []
        dup = sorted({r for r in roles if roles.count(r) > 1})
        if dup:
            out.append("Two columns are set to the same thing: " + ", ".join(ROLE_WORDS[r] for r in dup) +
                       ". Each one can be used once.")
        if "date" not in roles:
            out.append("Please choose the Date column.")
        if "balance" not in roles:
            out.append("Please choose the Balance column. The check needs the running balance.")
        if "amount" in roles and ({"debit", "credit"} & set(roles)):
            out.append("Choose either one Amount column, or Debit and Credit columns, not both.")
        if "amount" not in roles and not ({"debit", "credit"} <= set(roles)):
            out.append("Please choose the Debit and Credit columns (or one Amount column).")
        if "description" not in roles:
            out.append("Please choose the Description column.")
        for a, b in zip(self.columns, self.columns[1:]):
            if b["x0"] < a["x0"] + 4:
                out.append("Two column lines are on top of each other. Drag them apart.")
                break
        return out

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "approved": self.approved, "fingerprint": self.fingerprint,
                "labels": self.labels, "label_cx": [round(x, 2) for x in self.label_cx],
                "date_format": self.date_format, "date_fill": self.date_fill, "desc_above": bool(self.desc_above),
                "wrap_seen": self.wrap_seen,
                "columns": [{"role": c["role"], "label": c.get("label", ""), "x0": round(float(c["x0"]), 2),
                             "x1": round(float(c["x1"]), 2)} for c in self.columns]}

    @classmethod
    def from_dict(cls, d: dict) -> "Template":
        cols = []
        for c in d.get("columns") or []:
            role = c.get("role", "ignore")
            if role not in ROLES:
                raise ValueError(f"Unknown column type '{role}'. Use one of: {', '.join(ROLES)}.")
            cols.append({"role": role, "label": c.get("label", ""), "x0": float(c["x0"]), "x1": float(c["x1"])})
        cols.sort(key=lambda c: c["x0"])
        return cls(str(d.get("id") or ""), str(d.get("name") or "Layout"), str(d.get("fingerprint") or ""),
                   list(d.get("labels") or []), [float(x) for x in d.get("label_cx") or []], cols,
                   d.get("date_format"), d.get("date_fill") or "previous", str(d.get("approved") or ""),
                   bool(d.get("desc_above", False)),
                   wrap_seen=d.get("wrap_seen") if isinstance(d.get("wrap_seen"), bool) else None)

    def save(self, folder: str | Path) -> Path:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        p = folder / f"{self.id}.yaml"
        head = ("# A bank statement layout approved in bank-statement-ledger. Column positions are in points from the\n"
                "# left edge of the page. It holds no statement text or amounts, so it can be shared.\n")
        p.write_text(head + yaml.safe_dump(self.to_dict(), sort_keys=False, allow_unicode=True), encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> "Template":
        return cls.from_dict(yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {})


def load_all(folder: str | Path) -> list[Template]:
    folder = Path(folder)
    out = []
    for p in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:
        try:
            out.append(Template.load(p))
        except (ValueError, KeyError, TypeError, yaml.YAMLError):
            continue
    return out


def _occupancy(lines: list[Line], width: float, step: float = 0.5) -> list[int]:
    n = int(width / step) + 2
    occ = [0] * n
    for ln in lines:
        for w in ln.words:
            for i in range(max(0, int(w.x0 / step)), min(n, int(w.x1 / step) + 1)):
                occ[i] += 1
    return occ


def _gutter(occ: list[int], a: float, b: float, step: float = 0.5, low: int = 0,
            vrules: list[float] | None = None) -> float:
    """The middle of the widest strip between a and b that (almost) no word crosses. A line that runs across
    several columns (a closing note, say) is allowed to cross it. A ruled table's own vertical line wins when one
    lies in that strip. If there is no such strip, the least used point."""
    i0, i1 = int(a / step), int(b / step)
    best, run_start, best_len = None, None, 0
    for i in range(i0, i1 + 1):
        if i < len(occ) and occ[i] <= low:
            if run_start is None:
                run_start = i
            if i - run_start + 1 > best_len:
                best_len, best = i - run_start + 1, (run_start, i)
        else:
            run_start = None
    if best is None:
        seg = occ[i0:i1 + 1] or [0]
        k = i0 + seg.index(min(seg))
        best = (k, k)
    lo, hi = best[0] * step, best[1] * step
    for x in sorted(vrules or [], key=lambda x: abs(x - (lo + hi) / 2)):
        if lo - 2 <= x <= hi + 2:
            return x
    return (lo + hi) / 2


def data_lines(doc: Doc, headers: dict[int, Header]) -> list[Line]:
    """Lines under the headings that place the columns: lines with an amount, and lines of text that sit inside
    the headings' width (wrapped descriptions; on some layouts the long part of a description is on these)."""
    import re as _re
    foot = _re.compile(r"page\s+\d+|computer[- ]generated|sample\s+(data|statement)|signature|statement|balance", _re.I)
    out = []
    for p in doc.pages:
        h = headers.get(p.n)
        if not h:
            continue
        x0, x1 = h.cells[0].x0 - 20, h.cells[-1].x1 + 20
        for ln in lines_of(p.words):
            if ln.top <= h.bottom + 1:
                continue
            if any(looks_like_amount(w.text) for w in ln.words):
                out.append(ln)
            elif not foot.search(ln.text) and all(x0 <= w.x0 and w.x1 <= x1 for w in ln.words):
                out.append(ln)
    return out


def headers_of(doc: Doc) -> dict[int, Header]:
    return {p.n: h for p in doc.pages if (h := find_header(p))}


def propose(doc: Doc, name: str = "") -> Template | None:
    """A first guess at the layout, from the headings and the gaps between the numbers. None if no headings."""
    hs = headers_of(doc)
    if not hs:
        return None
    first = hs[min(hs)]
    # the most common heading line wins (a summary page may look like headings)
    common = statistics.mode([h.fingerprint for h in hs.values()])
    hs = {n: h for n, h in hs.items() if h.fingerprint == common}
    first = hs[min(hs)]
    page = doc.pages[first.page - 1]
    rows = data_lines(doc, hs)
    occ = _occupancy(rows, page.width)
    low = max(0, int(0.05 * len(rows)))
    vr = sorted({round(v[0], 1) for p in doc.pages if p.n in hs for v in p.vrules if v[1] >= hs[p.n].top - 30})
    cells = first.cells
    bounds = [_gutter(occ, a.cx, b.cx, low=low, vrules=vr) for a, b in zip(cells, cells[1:])]
    xs = [w.x0 for ln in rows for w in ln.words] + [c.x0 for c in cells]
    xe = [w.x1 for ln in rows for w in ln.words] + [c.x1 for c in cells]
    left, right = min(xs) - 2, max(xe) + 2
    edges = [left] + bounds + [right]
    cols = [{"role": role_of(c.text), "label": c.text, "x0": round(edges[i], 2), "x1": round(edges[i + 1], 2)}
            for i, c in enumerate(cells)]
    # a second column of the same kind (two date-like headings, say) is set to "not used"
    seen = set()
    for c in cols:
        if c["role"] != "ignore" and c["role"] in seen:
            c["role"] = "ignore"
        seen.add(c["role"])
    tid = re.sub(r"[^a-z0-9]+", "-", (name or "layout").lower()).strip("-")[:40] or "layout"
    t = Template(tid, name or "Bank layout", first.fingerprint, first.labels, [c.cx for c in cells], cols)
    for c in cols:
        if c["role"] == "ignore":
            t.notes.append(f"I did not recognise the heading '{c['label']}'. It is set to 'not used'; "
                           "change it if it holds something the ledger needs.")
    from .parse import fit_dates, fit_wrap   # dates, merged cells and row shape are read from the page itself
    fit_dates(doc, t)
    fit_wrap(doc, t)
    return t


def today() -> str:
    return date.today().isoformat()
