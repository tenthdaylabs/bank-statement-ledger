"""The proof on hand-made rows."""
from bankledger.check import prove
from bankledger.parse import Found, Parsed, Row


def mk(rows, found=(), pages=1):
    rs = [Row(i + 1, "2026-10-%02d" % (i + 1), "", f"row {i + 1}", "", d, c, b, 1, [[1, 100 + 12 * i, 108 + 12 * i]])
          for i, (d, c, b) in enumerate(rows)]
    return Parsed(rs, list(found), [], [], pages, [1], [], "", 30, 560)


OPEN = Found("opening", 100000, 1, 50, "summary", "Opening Balance")


def close(v):
    return Found("closing", v, 1, 60, "summary", "Closing Balance")


def test_ties():
    pr = prove(mk([(0, 5000, 105000), (2000, 0, 103000)], [OPEN, close(103000)]))
    assert pr["verdict"] == "ties" and pr["rows_ok"] == 2 and pr["closing_computed"] == 103000


def test_printed_balance_typo():
    pr = prove(mk([(0, 5000, 105000), (2000, 0, 130000), (1000, 0, 102000)], [OPEN, close(102000)]))
    assert pr["verdict"] == "fails"
    assert [s["status"] for s in pr["rows"]] == ["ok", "fail", "ok"]
    assert "printed balance on this row is wrong" in pr["rows"][1]["reason"]


def test_missing_row():
    # a row of 3000 out was lost between row 1 and row 2: row 2 fails, the rest follow it, the total fails
    pr = prove(mk([(0, 5000, 105000), (2000, 0, 100000), (1000, 0, 99000)], [OPEN, close(99000)]))
    assert [s["status"] for s in pr["rows"]] == ["ok", "fail", "ok"]
    assert "missing" in pr["rows"][1]["reason"]
    assert next(c for c in pr["checks"] if c["key"] == "closing")["status"] == "fail"


def test_no_closing_is_partial():
    pr = prove(mk([(0, 5000, 105000)], [OPEN]))
    assert pr["verdict"] == "partial"


def test_no_opening_worked_out():
    pr = prove(mk([(0, 5000, 105000), (2000, 0, 103000)], [close(103000)]))
    assert pr["opening"] == 100000 and pr["verdict"] == "partial"
    assert "Worked out from the first row" in pr["opening_source"]


def test_opening_printed_twice_differently():
    pr = prove(mk([(0, 5000, 105000)], [OPEN, Found("open", 90000, 1, 80, "table", "B/F"), close(105000)]))
    assert any(c["key"] == "opening" and c["status"] == "fail" for c in pr["checks"])


def test_follows_previous_and_account():
    p = mk([(0, 5000, 105000)], [OPEN, close(105000)])
    p.account_last4 = "1111"
    pr = prove(p, prev_closing=99000, prev_label="September", expected_last4="2222")
    keys = {c["key"]: c["status"] for c in pr["checks"]}
    assert keys["follows"] == "warn" and keys["account"] == "warn"
    assert pr["verdict"] == "ties"     # warnings do not block


def test_both_debit_and_credit_fails():
    pr = prove(mk([(100, 5000, 104900)], [OPEN, close(104900)]))
    assert pr["rows"][0]["status"] == "fail"


def test_no_rows():
    assert prove(mk([]))["verdict"] == "fails"


def test_empty_description_is_marked():
    from bankledger.layout import propose
    from bankledger.parse import EMPTY_NOTE, parse
    from bankledger.pdfread import Doc, Page, Word

    def line(top, items):
        return [Word(t, x, x + 6 * len(t), top, top + 8) for x, t in items]
    words = line(100, [(36, "Date"), (100, "Narration"), (350, "Debit"), (420, "Credit"), (500, "Balance")])
    words += line(112, [(36, "01/10/2026"), (100, "UPI/123/Kiran"), (340, "100.00"), (500, "900.00")])
    words += line(124, [(36, "02/10/2026"), (340, "50.00"), (500, "850.00")])
    doc = Doc("x.pdf", "0", [Page(1, 595, 842, words)])
    p = parse(doc, propose(doc))
    assert [r.note for r in p.rows] == ["", EMPTY_NOTE]
    assert next(c for c in prove(p)["checks"] if c["key"] == "descriptions")["status"] == "warn"
