"""Measure the reader on invented statements whose every row is known.

    bankledger evaluate [--out reports] [--variants N]

1. The sample set that ships with the tool (six statements, five layouts, one locked, one planted bad row,
   one scanned copy). Layouts are found by the rules with no person correcting them, which is harder than the
   app, where a person checks the columns.
2. With --variants N: N more invented statements per layout from the sample maker (needs reportlab), about 30 percent
   of them with a planted wrong balance. For the layout with amounts on the last line, every second one has a first
   row that fits on one line (the mixed case).
3. Two harder layouts, N statements each: headings printed on the first page only, and amounts on the last line
   with no extra space between rows. The report shows the rows that cross a page break and the rows with a note.

Writes reports/<date>-evaluation.md and .json (with -2, -3 and so on when a report of that day is already there).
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
    cross = cross_exact = 0
    for a, b in zip(want, got):
        bad = [f for f in FIELDS if a[f] != getattr(b, f)]
        exact += not bad
        for f in bad:
            wrong[f] += 1
        if len({sp[0] for sp in b.spans}) > 1:
            cross += 1
            cross_exact += not bad
    planted = [i + 1 for i in truth["planted"]]
    flagged = [s["n"] for s in pr["rows"] if s["status"] == "fail"]
    expect = "fails" if planted else "ties"
    return {"file": pdf.name, "layout": truth["layout"], "pages": truth["pages"], "rows_truth": len(want),
            "rows_read": len(got), "rows_exact": exact, "wrong_fields": {k: v for k, v in wrong.items() if v},
            "verdict": pr["verdict"], "expected_verdict": expect, "verdict_right": pr["verdict"] == expect,
            "planted": planted, "flagged": flagged, "planted_caught": all(n in flagged for n in planted),
            "false_alarms": [n for n in flagged if n not in planted], "split_rows": truth.get("split_rows", 0),
            "cross_rows": cross, "cross_exact": cross_exact,
            "noted_rows": sum(1 for r in got if r.note), "empty_rows": sum(1 for r in got if not r.description.strip()),
            "first_short": bool(truth.get("first_short")), "desc_above": t.desc_above,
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


def _wrap_without_words(n: int) -> dict:
    """How the rule for 'the description starts above the line with the amounts' does when narrations do not start
    with the words it knows (UPI, NEFT, ATM and so on), as another bank's might not. Only the spacing and the text
    before the first row or after the last one are left to go on."""
    import re

    from . import parse as P
    from .samples.generate import variant
    saved = P.START
    P.START = re.compile(r"(?!x)x")       # matches nothing
    out = {}
    try:
        with tempfile.TemporaryDirectory() as td:
            for lay, want in (("lotus", True), ("lotus_even", True), ("peacock", False), ("heron", False)):
                c = {"statements": 0, "right_and_sure": 0, "right_not_sure": 0, "wrong_not_sure": 0,
                     "wrong_and_sure": 0, "expected": want}
                for seed in range(3000, 3000 + n):
                    tr = variant(lay, seed, td, plant_rate=0, first_short=seed % 2 == 0)
                    doc = R.read(Path(td) / tr["file"], tr["password"] or None)
                    t = propose(doc)
                    sure = P.wrap_seen(doc, t)
                    c["statements"] += 1
                    key = ("right" if t.desc_above == want else "wrong") + ("_and_sure" if sure is not None else "_not_sure")
                    c[key] += 1
                out[lay] = c
    finally:
        P.START = saved
    return out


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
            "split_rows": sum(r.get("split_rows", 0) for r in ok),
            "cross_rows": sum(r.get("cross_rows", 0) for r in ok),
            "cross_exact": sum(r.get("cross_exact", 0) for r in ok),
            "noted_rows": sum(r.get("noted_rows", 0) for r in ok),
            "empty_rows": sum(r.get("empty_rows", 0) for r in ok),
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
        from .samples.generate import EXTRA, LAYOUTS, variant
        main = [k for k in LAYOUTS if k not in EXTRA]
        with tempfile.TemporaryDirectory() as td:
            for k, lay in enumerate(main):
                # seeds as in the first report for the four layouts it had; the fifth gets its own range
                base = 1000 + 1000 * (k if lay != "lotus" else 10)
                for seed in range(base, base + variants):
                    short = lay == "lotus" and seed % 2 == 0
                    tr = variant(lay, seed, td, first_short=short)
                    tr["first_short"] = short
                    var_rows.append(measure(Path(td) / tr["file"], tr))
            for lay in EXTRA:
                for seed in range(2000, 2000 + variants):
                    tr = variant(lay, seed, td, plant_rate=0, first_short=lay == "lotus_even" and seed % 2 == 0)
                    stress_rows.append(measure(Path(td) / tr["file"], tr))
    wrap_probe = _wrap_without_words(variants) if variants else None
    today = date.today().isoformat()
    res = {"date": today, "version": __version__, "python": platform.python_version(), "machine": platform.platform(),
           "fixed": fixed, "fixed_total": _sum(fixed), "variants": var_rows,
           "variants_total": _sum(var_rows) if var_rows else None,
           "variants_by_layout": {lay: _sum([r for r in var_rows if r["layout"] == lay])
                                  for lay in sorted({r["layout"] for r in var_rows})},
           "stress": {lay: _sum([r for r in stress_rows if r["layout"] == lay])
                      for lay in sorted({r["layout"] for r in stress_rows})},
           "stress_rows": stress_rows, "wrap_without_words": wrap_probe, **extra}
    if stress_rows:
        from .samples.generate import EXTRA
        for lay, d in res["stress"].items():
            d["what"] = EXTRA[lay]
            rs = [r for r in stress_rows if r["layout"] == lay]
            d["wrong_fields"] = {f: sum(r["wrong_fields"].get(f, 0) for r in rs) for f in FIELDS}
    stem, k = f"{today}-evaluation", 1
    while (out / f"{stem}.md").exists() or (out / f"{stem}.json").exists():
        k += 1
        stem = f"{today}-evaluation-{k}"
    res["report"] = stem
    (out / f"{stem}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    (out / f"{stem}.md").write_text(markdown(res), encoding="utf-8")
    print(markdown(res))
    return res


def _cross(d: dict) -> str:
    if not d.get("cross_rows"):
        return "none"
    return f"{d['cross_exact']} of {d['cross_rows']} exactly right"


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
    planted_files = sum(1 for x in r["fixed"] if x["planted"])
    L += ["", f"Total: {f['rows_exact']} of {f['rows_truth']} rows exactly right (date, description, reference, "
              f"debit, credit, balance). {f['ties_out']} of {f['statements']} statements tie out; "
              f"{planted_files} has a planted wrong balance. Results right: {f['verdict_right']} of "
              f"{f['statements']}. Planted bad rows caught: {f['planted_caught']} of {f['planted']}. "
              f"Rows flagged that were not planted: {f['false_alarm_rows']}. Rows that cross a page break: "
              f"{_cross(f)}. Rows with a note to look over: {f['noted_rows']}. {f['seconds_per_page']} seconds per "
              "page (reading the PDF, finding the layout, rows and the check; pictures of the pages are not "
              "included).", ""]
    lot = [x for x in r["fixed"] if x["layout"] == "lotus"]
    if lot:
        L += [f"The lotus statement prints the date and amounts on the last line of each row. The rules set "
              f"'the description starts above the line with the amounts' {'on' if lot[0]['desc_above'] else 'OFF'} by "
              "themselves. "
              "Its first row fits on one line, so there is no text before the first row to give the layout away.",
              ""]
    L += [f"Through the app's own steps, which also draw a picture of every page: {r['app']['seconds_per_page']} "
          f"seconds per page ({r['app']['pages']} pages in {r['app']['seconds']} s).", "",
          f"Locked file: with no password the tool {r['password']['no password']}; with a wrong one it "
          f"{r['password']['wrong password']}.", ""]
    for s in r["scanned"]:
        L.append(f"Scanned copy {s['file']}: {s['pages']} pages, all without text: {s['all_pages_without_text']}. "
                 "The app says it cannot read scanned PDFs in version 0.1.")
    head = ("| Layout | Statements | Rows (known) | Rows exactly right | Result right | Planted caught | "
            "Rows flagged that were fine | Rows across a page break | Rows with a note | Seconds per page |")
    if r.get("variants_total"):
        v = r["variants_total"]
        L += ["", "## More invented statements", "",
              f"{v['statements']} more statements ({v['pages']} pages) from the sample maker with other seeds: other "
              "months, 20 to 80 rows, other descriptions and page breaks, and a planted wrong balance in about 30 "
              "percent of them. For lotus, every second statement has a first row that fits on one line.", "",
              head, "|---|---|---|---|---|---|---|---|---|---|"]
        for lay, d in list(r["variants_by_layout"].items()) + [("all", v)]:
            L.append(f"| {lay} | {d['statements']} | {d['rows_truth']} | {d['rows_exact']} | {d['verdict_right']} | "
                     f"{d['planted_caught']} of {d['planted']} | {d['false_alarm_rows']} | {_cross(d)} | "
                     f"{d['noted_rows']} | {d['seconds_per_page']} |")
        L += ["", "These are made by the same sample maker the reader was built against, so they test the rules on "
                  "new rows and page breaks, not on layouts the tool has never seen."]
    if r.get("stress"):
        L += ["", "## Two harder layouts", "",
              "| Layout | What is different | Statements | Rows exactly right | Wrong fields | Rows across a page break | Rows with a note | Result |",
              "|---|---|---|---|---|---|---|---|"]
        for lay, d in r["stress"].items():
            wf = ", ".join(f"{k} {n}" for k, n in d["wrong_fields"].items() if n) or "none"
            L.append(f"| {lay} | {d['what']} | {d['statements']} | {d['rows_exact']} of {d['rows_truth']} | {wf} | "
                     f"{_cross(d)} | {d['noted_rows']} | {d['ties_out']} of {d['statements']} tie out |")
        L += ["", "On a page with no headings the reader joins the text at the top of the page to the last row of "
                  "the page before, and marks that row 'Check this description, it crosses a page break', because "
                  "it cannot be sure. The proof checks money, not descriptions, so a wrong description never "
                  "changes the result."]
    if r.get("wrap_without_words"):
        L += ["", "## The wrap rule without its word list", "",
              "The rule that sets 'the description starts above the line with the amounts' looks at three things: "
              "text before the first row or after the last one, the space between rows, and the words narrations "
              "usually start with (UPI, NEFT, ATM and so on). Another bank's narrations may not start with those "
              "words. Here the word list is switched off, every second statement has a first row on one line, and "
              "nothing else changes.", "",
              "| Layout | Should be | Statements | Right, and sure | Right, not sure | Wrong, said not sure | Wrong, and sure |",
              "|---|---|---|---|---|---|---|"]
        for lay, c in r["wrap_without_words"].items():
            L.append(f"| {lay} | {'on' if c['expected'] else 'off'} | {c['statements']} | {c['right_and_sure']} | "
                     f"{c['right_not_sure']} | {c['wrong_not_sure']} | {c['wrong_and_sure']} |")
        L += ["", "When the rule is not sure, the columns screen says so and asks the person to check the switch "
                  "against the page. 'Wrong, and sure' is the case that would go unnoticed until someone reads the "
                  "descriptions."]
    return "\n".join(L) + "\n"
