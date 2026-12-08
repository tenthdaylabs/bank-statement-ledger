"""The browser app's server, end to end over HTTP, on a temporary data folder."""
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from bankledger.app import serve
from bankledger.store import Store


class App:
    def __init__(self, url):
        self.url = url

    def req(self, path, body=None, raw=None, headers=None):
        h = {"X-Bankledger": "1", **(headers or {})}
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        r = urllib.request.Request(self.url + path, data=data, headers=h, method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(r, timeout=60) as resp:
                b = resp.read()
                return resp.status, (json.loads(b) if resp.headers.get_content_type() == "application/json" else b)
        except urllib.error.HTTPError as e:
            b = e.read()
            try:
                return e.code, json.loads(b)
            except ValueError:
                return e.code, b

    def upload(self, path):
        p = Path(path)
        code, r = self.req("api/upload", raw=p.read_bytes(), headers={"X-Filename": p.name})
        assert code == 200, r
        return r["token"]

    def account(self, name, bank, last4=""):
        code, a = self.req("api/accounts", {"name": name, "bank": bank, "last4": last4})
        assert code == 200, a
        return a["slug"]

    def read(self, slug, path, password=None):
        return self.req(f"api/accounts/{slug}/read", {"token": self.upload(path), "password": password})


@pytest.fixture()
def app(tmp_path):
    store = Store(tmp_path / "data")
    srv, url = serve(store, 0, False, block=False)
    yield App(url), store
    srv.shutdown()
    srv.server_close()


def setup_and_confirm(a, slug, path, password=None):
    code, r = a.read(slug, path, password)
    assert code == 200 and r["status"] == "setup", r
    code, p = a.req(f"api/jobs/{r['job']}")
    assert code == 200 and p["problems"] == []
    code, d = a.req(f"api/jobs/{r['job']}/confirm", {"template": p["template"], "name": "Test layout"})
    assert code == 200, d
    return d


def test_pages_and_static(app):
    a, store = app
    code, body = a.req("")
    assert code == 200 and b"Bank statement ledger" in body
    for f in ("static/app.js", "static/style.css", "static/fonts/archivo-latin-400-normal.woff2"):
        assert a.req(f)[0] == 200
    assert a.req("static/../app.py")[0] == 404
    code, info = a.req("api/info")
    assert info["version"] and "balance" in info["roles"]


def test_two_months_second_needs_no_setup(app, samples):
    a, store = app
    slug = a.account("Tamarind current", "Peacock Sample Bank", "4471")
    d = setup_and_confirm(a, slug, samples / "peacock_2026-10.pdf")
    assert d["statement"]["proof"]["verdict"] == "ties"
    code, r = a.read(slug, samples / "peacock_2026-11.pdf")
    assert r["status"] == "done" and r["how"] == "known"
    follows = next(c for c in r["statement"]["proof"]["checks"] if c["key"] == "follows")
    assert follows["status"] == "ok"
    code, info = a.req(f"api/accounts/{slug}")
    assert [s["period_from"] for s in info["statements"]] == ["2026-10-01", "2026-11-01"]
    assert info["statements"][1]["follows"] is True and info["layout"]["name"] == "Test layout"
    assert info["sample"] is True       # it was a sample file


def test_password_flow_and_never_stored(app, samples, tmp_path):
    a, store = app
    slug = a.account("Ravi savings", "Monsoon Sample Bank")
    tok = a.upload(samples / "monsoon_2026-10_locked.pdf")
    assert a.req(f"api/accounts/{slug}/read", {"token": tok})[1]["status"] == "password"
    assert a.req(f"api/accounts/{slug}/read", {"token": tok, "password": "wrong"})[1]["status"] == "wrong_password"
    r = a.req(f"api/accounts/{slug}/read", {"token": tok, "password": "RAVI1507"})[1]
    assert r["status"] == "setup"
    code, p = a.req(f"api/jobs/{r['job']}")
    a.req(f"api/jobs/{r['job']}/confirm", {"template": p["template"]})
    for f in store.root.rglob("*"):
        if f.is_file() and f.name != "source.pdf":
            assert b"RAVI1507" not in f.read_bytes(), f
    # the stored copy is still locked
    src = next(store.root.rglob("source.pdf"))
    from bankledger.pdfread import is_locked
    assert is_locked(src)


def test_planted_row_blocks_export(app, samples):
    a, store = app
    slug = a.account("Sunrise", "Neem Tree Sample Bank", "2265")
    d = setup_and_confirm(a, slug, samples / "neem_2026-10.pdf")
    s = d["statement"]
    assert s["proof"]["verdict"] == "fails"
    sid = s["id"]
    code, r = a.req(f"api/accounts/{slug}/statements/{sid}/export", {"kind": "xlsx"})
    assert code == 409 and "does not tie out" in r["error"]
    code, r = a.req(f"api/accounts/{slug}/statements/{sid}/export", {"kind": "xlsx", "with_failures": True})
    assert code == 200 and "with-failures-marked" in r["name"]
    code, body = a.req(r["url"].lstrip("/"))
    assert code == 200 and body[:2] == b"PK"
    code, png = a.req(f"img/row/{slug}/{sid}/24")
    assert code == 200 and png[:4] == b"\x89PNG"
    code, r = a.req(f"api/accounts/{slug}/statements/{sid}/export",
                    {"kind": "tally", "with_failures": True, "ledger": "Neem Sample Bank A/c"})
    assert code == 200
    assert store.account(slug)["ledger"] == "Neem Sample Bank A/c"   # remembered for next month


def test_changed_layout_asks_again(app, samples):
    a, store = app
    slug = a.account("Tamarind", "Peacock Sample Bank")
    setup_and_confirm(a, slug, samples / "peacock_2026-10.pdf")
    code, r = a.read(slug, samples / "kite_2026-10.pdf")
    assert r["status"] == "setup" and "different" in r["reason"]


def test_scanned_and_not_pdf(app, samples, tmp_path):
    a, store = app
    slug = a.account("X", "Peacock Sample Bank")
    code, r = a.read(slug, samples / "scanned_peacock_2026-10.pdf")
    assert r["status"] == "scanned" and "scanned" in r["message"]
    bad = tmp_path / "notes.pdf"
    bad.write_text("not a pdf")
    code, r = a.read(slug, bad)
    assert r["status"] == "not_pdf"


def test_preview_and_problems(app, samples):
    a, store = app
    slug = a.account("Kite", "Kite Sample Bank")
    code, r = a.read(slug, samples / "kite_2026-10.pdf")
    code, p = a.req(f"api/jobs/{r['job']}")
    assert p["count"] == 51 and p["proof"]["verdict"] == "ties" and p["date_fill"] == "cells"
    t = p["template"]
    t["columns"][5]["role"] = "ignore"            # no balance column
    code, q = a.req(f"api/jobs/{r['job']}/preview", {"template": t})
    assert q["problems"] and "Balance" in q["problems"][0]
    code, q = a.req(f"api/jobs/{r['job']}/confirm", {"template": t})
    assert code == 400
    # a wrong column edge shows in the proof straight away
    t = p["template"]
    t["columns"][5]["role"] = "balance"
    t["columns"][3]["x1"] = t["columns"][4]["x0"] = t["columns"][4]["x1"] - 20
    code, q = a.req(f"api/jobs/{r['job']}/preview", {"template": t})
    assert q["proof"]["verdict"] == "fails"


def test_safety(app):
    a, store = app
    r = urllib.request.Request(a.url + "api/accounts", data=b"{}", method="POST")   # no X-Bankledger header
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(r)
    assert e.value.code == 403
    r = urllib.request.Request(a.url + "api/info", headers={"Host": "evil.example"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(r)
    assert e.value.code == 403
    assert a.req("api/accounts/..%2f..%2fetc")[0] == 404
    assert a.req("files/x/y/..%2f..%2faccount.yaml")[0] == 404
    assert a.req("api/accounts", {"name": ""})[0] == 400
    assert a.req("api/accounts", {"name": "A", "last4": "12"})[0] == 400


def test_samples_route(app):
    a, store = app
    code, s = a.req("api/samples", {})
    assert code == 200 and len(s["files"]) == 7 and s["password"] == "RAVI1507"
    slug = a.account("Peacock", "Peacock Sample Bank")
    code, up = a.req(f"api/accounts/{slug}/sample", {"file": "peacock_2026-10.pdf"})
    assert code == 200 and up["token"]
    assert a.req(f"api/accounts/{slug}/sample", {"file": "../x"})[0] == 404


def test_description_above_switch(app, samples):
    """Lotus prints the amounts on the last line of a row. The switch is set by itself, saved in the layout, and
    flipping it moves the descriptions while the money proof still ties out (the proof does not check words)."""
    a, store = app
    slug = a.account("Green Chilli", "Lotus Pond Sample Bank")
    code, r = a.read(slug, samples / "lotus_2026-10.pdf")
    code, p = a.req(f"api/jobs/{r['job']}")
    assert p["template"]["desc_above"] is True and p["desc_above"] is True
    t = dict(p["template"], desc_above=False)
    code, q = a.req(f"api/jobs/{r['job']}/preview", {"template": t})
    assert q["proof"]["verdict"] == "ties"
    assert [x["description"] for x in q["rows"]] != [x["description"] for x in p["rows"]]
    code, d = a.req(f"api/jobs/{r['job']}/confirm", {"template": p["template"]})
    assert d["statement"]["proof"]["verdict"] == "ties"
    assert store.template(store.account(slug)["template"]).desc_above is True


def test_same_headings_other_wrap_asks(app, samples, tmp_path):
    """Two banks with the same headings but descriptions wrapped the other way: the saved layout of one is not
    used for the other without a look."""
    pytest.importorskip("reportlab")
    from bankledger.samples.generate import variant
    a, store = app
    slug = a.account("Green Chilli", "Lotus Pond Sample Bank")
    setup_and_confirm(a, slug, samples / "lotus_2026-10.pdf")
    tr = variant("heron", 702, tmp_path, plant_rate=0)
    other = a.account("Heron one", "Heron Sample Bank")
    code, r = a.read(other, tmp_path / tr["file"])
    assert r["status"] == "setup"
    code, p = a.req(f"api/jobs/{r['job']}")
    assert p["template"]["desc_above"] is False


def test_persons_choice_is_kept_next_month(app, samples, tmp_path):
    """The person flips the switch against what the rules saw and saves. The next statement from the same bank is
    still read straight away with the person's choice; the layout is not asked about again every month."""
    pytest.importorskip("reportlab")
    from bankledger.samples.generate import variant
    a, store = app
    slug = a.account("Green Chilli", "Lotus Pond Sample Bank")
    code, r = a.read(slug, samples / "lotus_2026-10.pdf")
    code, p = a.req(f"api/jobs/{r['job']}")
    code, d = a.req(f"api/jobs/{r['job']}/confirm", {"template": dict(p["template"], desc_above=False)})
    t = store.template(store.account(slug)["template"])
    assert t.desc_above is False and t.wrap_seen is True
    tr = variant("lotus", 1503, tmp_path, plant_rate=0)
    code, r2 = a.read(slug, tmp_path / tr["file"])
    assert r2["status"] == "done"
