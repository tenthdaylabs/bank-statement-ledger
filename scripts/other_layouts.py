"""A second measurement, on statements the sample maker did not draw.

    python scripts/other_layouts.py [--n 10] [--out reports]

The sample maker in bankledger/samples was written together with the reader, so its statements can only show that
the rules work on the layouts they were built against. This script draws five other invented layouts on its own:
other headings and column order, other fonts and page furniture, other wording. Every row is known, the layout is
found by the rules alone, and the report says what came out, including what came out wrong.

Needs reportlab. Writes reports/<date>-other-layouts.md and .json.
"""
from __future__ import annotations

import argparse
import copy
import json
import random
import tempfile
import textwrap
from datetime import date, timedelta
from pathlib import Path

from reportlab.pdfgen import canvas

from bankledger import __version__
from bankledger import pdfread as R
from bankledger.check import prove
from bankledger.layout import propose
from bankledger.parse import parse, wrap_seen

W, H = 595.27, 841.89
FIELDS = ("date", "description", "reference", "debit", "credit", "balance")

KNOWN = ["UPI/{r}/{n}/okaxis/Payment from PhonePe", "NEFT-{r}-{N} PRIVATE LIMITED-invoice settlement",
         "IMPS/P2A/{r}/{n}/rent", "ATM WDL {r} SECUNDERABAD", "POS {r} {N} STORES HYDERABAD",
         "ACH D- {N} FINANCE-{r}", "CHQ DEP {r} MICR CLG"]
PLAIN = ["{N} Traders monthly supply bill no {r}", "Paid to {n} for transport of goods {r}",
         "{N} Agencies advance against order {r} part two", "Received from {n} towards October dues",
         "{N} Packaging material purchase {r}", "Shop rent {n} landlord",
         "Quarterly maintenance {N} Apartments Owners Association block C", "{n} salary",
         "Insurance premium {N} General policy {r} renewal for the year"]
NAMES = ["Sravani", "Mahesh Babu K", "Lakshmi Narasimha", "Farooq", "Anitha R", "Venkat Rao", "Joseph"]
FIRMS = ["Sri Balaji", "Godavari", "Deccan Star", "Kakatiya", "Charminar", "Nallamala", "Krishnaveni"]

# heads: (label, what it holds, x, left or right aligned). mode: the line of a wrapped row the amounts are on.
LAYOUTS = {
    "banyan": dict(
        about="seven columns with a value date, balance headed 'Closing Balance', amounts on the first line",
        heads=[("Date", "date", 36, "l"), ("Narration", "desc", 92, "l"), ("Chq./Ref.No.", "ref", 250, "l"),
               ("Value Dt", "vdate", 335, "l"), ("Withdrawal Amt.", "debit", 440, "r"),
               ("Deposit Amt.", "credit", 505, "r"), ("Closing Balance", "balance", W - 20, "r")],
        wrap=30, mode="top", gap=5, every=True, dfmt="%d/%m/%y", narr=KNOWN + PLAIN, font="Helvetica", size=7.5),
    "tamarind": dict(
        about="one Amount column with a Dr/Cr column next to it, amounts on the first line",
        heads=[("Txn Date", "date", 40, "l"), ("Particulars", "desc", 110, "l"), ("Ref No", "ref", 300, "l"),
               ("Amount", "amount", 430, "r"), ("Dr/Cr", "drcr", 446, "l"), ("Balance", "balance", W - 40, "r")],
        wrap=34, mode="top", gap=3, every=True, dfmt="%d-%b-%Y", narr=KNOWN + PLAIN, font="Times-Roman", size=8.5),
    "arjun": dict(
        about="amounts on the last line of each row, space between rows, plain wording",
        heads=[("Date", "date", 36, "l"), ("Remarks", "desc", 100, "l"), ("Instrument No", "ref", 290, "l"),
               ("Withdrawals", "debit", 420, "r"), ("Deposits", "credit", 490, "r"), ("Balance", "balance", W - 36, "r")],
        wrap=32, mode="bottom", gap=7, every=True, dfmt="%d-%m-%Y", narr=PLAIN, font="Helvetica", size=7.5),
    "sal": dict(
        about="amounts on the last line, no space between rows, plain wording, headings on the first page only",
        heads=[("Tran Date", "date", 36, "l"), ("Transaction Details", "desc", 100, "l"), ("Cheque No", "ref", 290, "l"),
               ("Debit", "debit", 420, "r"), ("Credit", "credit", 490, "r"), ("Balance", "balance", W - 36, "r")],
        wrap=32, mode="bottom", gap=0, every=False, dfmt="%d %b %Y", narr=PLAIN, font="Courier", size=7),
    "mahua": dict(
        about="amounts on the middle line of each row (description above and below them)",
        heads=[("Post Date", "date", 36, "l"), ("Description", "desc", 100, "l"), ("Reference", "ref", 290, "l"),
               ("Debits", "debit", 420, "r"), ("Credits", "credit", 490, "r"), ("Balance", "balance", W - 36, "r")],
        wrap=26, mode="middle", gap=6, every=True, dfmt="%d/%m/%Y", narr=KNOWN + PLAIN, font="Helvetica", size=8),
}


def inr(p: int) -> str:
    s, d = str(p // 100), f"{p % 100:02d}"
    if len(s) > 3:
        head, tail, parts = s[:-3], s[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + parts + [tail])
    return f"{s}.{d}"


def make(layout: str, seed: int, out: Path) -> dict:
    lay = LAYOUTS[layout]
    rnd = random.Random(seed * 7919 + sorted(LAYOUTS).index(layout))
    d0 = date(2026, rnd.randint(4, 10), 1)
    bal = opening = rnd.randint(50_000_00, 9_00_000_00)
    rows, d = [], d0
    for i in range(rnd.randint(28, 70)):
        d += timedelta(days=rnd.choice([0, 0, 1, 1, 2]))
        if d.month != d0.month:
            d = date(d0.year, d0.month, 28)
        text = rnd.choice(lay["narr"]).format(r=rnd.randint(10 ** 8, 10 ** 12), n=rnd.choice(NAMES), N=rnd.choice(FIRMS))
        if i == 0 and seed % 2 == 0:
            text = "Cash deposit"                    # a first row that fits on one line
        amt = rnd.choice([rnd.randint(50_00, 9_000_00), rnd.randint(1_00_000_00, 12_00_000_00),
                          rnd.randint(1, 99) * 100 + rnd.randint(1, 99)])
        credit = rnd.random() < 0.42 or bal - amt < 0
        bal += amt if credit else -amt
        ref = rnd.choice(["", "", str(rnd.randint(100000, 999999)), "N" + str(rnd.randint(10 ** 9, 10 ** 10))])
        rows.append(dict(date=d.isoformat(), description=text, reference=ref, debit=0 if credit else amt,
                         credit=amt if credit else 0, balance=bal))
    pdf = out / f"{layout}_{seed}.pdf"
    c = canvas.Canvas(str(pdf), pagesize=(W, H))
    font, size = lay["font"], lay["size"]
    lh = size + 2.6
    page = 1
    x = {k: (pos, al) for _, k, pos, al in lay["heads"]}

    def furniture(first: bool) -> None:
        c.setFont(font, 11)
        c.drawString(36, H - 40, f"{layout.title()} Tree Co-operative Bank (invented, sample data)")
        c.setFont(font, size)
        if first:
            c.drawString(36, H - 58, "Statement of Account for the period %s to %s"
                         % (d0.strftime("%d/%m/%Y"), date.fromisoformat(rows[-1]["date"]).strftime("%d/%m/%Y")))
            c.drawString(36, H - 70, "Account No : XXXXXXXX%04d    Customer : Sample Stores" % (1000 + seed))
            c.drawString(36, H - 82, "Opening Balance : %s" % inr(opening))
        c.drawRightString(W - 36, 24, f"Page {page}")
        c.drawString(36, 24, "This is a computer generated statement and needs no signature.")

    def headings(y: float) -> None:
        c.setFont("Times-Bold" if font == "Times-Roman" else font + "-Bold", size)
        for lab, _, pos, al in lay["heads"]:
            (c.drawRightString if al == "r" else c.drawString)(pos, y, lab)
        c.line(30, y - 3, W - 20, y - 3)
        c.setFont(font, size)

    furniture(True)
    y = H - 104
    headings(y)
    y -= lh + 4
    for r in rows:
        lines = textwrap.wrap(r["description"], lay["wrap"]) or [""]      # long words are cut, as banks cut them
        need = len(lines) * lh + lay["gap"]
        if y - need < 50:
            c.showPage()
            page += 1
            furniture(False)
            y = H - 60
            if lay["every"]:
                headings(y)
                y -= lh + 4
        for j, ln in enumerate(lines):
            c.drawString(x["desc"][0], y - j * lh, ln)
        yy = y - {"top": 0, "bottom": len(lines) - 1, "middle": (len(lines) - 1) // 2}[lay["mode"]] * lh
        dt = date.fromisoformat(r["date"]).strftime(lay["dfmt"])
        c.drawString(x["date"][0], yy, dt)
        if "vdate" in x:
            c.drawString(x["vdate"][0], yy, dt)
        if r["reference"]:
            c.drawString(x["ref"][0], yy, r["reference"])
        if "amount" in x:
            c.drawRightString(x["amount"][0], yy, inr(r["debit"] or r["credit"]))
            c.drawString(x["drcr"][0], yy, "Dr" if r["debit"] else "Cr")
        else:
            if r["debit"]:
                c.drawRightString(x["debit"][0], yy, inr(r["debit"]))
            if r["credit"]:
                c.drawRightString(x["credit"][0], yy, inr(r["credit"]))
        c.drawRightString(x["balance"][0], yy, inr(r["balance"]))
        y -= need
    if y < 110:
        c.showPage()
        page += 1
        furniture(False)
        y = H - 60
    y -= 10
    c.drawString(36, y, "Closing Balance : %s" % inr(bal))
    y -= lh
    c.drawString(36, y, "Total Debits : %s     Total Credits : %s"
                 % (inr(sum(r["debit"] for r in rows)), inr(sum(r["credit"] for r in rows))))
    y -= lh * 2
    for ln in textwrap.wrap("Please examine this statement and report any discrepancy within 30 days. Do not share "
                            "your PIN or OTP with anyone. The bank never asks for them.", 110):
        c.drawString(36, y, ln)
        y -= lh
    c.save()
    return dict(file=pdf.name, layout=layout, mode=lay["mode"], pages=page, rows=rows)


def squeeze(v):
    return " ".join(v.split()) if isinstance(v, str) else v


def score(p, want: list[dict]) -> dict:
    """Rows exactly right; rows whose only fault is a space where the bank cut a long word; rows wrong otherwise."""
    exact = cut = money_wrong = 0
    for a, b in zip(want, p.rows):
        bad = [f for f in FIELDS if squeeze(a[f]) != squeeze(getattr(b, f))]
        if not bad:
            exact += 1
        elif bad == ["description"] and a["description"].replace(" ", "") == b.description.replace(" ", ""):
            cut += 1
        if any(f in bad for f in ("debit", "credit", "balance")):
            money_wrong += 1
    return {"exact": exact, "cut_word_only": cut, "money_wrong": money_wrong}


def measure(n: int) -> dict:
    res = {}
    with tempfile.TemporaryDirectory() as td:
        for layout, lay in LAYOUTS.items():
            a = dict(about=lay["about"], statements=0, pages=0, rows=0, rows_read=0, exact=0, cut_word_only=0,
                     money_wrong=0, ties=0, switch_right_sure=0, switch_right_not_sure=0, switch_wrong_not_sure=0,
                     switch_wrong_sure=0, exact_switch_by_hand=0, cut_switch_by_hand=0, noted=0)
            for seed in range(1, n + 1):
                tr = make(layout, seed, Path(td))
                doc = R.read(Path(td) / tr["file"], None)
                t = propose(doc)
                a["statements"] += 1
                a["pages"] += tr["pages"]
                a["rows"] += len(tr["rows"])
                if t is None:
                    continue
                p = parse(doc, t)
                s = score(p, tr["rows"])
                a["rows_read"] += len(p.rows)
                a["exact"] += s["exact"]
                a["cut_word_only"] += s["cut_word_only"]
                a["money_wrong"] += s["money_wrong"]
                a["ties"] += prove(p)["verdict"] == "ties"
                a["noted"] += sum(1 for r in p.rows if r.note)
                want = tr["mode"] == "bottom"
                sure = wrap_seen(doc, t) is not None
                a[f"switch_{'right' if t.desc_above == want else 'wrong'}_{'sure' if sure else 'not_sure'}"] += 1
                t2 = copy.deepcopy(t)
                t2.desc_above = want                     # what a person gets after setting the switch by hand
                s2 = score(parse(doc, t2), tr["rows"])
                a["exact_switch_by_hand"] += s2["exact"]
                a["cut_switch_by_hand"] += s2["cut_word_only"]
            res[layout] = a
    return res


def report(res: dict, n: int) -> str:
    L = ["# Other layouts, " + date.today().isoformat(), "",
         f"bankledger {__version__}. {n} invented statements in each of five layouts drawn by `scripts/other_layouts.py`, "
         "not by the sample maker. The layout is found by the rules alone. Run it again with "
         f"`python scripts/other_layouts.py --n {n}`.", "",
         "| Layout | What it is | Statements | Rows | Rows exactly right | Only a space where a long word was cut | "
         "Rows with money wrong | Tie out | Switch right and sure | Not sure | Wrong and sure | "
         "Exactly right with the switch set by hand |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, a in res.items():
        L.append(f"| {name} | {a['about']} | {a['statements']} | {a['rows']} | {a['exact']} | {a['cut_word_only']} | "
                 f"{a['money_wrong']} | {a['ties']} of {a['statements']} | {a['switch_right_sure']} | "
                 f"{a['switch_right_not_sure'] + a['switch_wrong_not_sure']} | {a['switch_wrong_sure']} | "
                 f"{a['exact_switch_by_hand']} |")
    L += ["",
          "Reading the table:", "",
          "- **Only a space where a long word was cut.** Banks cut a long narration at the column width, in the middle "
          "of a word if need be. The reader joins the two lines with a space, so `.../Payment` cut after `Pay` comes "
          "out as `Pay ment`. Nothing on the page says whether a space belongs there. The rest of the row is right.",
          "- **Not sure** means the columns screen says it could not tell which way descriptions wrap and asks the "
          "person to check the switch. The last column is what the person gets after setting it.",
          "- **mahua** is not read right and the switch cannot fix it: the reader takes a description from one side of "
          "its amounts only, so with the amounts on the middle line parts of descriptions go to the row next to "
          "them. The money is right and the proof ties out. The columns screen says so in a note.", ""]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--out", default="reports")
    a = ap.parse_args()
    res = measure(a.n)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"{date.today().isoformat()}-other-layouts"
    stem.with_suffix(".md").write_text(report(res, a.n), encoding="utf-8")
    stem.with_suffix(".json").write_text(json.dumps({"version": __version__, "n": a.n, "layouts": res}, indent=1),
                                         encoding="utf-8")
    print(report(res, a.n))


if __name__ == "__main__":
    main()
