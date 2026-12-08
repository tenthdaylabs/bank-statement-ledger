"""The proof. Opening balance plus credits minus debits must equal the closing balance, and every row's printed
balance must follow from the row before it. All sums are in whole paise, so there is no rounding.

When one row fails, the next row tells us more:
- if the next row carries on from the balance this row should have had, the balance printed on this row is wrong
  (a typing slip on the statement, or a misread digit);
- if the next row carries on from the printed balance, an amount on this row is wrong or a row is missing just
  before it.
Either way the row is shown with a picture of that part of the page.
"""
from __future__ import annotations

from .amounts import indian
from .parse import Found, Parsed


def _at(r) -> tuple[int, float]:
    """Where a row's amounts are: the first part of the row on the page that has its amounts (a row whose
    description starts on the page before has its amounts on the later page)."""
    sp = next((x for x in r.spans if x[0] == r.page), None)
    return _pos(r.page, sp[1] if sp else (r.spans[0][1] if r.spans else 0.0))


def _pos(page: int, top: float) -> tuple[int, float]:
    return (page, top)


def _check(key: str, title: str, status: str, detail: str, **extra) -> dict:
    return {"key": key, "title": title, "status": status, "detail": detail, **extra}


def prove(p: Parsed, prev_closing: int | None = None, prev_label: str = "", expected_last4: str = "") -> dict:
    rows = p.rows
    checks: list[dict] = []
    row_status: list[dict] = []
    if p.scanned_pages:
        pages = ", ".join(str(n) for n in p.scanned_pages)
        checks.append(_check("scanned", "Every page has text", "fail",
                             f"Page {pages} has no text in it (it looks scanned). Version 0.1 cannot read scanned "
                             "pages, so rows on them are missing."))
    if not rows:
        checks.append(_check("rows", "Rows were found", "fail", "No rows were read with this layout."))
        return {"verdict": "fails", "checks": checks, "rows": [], "opening": None, "closing_printed": None,
                "closing_computed": None, "credits": 0, "debits": 0, "n_credits": 0, "n_debits": 0,
                "rows_ok": 0, "rows_failed": 0, "rows_unchecked": 0}

    first = _at(rows[0])
    last = _at(rows[-1])

    # opening balance
    opens = [f for f in p.found if (f.kind == "opening" and f.where == "summary") or
             (f.where == "table" and f.kind == "open" and _pos(f.page, f.top) < first)]
    opening, open_src = None, ""
    if opens:
        opening = opens[0].value
        open_src = _where(opens[0], "Opening balance")
        vals = sorted({f.value for f in opens})
        if len(vals) > 1:
            checks.append(_check("opening", "Opening balance printed once", "fail",
                                 "The opening balance is printed as different amounts: " +
                                 ", ".join(indian(v) for v in vals) + "."))
    elif rows[0].balance is not None:
        opening = rows[0].balance - rows[0].credit + rows[0].debit
        open_src = "Not printed. Worked out from the first row, so the first row cannot be checked on its own."

    # closing balance
    closes = [f for f in p.found if (f.kind == "closing" and f.where == "summary") or
              (f.where == "table" and f.kind == "close") or
              (f.where == "table" and f.kind == "carry" and _pos(f.page, f.top) > last and f.page == p.pages)]
    closing_printed, close_src = None, ""
    if closes:
        closing_printed = closes[-1].value
        close_src = _where(closes[-1], "Closing balance")
        vals = sorted({f.value for f in closes})
        if len(vals) > 1:
            checks.append(_check("closing_once", "Closing balance printed once", "fail",
                                 "The closing balance is printed as different amounts: " +
                                 ", ".join(indian(v) for v in vals) + "."))

    credits = sum(r.credit for r in rows)
    debits = sum(r.debit for r in rows)
    n_cr = sum(1 for r in rows if r.credit)
    n_dr = sum(1 for r in rows if r.debit)
    computed = opening + credits - debits if opening is not None else None

    # every row against the one before
    running = opening
    ok = failed = unchecked = 0
    for i, r in enumerate(rows):
        exp = running + r.credit - r.debit if running is not None else None
        st = {"n": r.n, "status": "ok", "expected": exp, "reason": ""}
        if r.debit and r.credit:
            st.update(status="fail", reason="This row has both a debit and a credit. Check the columns.")
        if r.balance is None or exp is None:
            if st["status"] != "fail":
                st["status"] = "unchecked"
                st["reason"] = "No balance printed on this row." if r.balance is None else "No opening balance."
            running = exp if r.balance is None else r.balance
        elif r.balance == exp and st["status"] == "ok":
            running = r.balance
        else:
            diff = r.balance - exp if exp is not None else 0
            nxt = rows[i + 1] if i + 1 < len(rows) else None
            st["status"] = "fail"
            st["printed"] = r.balance
            st["difference"] = diff
            follows_expected = nxt is not None and nxt.balance is not None and \
                nxt.balance == exp + nxt.credit - nxt.debit
            follows_printed = nxt is not None and nxt.balance is not None and \
                nxt.balance == r.balance + nxt.credit - nxt.debit
            if st["reason"]:
                running = r.balance
            elif follows_expected:
                st["reason"] = (f"The balance printed here is {indian(r.balance)}, but the row before and this row's "
                                f"amount give {indian(exp)} (off by {indian(abs(diff))}). The next row carries on "
                                f"from {indian(exp)}, so the printed balance on this row is wrong.")
                running = exp
            elif follows_printed or nxt is None:
                st["reason"] = (f"The balance printed here is {indian(r.balance)}, but the row before and this row's "
                                f"amount give {indian(exp)} (off by {indian(abs(diff))}). An amount on this row was "
                                "read wrong, or a row just before it is missing.")
                running = r.balance
            else:
                st["reason"] = (f"The balance printed here is {indian(r.balance)}, but the row before and this row's "
                                f"amount give {indian(exp)} (off by {indian(abs(diff))}).")
                running = r.balance
        if st["status"] == "ok":
            ok += 1
        elif st["status"] == "fail":
            failed += 1
        else:
            unchecked += 1
        if not r.date:
            st["status"] = "fail"
            st["reason"] = (st["reason"] + " " if st["reason"] else "") + "No date was found for this row."
        row_status.append(st)
    failed = sum(1 for s in row_status if s["status"] == "fail")
    ok = sum(1 for s in row_status if s["status"] == "ok")

    checks.insert(0, _check(
        "rows_chain", "Every row's running balance", "fail" if failed else ("ok" if ok else "missing"),
        (f"{ok} of {len(rows)} rows agree with the balance before them." +
         (f" {failed} do not." if failed else "") + (f" {unchecked} have no balance to check." if unchecked else ""))))

    if closing_printed is None:
        checks.insert(0, _check("closing", "Opening + credits - debits = closing", "missing",
                                "No closing balance is printed, so the total cannot be proved. "
                                f"Worked out closing: {indian(computed)}." if computed is not None else
                                "No closing balance is printed."))
    else:
        tie = computed is not None and computed == closing_printed
        checks.insert(0, _check(
            "closing", "Opening + credits - debits = closing", "ok" if tie else "fail",
            (f"{indian(opening)} + {indian(credits)} - {indian(debits)} = {indian(computed)}. "
             f"Printed closing balance: {indian(closing_printed)}." +
             ("" if tie else f" Off by {indian(abs((computed or 0) - closing_printed))}."))))
    if not opens:
        checks.append(_check("opening_printed", "Opening balance printed", "missing", open_src or
                             "No opening balance was found."))

    tot = {f.kind: f for f in p.found if f.kind in ("debits", "credits") and f.where == "summary"}
    for kind, words, val in (("debits", "Total debits printed", debits), ("credits", "Total credits printed", credits)):
        f = tot.get(kind)
        if f:
            good = f.value == val
            checks.append(_check(kind, words, "ok" if good else "fail",
                                 f"Printed {indian(f.value)}, rows add up to {indian(val)}." +
                                 ("" if good else f" Off by {indian(abs(f.value - val))}.")))

    # balances carried and brought forward at page breaks
    carries = [f for f in p.found if f.where == "table" and f.kind in ("carry", "open") and _pos(f.page, f.top) > first]
    bad = []
    for f in carries:
        before = [r for r in rows if _at(r) < _pos(f.page, f.top)]
        if before and before[-1].balance is not None and before[-1].balance != f.value:
            bad.append(f"page {f.page}: {indian(f.value)} against {indian(before[-1].balance)}")
    if carries:
        checks.append(_check("carry", "Balances carried between pages", "fail" if bad else "ok",
                             (f"{len(carries) - len(bad)} of {len(carries)} agree." +
                              (" Do not agree: " + "; ".join(bad) + "." if bad else ""))))

    if prev_closing is not None and opening is not None:
        same = prev_closing == opening
        checks.append(_check("follows", "Follows on from the last statement", "ok" if same else "warn",
                             (f"Opening {indian(opening)} equals the closing balance of {prev_label}." if same else
                              f"Opening {indian(opening)} is not the closing balance of {prev_label} "
                              f"({indian(prev_closing)}). A statement may be missing between them.")))
    if expected_last4 and p.account_last4 and expected_last4 != p.account_last4:
        checks.append(_check("account", "Same account", "warn",
                             f"This statement is for an account ending {p.account_last4}, but this bank account "
                             f"was saved as ending {expected_last4}. Check that it is the right statement."))
    money_lines = [u for u in p.unread if u.get("kind") != "text"]
    text_lines = [u for u in p.unread if u.get("kind") == "text"]
    if money_lines:
        checks.append(_check("unread", "Every line with an amount was used", "warn",
                             f"{len(money_lines)} line(s) with an amount under the headings were not read as rows: " +
                             "; ".join(f"page {u['page']}: {u['text'][:70]}" for u in money_lines[:4]),
                             lines=money_lines))
    if text_lines:
        checks.append(_check("text_first", "Every line of text belongs to a row", "warn",
                             f"{len(text_lines)} line(s) of description text were not joined to any row "
                             f"(page {text_lines[0]['page']}: {text_lines[0]['text'][:60]}). If this bank prints "
                             "the amounts on the last line of each row, or on the first, the switch 'The description "
                             "starts above the line with the amounts' in the layout may be the wrong way round. "
                             "Amounts and balances are still checked. Compare a few descriptions with the PDF.",
                             lines=text_lines))
    noted = [r for r in rows if r.note]
    if noted:
        groups: dict[str, list[int]] = {}
        for r in noted:
            groups.setdefault(r.note, []).append(r.n)
        parts = []
        for note, ns in groups.items():
            shown = ", ".join(map(str, ns[:8])) + (" and more" if len(ns) > 8 else "")
            parts.append(f"{'Rows' if len(ns) > 1 else 'Row'} {shown}: {note[0].lower() + note[1:]}")
        checks.append(_check("descriptions", "Descriptions to look over", "warn", " ".join(parts),
                             rows=[r.n for r in noted]))
    no_date = [r.n for r in rows if not r.date]
    if no_date:
        checks.append(_check("dates", "Every row has a date", "fail",
                             f"{len(no_date)} row(s) have no date: row " + ", ".join(map(str, no_date[:10])) + "."))

    fails = any(c["status"] == "fail" for c in checks)
    partial = any(c["status"] == "missing" for c in checks)
    verdict = "fails" if fails else ("partial" if partial else "ties")
    return {"verdict": verdict, "checks": checks, "rows": row_status, "opening": opening, "opening_source": open_src,
            "closing_printed": closing_printed, "closing_source": close_src, "closing_computed": computed,
            "credits": credits, "debits": debits, "n_credits": n_cr, "n_debits": n_dr,
            "rows_ok": ok, "rows_failed": failed, "rows_unchecked": unchecked}


def _where(f: Found, name: str) -> str:
    place = "in the summary" if f.where == "summary" else "as a line in the table"
    return f"{name} printed {place} on page {f.page}."


VERDICT_WORDS = {
    "ties": "Ties out",
    "partial": "Partly checked",
    "fails": "Does not tie out",
}
