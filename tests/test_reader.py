"""The reader on the invented sample statements, whose every row is known."""
import pytest

from bankledger import pdfread as R
from bankledger.check import prove
from bankledger.layout import propose, role_of
from bankledger.parse import parse



def sample_truth(truth, name):
    return next(s for s in truth["statements"] if s["file"] == name)

FIELDS = ("date", "description", "reference", "debit", "credit", "balance")
FILES = ["peacock_2026-10.pdf", "peacock_2026-11.pdf", "monsoon_2026-10_locked.pdf", "neem_2026-10.pdf",
         "kite_2026-10.pdf", "lotus_2026-10.pdf"]


def read_all(path, pw=None):
    doc = R.read(path, pw)
    t = propose(doc)
    p = parse(doc, t)
    return doc, t, p, prove(p)


@pytest.mark.parametrize("name", FILES)
def test_every_row_exact(samples, truth, name):
    tr = sample_truth(truth, name)
    doc, t, p, pr = read_all(samples / name, tr["password"] or None)
    assert len(p.rows) == len(tr["rows"])
    for want, got in zip(tr["rows"], p.rows):
        assert {f: want[f] for f in FIELDS} == {f: getattr(got, f) for f in FIELDS}
    planted = [i + 1 for i in tr["planted"]]
    assert [s["n"] for s in pr["rows"] if s["status"] == "fail"] == planted
    assert pr["verdict"] == ("fails" if planted else "ties")
    assert pr["closing_printed"] == tr["closing"] and pr["opening"] == tr["opening"]


def test_planted_row_is_explained(samples, truth):
    _, _, p, pr = read_all(samples / "neem_2026-10.pdf")
    bad = next(s for s in pr["rows"] if s["status"] == "fail")
    assert "printed balance on this row is wrong" in bad["reason"]
    # the closing balance still ties: only the printed balance on that one row is off
    assert next(c for c in pr["checks"] if c["key"] == "closing")["status"] == "ok"


def test_layouts_found(samples, truth):
    _, t, _, _ = read_all(samples / "kite_2026-10.pdf")
    assert t.date_fill == "cells" and t.date_format == "%d %b %Y"
    assert [c["role"] for c in t.columns] == ["date", "value_date", "description", "debit", "credit", "balance"]
    _, t, _, _ = read_all(samples / "peacock_2026-10.pdf")
    assert [c["label"] for c in t.columns][4:6] == ["Withdrawal Amt.", "Deposit Amt."]   # two-line headings joined
    _, t, p, _ = read_all(samples / "lotus_2026-10.pdf")
    assert t.desc_above is True                       # amounts on the last line of each row
    assert len(p.rows[0].description) < 30            # the first row fits on one line (the mixed case)
    _, t, _, _ = read_all(samples / "peacock_2026-10.pdf")
    assert t.desc_above is False
    _, t, _, pr = read_all(samples / "monsoon_2026-10_locked.pdf", "RAVI1507")
    assert [c["role"] for c in t.columns] == ["date", "description", "reference", "amount", "balance"]


def test_page_carries_checked(samples):
    _, _, _, pr = read_all(samples / "peacock_2026-10.pdf")
    c = next(c for c in pr["checks"] if c["key"] == "carry")
    assert c["status"] == "ok" and c["detail"].startswith("4 of 4")


def test_password(samples):
    assert R.is_locked(samples / "monsoon_2026-10_locked.pdf")
    assert not R.is_locked(samples / "neem_2026-10.pdf")
    with pytest.raises(R.NeedsPassword) as e:
        R.read(samples / "monsoon_2026-10_locked.pdf")
    assert not e.value.wrong
    with pytest.raises(R.NeedsPassword) as e:
        R.read(samples / "monsoon_2026-10_locked.pdf", "nope")
    assert e.value.wrong
    assert R.read(samples / "monsoon_2026-10_locked.pdf", "RAVI1507").encrypted


def test_scanned(samples):
    doc = R.read(samples / "scanned_peacock_2026-10.pdf")
    assert doc.scanned_pages == [1, 2, 3]


def test_not_a_pdf(tmp_path):
    p = tmp_path / "x.pdf"
    p.write_text("hello")
    with pytest.raises(R.ReadError):
        R.read(p)


@pytest.mark.parametrize("label,role", [("Txn Date", "date"), ("Value Dt", "value_date"), ("Withdrawal Amt.", "debit"),
                                        ("Deposit Amt.", "credit"), ("Amount (INR)", "amount"), ("Dr/Cr", "drcr"),
                                        ("Chq./Ref.No.", "reference"), ("Particulars", "description"),
                                        ("Closing Balance", "balance"), ("Transaction Details", "description"),
                                        ("Branch", "ignore")])
def test_heading_words(label, role):
    assert role_of(label) == role
