"""Invented bank statements with a known answer, for the demo, the tests and the measurements.

    bankledger samples --out sample-statements          (copies the ready-made files)
    python -m bankledger.samples.generate OUT_DIR        (makes them again; needs reportlab)

Five made-up layouts from five made-up banks. Every bank, account, person and company in them is invented, and
every page says SAMPLE DATA. None of them copies the name, logo, colours or design of a real bank.

    peacock  separate Withdrawal and Deposit columns, two-line headings, dd/mm/yyyy, balance carried and brought
             forward at each page break, opening, closing and totals printed at the top
    monsoon  one Amount column with Dr/Cr after the number, balance with Cr, dd-Mon-yyyy, opening and closing as
             table rows, password protected
    neem     one Amount column with withdrawals in brackets, dd-mm-yy, a summary box at the top,
             one planted row whose printed balance is wrong
    kite     a ruled table with merged date cells (one date for several rows, centred), dd Mon yyyy,
             Debit and Credit columns, closing balance after the table
    lotus    the description starts above the line with the date and amounts (amounts on the LAST line of a
             wrapped row), Debit and Credit columns; the first row fits on one line

All five have descriptions that wrap onto two or three lines, some of them across a page break, and amounts in
lakhs (1,23,456.78). truth.json holds every row as printed, so the reader can be measured against it.
"""
from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from ..amounts import indian

SAMPLE_NOTE = "SAMPLE DATA - invented bank, account and people. Not a real bank statement."
FOOT_NOTE = "Sample statement made by the sample maker in bank-statement-ledger. All data is invented."
PASSWORD = "RAVI1507"   # the sample password, printed in the README and on the app's sample page

PARTIES = ["Kiran Electricals", "Lakshmi Agencies", "Om Sai Packaging", "Green Leaf Caterers", "Sri Venkata Hardware",
           "Meena Textiles", "Blue Hill Logistics", "Saffron Spice Traders", "Patel Stationers", "Classic Printers",
           "Anand Dairy Farm", "Shree Plastics", "Nova Tech Services", "Pooja Medical Hall", "Hilltop Rice Mill",
           "Coral Cold Storage", "Vasavi Steel Works", "Jasmine Florists", "Orbit Courier Point", "Silver Oak Interiors"]
PEOPLE = ["Suresh Babu", "Anitha Reddy", "Mohammed Irfan", "Kavya Sharma", "Ramesh Naidu", "Farida Begum",
          "Prakash Joshi", "Lalitha Devi", "Joseph Mathew", "Harpreet Singh"]
TOWNS = ["Hyderabad", "Secunderabad", "Warangal", "Nizamabad", "Karimnagar", "Guntur", "Nellore", "Khammam"]
ITEMS = ["packing material", "raw stock", "printing job", "festival order", "repair work", "transport charges",
         "catering order", "office rent", "spare parts", "advance for order"]


@dataclass
class Row:
    d: date
    desc: str
    ref: str
    debit: int
    credit: int
    balance: int            # as printed
    correct: int = 0        # the right running balance (differs only on a planted row)


@dataclass
class Statement:
    key: str
    layout: str
    bank: str
    branch: str
    holder: str
    account: str
    month: date             # first day of the month
    opening: int
    rows: list[Row] = field(default_factory=list)
    planted: list[int] = field(default_factory=list)

    @property
    def closing(self) -> int:
        return self.opening + sum(r.credit - r.debit for r in self.rows)


def _ref(rng: random.Random, kind: str) -> str:
    if kind == "chq":
        return f"{rng.randint(1, 999):06d}"
    if kind == "upi":
        return f"{rng.randint(10**11, 10**12 - 1)}"
    return f"N{rng.randint(10**8, 10**9 - 1)}"


def _txn(rng: random.Random, mon: str) -> tuple[str, str, bool, int]:
    """One invented transaction: description, reference, is_credit, amount in paise."""
    p, q = rng.choice(PARTIES), rng.choice(PARTIES)
    who, town, item = rng.choice(PEOPLE), rng.choice(TOWNS), rng.choice(ITEMS)
    n = rng.randint(100, 9999)
    big = rng.random() < 0.18
    amt = lambda lo, hi: rng.randint(lo, hi) * 100 + rng.choice([0, 0, 0, 50, rng.randint(1, 99)])  # noqa: E731
    kind = rng.randrange(15)
    if kind == 0:
        r = _ref(rng, "upi")
        return f"UPI/{r}/{p}/Payment received for {item}", "UPI" + r[-8:], True, amt(800, 48000)
    if kind == 1:
        r = _ref(rng, "upi")
        return f"UPI/{r}/Paid to {q} for {item}", "UPI" + r[-8:], False, amt(150, 26000)
    if kind == 2:
        return (f"NEFT CR-SMPL0{n:06d}-{p}-INVOICE {rng.randint(100, 999)}/{mon.upper()}",
                _ref(rng, "neft"), True, amt(150000, 480000) if big else amt(12000, 95000))
    if kind == 3:
        return (f"NEFT DR-SMPL0{n:06d}-{q}-BILL NO {rng.randint(1000, 9999)}", _ref(rng, "neft"), False,
                amt(120000, 260000) if big else amt(5000, 90000))
    if kind == 4:
        return f"IMPS/P2A/{_ref(rng, 'upi')}/{who}/advance", _ref(rng, "neft"), False, amt(2000, 40000)
    if kind == 5:
        return f"ATM CASH WITHDRAWAL {town.upper()} ATM {rng.randint(10, 99)}", "", False, rng.choice([2000, 5000, 10000, 20000]) * 100
    if kind == 6:
        return f"CASH DEPOSIT BY SELF AT {town.upper()} BRANCH", "", True, amt(5000, 150000)
    if kind == 7:
        c = _ref(rng, "chq")
        return f"CHQ DEPOSIT {c} CLEARING {p}", c, True, amt(15000, 220000)
    if kind == 8:
        c = _ref(rng, "chq")
        return f"CHQ PAID {c} {q}", c, False, amt(8000, 120000)
    if kind == 9:
        return f"GST PAYMENT CHALLAN CPIN 26{n:08d} {mon.upper()} 2026", _ref(rng, "neft"), False, amt(9000, 85000)
    if kind == 10:
        return f"ACH DR SAMPLE FINANCE LTD LOAN EMI {mon.upper()} 2026", _ref(rng, "neft"), False, amt(18000, 42000)
    if kind == 11:
        return f"SALARY {mon.upper()} 2026 STAFF {who.upper()}", _ref(rng, "neft"), False, amt(14000, 36000)
    if kind == 12:
        return f"POS {rng.randint(1000, 9999)} {q} {town}", "", False, amt(300, 12000)
    if kind == 13:
        return (f"ELECTRICITY BILL PAYMENT CONSUMER {rng.randint(10**9, 10**10 - 1)} VIA BBPS", _ref(rng, "neft"), False,
                amt(1500, 18000))
    return "SMS ALERT CHARGES FOR THE QUARTER INCL GST", "", False, rng.choice([1770, 2950, 3540])


def make_rows(seed: int, month: date, opening: int, n_rows: int) -> list[Row]:
    rng = random.Random(seed)
    mon = month.strftime("%b")
    days = (date(month.year + month.month // 12, month.month % 12 + 1, 1) - month).days
    # several rows share a day now and then (merged date cells need that)
    picks = sorted(rng.randint(1, days) for _ in range(n_rows))
    rows, bal = [], opening
    for i, day in enumerate(picks):
        desc, ref, cr, a = _txn(rng, mon)
        if not cr and bal - a < 20000_00:   # keep the account in credit
            cr = True
            desc, ref = f"NEFT CR-SMPL0{rng.randint(1, 999999):06d}-{rng.choice(PARTIES)}-ADVANCE RECEIVED", _ref(rng, "neft")
            a = max(a, 50000_00)
        bal += a if cr else -a
        rows.append(Row(month.replace(day=day), desc, ref, 0 if cr else a, a if cr else 0, bal, bal))
    rows.append(Row(month.replace(day=days), "INTEREST CREDITED FOR THE PERIOD", "", 0, rng.randint(800, 4800), 0))
    rows[-1].balance = rows[-1].correct = bal + rows[-1].credit
    return rows


# ------------------------------------------------------------------ layouts

W, H = 595.0, 842.0
LEFT, RIGHT = 36.0, 559.0


@dataclass
class Col:
    key: str          # date vdate desc ref debit credit amount balance
    label: list[str]  # heading lines
    x0: float
    x1: float
    align: str = "l"  # l r c


LAYOUTS = {
    "peacock": dict(
        bank="Peacock Sample Bank", font="Helvetica", bold="Helvetica-Bold", size=8, pitch=10.5,
        date_fmt="%d/%m/%Y", cols=[
            Col("date", ["Date"], 36, 84), Col("desc", ["Narration"], 88, 252), Col("ref", ["Chq./Ref.No."], 256, 330),
            Col("vdate", ["Value Dt"], 334, 378), Col("debit", ["Withdrawal", "Amt."], 382, 442, "r"),
            Col("credit", ["Deposit", "Amt."], 446, 500, "r"), Col("balance", ["Balance"], 504, 559, "r")],
        carry=True, open_row=None, close_row=None, summary="lines", ruled=False, merged=False),
    "monsoon": dict(
        bank="Monsoon Sample Bank", font="Times-Roman", bold="Times-Bold", size=8.5, pitch=11,
        date_fmt="%d-%b-%Y", cols=[
            Col("date", ["Txn Date"], 36, 92), Col("desc", ["Description"], 96, 300), Col("ref", ["Ref No"], 304, 380),
            Col("amount", ["Amount"], 384, 470, "r"), Col("balance", ["Balance"], 474, 559, "r")],
        carry=False, open_row="Opening Balance", close_row="Closing Balance", summary=None, ruled=False, merged=False),
    "neem": dict(
        bank="Neem Tree Sample Bank", font="Helvetica", bold="Helvetica-Bold", size=8, pitch=10.5,
        date_fmt="%d-%m-%y", cols=[
            Col("date", ["Date"], 36, 80), Col("desc", ["Particulars"], 84, 300), Col("ref", ["Instrument"], 304, 370),
            Col("amount", ["Amount (INR)"], 374, 462, "r"), Col("balance", ["Balance (INR)"], 466, 559, "r")],
        carry=False, open_row=None, close_row=None, summary="box", ruled=False, merged=False),
    "kite": dict(
        bank="Kite Sample Bank", font="Helvetica", bold="Helvetica-Bold", size=8, pitch=10.5,
        date_fmt="%d %b %Y", cols=[
            Col("date", ["Date"], 36, 96, "c"), Col("vdate", ["Value Date"], 96, 150, "c"),
            Col("desc", ["Transaction", "Details"], 150, 330), Col("debit", ["Debit"], 330, 405, "r"),
            Col("credit", ["Credit"], 405, 480, "r"), Col("balance", ["Balance"], 480, 559, "r")],
        carry=False, open_row="Balance Brought Forward", close_row=None, summary="end", ruled=True, merged=True),
    "lotus": dict(
        bank="Lotus Pond Sample Bank", font="Helvetica", bold="Helvetica-Bold", size=8, pitch=10.5,
        date_fmt="%d/%m/%Y", cols=[
            Col("date", ["Date"], 36, 84), Col("desc", ["Narration"], 88, 270), Col("ref", ["Ref No"], 274, 340),
            Col("debit", ["Debit"], 344, 414, "r"), Col("credit", ["Credit"], 418, 488, "r"),
            Col("balance", ["Balance"], 492, 559, "r")],
        carry=False, open_row="Opening Balance", close_row="Closing Balance", summary=None, ruled=False, merged=False,
        amounts_last=True),
    # Two more layouts for the evaluation only (not in the sample set).
    "lotus_even": dict(
        bank="Lotus Pond Sample Bank", font="Helvetica", bold="Helvetica-Bold", size=8, pitch=10.5,
        date_fmt="%d/%m/%Y", cols=[
            Col("date", ["Date"], 36, 84), Col("desc", ["Narration"], 88, 270), Col("ref", ["Ref No"], 274, 340),
            Col("debit", ["Debit"], 344, 414, "r"), Col("credit", ["Credit"], 418, 488, "r"),
            Col("balance", ["Balance"], 492, 559, "r")],
        carry=False, open_row="Opening Balance", close_row="Closing Balance", summary=None, ruled=False, merged=False,
        amounts_last=True, row_gap=0),
    "heron": dict(
        bank="Heron Sample Bank", font="Helvetica", bold="Helvetica-Bold", size=8, pitch=10.5,
        date_fmt="%d/%m/%Y", cols=[
            Col("date", ["Date"], 36, 84), Col("desc", ["Narration"], 88, 270), Col("ref", ["Ref No"], 274, 340),
            Col("debit", ["Debit"], 344, 414, "r"), Col("credit", ["Credit"], 418, 488, "r"),
            Col("balance", ["Balance"], 492, 559, "r")],
        carry=False, open_row="Opening Balance", close_row="Closing Balance", summary=None, ruled=False, merged=False,
        repeat_header=False),
}
EXTRA = {"heron": "column headings printed on the first page only",
         "lotus_even": "amounts on the last line of a wrapped row, with no extra space between rows"}


def statement_set() -> list[Statement]:
    """The fixed sample set: two months of one account, and one month each of four other accounts."""
    oct1, nov1 = date(2026, 10, 1), date(2026, 11, 1)
    pea_oct = Statement("peacock_2026-10", "peacock", "Peacock Sample Bank", "Begumpet Sample Branch",
                        "Tamarind Lane Traders (sample)", "XXXXXXXX4471", oct1, 245118_40)
    pea_oct.rows = make_rows(11, oct1, pea_oct.opening, 64)
    pea_nov = Statement("peacock_2026-11", "peacock", "Peacock Sample Bank", "Begumpet Sample Branch",
                        "Tamarind Lane Traders (sample)", "XXXXXXXX4471", nov1, pea_oct.closing)
    pea_nov.rows = make_rows(12, nov1, pea_nov.opening, 58)
    mon = Statement("monsoon_2026-10_locked", "monsoon", "Monsoon Sample Bank", "Kukatpally Sample Branch",
                    "Ravi Kumar Rao (sample)", "XXXXXX0938", oct1, 83406_15)
    mon.rows = make_rows(21, oct1, mon.opening, 46)
    neem = Statement("neem_2026-10", "neem", "Neem Tree Sample Bank", "Ameerpet Sample Branch",
                     "Sunrise Tiffin Centre (sample)", "XXXXXXX2265", oct1, 512730_00)
    neem.rows = make_rows(31, oct1, neem.opening, 52)
    plant(neem, 23)
    kite = Statement("kite_2026-10", "kite", "Kite Sample Bank", "Malakpet Sample Branch",
                     "Ashoka Tailoring Works (sample)", "XXXXXXXXX7012", oct1, 318204_55)
    kite.rows = make_rows(41, oct1, kite.opening, 50)
    lotus = Statement("lotus_2026-10", "lotus", "Lotus Pond Sample Bank", "Kompally Sample Branch",
                      "Green Chilli Caterers (sample)", "XXXXXXX5310", oct1, 196442_80)
    lotus.rows = make_rows(51, oct1, lotus.opening, 48)
    short_first(lotus)
    return [pea_oct, pea_nov, mon, neem, kite, lotus]


def short_first(st: Statement) -> None:
    """Make the first row's description fit on one line (the case where a rule that looks for text before the
    first row would find none)."""
    r = st.rows[0]
    r.desc, r.ref = ("ATM CASH WITHDRAWAL ATM 12", "") if r.debit else ("CASH DEPOSIT BY SELF", "")


def plant(st: Statement, i: int) -> None:
    """Print a wrong balance on row i: two digits swapped, as a typing slip would. Later rows stay right."""
    r = st.rows[i]
    s = str(r.correct)
    for k in range(len(s) - 4, 0, -1):
        if s[k] != s[k - 1]:
            s = s[:k - 1] + s[k] + s[k - 1] + s[k + 1:]
            break
    r.balance = int(s)
    st.planted.append(i)


# ------------------------------------------------------------------ drawing

def _wrap(text: str, font: str, size: float, width: float) -> list[str]:
    from reportlab.lib.utils import simpleSplit
    return simpleSplit(text, font, size, width) or [""]


def _cell_texts(lay: dict, r: Row) -> dict:
    f = lay["date_fmt"]
    t = {"date": r.d.strftime(f), "vdate": r.d.strftime(f), "ref": r.ref}
    if "amount" in [c.key for c in lay["cols"]]:
        if lay["bank"].startswith("Monsoon"):
            t["amount"] = indian(r.debit or r.credit) + (" Dr" if r.debit else " Cr")
            t["balance"] = indian(r.balance) + " Cr"
        else:
            t["amount"] = f"({indian(r.debit)})" if r.debit else indian(r.credit)
            t["balance"] = indian(r.balance)
    else:
        t["debit"] = indian(r.debit) if r.debit else ""
        t["credit"] = indian(r.credit) if r.credit else ""
        t["balance"] = indian(r.balance)
    return t


def _bal_text(lay: dict, paise: int) -> str:
    return indian(paise) + (" Cr" if lay["bank"].startswith("Monsoon") else "")


def render(st: Statement, path: Path, password: str | None = None) -> dict:
    """Draw one statement. Returns facts for truth.json (rows as printed, with their page)."""
    from reportlab.lib import pdfencrypt
    from reportlab.pdfgen import canvas

    lay = LAYOUTS[st.layout]
    cols = {c.key: c for c in lay["cols"]}
    desc = cols["desc"]
    font, bold, size, pitch = lay["font"], lay["bold"], lay["size"], lay["pitch"]

    # 1. a flat list of table lines: ("row", i, line_no, text) or ("special", label, balance)
    lines: list[tuple] = []
    if lay["open_row"]:
        lines.append(("special", lay["open_row"], st.opening))
    n_lines: dict[int, int] = {}
    for i, r in enumerate(st.rows):
        wrapped = _wrap(r.desc, font, size, desc.x1 - desc.x0 - 4)
        n_lines[i] = len(wrapped)
        for k, t in enumerate(wrapped):
            lines.append(("row", i, k, t))
    last = bool(lay.get("amounts_last"))
    if lay["close_row"]:
        lines.append(("special", lay["close_row"], st.closing))

    # 2. pages: the first page has the account block, later pages only the band and the headings
    first_top, later_top, bottom = (250 if lay["summary"] == "box" else 232), 96, 770
    head_h = pitch * len(max((c.label for c in lay["cols"]), key=len)) + 6
    pages: list[list[tuple]] = [[]]
    y = first_top + head_h
    carry = lay["carry"]
    last_bal = st.opening
    i = 0
    while i < len(lines):
        room = bottom - (pitch if carry else 0)
        if y + pitch > room:
            if carry:
                pages[-1].append(("cf", last_bal))
            pages.append([])
            y = later_top + head_h
            if carry:
                pages[-1].append(("bf", last_bal))
                y += pitch
            continue
        ln = lines[i]
        if ln[0] == "row" and ln[2] == 0 and pages[-1] and pages[-1][-1][0] == "row":
            y += lay.get("row_gap", 3)   # a little air between transactions
        pages[-1].append(ln)
        if ln[0] == "row" and ln[2] == 0:
            last_bal = st.rows[ln[1]].balance
        y += pitch
        i += 1
    if lay["summary"] == "end" and y + 40 > bottom:
        pages.append([])

    enc = pdfencrypt.StandardEncryption(password, canPrint=1, canCopy=1) if password else None
    c = canvas.Canvas(str(path), pagesize=(W, H), invariant=1, encrypt=enc)
    c.setTitle(f"{st.bank} sample statement")
    c.setAuthor("bank-statement-ledger sample maker")
    c.setSubject(SAMPLE_NOTE)
    truth_rows: list[dict] = []
    split_rows = 0
    n_pages = len(pages)

    def ty(top: float) -> float:   # top-of-line to reportlab baseline
        return H - top - size

    def text(col: Col, top: float, s: str, f: str | None = None):
        c.setFont(f or font, size)
        if col.align == "r":
            c.drawRightString(col.x1 - 3, ty(top), s)
        elif col.align == "c":
            c.drawCentredString((col.x0 + col.x1) / 2, ty(top), s)
        else:
            c.drawString(col.x0 + (2 if lay["ruled"] else 0), ty(top), s)

    for pno, items in enumerate(pages, 1):
        # band and footer
        c.setFillColorRGB(0.08, 0.13, 0.24)
        c.rect(0, H - 22, W, 22, stroke=0, fill=1)
        c.setFillColorRGB(1, 1, 1)
        c.setFont("Helvetica-Bold", 9)
        c.drawCentredString(W / 2, H - 15, SAMPLE_NOTE)
        c.setFillColorRGB(0.25, 0.25, 0.25)
        c.setFont("Helvetica", 7)
        c.drawString(LEFT, 40, FOOT_NOTE)
        c.drawRightString(RIGHT, 40, f"Page {pno} of {n_pages}")
        c.setFillColorRGB(0, 0, 0)
        top = 40.0
        c.setFont(bold, 15)
        c.drawString(LEFT, H - top - 15, st.bank)
        c.setFont(font, 8)
        c.drawRightString(RIGHT, H - top - 10, st.branch)
        if pno == 1:
            _account_block(c, st, lay, font, bold)
        table_top = first_top if pno == 1 else later_top
        # headings
        c.setFillColorRGB(0.90, 0.91, 0.93)
        c.rect(LEFT, H - table_top - head_h + 2, RIGHT - LEFT, head_h, stroke=0, fill=1)
        c.setFillColorRGB(0, 0, 0)
        for col in lay["cols"]:
            if pno > 1 and not lay.get("repeat_header", True):
                break
            for k, lab in enumerate(col.label):
                text(col, table_top + 3 + k * pitch, lab, bold)
        y = table_top + head_h
        row_spans: list[tuple[int, float, float]] = []   # row index, top, bottom on this page
        for it in items:
            if it[0] in ("bf", "cf", "special"):
                label = {"bf": "Balance brought forward", "cf": "Balance carried forward"}.get(it[0]) or it[1]
                bal = it[-1]
                c.setFont(bold, size)
                c.drawString(desc.x0 + (2 if lay["ruled"] else 0), ty(y), label)
                text(cols["balance"], y, _bal_text(lay, bal), bold)
                row_spans.append((-1, y, y + pitch))
                y += pitch
                continue
            _, i, k, t = it
            r = st.rows[i]
            if k == 0 and row_spans and row_spans[-1][0] >= 0:
                y += lay.get("row_gap", 3)
            if k == (n_lines[i] - 1 if last else 0):
                cells = _cell_texts(lay, r)
                for key, s in cells.items():
                    if key in cols and s and not (key == "date" and lay["merged"]):
                        text(cols[key], y, s)
            if k == 0:
                truth_rows.append({"date": r.d.isoformat(), "description": "", "reference": r.ref if "ref" in cols else "",
                                   "debit": r.debit, "credit": r.credit, "balance": r.balance, "page": pno})
            elif not row_spans or row_spans[-1][0] != i:
                split_rows += 1
            text(desc, y, t)
            tr = truth_rows[-1]
            tr["description"] = (tr["description"] + " " + t).strip()
            if row_spans and row_spans[-1][0] == i:
                row_spans[-1] = (i, row_spans[-1][1], y + pitch)
            else:
                row_spans.append((i, y, y + pitch))
            y += pitch
        if lay["ruled"]:
            _rules(c, st, lay, table_top, head_h, row_spans, ty, text)
        if pno == n_pages and lay["summary"] == "end":
            c.setFont(bold, 9)
            c.drawString(LEFT, H - y - 26, f"Closing Balance as on {st.rows[-1].d.strftime(lay['date_fmt'])}: "
                                           f"{indian(st.closing)}")
        c.showPage()
    c.save()
    return {"file": path.name, "layout": st.layout, "bank": st.bank, "holder": st.holder, "account": st.account,
            "password": password or "", "opening": st.opening, "closing": st.closing, "pages": n_pages,
            "rows": truth_rows, "planted": st.planted, "split_rows": split_rows,
            "date_format": lay["date_fmt"]}


def _account_block(c, st: Statement, lay: dict, font: str, bold: str) -> None:
    f = lay["date_fmt"]
    end = st.rows[-1].d
    c.setFont(bold, 11)
    c.drawString(LEFT, H - 82, "Statement of Account")
    c.setFont(font, 8.5)
    info = [("Account holder", st.holder), ("Account No", st.account), ("Account type", "Current account (sample)"),
            ("Statement period", f"{st.month.strftime(f)} to {end.strftime(f)}"), ("Currency", "INR")]
    for k, (a, b) in enumerate(info):
        c.drawString(LEFT, H - 102 - k * 12, f"{a}")
        c.drawString(LEFT + 90, H - 102 - k * 12, f": {b}")
    if lay["summary"] == "lines":
        cr = sum(r.credit for r in st.rows)
        dr = sum(r.debit for r in st.rows)
        summ = [("Opening Balance", st.opening), ("Total Withdrawals", dr), ("Total Deposits", cr),
                ("Closing Balance", st.closing)]
        for k, (a, v) in enumerate(summ):
            c.drawString(340, H - 102 - k * 12, a)
            c.drawRightString(RIGHT, H - 102 - k * 12, indian(v))
    elif lay["summary"] == "box":
        cr = sum(r.credit for r in st.rows)
        dr = sum(r.debit for r in st.rows)
        heads = ["Opening Balance", "Total Credits", "Total Debits", "Closing Balance"]
        vals = [st.opening, cr, dr, st.closing]
        wcol = (RIGHT - LEFT) / 4
        c.setStrokeColorRGB(0.5, 0.5, 0.5)
        c.rect(LEFT, H - 222, RIGHT - LEFT, 40, stroke=1, fill=0)
        for k in range(4):
            cx = LEFT + wcol * k + wcol / 2
            c.setFont(bold, 8)
            c.drawCentredString(cx, H - 196, heads[k])
            c.setFont(font, 9)
            c.drawCentredString(cx, H - 214, indian(vals[k]))
        c.setStrokeColorRGB(0, 0, 0)


def _rules(c, st, lay, table_top, head_h, spans, ty, text) -> None:
    """Grid lines, with one merged date cell per run of same-day rows on this page, its date centred."""
    cols = lay["cols"]
    datec = cols[0]
    c.setLineWidth(0.5)
    c.setStrokeColorRGB(0.35, 0.35, 0.35)
    if not spans:
        return
    top = table_top
    bottom = spans[-1][2] + 2
    for col in cols:
        c.line(col.x0, H - top + 2, col.x0, H - bottom)
    c.line(RIGHT, H - top + 2, RIGHT, H - bottom)
    c.line(LEFT, H - top + 2, RIGHT, H - top + 2)
    c.line(LEFT, H - top - head_h + 2, RIGHT, H - top - head_h + 2)

    def day(i):
        return st.rows[i].d if i >= 0 else None

    # date groups
    groups: list[list[int]] = []
    for n, (i, a, b) in enumerate(spans):
        if groups and i >= 0 and day(spans[groups[-1][-1]][0]) == day(i):
            groups[-1].append(n)
        else:
            groups.append([n])
    for g in groups:
        g_top = spans[g[0]][1] - 2 if g[0] > 0 else spans[g[0]][1] - 2
        g_bot = spans[g[-1]][2] + 1
        i = spans[g[0]][0]
        if i >= 0:
            mid = (g_top + g_bot) / 2 - lay["size"] / 2
            text(datec, mid, st.rows[i].d.strftime(lay["date_fmt"]))
        c.line(LEFT, H - g_bot, datec.x1, H - g_bot)
    for n, (i, a, b) in enumerate(spans):
        c.line(datec.x1, H - (b + 1), RIGHT, H - (b + 1))


def scanned_copy(src: Path, out: Path) -> None:
    """A 'scanned' statement: each page of src as a picture only, with no text in the PDF."""
    import io

    import pypdfium2 as pdfium
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    doc = pdfium.PdfDocument(str(src))
    c = canvas.Canvas(str(out), pagesize=(W, H), invariant=1)
    c.setSubject(SAMPLE_NOTE)
    for i in range(len(doc)):
        img = doc[i].render(scale=1.4).to_pil().convert("L")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=70)
        buf.seek(0)
        c.drawImage(ImageReader(buf), 0, 0, W, H)
        c.showPage()
    c.save()
    doc.close()


def generate(out: str | Path) -> dict:
    """Write the fixed sample set and truth.json into out. Returns the truth."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    truth = {"note": "Invented statements made by bankledger.samples.generate. Amounts are in paise.", "statements": []}
    for st in statement_set():
        pw = PASSWORD if st.layout == "monsoon" else None
        truth["statements"].append(render(st, out / f"{st.key}.pdf", pw))
    import hashlib
    for s in truth["statements"]:
        s["sha256"] = hashlib.sha256((out / s["file"]).read_bytes()).hexdigest()
    scanned_copy(out / "peacock_2026-10.pdf", out / "scanned_peacock_2026-10.pdf")
    truth["scanned"] = ["scanned_peacock_2026-10.pdf"]
    (out / "truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
    return truth


def variant(layout: str, seed: int, out: str | Path, plant_rate: float = 0.3, first_short: bool = False) -> dict:
    """One more invented statement in a layout, for measuring on more than the fixed set."""
    rng = random.Random(seed)
    month = date(2026, rng.randint(1, 11), 1)
    st = Statement(f"{layout}_v{seed}", layout, LAYOUTS[layout]["bank"], "Sample Branch", "Variant Holder (sample)",
                   "XXXXXX" + str(rng.randint(1000, 9999)), month, rng.randint(80000, 900000) * 100 + rng.randint(0, 99))
    st.rows = make_rows(seed * 7 + 3, month, st.opening, rng.randint(20, 80))
    if first_short:
        short_first(st)
    if rng.random() < plant_rate:
        plant(st, rng.randrange(1, len(st.rows) - 1))
    p = Path(out) / f"{st.key}.pdf"
    return render(st, p, PASSWORD if layout == "monsoon" else None)


if __name__ == "__main__":
    t = generate(sys.argv[1] if len(sys.argv) > 1 else "sample-statements")
    for s in t["statements"]:
        print(s["file"], s["pages"], "pages", len(s["rows"]), "rows", "split", s["split_rows"], "planted", s["planted"])
