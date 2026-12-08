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


@pytest.mark.parametrize("layout", ["lotus", "lotus_even"])
def test_amounts_on_last_line(tmp_path, layout):
    """Descriptions printed above the line with the amounts: every description lands on its own row, also when
    the first row fits on one line and when there is no extra space between rows."""
    from bankledger.samples.generate import variant
    for seed in (601, 602, 603, 604):
        tr = variant(layout, seed, tmp_path, plant_rate=0, first_short=seed % 2 == 0)
        doc, t, p, pr = read_all(tmp_path / tr["file"])
        assert t.desc_above is True
        assert [{f: r[f] for f in FIELDS} for r in tr["rows"]] == [{f: getattr(r, f) for f in FIELDS} for r in p.rows]
        assert not any(c["key"] == "text_first" for c in pr["checks"])


def test_headings_on_first_page_only(tmp_path):
    """A description that crosses into a page without headings is joined, and that row says so."""
    from bankledger.samples.generate import variant
    from bankledger.parse import CROSS_NOTE
    for seed in (701, 702, 703):
        tr = variant("heron", seed, tmp_path, plant_rate=0)
        doc, t, p, pr = read_all(tmp_path / tr["file"])
        assert [{f: r[f] for f in FIELDS} for r in tr["rows"]] == [{f: getattr(r, f) for f in FIELDS} for r in p.rows]
        noted = [r.n for r in p.rows if r.note == CROSS_NOTE]
        crossing = [r.n for r in p.rows if len({s[0] for s in r.spans}) > 1]
        assert noted == crossing and len(noted) == tr["split_rows"]
        if noted:
            assert any(c["key"] == "descriptions" for c in pr["checks"])
            assert pr["verdict"] == "ties"          # a note does not block


def test_bundled_samples_are_reproducible(tmp_path, samples, truth):
    """The shipped samples are what the sample maker makes: the same words in the same places on every page.
    (Bytes differ between reportlab versions, so words and positions are compared, not files.)"""
    from bankledger.samples.generate import generate
    generate(tmp_path)
    pw = {s["file"]: s["password"] or None for s in truth["statements"]}
    for f in samples.glob("*.pdf"):
        a, b = R.read(f, pw.get(f.name)), R.read(tmp_path / f.name, pw.get(f.name))
        assert len(a.pages) == len(b.pages), f.name
        for pa, pb in zip(a.pages, b.pages):
            assert [(w.text, round(w.x0), round(w.top)) for w in pa.words] == \
                [(w.text, round(w.x0), round(w.top)) for w in pb.words], f.name
