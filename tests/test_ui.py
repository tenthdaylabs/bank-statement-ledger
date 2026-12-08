"""The real page in a headless browser: the whole job on the sample statements. Skipped when Playwright or its
Chromium is not installed (pip install playwright; python -m playwright install chromium)."""
import pytest

from bankledger.app import serve
from bankledger.store import Store

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture()
def page(tmp_path):
    store = Store(tmp_path / "data")
    srv, url = serve(store, 0, False, block=False)
    try:
        pw = sync_api.sync_playwright().start()
        browser = pw.chromium.launch()
    except Exception as e:  # noqa: BLE001
        srv.shutdown()
        pytest.skip(f"no headless browser here: {e}")
    pg = browser.new_page(viewport={"width": 1080, "height": 1400}, bypass_csp=True)
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    yield pg, url, store, errors
    browser.close()
    pw.stop()
    srv.shutdown()
    srv.server_close()


def add_account(pg, url, name, bank, last4=""):
    pg.goto(url + "#/new")
    pg.fill("#name", name)
    pg.fill("#bank", bank)
    pg.fill("#last4", last4)
    pg.click("#save")
    pg.wait_for_selector("#dz input", state="attached")


def test_whole_job_in_the_browser(page, samples):
    pg, url, store, errors = page
    pg.goto(url)
    pg.wait_for_selector("text=Turn bank statement PDFs into a ledger")
    add_account(pg, url, "Tamarind Lane current account", "Peacock Sample Bank", "4471")

    # first month: the columns screen, on the real page
    pg.set_input_files("#dz input", str(samples / "peacock_2026-10.pdf"))
    pg.wait_for_selector("text=Check the columns")
    pg.wait_for_selector("#prev .verdict.ties")
    assert pg.locator(".band").count() == 7 and pg.locator(".edge").count() == 6
    assert "65" in pg.inner_text("#prev .bigline")
    # move the Withdrawal/Deposit edge onto the withdrawal numbers: the proof breaks at once
    x = pg.locator(".edge").nth(4).bounding_box()["x"] + 7
    y = pg.locator("#pb").bounding_box()["y"] + 160
    pg.mouse.move(x, y)
    pg.mouse.down()
    pg.mouse.move(x - 60, y, steps=8)
    pg.mouse.up()
    pg.wait_for_selector("#prev .verdict.fails")
    pg.mouse.move(x - 60, y)
    pg.mouse.down()
    pg.mouse.move(x, y, steps=8)
    pg.mouse.up()
    pg.wait_for_selector("#prev .verdict.ties")
    pg.click("#ok")
    pg.wait_for_selector(".rowh .verdict.ties")
    assert "October 2026" in pg.inner_text("h1")

    # second month: no setup
    pg.goto(url + "#/a/tamarind-lane-current-account")
    pg.set_input_files("#dz input", str(samples / "peacock_2026-11.pdf"))
    pg.wait_for_selector("text=November 2026")
    assert "Follows on from the last statement" in pg.inner_text(".proof")

    # locked statement: wrong password, then the right one
    add_account(pg, url, "Ravi savings", "Monsoon Sample Bank")
    pg.set_input_files("#dz input", str(samples / "monsoon_2026-10_locked.pdf"))
    pg.wait_for_selector("#pw0")
    pg.fill("#pw0", "wrong")
    pg.press("#pw0", "Enter")
    pg.wait_for_selector("text=That password did not open the file")
    pg.fill("#pw0", "RAVI1507")
    pg.press("#pw0", "Enter")
    pg.wait_for_selector("#prev .verdict.ties")
    pg.click("#ok")
    pg.wait_for_selector(".rowh .verdict.ties")

    # the planted row: shown with its picture, exports stopped until asked
    add_account(pg, url, "Sunrise Tiffin Centre", "Neem Tree Sample Bank", "2265")
    pg.set_input_files("#dz input", str(samples / "neem_2026-10.pdf"))
    pg.wait_for_selector("#prev .verdict.fails")
    pg.click("#ok")
    pg.wait_for_selector(".rowh .verdict.fails")
    assert "Row 24" in pg.inner_text(".failcard h3")
    pg.wait_for_function("document.querySelector('.failcard img').naturalWidth > 100")
    assert pg.locator(".xb[data-k=xlsx]").is_disabled()
    pg.check("#withf")
    with pg.expect_download() as dl:
        pg.click(".xb[data-k=xlsx]")
        pg.wait_for_selector("#xf a.new")
        pg.click("#xf a.new")
    assert "with-failures-marked" in dl.value.suggested_filename

    # a scanned copy gets a plain message
    pg.goto(url + "#/a/tamarind-lane-current-account")
    pg.set_input_files("#dz input", str(samples / "scanned_peacock_2026-10.pdf"))
    pg.wait_for_selector("text=looks like a scanned paper statement")
    pg.goto(url)
    pg.wait_for_selector(".acct")
    assert pg.locator(".acct").count() == 3
    assert errors == []


def test_description_switch_and_notes(page, samples, tmp_path):
    pg, url, store, errors = page
    add_account(pg, url, "Green Chilli Caterers", "Lotus Pond Sample Bank")
    pg.set_input_files("#dz input", str(samples / "lotus_2026-10.pdf"))
    pg.wait_for_selector("#prev .verdict.ties")
    assert pg.is_checked("#dabove")                      # set by itself for this bank
    first = pg.inner_text("#prev table tr:nth-child(3) td:nth-child(2)")
    pg.click("label:has(#dabove)")
    pg.wait_for_function(f"!document.querySelector('#prev').innerText.includes({first!r})")
    pg.click("label:has(#dabove)")
    pg.wait_for_function(f"document.querySelector('#prev').innerText.includes({first!r})")
    pg.click("#ok")
    pg.wait_for_selector(".rowh .verdict.ties")
    assert "does not check descriptions" in pg.inner_text(".proof")

    # headings on the first page only: the row that crosses a page carries a visible note
    pytest.importorskip("reportlab")
    from bankledger.samples.generate import variant
    tr = next(t for t in (variant("heron", seed, tmp_path, plant_rate=0) for seed in range(700, 720))
              if t["split_rows"] >= 1)
    add_account(pg, url, "Heron test", "Heron Sample Bank")
    pg.set_input_files("#dz input", str(tmp_path / tr["file"]))
    pg.wait_for_selector("#prev .verdict")
    pg.click("#ok")
    pg.wait_for_selector(".rowh .verdict.ties")
    pg.click(".tab[data-f=note]")
    pg.wait_for_selector(".rnote")
    assert "crosses a page break" in pg.inner_text("#rows")
    assert errors == []
