"""Statements drawn here, not by the sample maker: other headings, fonts and page furniture (needs reportlab).

Three things these caught:
- a balance column headed 'Closing Balance' must not be read as a printed closing balance,
- a few continuation lines that start with 'bill' are not enough to be sure which way descriptions wrap,
- amounts printed in the middle of each row are said plainly, not read as if the layout were clear.
"""
import textwrap
from datetime import date, timedelta

import pytest

from bankledger import pdfread as R
from bankledger.check import prove
from bankledger.layout import propose
from bankledger.parse import parse, wrap_seen

reportlab = pytest.importorskip("reportlab")

W, H = 595.27, 841.89
FIELDS = ("date", "description", "reference", "debit", "credit", "balance")


def inr(p: int) -> str:
    s, d = str(p // 100), f"{p % 100:02d}"
    if len(s) > 3:
        head, tail, parts = s[:-3], s[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + parts + [tail])
    return f"{s}.{d}"


def draw(path, heads, descriptions, *, mode="top", gap=5.0, wrap=30, every=True, font="Helvetica", size=7.5,
         dfmt="%d/%m/%y"):
    """One invented statement. heads: (label, key, x, 'l' or 'r'). mode: where the amounts sit in a wrapped row."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(W, H))
    lh = size + 2.6
    x = {k: (pos, al) for _, k, pos, al in heads}
    bal = opening = 2_85_828_96
    rows, d = [], date(2026, 10, 1)
    for i, text in enumerate(descriptions):
        d += timedelta(days=i % 2)
        amt = 1_250_00 + 37_13 * (i + 1)
        credit = i % 3 == 0
        bal += amt if credit else -amt
        rows.append(dict(date=d.isoformat(), description=text, reference=str(400100 + i) if i % 2 else "",
                         debit=0 if credit else amt, credit=amt if credit else 0, balance=bal))

    def furniture(first):
        c.setFont(font, size)
        c.drawString(36, H - 40, "Banyan Tree Co-operative Bank (invented, sample data)")
        if first:
            c.drawString(36, H - 58, "Account No : XXXXXXXX1001    Customer : Sample Stores")
            c.drawString(36, H - 70, f"Opening Balance : {inr(opening)}")

    def headings(y):
        for lab, _, pos, al in heads:
            (c.drawRightString if al == "r" else c.drawString)(pos, y, lab)
        c.line(30, y - 3, W - 20, y - 3)

    furniture(True)
    y = H - 92
    headings(y)
    y -= lh + 4
    for r in rows:
        lines = textwrap.wrap(r["description"], wrap, break_long_words=False)
        need = len(lines) * lh + gap
        if y - need < 60:
            c.showPage()
            furniture(False)
            y = H - 60
            if every:
                headings(y)
                y -= lh + 4
        for j, ln in enumerate(lines):
            c.drawString(x["desc"][0], y - j * lh, ln)
        yy = y - {"top": 0, "bottom": len(lines) - 1, "middle": (len(lines) - 1) // 2}[mode] * lh
        c.drawString(x["date"][0], yy, date.fromisoformat(r["date"]).strftime(dfmt))
        if r["reference"]:
            c.drawString(x["ref"][0], yy, r["reference"])
        if r["debit"]:
            c.drawRightString(x["debit"][0], yy, inr(r["debit"]))
        if r["credit"]:
            c.drawRightString(x["credit"][0], yy, inr(r["credit"]))
        c.drawRightString(x["balance"][0], yy, inr(r["balance"]))
        y -= need
    y -= 10
    c.drawString(36, y, f"Closing Balance : {inr(bal)}")
    c.drawString(36, y - lh, f"Total Debits : {inr(sum(r['debit'] for r in rows))}     "
                             f"Total Credits : {inr(sum(r['credit'] for r in rows))}")
    c.save()
    return rows


def read_all(path):
    doc = R.read(path, None)
    t = propose(doc)
    p = parse(doc, t)
    return doc, t, p, prove(p)


def same(rows, p):
    return [{f: r[f] for f in FIELDS} for r in rows] == [{f: getattr(r, f) for f in FIELDS} for r in p.rows]


PLAIN = ["Godavari Traders monthly supply for the shop", "Paid to Mahesh Babu K for transport of goods",
         "Received from Anitha R towards October dues", "Deccan Star Packaging material purchase",
         "Quarterly maintenance Kakatiya Apartments Owners Association", "Shop rent Venkat Rao landlord"]


def test_heading_closing_balance_is_not_a_printed_balance(tmp_path):
    heads = [("Date", "date", 36, "l"), ("Narration", "desc", 92, "l"), ("Chq./Ref.No.", "ref", 250, "l"),
             ("Withdrawal Amt.", "debit", 440, "r"), ("Deposit Amt.", "credit", 505, "r"),
             ("Closing Balance", "balance", W - 20, "r")]
    texts = [f"NEFT-{9000 + i}-{PLAIN[i % 6]}" for i in range(130)]          # three pages, headings on each
    rows = draw(tmp_path / "s.pdf", heads, texts)
    doc, t, p, pr = read_all(tmp_path / "s.pdf")
    assert len(doc.pages) >= 2
    assert [c["role"] for c in t.columns] == ["date", "description", "reference", "debit", "credit", "balance"]
    assert same(rows, p)
    assert [f.value for f in p.found if f.kind == "closing"] == [rows[-1]["balance"]]
    assert pr["verdict"] == "ties", [c for c in pr["checks"] if c["status"] != "ok"]


def test_a_few_lines_starting_with_bill_do_not_decide_the_wrap(tmp_path):
    """Amounts on the last line, no space between rows, a first row on one line, plain wording. Four descriptions
    wrap so that their last line starts with 'bill'. The rule must say it is not sure, and the switch set by hand
    must give every row."""
    heads = [("Tran Date", "date", 36, "l"), ("Transaction Details", "desc", 100, "l"), ("Cheque No", "ref", 290, "l"),
             ("Debit", "debit", 420, "r"), ("Credit", "credit", 490, "r"), ("Balance", "balance", W - 36, "r")]
    texts = ["Cash deposit"] + [PLAIN[i % 6] for i in range(40)]
    for i in (5, 14, 23, 32):
        texts[i] = "Charminar Traders monthly supply bill no 3859994401"
    rows = draw(tmp_path / "s.pdf", heads, texts, mode="bottom", gap=0, wrap=32, font="Courier", size=7,
                dfmt="%d %b %Y")
    doc, t, p, pr = read_all(tmp_path / "s.pdf")
    assert wrap_seen(doc, t) is None
    assert any("could not tell for sure" in n for n in t.notes)
    t.desc_above = True
    p = parse(doc, t)
    assert same(rows, p) and prove(p)["verdict"] == "ties"


def test_amounts_in_the_middle_of_the_row_are_said_plainly(tmp_path):
    heads = [("Post Date", "date", 36, "l"), ("Description", "desc", 100, "l"), ("Reference", "ref", 290, "l"),
             ("Debits", "debit", 420, "r"), ("Credits", "credit", 490, "r"), ("Balance", "balance", W - 36, "r")]
    texts = [PLAIN[i % 6] + " against order part two of the month" for i in range(30)]       # three lines each
    rows = draw(tmp_path / "s.pdf", heads, texts, mode="middle", gap=6, wrap=26, size=8, dfmt="%d/%m/%Y")
    doc, t, p, pr = read_all(tmp_path / "s.pdf")
    assert wrap_seen(doc, t) is None
    assert any("both above and below" in n for n in t.notes)
    # the money is still read and proved
    assert [(r["debit"], r["credit"], r["balance"]) for r in rows] == [(r.debit, r.credit, r.balance) for r in p.rows]
    assert pr["verdict"] == "ties"
