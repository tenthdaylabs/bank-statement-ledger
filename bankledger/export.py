"""What the person takes away: Excel, CSV, a Tally import file and a check report.

Every export carries the check status of each row. A statement that does not tie out is only exported when the
person asks for "export with failures marked", and then every file says so.
The Tally file is written to disk for the person to import. Nothing is posted into Tally or anywhere else.
"""
from __future__ import annotations

import base64
import csv
import html
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from . import __version__
from .amounts import indian, plain
from .check import VERDICT_WORDS

COLUMNS = ["Date", "Description", "Reference", "Debit", "Credit", "Balance", "Page", "Check status"]
INR_FORMAT = '[>=10000000]##\\,##\\,##\\,##0.00;[>=100000]##\\,##\\,##0.00;##,##0.00'


class Blocked(Exception):
    """Export refused because the statement does not tie out."""


def status_text(st: dict, row: dict | None = None) -> str:
    note = (row or {}).get("note") or ""
    if st["status"] == "ok":
        out = "ok"
    elif st["status"] == "unchecked":
        out = "not checked: " + (st.get("reason") or "")
    else:
        out = "FAILS: " + (st.get("reason") or "")
    return out + (f"; {note}" if note else "")


def _guard(s: dict, with_failures: bool) -> None:
    if s["proof"]["verdict"] == "fails" and not with_failures:
        raise Blocked("This statement does not tie out, so it is not exported on its own. Look at the rows that fail, "
                      "or choose 'export with failures marked'.")


def _rows(s: dict):
    stat = {r["n"]: r for r in s["proof"]["rows"]}
    for r in s["rows"]:
        yield r, stat.get(r["n"], {"status": "unchecked", "reason": ""})


def base_name(s: dict, with_failures: bool) -> str:
    suffix = "_with-failures-marked" if with_failures and s["proof"]["verdict"] == "fails" else ""
    return f"{s['account']['slug']}_{s['id']}{suffix}"


def write_csv(s: dict, out: Path, with_failures: bool = False) -> Path:
    _guard(s, with_failures)
    out = Path(out)
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for r, st in _rows(s):
            w.writerow([r["date"] or "", r["description"], r["reference"], plain(r["debit"]) if r["debit"] else "",
                        plain(r["credit"]) if r["credit"] else "", plain(r["balance"]), r["page"], status_text(st, r)])
    return out


def write_xlsx(s: dict, out: Path, with_failures: bool = False) -> Path:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    _guard(s, with_failures)
    p = s["proof"]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ledger"
    ws.append(COLUMNS)
    head = PatternFill("solid", fgColor="0B5D4B")
    for c in ws[1]:
        c.font = Font(bold=True, color="FBFCFD")
        c.fill = head
    fail_fill = PatternFill("solid", fgColor="E6E9EF")
    for r, st in _rows(s):
        d = date.fromisoformat(r["date"]) if r["date"] else None
        ws.append([d, r["description"], r["reference"], r["debit"] / 100 if r["debit"] else None,
                   r["credit"] / 100 if r["credit"] else None,
                   r["balance"] / 100 if r["balance"] is not None else None, r["page"], status_text(st, r)])
        row = ws.max_row
        ws.cell(row, 1).number_format = "DD-MM-YYYY"
        for col in (4, 5, 6):
            ws.cell(row, col).number_format = INR_FORMAT
        if st["status"] == "fail":
            for col in range(1, 9):
                ws.cell(row, col).fill = fail_fill
                ws.cell(row, col).font = Font(bold=True, color="14213D")
    for col, wdt in zip("ABCDEFGH", (12, 60, 18, 14, 14, 16, 6, 40)):
        ws.column_dimensions[col].width = wdt
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:H{ws.max_row}"

    cs = wb.create_sheet("Check")
    for line in check_lines(s):
        cs.append(line)
    cs.column_dimensions["A"].width = 38
    cs.column_dimensions["B"].width = 26
    cs.column_dimensions["C"].width = 90
    cs["A1"].font = Font(bold=True, size=13)
    for row in cs.iter_rows(min_row=1):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(out)
    return Path(out)


def check_lines(s: dict) -> list[list]:
    p = s["proof"]
    a = s["account"]
    out = [[f"Check report: {a['name']}", "", ""]]
    if a.get("sample"):
        out.append(["SAMPLE DATA", "Invented bank, account and rows, made by the sample maker.", ""])
    out += [
        ["Statement file", s["file"], f"SHA-256 {s['sha256']}"],
        ["Bank", a.get("bank", ""), ""],
        ["Period", f"{s['period_from']} to {s['period_to']}", ""],
        ["Result", VERDICT_WORDS[p["verdict"]], ""],
        ["Opening balance", indian(p["opening"]), p.get("opening_source", "")],
        [f"Credits ({p['n_credits']} rows)", indian(p["credits"]), ""],
        [f"Debits ({p['n_debits']} rows)", indian(p["debits"]), ""],
        ["Worked out closing", indian(p["closing_computed"]), "Opening + credits - debits"],
        ["Printed closing", indian(p["closing_printed"], "not printed"), p.get("closing_source", "")],
        ["Descriptions", "not proved", "The proof checks the money. It does not check descriptions: look them over "
                                       "the first time you use a bank."],
        [],
        ["Check", "Result", "Detail"],
    ]
    for c in p["checks"]:
        out.append([c["title"], {"ok": "agrees", "fail": "FAILS", "missing": "not printed", "warn": "look at this"}
                    .get(c["status"], c["status"]), c["detail"]])
    fails = [st for st in p["rows"] if st["status"] == "fail"]
    if fails:
        out += [[], ["Rows that fail", "", ""]]
        rows = {r["n"]: r for r in s["rows"]}
        for st in fails:
            r = rows[st["n"]]
            out.append([f"Row {r['n']}, page {r['page']}, {r['date'] or 'no date'}", indian(r["balance"]), st["reason"]])
    out += [[], ["Made by", f"bank-statement-ledger {__version__} on {s['read_at'][:10]}",
                 "Read on this computer. Nothing was sent anywhere."]]
    return out


def write_tally(s: dict, out: Path, bank_ledger: str, other_ledger: str = "Suspense A/c", company: str = "",
                with_failures: bool = False) -> Path:
    """A Tally import file: one Receipt voucher per credit and one Payment voucher per debit, between the bank
    ledger and one other ledger (Suspense by default, to be sorted in Tally). The ledgers must exist in Tally."""
    _guard(s, with_failures)
    bank_ledger = (bank_ledger or "").strip()
    other_ledger = (other_ledger or "").strip() or "Suspense A/c"
    if not bank_ledger:
        raise ValueError("Please type the name of the bank ledger as it is in Tally.")
    e = lambda t: escape(str(t), {'"': "&quot;"})  # noqa: E731
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             f"<!-- Made by bank-statement-ledger {__version__} from {e(s['file'])}, {s['period_from']} to "
             f"{s['period_to']}. Result of the check: {VERDICT_WORDS[s['proof']['verdict']]}. -->"]
    if s["account"].get("sample"):
        parts.append("<!-- SAMPLE DATA: invented bank, account and rows. -->")
    parts += ["<ENVELOPE>", "<HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>", "<BODY><IMPORTDATA>",
              "<REQUESTDESC><REPORTNAME>Vouchers</REPORTNAME>"]
    if company.strip():
        parts.append(f"<STATICVARIABLES><SVCURRENTCOMPANY>{e(company.strip())}</SVCURRENTCOMPANY></STATICVARIABLES>")
    parts += ["</REQUESTDESC>", "<REQUESTDATA>"]
    for r, st in _rows(s):
        amt = r["credit"] or r["debit"]
        if not amt or not r["date"]:
            continue
        receipt = bool(r["credit"])
        vtype = "Receipt" if receipt else "Payment"
        d = r["date"].replace("-", "")
        narr = r["description"] + (f" Ref {r['reference']}" if r["reference"] else "")
        if st["status"] == "fail":
            narr = "CHECK FAILED: " + narr
        # Tally: debit entries are negative with ISDEEMEDPOSITIVE Yes, credit entries positive with No
        dr_ledger, cr_ledger = (bank_ledger, other_ledger) if receipt else (other_ledger, bank_ledger)
        parts.append(
            f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><VOUCHER VCHTYPE="{vtype}" ACTION="Create">'
            f"<DATE>{d}</DATE><EFFECTIVEDATE>{d}</EFFECTIVEDATE><VOUCHERTYPENAME>{vtype}</VOUCHERTYPENAME>"
            f"<NARRATION>{e(narr)}</NARRATION>"
            f"<ALLLEDGERENTRIES.LIST><LEDGERNAME>{e(dr_ledger)}</LEDGERNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>"
            f"<AMOUNT>-{plain(amt)}</AMOUNT></ALLLEDGERENTRIES.LIST>"
            f"<ALLLEDGERENTRIES.LIST><LEDGERNAME>{e(cr_ledger)}</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>"
            f"<AMOUNT>{plain(amt)}</AMOUNT></ALLLEDGERENTRIES.LIST>"
            "</VOUCHER></TALLYMESSAGE>")
    parts += ["</REQUESTDATA>", "</IMPORTDATA></BODY>", "</ENVELOPE>", ""]
    Path(out).write_text("\n".join(parts), encoding="utf-8")
    return Path(out)


def write_report(s: dict, out: Path, crops_dir: Path | None = None) -> Path:
    """A one-file check report (HTML, pictures inside) that opens in any browser and prints."""
    p = s["proof"]
    a = s["account"]
    esc = html.escape
    v = p["verdict"]

    def img(n: int) -> str:
        if not crops_dir:
            return ""
        f = Path(crops_dir) / f"row-{n}.png"
        if not f.exists():
            return ""
        return f'<img alt="Row {n} on the page" src="data:image/png;base64,{base64.b64encode(f.read_bytes()).decode()}">'

    rows = {r["n"]: r for r in s["rows"]}
    fails = [st for st in p["rows"] if st["status"] == "fail"]
    css = """
body{font-family:Archivo,Arial,sans-serif;color:#14213D;background:#EDF1F4;margin:0}
main{max-width:980px;margin:0 auto;padding:24px;background:#FBFCFD}
.band{background:#0A5142;color:#E3F8EE;padding:6px 24px;font-size:13px}
h1{font-size:22px;margin:0 0 4px} h2{font-size:16px;margin:22px 0 8px}
.v{display:inline-block;padding:6px 14px;border-radius:8px;font-weight:800;font-size:18px}
.ties{background:#E3F8EE;color:#0B5D4B;border:2px solid #0B5D4B}.partial{background:#E6E9EF}
.fails{background:#14213D;color:#FBFCFD}
table{border-collapse:collapse;width:100%;font-size:13px} td,th{padding:5px 8px;border-bottom:1px solid #CBD3DC;text-align:left;vertical-align:top}
td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr.fail td{background:#E6E9EF;font-weight:700}
.fail-card{border:2px solid #14213D;border-radius:10px;padding:12px;margin:10px 0}
.fail-card img{max-width:100%;border:1px solid #CBD3DC;margin-top:8px}
.small{color:#566178;font-size:12px}
@media print{body{background:#fff}main{padding:0}}
"""
    h = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Check report {esc(a['name'])} "
         f"{esc(s['id'])}</title><style>{css}</style></head><body>"]
    if a.get("sample"):
        h.append("<div class='band'>Sample data: an invented bank, account and rows, made by the sample maker in "
                 "this tool. Not a real statement.</div>")
    h.append("<main>")
    h.append(f"<h1>Check report: {esc(a['name'])}</h1><p class='small'>{esc(a.get('bank', ''))} &middot; "
             f"{esc(s['period_from'])} to {esc(s['period_to'])} &middot; file {esc(s['file'])}</p>")
    h.append(f"<p><span class='v {v}'>{VERDICT_WORDS[v]}</span></p>")
    h.append("<table>")
    for k, val, note in [("Opening balance", indian(p["opening"]), p.get("opening_source", "")),
                         (f"+ Credits ({p['n_credits']} rows)", indian(p["credits"]), ""),
                         (f"- Debits ({p['n_debits']} rows)", indian(p["debits"]), ""),
                         ("= Worked out closing", indian(p["closing_computed"]), ""),
                         ("Printed closing", indian(p["closing_printed"], "not printed"), p.get("closing_source", ""))]:
        h.append(f"<tr><td>{esc(k)}</td><td class='n'>{esc(val)}</td><td class='small'>{esc(note)}</td></tr>")
    h.append("</table><p class='small'>The proof checks the money. It does not check descriptions: look them over "
             "the first time you use a bank.</p><h2>Checks</h2><table><tr><th>Check</th><th>Result</th><th>Detail</th></tr>")
    words = {"ok": "agrees", "fail": "FAILS", "missing": "not printed", "warn": "look at this"}
    for c in p["checks"]:
        h.append(f"<tr class='{'fail' if c['status'] == 'fail' else ''}'><td>{esc(c['title'])}</td>"
                 f"<td>{words.get(c['status'], c['status'])}</td><td>{esc(c['detail'])}</td></tr>")
    h.append("</table>")
    if fails:
        h.append(f"<h2>Rows that fail ({len(fails)})</h2>")
        for st in fails:
            r = rows[st["n"]]
            h.append(f"<div class='fail-card'><b>Row {r['n']}</b>, page {r['page']}, {esc(r['date'] or 'no date')}: "
                     f"{esc(r['description'])}<br>{esc(st['reason'])}{img(r['n'])}</div>")
    h.append(f"<h2>All rows ({len(s['rows'])})</h2><table><tr><th>#</th><th>Date</th><th>Description</th>"
             "<th>Reference</th><th>Debit</th><th>Credit</th><th>Balance</th><th>Page</th><th>Check</th></tr>")
    for r, st in _rows(s):
        h.append(f"<tr class='{'fail' if st['status'] == 'fail' else ''}'><td>{r['n']}</td><td>{esc(r['date'] or '')}"
                 f"</td><td>{esc(r['description'])}</td><td>{esc(r['reference'])}</td>"
                 f"<td class='n'>{indian(r['debit']) if r['debit'] else ''}</td>"
                 f"<td class='n'>{indian(r['credit']) if r['credit'] else ''}</td>"
                 f"<td class='n'>{indian(r['balance'])}</td><td>{r['page']}</td>"
                 f"<td>{'ok' if st['status'] == 'ok' else ('FAILS' if st['status'] == 'fail' else 'not checked')}"
                 f"{('<br>' + esc(r['note'])) if r.get('note') else ''}</td></tr>")
    h.append(f"</table><p class='small'>Made by bank-statement-ledger {__version__} on {esc(s['read_at'][:16])}. "
             f"Read on this computer; nothing was sent anywhere. SHA-256 of the statement file: {s['sha256']}</p>")
    h.append("</main></body></html>")
    Path(out).write_text("".join(h), encoding="utf-8")
    return Path(out)
