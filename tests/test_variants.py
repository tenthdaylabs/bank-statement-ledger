"""More invented statements from the sample maker (needs reportlab), and a layout 0.1 does not handle."""
import pytest

from bankledger import pdfread as R
from bankledger.check import prove
from bankledger.layout import propose
from bankledger.parse import parse

FIELDS = ("date", "description", "reference", "debit", "credit", "balance")


def read_all(path, pw=None):
    doc = R.read(path, pw)
    t = propose(doc)
    p = parse(doc, t)
    return doc, t, p, prove(p)


reportlab = pytest.importorskip("reportlab")


@pytest.mark.parametrize("layout", ["peacock", "monsoon", "neem", "kite"])
def test_more_variants(tmp_path, layout):
    from bankledger.samples.generate import variant
    for seed in (501, 502, 503):
        tr = variant(layout, seed, tmp_path, plant_rate=0.5)
        doc, t, p, pr = read_all(tmp_path / tr["file"], tr["password"] or None)
        assert [{f: r[f] for f in FIELDS} for r in tr["rows"]] == [{f: getattr(r, f) for f in FIELDS} for r in p.rows]
        assert [s["n"] for s in pr["rows"] if s["status"] == "fail"] == [i + 1 for i in tr["planted"]]


def test_amounts_on_last_line_is_warned(tmp_path):
    """A layout 0.1 does not handle: the amounts and balances are still right and checked, the descriptions are off,
    and the person is warned."""
    from bankledger.samples.generate import variant
    tr = variant("lotus", 2000, tmp_path, plant_rate=0)
    doc, t, p, pr = read_all(tmp_path / tr["file"])
    assert [(r["debit"], r["credit"], r["balance"]) for r in tr["rows"]] == [(r.debit, r.credit, r.balance) for r in p.rows]
    assert any(c["key"] == "text_first" for c in pr["checks"])


def test_bundled_samples_are_reproducible(tmp_path, samples):
    from bankledger.samples.generate import generate
    generate(tmp_path)
    for f in samples.glob("*.pdf"):
        assert (tmp_path / f.name).read_bytes() == f.read_bytes(), f.name
