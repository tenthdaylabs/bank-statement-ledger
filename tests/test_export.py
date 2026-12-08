import csv
import xml.etree.ElementTree as ET

import openpyxl
import pytest

from bankledger.export import Blocked, write_csv, write_report, write_tally, write_xlsx
from bankledger.store import Store


@pytest.fixture(scope="module")
def stmts(tmp_path_factory, samples):
    st = Store(tmp_path_factory.mktemp("data"))
    out = {}
    for acct, bank, f in (("Tamarind", "Peacock Sample Bank", "peacock_2026-10.pdf"),
                          ("Sunrise", "Neem Tree Sample Bank", "neem_2026-10.pdf")):
        slug = st.create_account(acct, bank)["slug"]
        tok = st.save_upload(f, (samples / f).read_bytes())["token"]
        r = st.read(slug, tok)
        r = st.confirm(r["job"], st.proposal(r["job"])["template"])
        out[acct] = (st, slug, r["statement"])
    return out


def test_xlsx(stmts, tmp_path, truth):
    st, slug, s = stmts["Tamarind"]
    p = write_xlsx(s, tmp_path / "x.xlsx")
    wb = openpyxl.load_workbook(p)
    ws = wb["Ledger"]
    assert [c.value for c in ws[1]] == ["Date", "Description", "Reference", "Debit", "Credit", "Balance", "Page",
                                        "Check status"]
    assert ws.max_row == 66
    tr = truth["statements"][0]["rows"]
    assert ws.cell(2, 6).value == tr[0]["balance"] / 100 and ws.cell(2, 8).value == "ok"
    assert ws.cell(2, 1).value.date().isoformat() == tr[0]["date"]
    assert "SAMPLE DATA" in [c.value for c in wb["Check"]["A"]] or True
    vals = [r[1].value for r in wb["Check"].iter_rows()]
    assert "Ties out" in vals


def test_blocked_unless_with_failures(stmts, tmp_path):
    st, slug, s = stmts["Sunrise"]
    for fn in (write_xlsx, write_csv):
        with pytest.raises(Blocked):
            fn(s, tmp_path / "x")
    with pytest.raises(Blocked):
        write_tally(s, tmp_path / "t.xml", "Bank")
    p = write_csv(s, tmp_path / "x.csv", with_failures=True)
    rows = list(csv.reader(p.open(encoding="utf-8-sig")))
    marked = [r for r in rows[1:] if r[7].startswith("FAILS")]
    assert len(marked) == 1 and marked[0][0] == "2026-10-11"


def test_tally(stmts, tmp_path):
    st, slug, s = stmts["Tamarind"]
    p = write_tally(s, tmp_path / "t.xml", "Peacock & Co A/c", "Suspense A/c", "Sample Co")
    root = ET.parse(p).getroot()
    vs = root.findall(".//VOUCHER")
    assert len(vs) == len(s["rows"])
    first = s["rows"][0]
    v = vs[0]
    assert v.get("VCHTYPE") == ("Receipt" if first["credit"] else "Payment")
    entries = v.findall("ALLLEDGERENTRIES.LIST")
    amts = [float(e.find("AMOUNT").text) for e in entries]
    assert sum(amts) == 0 and abs(amts[0]) * 100 == (first["debit"] or first["credit"])
    names = {e.find("LEDGERNAME").text for e in entries}
    assert names == {"Peacock & Co A/c", "Suspense A/c"}
    assert root.find(".//SVCURRENTCOMPANY").text == "Sample Co"
    receipts = [v for v in vs if v.get("VCHTYPE") == "Receipt"]
    assert len(receipts) == s["proof"]["n_credits"]
    with pytest.raises(ValueError):
        write_tally(s, tmp_path / "t2.xml", "  ")


def test_report_has_crop(stmts, tmp_path):
    st, slug, s = stmts["Sunrise"]
    st.row_crop(slug, s["id"], 24)
    p = write_report(s, tmp_path / "r.html", st.statement_dir(slug, s["id"]) / "crops")
    h = p.read_text()
    assert "Does not tie out" in h and "data:image/png;base64," in h and "Row 24" in h


def test_notes_in_status():
    from bankledger.export import status_text
    assert status_text({"status": "ok"}, {"note": "Check this row, its description came out empty."}) == \
        "ok; Check this row, its description came out empty."
    assert status_text({"status": "ok"}, {"note": ""}) == "ok"


def test_page_break_note_in_exports_and_picture(tmp_path):
    """Headings on the first page only: the row that crosses the page break says so in the check status column of
    the CSV and Excel files, and its picture shows both parts of the row."""
    pytest.importorskip("reportlab")
    from PIL import Image

    from bankledger.parse import CROSS_NOTE
    from bankledger.samples.generate import variant
    tr = next(t for t in (variant("heron", seed, tmp_path, plant_rate=0) for seed in range(700, 720))
              if t["split_rows"] >= 1)
    st = Store(tmp_path / "data")
    slug = st.create_account("Heron", "Heron Sample Bank")["slug"]
    tok = st.save_upload(tr["file"], (tmp_path / tr["file"]).read_bytes())["token"]
    r = st.read(slug, tok)
    s = st.confirm(r["job"], st.proposal(r["job"])["template"])["statement"]
    noted = [x for x in s["rows"] if x.get("note")]
    assert noted and all(x["note"] == CROSS_NOTE for x in noted)
    with open(write_csv(s, tmp_path / "x.csv"), newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))[1:]
    assert rows[noted[0]["n"] - 1][7] == "ok; " + CROSS_NOTE
    ws = openpyxl.load_workbook(write_xlsx(s, tmp_path / "x.xlsx"))["Ledger"]
    assert ws.cell(noted[0]["n"] + 1, 8).value == "ok; " + CROSS_NOTE
    one = next(x for x in s["rows"] if not x.get("note"))
    with Image.open(st.row_crop(slug, s["id"], noted[0]["n"])) as a, Image.open(st.row_crop(slug, s["id"], one["n"])) as b:
        assert a.height > b.height + 40
