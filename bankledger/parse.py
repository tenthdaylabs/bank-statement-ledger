"""Rows out of a statement, with an approved layout. No guessing here: the same file and layout always give the
same rows.

Rules:
- A row starts on a line that has a money-in or money-out amount.
- A line with text only in the description or reference column, close under the line before it, belongs to the row
  above. At the top of a page it belongs to the last row of the page before (descriptions that cross a page break).
- Balance brought forward, carried forward, opening and closing lines are not rows. They are kept for the check.
- A row with no date of its own takes the date above it, or the date of its merged date cell when the date column
  is ruled into cells.
- Anything else under the headings that holds an amount and was not used is listed, so nothing disappears quietly.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import asdict, dataclass, field

from .amounts import Amount, parse_amount, parse_mark
from .dates import guess_format, parse_date
from .layout import Header, Line, Template, find_header, lines_of, norm
from .pdfread import Doc, Page, Word

SPECIAL = [
    ("open", re.compile(r"opening\s+balance|balance\s+b\s*/\s*f\b|brought\s+forward|\bb\s*/\s*f\b|balance\s+forward|"
                        r"bal(ance)?\s+b/?fwd", re.I)),
    ("carry", re.compile(r"carried\s+forward|balance\s+c\s*/\s*f\b|\bc\s*/\s*f\b|bal(ance)?\s+c/?fwd", re.I)),
    ("close", re.compile(r"closing\s+balance", re.I)),
    ("total", re.compile(r"^\s*(page\s+|grand\s+|transaction\s+)?totals?\b", re.I)),
]
FOOTER = re.compile(r"page\s+\d+\s*(of|/)\s*\d+|computer[- ]generated|sample\s+(data|statement)|signature|"
                    r"end\s+of\s+statement|^\s*\*+|continued|contd", re.I)
LABELS = [
    ("opening", re.compile(r"opening\s+balance", re.I)),
    ("closing", re.compile(r"closing\s+balance", re.I)),
    ("debits", re.compile(r"total\s+(debits?|withdrawals?)(\s+amount)?", re.I)),
    ("credits", re.compile(r"total\s+(credits?|deposits?)(\s+amount)?", re.I)),
]
CROSS_NOTE = "Check this description, it crosses a page break."
EMPTY_NOTE = "Check this row, its description came out empty."
# Words a bank narration usually starts with. Used only to decide which way descriptions wrap.
START = re.compile(r"^(UPI|NEFT|IMPS|RTGS|ATM|POS|CHQ|CHEQUE|ACH|NACH|ECS|BIL|BILL|CASH|SALARY|SAL|INT|INTEREST|GST|"
                   r"ELECTRICITY|SMS|TRF|TRANSFER|BY|TO|MB|IB|NETBANKING|DEBIT|REFUND|CHARGES?|EMI|LOAN)\b", re.I)
ACCOUNT = re.compile(r"(?:account|a/c)\s*(?:no|number|#)\.?\s*:?\s*([xX*\d][xX*\d \-]{3,})")


@dataclass
class Row:
    n: int                      # 1-based, in statement order
    date: str | None            # ISO date
    date_text: str
    description: str
    reference: str
    debit: int                  # paise, 0 if none
    credit: int
    balance: int | None         # signed paise as printed, None if no balance on the row
    page: int
    spans: list[list[float]] = field(default_factory=list)   # [page, top, bottom] per page the row is on
    note: str = ""              # something about the words of this row the person should look at


@dataclass
class Found:
    """A balance or total printed somewhere on the statement."""
    kind: str
    value: int
    page: int
    top: float
    where: str                  # "summary" or "table"
    text: str


@dataclass
class Parsed:
    rows: list[Row]
    found: list[Found]
    unread: list[dict]                       # {"page", "text", "top"}
    notes: list[str]
    pages: int
    pages_with_rows: list[int]
    scanned_pages: list[int]
    account_last4: str
    table_x0: float
    table_x1: float

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


def _assign(words: list[Word], cols: list[dict]) -> dict[str, list[Word]]:
    out: dict[str, list[Word]] = {}
    for w in words:
        col = next((c for c in cols if c["x0"] <= w.cx < c["x1"]), None)
        if col is None:
            near = min(cols, key=lambda c: min(abs(w.cx - c["x0"]), abs(w.cx - c["x1"])))
            if min(abs(w.cx - near["x0"]), abs(w.cx - near["x1"])) <= 6:
                col = near
        out.setdefault(col["role"] if col else "outside", []).append(w)
    return out


def _txt(ws: list[Word] | None) -> str:
    return " ".join(w.text for w in ws or [])


def _special(text: str) -> str | None:
    for kind, rx in SPECIAL:
        if rx.search(text):
            return kind
    return None


def _page_header(page: Page, lines: list[Line], t: Template) -> Header | None:
    h = find_header(page, lines)
    if h is None:
        return None
    want = [norm(x) for x in t.labels]
    got = [norm(c.text) for c in h.cells]
    if h.fingerprint == t.fingerprint or sum(1 for g in got if g in want) >= max(2, int(0.7 * len(want))):
        return h
    return None


def _shift(h: Header | None, t: Template) -> float:
    """How far this page's headings sit from the saved ones (the same layout printed a little to one side)."""
    if h is None or not t.label_cx:
        return 0.0
    ref = {norm(lab): cx for lab, cx in zip(t.labels, t.label_cx)}
    d = [c.cx - ref[norm(c.text)] for c in h.cells if norm(c.text) in ref]
    return statistics.median(d) if d else 0.0


def _labels_in(doc: Doc, t: Template | None = None) -> list[Found]:
    """Opening, closing and totals printed with a label: 'Opening Balance : 2,45,118.40', or a box with the labels
    on one line and the amounts under them. The table's own headings are left out: a balance column headed
    'Closing Balance' is a heading, and the number under it is the first row's balance, not the closing balance."""
    out: list[Found] = []
    for p in doc.pages:
        lines = lines_of(p.words)
        head = _page_header(p, lines, t) if t is not None else None
        for k, ln in enumerate(lines):
            if head is not None and head.top - 1 <= ln.top and ln.bottom <= head.bottom + 1:
                continue
            text = ln.text
            for kind, rx in LABELS:
                for m in rx.finditer(text):
                    # which words the label covers
                    pos, span = 0, []
                    for w in ln.words:
                        s, e = pos, pos + len(w.text)
                        if e > m.start() and s < m.end():
                            span.append(w)
                        pos = e + 1
                    if not span:
                        continue
                    x0, x1 = span[0].x0, span[-1].x1
                    val = None
                    after = [w for w in ln.words if w.x0 > x1]
                    for i, w in enumerate(after):
                        if re.search(r"[a-z]{3,}", w.text, re.I) and not parse_mark(w.text):
                            if any(rx2.search(w.text) for _, rx2 in LABELS) or w.text.lower() in ("total", "closing",
                                                                                                  "opening"):
                                break
                        a = parse_amount(w.text)
                        if a is None and i + 1 < len(after):
                            a = parse_amount(w.text + " " + after[i + 1].text)
                        if a:
                            nxt = after[i + 1].text if i + 1 < len(after) else ""
                            if not a.mark and parse_mark(nxt):
                                a = Amount(a.paise, a.negative, parse_mark(nxt))
                            val = a
                            break
                    if val is None:
                        h = max(1.0, ln.bottom - ln.top)
                        for ln2 in lines[k + 1:k + 4]:
                            if ln2.top - ln.bottom > 2.5 * h:
                                break
                            cands = [w for w in ln2.words if w.x1 >= x0 - 25 and w.x0 <= x1 + 25 and parse_amount(w.text)]
                            if cands:
                                w = min(cands, key=lambda w: abs(w.cx - (x0 + x1) / 2))
                                val = parse_amount(w.text)
                                break
                    if val is not None:
                        out.append(Found(kind, val.signed if kind in ("opening", "closing") else val.paise, p.n,
                                         ln.top, "summary", text))
    return out


def _date_texts(doc: Doc, t: Template) -> tuple[list[str], int, bool]:
    """The texts in the Date column under the headings, how many of them sit on lines with no money (merged date
    cells), and whether ruled lines cross the Date column."""
    cols = t.columns
    texts, off_row, rules_cross = [], 0, False
    if not any(c["role"] == "date" for c in cols):
        return texts, off_row, rules_cross
    for p in doc.pages:
        lines = lines_of(p.words)
        h = _page_header(p, lines, t)
        if h is None:
            continue
        dx = _shift(h, t)
        sc = [{**c, "x0": c["x0"] + dx, "x1": c["x1"] + dx} for c in cols]
        dc = next(c for c in sc if c["role"] == "date")
        cx = (dc["x0"] + dc["x1"]) / 2
        if any(r[0] <= cx <= r[1] and r[2] > h.bottom for r in p.hrules):
            rules_cross = True
        for ln in lines:
            if ln.top <= h.bottom:
                continue
            parts = _assign(ln.words, sc)
            d = _txt(parts.get("date"))
            if not d or FOOTER.search(ln.text) or _special(ln.text):
                continue
            has_money = any(parse_amount(_txt(parts.get(r))) for r in ("debit", "credit", "amount"))
            if not has_money and set(parts) - {"date", "description", "value_date"}:
                continue      # a line that is not a row and not a merged date cell
            texts.append(d)
            if not has_money:
                off_row += 1
    return texts, off_row, rules_cross


def fit_dates(doc: Doc, t: Template) -> None:
    """Choose the date format and whether dates sit in merged cells, from the statement itself."""
    if not any(c["role"] == "date" for c in t.columns):
        return
    texts, off_row, rules_cross = _date_texts(doc, t)
    fmt, n = guess_format(texts)
    t.date_format = fmt
    t.date_fill = "cells" if (off_row >= max(1, len(texts) // 5) and rules_cross) else "previous"
    if not fmt:
        t.notes.append("I could not read the dates in the Date column. Check that the Date column is set right.")
    elif n < len(texts):
        t.notes.append(f"{len(texts) - n} of {len(texts)} texts in the Date column did not read as dates.")


def parse(doc: Doc, t: Template) -> Parsed:
    rows: list[Row] = []
    found: list[Found] = []
    unread: list[dict] = []
    notes: list[str] = []
    pages_with_rows: list[int] = []
    seen_header = False
    current: Row | None = None
    pending: list[dict] = []          # description lines waiting for the line with their amounts (desc_above)
    headerless: set[int] = set()
    fmt = t.date_format or "%d/%m/%Y"
    last_date: str | None = None
    for p in doc.pages:
        if p.scanned:
            continue
        lines = lines_of(p.words)
        h = _page_header(p, lines, t)
        if h is not None:
            seen_header = True
        elif not seen_header:
            continue          # pages before the table (a cover page, a summary)
        if h is None:
            headerless.add(p.n)
        anchor_on_page = False
        dx = _shift(h, t)
        cols = [{**c, "x0": c["x0"] + dx, "x1": c["x1"] + dx} for c in t.columns]
        roles = {c["role"] for c in cols}
        dcol = next((c for c in cols if c["role"] == "date"), None)
        start = h.bottom + 0.5 if h else 0.0
        hgt = statistics.median([w.bottom - w.top for w in p.words]) if p.words else 8.0
        last_bottom = start
        page_rows: list[tuple[Row, Line]] = []
        date_tokens: list[tuple[float, str]] = []
        for ln in lines:
            if ln.top < start:
                continue
            parts = _assign(ln.words, cols)
            cell = {r: _txt(parts.get(r)) for r in parts}
            dr = parse_amount(cell.get("debit", ""))
            cr = parse_amount(cell.get("credit", ""))
            am = parse_amount(cell.get("amount", ""))
            if am is None and cell.get("amount"):
                am = parse_amount(cell["amount"].replace(" ", ""))
            bal = parse_amount(cell.get("balance", ""))
            mark = parse_mark(cell.get("drcr", ""))
            desc = cell.get("description", "")
            money = bool(dr or cr or am)
            kind = _special(desc) or (None if money else _special(ln.text))
            if dcol is not None and t.date_fill == "cells" and cell.get("date"):
                date_tokens.append((ln.cy, cell["date"]))
            if kind and not money:
                if bal is not None:
                    found.append(Found(kind, bal.signed, p.n, ln.top, "table", ln.text))
                last_bottom = ln.bottom
                continue
            if kind == "total":
                last_bottom = ln.bottom
                continue
            if money:
                debit = dr.paise if dr else 0
                credit = cr.paise if cr else 0
                if am is not None:
                    side = am.mark or mark
                    if side == "dr" or (not side and am.negative):
                        debit = am.paise
                    else:
                        credit = am.paise
                d_txt = cell.get("date", "") if t.date_fill == "previous" else ""
                d = parse_date(d_txt, fmt) if d_txt else None
                if d_txt and d is None:
                    notes.append(f"Page {p.n}: '{d_txt}' did not read as a date ({ln.text[:60]}).")
                row = Row(len(rows) + 1, d.isoformat() if d else None, d_txt, desc.strip(),
                          cell.get("reference", "").strip(), debit, credit, bal.signed if bal else None, p.n,
                          [[p.n, ln.top, ln.bottom]])
                if t.desc_above and pending:
                    _take_pending(row, pending, desc.strip(), cell.get("reference", "").strip(), ln, p.n, hgt,
                                  headerless, unread)
                    pending = []
                anchor_on_page = True
                if d is None and t.date_fill == "previous":
                    row.date = last_date
                if row.date:
                    last_date = row.date
                rows.append(row)
                page_rows.append((row, ln))
                current = row
                last_bottom = ln.bottom
                continue
            # no money on this line: is it more of the row above?
            used = set(parts) - {"date"} if t.date_fill == "cells" else set(parts)
            gap = ln.top - last_bottom
            textual = bool(used) and used <= {"description", "reference", "value_date"} and not FOOTER.search(ln.text)
            if t.desc_above and textual:
                if pending and pending[-1]["page"] == p.n and ln.top - pending[-1]["bottom"] > max(2.5 * hgt, hgt + 12):
                    unread.extend({"page": x["page"], "top": x["top"], "text": x["text"], "kind": "text"}
                                  for x in pending)
                    pending = []
                pending.append({"desc": desc.strip(), "ref": cell.get("reference", "").strip(), "page": p.n,
                                "top": ln.top, "bottom": ln.bottom, "text": ln.text})
                last_bottom = ln.bottom
                continue
            # the top of a page that has no headings: text before its first row most likely goes on from the
            # last row of the page before, but that cannot be proved, so the row gets a note
            page_top = h is None and not anchor_on_page and current is not None and current.page != p.n
            if current is not None and textual and (gap <= max(1.7 * hgt, hgt + 6) or page_top):
                if page_top and gap > max(1.7 * hgt, hgt + 6):
                    current.note = CROSS_NOTE
                if desc:
                    current.description = (current.description + " " + desc.strip()).strip()
                if cell.get("reference"):
                    current.reference = current.reference + cell["reference"].strip()
                if current.spans[-1][0] == p.n:
                    current.spans[-1][2] = ln.bottom
                else:
                    current.spans.append([p.n, ln.top, ln.bottom])
                last_bottom = ln.bottom
                continue
            if t.date_fill == "cells" and set(parts) <= {"date"}:
                continue
            if (current is None and used and used <= {"description", "reference", "value_date"}
                    and not FOOTER.search(ln.text)):
                unread.append({"page": p.n, "top": ln.top, "text": ln.text, "kind": "text"})
                continue
            if any(parse_amount(w.text) for w in ln.words) and not FOOTER.search(ln.text):
                unread.append({"page": p.n, "top": ln.top, "text": ln.text, "kind": "amount"})
        if page_rows:
            pages_with_rows.append(p.n)
        if t.date_fill == "cells" and dcol is not None:
            _dates_from_cells(p, dcol, page_rows, date_tokens, fmt, notes)
    for x in pending:
        unread.append({"page": x["page"], "top": x["top"], "text": x["text"], "kind": "text"})
    for r in rows:
        if not r.description.strip():
            r.note = EMPTY_NOTE
    if t.date_fill == "cells":
        last = None
        for r in rows:
            if r.date:
                last = r.date
            else:
                r.date = last
    found = _labels_in(doc, t) + found
    last4 = ""
    for p in doc.pages[:1]:
        for ln in lines_of(p.words):
            m = ACCOUNT.search(ln.text)
            if m:
                digits = re.sub(r"\D", "", m.group(1))
                last4 = digits[-4:] if len(digits) >= 4 else ""
                break
    return Parsed(rows, found, unread, notes, len(doc.pages), pages_with_rows, doc.scanned_pages, last4,
                  t.x0, t.x1)


def _take_pending(row: Row, pending: list[dict], desc: str, ref: str, ln: Line, page: int, hgt: float,
                  headerless: set[int], unread: list) -> None:
    """Description lines printed above the line with the amounts belong to that row."""
    last = pending[-1]
    if last["page"] == page and ln.top - last["bottom"] > max(2.5 * hgt, hgt + 12):
        unread.extend({"page": x["page"], "top": x["top"], "text": x["text"], "kind": "text"} for x in pending)
        return
    row.description = " ".join([x["desc"] for x in pending if x["desc"]] + ([desc] if desc else []))
    row.reference = "".join([x["ref"] for x in pending if x["ref"]]) + ref
    spans: list[list[float]] = []
    for x in pending:
        if spans and spans[-1][0] == x["page"]:
            spans[-1][2] = x["bottom"]
        else:
            spans.append([x["page"], x["top"], x["bottom"]])
    if spans and spans[-1][0] == page:
        spans[-1][2] = ln.bottom
    else:
        spans.append([page, ln.top, ln.bottom])
    row.spans = spans
    pages = {x["page"] for x in pending} | {page}
    if len(pages) > 1 and (pages & headerless):
        row.note = CROSS_NOTE


def fit_wrap(doc: Doc, t: Template) -> bool | None:
    """Decide whether a row's description starts above the line with its amounts (some banks print the amounts on
    the last line of a wrapped row). Signals: text before the first row or after the last one, which neighbour a
    description line sits closer to, and which lines start with the words narrations usually start with."""
    seq: list[tuple] = []        # (page, kind, top, bottom, desc) for table lines in order
    seen = False
    for p in doc.pages:
        if p.scanned:
            continue
        lines = lines_of(p.words)
        h = _page_header(p, lines, t)
        if h is not None:
            seen = True
        elif not seen:
            continue
        dx = _shift(h, t)
        cols = [{**c, "x0": c["x0"] + dx, "x1": c["x1"] + dx} for c in t.columns]
        start = h.bottom + 0.5 if h else 0.0
        for ln in lines:
            if ln.top < start or FOOTER.search(ln.text):
                continue
            parts = _assign(ln.words, cols)
            cell = {r: _txt(parts.get(r)) for r in parts}
            money = any(parse_amount(cell.get(r, "")) for r in ("debit", "credit", "amount"))
            desc = cell.get("description", "")
            used = set(parts) - {"date"} if t.date_fill == "cells" else set(parts)
            if money:
                seq.append((p.n, "row", ln.top, ln.bottom, desc))
            elif _special(desc) or _special(ln.text):
                seq.append((p.n, "special", ln.top, ln.bottom, desc))
            elif used and used <= {"description", "reference", "value_date"}:
                seq.append((p.n, "text", ln.top, ln.bottom, desc))
    texts = [i for i, x in enumerate(seq) if x[1] == "text"]
    if not texts:
        t.desc_above = False
        return None
    rows = [i for i, x in enumerate(seq) if x[1] == "row"]
    before = after = False
    if rows:
        before = any(i < rows[0] for i in texts)
        after = any(i > rows[-1] and seq[i][0] == seq[rows[-1]][0] for i in texts)
    sp_above = sp_below = wd_above = wd_below = 0       # votes from the space between lines, and from the words
    for i in texts:
        pg, _, top, bot, desc = seq[i]
        if START.search(desc.strip()):
            wd_above += 1
        if 0 < i < len(seq) - 1 and seq[i - 1][0] == pg == seq[i + 1][0]:
            ga, gb = top - seq[i - 1][3], seq[i + 1][2] - bot
            if gb + 1 < ga:
                sp_above += 1
            elif ga + 1 < gb:
                sp_below += 1
    for i in rows:
        if i > 0 and seq[i - 1][1] == "text" and START.search(seq[i][4].strip()):
            wd_below += 1
    above = 3 * before + sp_above + wd_above
    below = 3 * after + sp_below + wd_below
    t.desc_above = above > below
    # Text on both sides of the rows: the amounts are most likely printed in the middle of each row.
    both = (before and after) or (min(sp_above, sp_below) >= 3 and 4 * min(sp_above, sp_below) >= max(sp_above, sp_below))
    if both:
        t.notes.append("Description text sits both above and below the lines with the amounts, as when a bank prints "
                       "the amounts in the middle of each row. This version reads a description on one side of its "
                       "amounts only, so parts of descriptions may be joined to the row next to them. The money "
                       "is not affected. Check the descriptions against the page.")
        return None
    # Words alone decide only when they are on a good share of the wrapped rows: a few continuation lines that
    # happen to start with 'bill' or 'to' are not enough to be sure.
    runs = sum(1 for k, i in enumerate(texts) if k == 0 or texts[k - 1] != i - 1)
    placed = before or after or sp_above or sp_below
    thin = not placed and max(wd_above, wd_below) < max(3, 0.3 * runs)
    if abs(above - below) >= 3 and not thin:
        return t.desc_above
    t.notes.append("I could not tell for sure whether each row's description starts above the line with its "
                   "amounts or on it. Check the switch 'The description starts above the line with the amounts' "
                   "against the page.")
    return None


def wrap_seen(doc: Doc, t: Template) -> bool | None:
    """What the rules see on this statement: True when descriptions clearly start above the amounts, False when
    they clearly start on the line with the amounts, None when it is not clear."""
    import copy
    probe = copy.deepcopy(t)
    probe.notes = []
    return fit_wrap(doc, probe)


def fits(doc: Doc, t: Template) -> bool:
    """Does a saved layout suit this statement? Most of its Date column must read with the saved date format, and
    where both this statement and the one the layout was approved on clearly show which way descriptions wrap,
    they must agree. The person's own choices in the layout are kept: this compares statements, not guesses."""
    texts, _, _ = _date_texts(doc, t)
    if texts and t.date_format:
        n = sum(1 for x in texts if parse_date(x, t.date_format))
        if n < 0.8 * len(texts):
            return False
    if t.wrap_seen is None:
        return True
    sure = wrap_seen(doc, t)
    return sure is None or sure == t.wrap_seen


def _dates_from_cells(p: Page, dcol: dict, page_rows: list, tokens: list, fmt: str, notes: list) -> None:
    cx = (dcol["x0"] + dcol["x1"]) / 2
    ys = sorted({r[2] for r in p.hrules if r[0] - 1 <= cx <= r[1] + 1})
    for row, ln in page_rows:
        above = [y for y in ys if y <= ln.cy]
        below = [y for y in ys if y >= ln.cy]
        lo = above[-1] if above else -1e9
        hi = below[0] if below else 1e9
        inside = [tx for (y, tx) in tokens if lo < y < hi]
        if inside:
            d = parse_date(inside[0], fmt)
            row.date_text = inside[0]
            if d:
                row.date = d.isoformat()
            else:
                notes.append(f"Page {p.n}: '{inside[0]}' did not read as a date.")
