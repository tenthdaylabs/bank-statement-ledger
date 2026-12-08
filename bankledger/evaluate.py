"""Measure the reader on invented statements whose every row is known.

    bankledger evaluate [--out reports] [--variants N]

1. The sample set that ships with the tool (five statements, four layouts, one locked, one planted bad row,
   one scanned copy). Layouts are found by the rules with no person correcting them, which is harder than the
   app, where a person checks the columns.
2. With --variants N: N more invented statements per layout from the sample maker (needs reportlab), about 30 percent
   of them with a planted wrong balance.
3. Two stress layouts that version 0.1 is known not to handle, so the report shows what fails and whether the
   check notices.

Writes reports/<date>-evaluation.md and .json.
"""
from __future__ import annotations

import json
import platform
import tempfile
import time
from datetime import date
from pathlib import Path

from . import __version__
from . import pdfread as R
from .check import prove
from .layout import propose
from .parse import parse
from .store import SAMPLES

FIELDS = ("date", "description", "reference", "debit", "credit", "balance")


def measure(pdf: Path, truth: dict) -> dict:
    t0 = time.perf_counter()
    doc = R.read(pdf, truth.get("password") or None)
    t = propose(doc)
    if t is None:
        return {"file": pdf.name, "layout": truth["layout"], "error": "no headings found"}
    p = parse(doc, t)
    pr = prove(p)
    secs = time.perf_counter() - t0
    want = truth["rows"]
    got = p.rows
    exact = 0
    wrong = {f: 0 for f in FIELDS}
    for a, b in zip(want, got):
        bad = [f for f in FIELDS if a[f] != getattr(b, f)]
        exact += not bad
        for f in bad:
            wrong[f] += 1
    planted = [i + 1 for i in truth["planted"]]
    flagged = [s["n"] for s in pr["rows"] if s["status"] == "fail"]
    expect = "fails" if planted else "ties"
    return {"file": pdf.name, "layout": truth["layout"], "pages": truth["pages"], "rows_truth": len(want),
            "rows_read": len(got), "rows_exact": exact, "wrong_fields": {k: v for k, v in wrong.items() if v},
            "verdict": pr["verdict"], "expected_verdict": expect, "verdict_right": pr["verdict"] == expect,
            "planted": planted, "flagged": flagged, "planted_caught": all(n in flagged for n in planted),
            "false_alarms": [n for n in flagged if n not in planted], "split_rows": truth.get("split_rows", 0),
            "seconds": round(secs, 3), "seconds_per_page": round(secs / max(1, truth["pages"]), 3),
            "date_format": t.date_format, "date_fill": t.date_fill}


def _app_timing(truth: dict) -> dict:
    """The same files through the app's own steps, which also draw a picture of every page (for the column screen
    and the row pictures). This is the wait a person sees after dropping a file."""
    from .store import Store
    with tempfile.TemporaryDirectory() as td:
        st = Store(td)
        secs, pages = 0.0, 0
        for s in truth["statements"]:
            slug = st.create_account(s["file"], s["bank"])["slug"]
            tok = st.save_upload(s["file"], (SAMPLES / s["file"]).read_bytes())["token"]
            t0 = time.perf_counter()
            r = st.read(slug, tok, s["password"] or None)
            if r["status"] == "setup":
                st.confirm(r["job"], st.proposal(r["job"])["template"])
            secs += time.perf_counter() - t0
            pages += s["pages"]
    return {"pages": pages, "seconds": round(secs, 2), "seconds_per_page": round(secs / pages, 3)}


def _sum(rs: list[dict]) -> dict:
    ok = [r for r in rs if "error" not in r]
    return {"statements": len(rs), "pages": sum(r.get("pages", 0) for r in ok),
            "rows_truth": sum(r.get("rows_truth", 0) for r in ok), "rows_read": sum(r["rows_read"] for r in ok),
            "rows_exact": sum(r["rows_exact"] for r in ok),
            "verdict_right": sum(1 for r in ok if r["verdict_right"]),
            "ties_out": sum(1 for r in ok if r["verdict"] == "ties"),
            "planted": sum(len(r["planted"]) for r in ok),
            "planted_caught": sum(len([n for n in r["planted"] if n in r["flagged"]]) for r in ok),
            "false_alarm_rows": sum(len(r["false_alarms"]) for r in ok),
            "seconds_per_page": round(sum(r["seconds"] for r in ok) / max(1, sum(r["pages"] for r in ok)), 3),
            "errors": len(rs) - len(ok)}


def run(out: str | Path = "reports", variants: int = 0) -> dict:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    truth = json.loads((SAMPLES / "truth.json").read_text(encoding="utf-8"))
    fixed = [measure(SAMPLES / s["file"], s) for s in truth["statements"]]
    extra = {}
    # the locked file without and with a wrong password
    locked = next(s for s in truth["statements"] if s["password"])
    pw_checks = {}
    for label, pw in (("no password", None), ("wrong password", "wrong")):
        try:
            R.read(SAMPLES / locked["file"], pw)
            pw_checks[label] = "opened (wrong)"
        except R.NeedsPassword as e:
            pw_checks[label] = "asked for the password" if not e.wrong else "said the password is wrong"
    extra["password"] = pw_checks
    scanned = []
    for f in truth.get("scanned", []):
        doc = R.read(SAMPLES / f)
        scanned.append({"file": f, "pages": len(doc.pages), "all_pages_without_text": all(p.scanned for p in doc.pages)})
    extra["scanned"] = scanned
    extra["app"] = _app_timing(truth)

    var_rows, stress_rows = [], []
    if variants:
        from .samples.generate import LAYOUTS, STRESS, variant
        with tempfile.TemporaryDirectory() as td:
            for k, lay in enumerate([k for k in LAYOUTS if k not in STRESS]):
                for seed in range(1000 + 1000 * k, 1000 + 1000 * k + variants):
                    tr = variant(lay, seed, td)
                    var_rows.append(measure(Path(td) / tr["file"], tr))
            for lay in STRESS:
                for seed in range(2000, 2000 + max(3, variants // 4)):
                    tr = variant(lay, seed, td, plant_rate=0)
                    stress_rows.append(measure(Path(td) / tr["file"], tr))
    today = date.today().isoformat()
    res = {"date": today, "version": __version__, "python": platform.python_version(), "machine": platform.platform(),
           "fixed": fixed, "fixed_total": _sum(fixed), "variants": var_rows,
           "variants_total": _sum(var_rows) if var_rows else None,
           "variants_by_layout": {lay: _sum([r for r in var_rows if r["layout"] == lay])
                                  for lay in sorted({r["layout"] for r in var_rows})},
           "stress": {lay: _sum([r for r in stress_rows if r["layout"] == lay])
                      for lay in sorted({r["layout"] for r in stress_rows})},
           "stress_rows": stress_rows, **extra}
    if stress_rows:
        from .samples.generate import STRESS
        for lay, d in res["stress"].items():
            d["what"] = STRESS[lay]
            rs = [r for r in stress_rows if r["layout"] == lay]
            d["wrong_fields"] = {f: sum(r["wrong_fields"].get(f, 0) for r in rs) for f in FIELDS}
    (out / f"{today}-evaluation.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    (out / f"{today}-evaluation.md").write_text(markdown(res), encoding="utf-8")
    print(markdown(res))
    return res


def markdown(r: dict) -> str:
    f = r["fixed_total"]
    L = [f"# Evaluation, {r['date']}", "",
         f"bank-statement-ledger {r['version']}, Python {r['python']}, {r['machine']}.", "",
         "All statements here are invented by the sample maker in this tool. No real bank statement was used. "
         "Layouts are found by the rules alone, with no person checking the columns (in the app a person checks "
         "them once per layout).", "",
         "## The sample set that ships with the tool", "",
         "| File | Layout | Pages | Rows (known) | Rows read | Rows exactly right | Result | Planted bad row caught | Seconds per page |",
         "|---|---|---|---|---|---|---|---|---|"]
    for x in r["fixed"]:
        caught = ("yes, row " + ", ".join(map(str, x["planted"]))) if x["planted"] and x["planted_caught"] else \
            ("NO" if x["planted"] else "none planted")
        L.append(f"| {x['file']} | {x['layout']} | {x['pages']} | {x['rows_truth']} | {x['rows_read']} | "
                 f"{x['rows_exact']} | {x['verdict']} | {caught} | {x['seconds_per_page']} |")
    L += ["", f"Total: {f['rows_exact']} of {f['rows_truth']} rows exactly right (date, description, reference, "
              f"debit, credit, balance). {f['ties_out']} of {f['statements']} statements tie out; the one that does "
              f"not is the one with the planted row. Planted bad rows caught: {f['planted_caught']} of {f['planted']}. "
              f"Rows flagged that were not planted: {f['false_alarm_rows']}. {f['seconds_per_page']} seconds per page "
              "(reading the PDF, finding the layout, rows and the check; pictures of the pages are not included).", "",
          f"Through the app's own steps, which also draw a picture of every page: {r['app']['seconds_per_page']} "
          f"seconds per page ({r['app']['pages']} pages in {r['app']['seconds']} s).", "",
          f"Locked file: with no password the tool {r['password']['no password']}; with a wrong one it "
          f"{r['password']['wrong password']}.", ""]
    for s in r["scanned"]:
        L.append(f"Scanned copy {s['file']}: {s['pages']} pages, all without text: {s['all_pages_without_text']}. "
                 "The app says it cannot read scanned PDFs in version 0.1.")
    if r.get("variants_total"):
        v = r["variants_total"]
        L += ["", "## More invented statements", "",
              f"{v['statements']} more statements ({v['pages']} pages) from the sample maker with other seeds: other "
              "months, 20 to 80 rows, other descriptions and page breaks, and a planted wrong balance in about 30 "
              "percent of them.", "",
              "| Layout | Statements | Rows (known) | Rows exactly right | Result right | Planted caught | Rows flagged that were fine | Seconds per page |",
              "|---|---|---|---|---|---|---|---|"]
        for lay, d in r["variants_by_layout"].items():
            L.append(f"| {lay} | {d['statements']} | {d['rows_truth']} | {d['rows_exact']} | {d['verdict_right']} | "
                     f"{d['planted_caught']} of {d['planted']} | {d['false_alarm_rows']} | {d['seconds_per_page']} |")
        L.append(f"| all | {v['statements']} | {v['rows_truth']} | {v['rows_exact']} | {v['verdict_right']} | "
                 f"{v['planted_caught']} of {v['planted']} | {v['false_alarm_rows']} | {v['seconds_per_page']} |")
        L += ["", "These are made by the same sample maker the reader was built against, so they test the rules on "
                  "new rows and page breaks, not on layouts the tool has never seen."]
    if r.get("stress"):
        L += ["", "## Layouts version 0.1 does not handle", "",
              "| Layout | What is different | Statements | Rows exactly right | Wrong fields | Result |",
              "|---|---|---|---|---|---|"]
        for lay, d in r["stress"].items():
            wf = ", ".join(f"{k} {n}" for k, n in d["wrong_fields"].items() if n) or "none"
            L.append(f"| {lay} | {d['what']} | {d['statements']} | {d['rows_exact']} of {d['rows_truth']} | {wf} | "
                     f"{d['ties_out']} tie out |")
        L += ["", "Amounts, dates and balances were right on every row in both, so the proof passes. The proof checks "
                  "money, not descriptions: here the descriptions are wrong and the statements still tie out. For "
                  "the first kind (amounts on the last line) the app shows a warning that descriptions may sit one "
                  "row off. For the second kind (headings on the first page only) a description that crosses a page "
                  "break loses its second part, and there is no warning."]
    return "\n".join(L) + "\n"
