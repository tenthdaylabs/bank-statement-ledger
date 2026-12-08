"""Record the demo clips of the app with Playwright, 1080 x 1400 at 30 fps.

    python scripts/record_demo.py --out recordings

Starts the app on an empty data folder with the invented sample statements written out (so the "Sample data" band
is on screen from the first frame), and drives the real app at a calm pace with a visible pointer: a bank account
added, the first statement's columns checked on the real page (one edge dragged off and back to show the proof
reacting), the proof and the rows, the second month with no setup, a locked statement with a wrong and then the
right password, the statement with the planted bad row and its blocked export, the exports themselves (Excel and
the Tally file shown from their real contents, the check report opened), a scanned PDF refused, a bank that prints
the amounts on the last line of each row (the switch flipped off and back on), a statement with headings on the
first page only (the row that crosses a page break and its note), and a terminal clip
that replays the real output of a clean install. Writes h264 mp4 files, full-size PNG stills, and facts.json with
every number shown and where it comes from.

Needs: pip install -e .[dev], python -m playwright install chromium, ffmpeg, pipx (for the install clip).
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bankledger.app import serve  # noqa: E402
from bankledger.store import SAMPLES, Store  # noqa: E402

W, H, FPS = 1080, 1400, 30

POINTER = """
(() => {
  const add = () => {
    if (document.getElementById('__ptr')) return;
    const d = document.createElement('div'); d.id = '__ptr';
    d.style.cssText = 'position:fixed;left:0;top:0;width:22px;height:22px;z-index:99999;pointer-events:none;transform:translate(-3px,-2px);transition:transform .08s';
    d.innerHTML = '<svg width="22" height="22" viewBox="0 0 22 22"><path d="M2 1 L2 18 L7 13.5 L10.5 21 L13.5 19.6 L10 12.3 L17 12.3 Z" fill="#14213D" stroke="#FBFCFD" stroke-width="1.6"/></svg>';
    document.body.appendChild(d);
    document.addEventListener('mousemove', e => { d.style.left = e.clientX + 'px'; d.style.top = e.clientY + 'px'; }, true);
    document.addEventListener('mousedown', () => d.style.transform = 'translate(-3px,-2px) scale(.82)', true);
    document.addEventListener('mouseup', () => d.style.transform = 'translate(-3px,-2px)', true);
  };
  if (document.body) add(); else document.addEventListener('DOMContentLoaded', add);
})();
"""


class Recorder:
    """Collects CDP screencast frames and writes a constant 30 fps h264 file."""

    def __init__(self, page, cdp):
        self.page, self.cdp, self.frames = page, cdp, []
        cdp.on("Page.screencastFrame", self._on)

    def _on(self, ev):
        self.frames.append((ev["metadata"]["timestamp"], ev["data"]))
        asyncio.ensure_future(self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]}))

    async def start(self):
        self.frames = []
        self.t0 = time.time()
        await self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": W, "maxHeight": H,
                                                     "everyNthFrame": 1})

    async def stop(self, out: Path) -> float:
        await self.page.wait_for_timeout(300)
        await self.cdp.send("Page.stopScreencast")
        self.t1 = time.time()
        frames = sorted(self.frames)
        if not frames:
            raise SystemExit("No frames captured.")
        ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg",
                               "-i", "-", "-vf", f"scale={W}:{H}:flags=lanczos,format=yuv420p", "-c:v", "libx264",
                               "-preset", "medium", "-crf", "18", "-r", str(FPS), "-movflags", "+faststart", str(out)],
                              stdin=subprocess.PIPE)
        n = int((self.t1 - self.t0) * FPS)
        k, cur = 0, base64.b64decode(frames[0][1])
        for i in range(n):
            t = self.t0 + i / FPS
            while k + 1 < len(frames) and frames[k + 1][0] <= t:
                k += 1
                cur = None
            if cur is None:
                cur = base64.b64decode(frames[k][1])
            ff.stdin.write(cur)
        ff.stdin.close()
        if ff.wait() != 0:
            raise SystemExit("ffmpeg failed")
        return round(n / FPS, 1)


class Human:
    def __init__(self, page):
        self.p = page

    async def wait(self, ms):
        await self.p.wait_for_timeout(ms)

    async def move(self, x, y, ms=600):
        await self.p.mouse.move(x, y, steps=max(8, int(ms / 16)))

    async def to(self, sel, ms=650, dx=0.5, dy=0.5):
        loc = self.p.locator(sel).first
        await loc.scroll_into_view_if_needed()
        box = await loc.bounding_box()
        await self.move(box["x"] + box["width"] * dx, box["y"] + box["height"] * dy, ms)
        return loc

    async def click(self, sel, ms=650, after=450):
        loc = await self.to(sel, ms)
        await self.wait(150)
        await loc.click(delay=90)
        await self.wait(after)

    async def scroll_to(self, sel, offset=120, ms=1100):
        y = await self.p.evaluate(f"(() => {{ const e = document.querySelector({json.dumps(sel)}); "
                                  f"return e.getBoundingClientRect().top + window.scrollY - {offset}; }})()")
        start = await self.p.evaluate("window.scrollY")
        steps = max(10, int(ms / 30))
        for i in range(1, steps + 1):
            t = i / steps
            e = t * t * (3 - 2 * t)
            await self.p.evaluate(f"window.scrollTo(0, {start + (y - start) * e})")
            await self.p.wait_for_timeout(30)


def install_capture(work: Path) -> list[tuple[str, str]]:
    """Run a clean install from a git clone of the committed tree and start the app; keep the real output."""
    clone = work / "bank-statement-ledger"
    if clone.exists():
        shutil.rmtree(clone)
    subprocess.run(["git", "clone", "-q", str(ROOT), str(clone)], check=True)
    home = work / "home"
    home.mkdir(exist_ok=True)
    env = {**os.environ, "PIPX_HOME": str(work / "pipx"), "PIPX_BIN_DIR": str(work / "bin"), "HOME": str(home)}
    steps = []
    p = subprocess.run(["pipx", "install", "./bank-statement-ledger"], cwd=work, env=env, capture_output=True, text=True)
    steps.append(("pipx install ./bank-statement-ledger", (p.stdout + p.stderr).strip()))
    exe = work / "bin" / "bankledger"
    proc = subprocess.Popen([str(exe), "app", "--no-browser", "--port", "8799"], cwd=home, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines = []
    t0 = time.time()
    while len(lines) < 3 and time.time() - t0 < 20:
        line = proc.stdout.readline()
        if line:
            lines.append(line.rstrip())
    proc.terminate()
    steps.append(("bankledger app", "\n".join(lines)))
    return steps


def terminal_html(steps: list[tuple[str, str]]) -> str:
    blocks = []
    for cmd, out in steps:
        blocks.append({"cmd": cmd, "out": out})
    return """<!doctype html><html><head><meta charset="utf-8"><style>
    body{margin:0;background:#14213D;color:#EDF1F4;font:22px/1.5 ui-monospace,Consolas,'DejaVu Sans Mono',monospace}
    .bar{background:#0A5142;color:#E3F8EE;font:15px Arial,sans-serif;padding:8px 16px}
    pre{margin:0;padding:22px 26px;white-space:pre-wrap;word-break:break-all}
    .p{color:#3DDC97}.c{color:#FBFCFD}.o{color:#CBD3DC}
    </style></head><body><div class="bar">Terminal</div><pre id="t"></pre><script>
    const steps=""" + json.dumps(blocks) + """;
    const t=document.getElementById('t');
    async function sleep(ms){return new Promise(r=>setTimeout(r,ms));}
    function add(cls,text){const s=document.createElement('span');s.className=cls;s.textContent=text;t.appendChild(s);return s;}
    (async()=>{await sleep(700);
      for(const st of steps){add('p','$ ');const c=add('c','');
        for(const ch of st.cmd){c.textContent+=ch;await sleep(55);} add('c','\\n'); await sleep(900);
        for(const line of st.out.split('\\n')){add('o',line+'\\n');await sleep(260);} add('o','\\n'); await sleep(1200);}
      window.done=true;})();
    </script></body></html>"""




def sheet_html(xlsx: Path, sheet: str, out_html: Path, max_rows: int = 34) -> Path:
    """A spreadsheet-like picture of a sheet, drawn from its cells (values, fills, bold, widths)."""
    import openpyxl
    from openpyxl.utils import get_column_letter

    from bankledger.amounts import indian
    wb = openpyxl.load_workbook(xlsx)
    ws = wb[sheet]
    cols = list(range(1, ws.max_column + 1))
    px = [int((ws.column_dimensions[get_column_letter(c)].width or 9) * 7.0) + 10 for c in cols]
    rows = []
    for r in range(1, min(ws.max_row, max_rows) + 1):
        cells = []
        for c in cols:
            cell = ws.cell(r, c)
            v = cell.value
            if isinstance(v, (int, float)) and c in (4, 5, 6) and sheet == "Ledger":
                txt, align = indian(round(v * 100)), "right"
            elif hasattr(v, "strftime"):
                txt, align = v.strftime("%d-%m-%Y"), "left"
            else:
                txt, align = ("" if v is None else str(v)), ("right" if isinstance(v, (int, float)) else "left")
            st = [f"text-align:{align}"]
            fill = cell.fill.fgColor.rgb if cell.fill and cell.fill.fill_type == "solid" else None
            if isinstance(fill, str) and len(fill) >= 6 and fill != "00000000":
                st.append(f"background:#{fill[-6:]}")
            if cell.font and cell.font.bold:
                st.append("font-weight:700")
            if cell.font and cell.font.color is not None and isinstance(cell.font.color.rgb, str):
                st.append(f"color:#{cell.font.color.rgb[-6:]}")
            cells.append(f'<td style="{";".join(st)}">{html.escape(txt)}</td>')
        rows.append(f"<tr><th>{r}</th>{''.join(cells)}</tr>")
    head = "".join(f'<th style="width:{w}px">{get_column_letter(c)}</th>' for c, w in zip(cols, px))
    tabs = "".join(f"<b>{html.escape(n)}</b>" if n == sheet else f"<span>{html.escape(n)}</span>" for n in wb.sheetnames)
    out_html.write_text(f"""<!doctype html><html><head><meta charset="utf-8"><style>
    body{{margin:0;background:#fff;font-family:Calibri,Carlito,Arial,sans-serif;font-size:13px;color:#14213D}}
    .file{{background:#0B5D4B;color:#FBFCFD;padding:8px 12px;font:600 14px Arial,sans-serif}}
    .tabbar{{background:#EDF1F4;padding:6px 10px;font-size:12px;border-bottom:1px solid #CBD3DC}}
    .tabbar b{{background:#fff;padding:3px 10px;border:1px solid #CBD3DC;border-bottom:0;margin-right:4px}}
    .tabbar span{{padding:3px 10px;color:#566178}}
    .sample{{background:#0A5142;color:#E3F8EE;font:12.5px Arial,sans-serif;padding:5px 12px}}
    table{{border-collapse:collapse;table-layout:fixed}}
    td,th{{border:1px solid #DDE3E9;padding:3px 5px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}}
    th{{background:#EDF1F4;color:#566178;font-weight:400;font-size:11px;text-align:center}}
    </style></head><body><div class="file">{html.escape(xlsx.name)}</div>
    <div class="sample">Sample data: invented bank, account and rows.</div><div class="tabbar">{tabs}</div>
    <table><thead><tr><th style="width:34px"></th>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></body></html>""",
                        encoding="utf-8")
    return out_html


def xml_html(xml: Path, out_html: Path, n_vouchers: int = 4) -> Path:
    """The real Tally file, first vouchers, one tag per line, as text."""
    import re
    raw = xml.read_text(encoding="utf-8")
    head, _, rest = raw.partition("<REQUESTDATA>")
    vouchers = re.findall(r"<TALLYMESSAGE.*?</TALLYMESSAGE>", rest)
    shown = head + "<REQUESTDATA>\n" + "\n".join(vouchers[:n_vouchers]) + f"\n... {len(vouchers) - n_vouchers} more vouchers ..."
    pretty = re.sub(r"(<VOUCHER |<ALLLEDGERENTRIES.LIST>|<NARRATION>|<DATE>|</VOUCHER>)", r"\n  \1", shown)
    pretty = re.sub(r"(<LEDGERNAME>|<ISDEEMEDPOSITIVE>|<AMOUNT>)", r"\n    \1", pretty)
    out_html.write_text(f"""<!doctype html><html><head><meta charset="utf-8"><style>
    body{{margin:0;background:#FBFCFD;color:#14213D;font:15px/1.45 ui-monospace,Consolas,'DejaVu Sans Mono',monospace}}
    .file{{background:#0B5D4B;color:#FBFCFD;padding:8px 12px;font:600 14px Arial,sans-serif}}
    .sample{{background:#0A5142;color:#E3F8EE;font:12.5px Arial,sans-serif;padding:5px 12px}}
    pre{{margin:0;padding:16px 18px;white-space:pre-wrap;word-break:break-all}}
    </style></head><body><div class="file">{html.escape(xml.name)}</div>
    <div class="sample">Sample data: invented bank, account and rows.</div><pre>{html.escape(pretty)}</pre></body></html>""",
                        encoding="utf-8")
    return out_html


async def record(out: Path, url: str, store: Store, facts: dict, term_html: Path, work: Path):
    from playwright.async_api import async_playwright

    stills = out / "stills"
    stills.mkdir(parents=True, exist_ok=True)
    S = Path(store.sample_files()["folder"])
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        ctx = await browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1, bypass_csp=True,
                                        accept_downloads=True)
        await ctx.add_init_script(POINTER)
        page = await ctx.new_page()
        cdp = await ctx.new_cdp_session(page)
        rec, hu = Recorder(page, cdp), Human(page)

        async def still(name, full=False):
            await page.screenshot(path=str(stills / f"{name}.png"), full_page=full)

        async def ready(sel):
            await page.wait_for_selector(sel)
            await page.evaluate("document.fonts.ready")

        async def api(path):
            return await page.evaluate(f"fetch('/api/{path}').then(r => r.json())")

        async def typein(sel, text, delay=32):
            await hu.click(sel, after=120)
            await page.keyboard.type(text, delay=delay)

        # ------------------------------------------------ 1: start, add a bank account
        await page.goto("about:blank")
        await hu.move(540, 300, 10)
        await rec.start()
        await hu.wait(400)
        await page.goto(url)
        await ready(".empty")
        await hu.wait(900)
        await hu.to(".empty ol li:nth-child(4)", 700, dx=0.3)
        await hu.wait(1200)
        await still("01a_home_empty")
        await hu.click('.empty a.btn[href="#/new"]', after=500)
        await ready("#name")
        await typein("#name", "Tamarind Lane current account")
        await typein("#bank", "Peacock Sample Bank")
        await typein("#last4", "4471", 60)
        await typein("#ledger", "Peacock Sample Bank A/c")
        await hu.wait(500)
        await still("01b_new_account")
        await hu.click("#save", after=600)
        await ready("#dz")
        await hu.wait(900)
        facts["clips"]["01_add_account"] = {"seconds": await rec.stop(out / "01_add_account.mp4")}
        slug = (await api("accounts"))["accounts"][0]["slug"]

        # ------------------------------------------------ 2: first statement, the columns on the real page
        await hu.move(540, 300, 10)
        await rec.start()
        await hu.wait(500)
        await hu.to("#dz button", 600)
        await hu.wait(300)
        await page.set_input_files("#dz input", str(S / "peacock_2026-10.pdf"))
        await ready("#prev .verdict")
        await hu.wait(800)
        for i in (0, 1, 4, 5, 6):
            await hu.to(f".bandtag[data-i='{i}']", 450)
            await hu.wait(380)
        await hu.to("#prev .bigline", 600, dx=0.3)
        await hu.wait(1200)
        await still("02a_columns_found")
        prop = await page.evaluate("fetch('/api/jobs/' + location.hash.split('/')[4]).then(r => r.json())")
        # drag the Withdrawal / Deposit edge onto the withdrawal numbers: the proof breaks; drag it back
        pb = await page.locator("#pb").bounding_box()
        ex = (await page.locator(".edge").nth(4).bounding_box())["x"] + 7
        ey = pb["y"] + 150
        await hu.move(ex, ey, 600)
        await page.mouse.down()
        await hu.move(ex - 62, ey, 900)
        await page.mouse.up()
        await ready("#prev .verdict.fails")
        await hu.to("#prev .verdict", 500)
        await hu.wait(1700)
        await still("02b_edge_wrong")
        bad_text = await page.inner_text("#prev .bigline")
        bad_sub = await page.inner_text("#prev .sub")
        await hu.move(ex - 62, ey, 700)
        await page.mouse.down()
        await hu.move(ex, ey, 900)
        await page.mouse.up()
        await ready("#prev .verdict.ties")
        await hu.to("#prev .verdict", 500)
        await hu.wait(1400)
        await hu.click("#ok", after=300)
        await ready(".rowh .verdict")
        await hu.wait(900)
        facts["clips"]["02_columns_on_the_page"] = {"seconds": await rec.stop(out / "02_columns_on_the_page.mp4")}
        facts["screens"]["02_columns"] = {
            "file": "peacock_2026-10.pdf", "columns": [(c["label"], c["role"]) for c in prop["template"]["columns"]],
            "rows_read": prop["count"], "verdict_found": prop["proof"]["verdict"],
            "edge_dragged": "Withdrawal Amt. / Deposit Amt. edge moved about 30 points left, then back",
            "while_wrong": {"headline": bad_text, "detail": bad_sub},
            "source": "the app's column screen and /api/jobs/<job>"}

        # ------------------------------------------------ 3: the proof and the rows
        sid = (await api(f"accounts/{slug}"))["statements"][0]["id"]
        s = await api(f"accounts/{slug}/statements/{sid}")
        await hu.move(540, 300, 10)
        await rec.start()
        await hu.wait(600)
        for i in range(1, 6):
            await hu.to(f".proof .eq div:nth-child({i}) b", 420)
            await hu.wait(420)
        await hu.to(".rowh .verdict", 600)
        await hu.wait(900)
        await hu.to(".checklist li:nth-child(2) b", 600, dx=0.2)
        await hu.wait(800)
        await hu.to(".checklist li:nth-child(5) b", 600, dx=0.2)
        await hu.wait(900)
        await still("03a_proof", True)
        await hu.scroll_to("#tabs", 40, 1100)
        await hu.click("#rows tr[data-n='3'] td:nth-child(3)", after=900)
        await hu.wait(1300)
        await still("03b_row_on_page")
        facts["clips"]["03_proof_and_rows"] = {"seconds": await rec.stop(out / "03_proof_and_rows.mp4")}
        facts["screens"]["03_proof_october"] = _proof_facts(s, f"/api/accounts/{slug}/statements/{sid}")

        # ------------------------------------------------ 4: second month, no setup
        await page.goto(url + f"#/a/{slug}")
        await ready("#dz")
        await hu.move(540, 300, 10)
        await rec.start()
        await hu.wait(600)
        await hu.to("#dz button", 600)
        await page.set_input_files("#dz input", str(S / "peacock_2026-11.pdf"))
        await ready(".rowh .verdict")
        await hu.wait(700)
        await hu.to(".proof .eq div:nth-child(1) b", 600)
        await hu.wait(700)
        await hu.to(".checklist li:last-child b", 600, dx=0.2)
        await hu.wait(1500)
        await still("04a_november")
        await hu.click(f'.crumbs a[href="#/a/{slug}"]', after=600)
        await ready(".hist")
        await hu.to(".hist tr:nth-child(2) td:last-child", 600, dx=0.2)
        await hu.wait(1500)
        await still("04b_history")
        facts["clips"]["04_second_month"] = {"seconds": await rec.stop(out / "04_second_month.mp4")}
        info = await api(f"accounts/{slug}")
        nov = info["statements"][1]
        snov = await api(f"accounts/{slug}/statements/{nov['id']}")
        facts["screens"]["04_november"] = {**_proof_facts(snov, f"/api/accounts/{slug}/statements/{nov['id']}"),
                                           "how": snov["how"], "history": info["statements"]}

        # ------------------------------------------------ 5: a locked statement
        ravi = store.create_account("Ravi Kumar savings account", "Monsoon Sample Bank", "0938")["slug"]
        await page.goto(url + f"#/a/{ravi}")
        await ready("#dz")
        await hu.move(540, 300, 10)
        await rec.start()
        await hu.wait(600)
        await hu.to("#dz button", 600)
        await page.set_input_files("#dz input", str(S / "monsoon_2026-10_locked.pdf"))
        await ready("#pw0")
        await hu.wait(900)
        await still("05a_password_asked")
        await typein("#pw0", "RAVI1705", 80)
        await page.keyboard.press("Enter")
        await page.wait_for_selector("text=That password did not open the file")
        await hu.wait(1300)
        await still("05b_wrong_password")
        await typein("#pw0", "RAVI1507", 80)
        await page.keyboard.press("Enter")
        await ready("#prev .verdict")
        await hu.wait(700)
        await hu.to(".bandtag[data-i='3']", 500)
        await hu.wait(700)
        await hu.to("#prev .verdict", 500)
        await hu.wait(800)
        await hu.click("#ok", after=300)
        await ready(".rowh .verdict")
        await hu.to(".rowh p.sub, p.sub", 500, dx=0.6)
        await hu.wait(1400)
        await still("05c_locked_ties_out")
        facts["clips"]["05_locked_statement"] = {"seconds": await rec.stop(out / "05_locked_statement.mp4")}
        rs = (await api(f"accounts/{ravi}"))["statements"][0]
        facts["screens"]["05_locked"] = {**_proof_facts(await api(f"accounts/{ravi}/statements/{rs['id']}"),
                                                        f"/api/accounts/{ravi}/statements/{rs['id']}"),
                                         "wrong_password_typed": "RAVI1705", "right_password": "RAVI1507 (the sample's)"}

        # ------------------------------------------------ 6: the planted bad row
        sun = store.create_account("Sunrise Tiffin Centre current account", "Neem Tree Sample Bank", "2265")["slug"]
        await page.goto(url + f"#/a/{sun}")
        await ready("#dz")
        await hu.move(540, 300, 10)
        await rec.start()
        await hu.wait(500)
        await hu.to("#dz button", 600)
        await page.set_input_files("#dz input", str(S / "neem_2026-10.pdf"))
        await ready("#prev .verdict")
        await hu.to("#prev .verdict", 600)
        await hu.wait(1200)
        await hu.click("#ok", after=300)
        await ready(".failcard img")
        await page.wait_for_function("document.querySelector('.failcard img').naturalWidth > 100")
        await hu.wait(600)
        await hu.to(".rowh .verdict", 600)
        await hu.wait(800)
        await hu.to(".checklist li:nth-child(2) b", 500, dx=0.2)
        await hu.wait(900)
        await hu.scroll_to(".failcard", 60, 900)
        await hu.to(".failcard .why", 600, dx=0.15)
        await hu.wait(1600)
        await hu.to(".failcard img", 600, dx=0.75, dy=0.5)
        await hu.wait(1600)
        await still("06a_failing_row")
        await hu.scroll_to("#exp", 60, 900)
        await hu.to(".xb[data-k=xlsx]", 600)
        await hu.wait(1200)
        await still("06b_export_blocked")
        await hu.click("#withf", after=700)
        await hu.click(".xb[data-k=xlsx]", after=900)
        await ready("#xm .msg")
        await hu.wait(1400)
        await still("06c_exported_with_failures")
        facts["clips"]["06_planted_bad_row"] = {"seconds": await rec.stop(out / "06_planted_bad_row.mp4")}
        ss = (await api(f"accounts/{sun}"))["statements"][0]
        sfull = await api(f"accounts/{sun}/statements/{ss['id']}")
        facts["screens"]["06_planted"] = {**_proof_facts(sfull, f"/api/accounts/{sun}/statements/{ss['id']}"),
                                          "export_written": sfull["exports"]}

        # ------------------------------------------------ 7: exports from October (real file contents)
        await page.goto(url + f"#/a/{slug}/s/{sid}")
        await ready("#exp")
        await hu.scroll_to("#exp", 60, 10)
        await hu.move(540, 300, 10)
        await rec.start()
        await hu.wait(500)
        await hu.to("#tl", 500)
        await hu.wait(600)
        for k in ("xlsx", "tally", "report"):
            await hu.click(f".xb[data-k={k}]", after=700)
            await ready("#xm .msg.ok")
        await hu.to("#xf a.new", 500)
        await hu.wait(900)
        await still("07a_exports_written")
        ex = await api(f"accounts/{slug}/statements/{sid}")
        edir = store.statement_dir(slug, sid) / "exports"
        xlsx = next(edir.glob("*_ledger.xlsx"))
        xml = next(edir.glob("*_tally.xml"))
        rep = next(edir.glob("*_check-report.html"))
        page_x = sheet_html(xlsx, "Ledger", work / "sheet.html")
        page_c = sheet_html(xlsx, "Check", work / "check.html")
        page_t = xml_html(xml, work / "tally.html")
        await page.goto(page_x.resolve().as_uri())
        await hu.move(300, 200, 600)
        await hu.wait(1500)
        await hu.move(700, 260, 800)
        await hu.wait(1000)
        await still("07b_excel_ledger")
        await page.goto(page_c.resolve().as_uri())
        await hu.move(400, 220, 600)
        await hu.wait(1700)
        await still("07c_excel_check")
        await page.goto(page_t.resolve().as_uri())
        await hu.move(500, 300, 600)
        await hu.wait(2300)
        await still("07d_tally_xml")
        await page.goto(url + f"files/{slug}/{sid}/{rep.name}")
        await page.wait_for_timeout(300)
        await hu.move(500, 300, 600)
        await hu.wait(1600)
        await still("07e_check_report")
        facts["clips"]["07_exports"] = {"seconds": await rec.stop(out / "07_exports.mp4")}
        facts["screens"]["07_exports"] = {"files": ex["exports"], "tally_vouchers": xml.read_text().count("<VOUCHER "),
                                          "receipts": xml.read_text().count('VCHTYPE="Receipt"'),
                                          "payments": xml.read_text().count('VCHTYPE="Payment"'),
                                          "source": f"files in {edir.name}/ written by the app; Excel and XML pictures "
                                                    "are drawn from the real files' contents"}

        # ------------------------------------------------ 8: a scanned PDF
        await page.goto(url + f"#/a/{slug}")
        await ready("#dz")
        await hu.move(540, 300, 10)
        await rec.start()
        await hu.wait(500)
        await hu.to("#dz button", 600)
        await page.set_input_files("#dz input", str(S / "scanned_peacock_2026-10.pdf"))
        await ready(".qi.stop")
        await hu.to(".qi.stop .st", 600, dx=0.2)
        await hu.wait(2600)
        await still("08_scanned")
        facts["clips"]["08_scanned_pdf"] = {"seconds": await rec.stop(out / "08_scanned_pdf.mp4")}
        facts["screens"]["08_scanned"] = {"message": await page.inner_text(".qi.stop .st")}

        # ------------------------------------------------ still: home with three accounts
        await page.goto(url)
        await ready(".acct")
        await still("08b_accounts")

        # ------------------------------------------------ 10: amounts on the last line of each row (Lotus)
        green = store.create_account("Green Chilli Caterers current account", "Lotus Pond Sample Bank", "5310")["slug"]
        await page.goto(url + f"#/a/{green}")
        await ready("#dz")
        await hu.move(540, 300, 10)
        await rec.start()
        await hu.wait(500)
        await hu.to("#dz button", 600)
        await page.set_input_files("#dz input", str(S / "lotus_2026-10.pdf"))
        await ready("#prev .verdict.ties")
        await hu.wait(700)
        await hu.to("label:has(#dabove)", 700, dx=0.5)
        await hu.wait(1200)
        await hu.scroll_to("#prev table", 80, 900)
        await hu.to("#prev table tr:nth-child(3) td:nth-child(2)", 700, dx=0.3)
        await hu.wait(1500)
        await still("10a_switch_on")
        right = await page.inner_text("#prev table tr:nth-child(3) td:nth-child(2)")
        await hu.scroll_to("label:has(#dabove)", 200, 700)
        await hu.click("label:has(#dabove)", after=200)
        await page.wait_for_function(f"!document.querySelector('#prev').innerText.includes({json.dumps(right)})")
        await hu.wait(400)
        await hu.scroll_to("#prev table", 80, 700)
        await hu.to("#prev table tr:nth-child(3) td:nth-child(2)", 700, dx=0.3)
        await hu.wait(1700)
        await still("10b_switch_off")
        off_text = await page.inner_text("#prev table tr:nth-child(3) td:nth-child(2)")
        off_verdict = await page.inner_text("#prev .verdict")
        await hu.scroll_to("label:has(#dabove)", 200, 700)
        await hu.click("label:has(#dabove)", after=200)
        await page.wait_for_function(f"document.querySelector('#prev').innerText.includes({json.dumps(right)})")
        await hu.wait(900)
        await hu.click("#ok", after=300)
        await ready(".rowh .verdict")
        await hu.to(".proof p.sub", 600, dx=0.3)
        await hu.wait(1800)
        await still("10c_lotus_proof")
        facts["clips"]["10_wrapped_descriptions"] = {"seconds": await rec.stop(out / "10_wrapped_descriptions.mp4")}
        gs = (await api(f"accounts/{green}"))["statements"][0]
        gfull = await api(f"accounts/{green}/statements/{gs['id']}")
        facts["screens"]["10_lotus"] = {**_proof_facts(gfull, f"/api/accounts/{green}/statements/{gs['id']}"),
                                        "switch_set_by_itself": True, "row_2_with_switch_on": right,
                                        "row_2_with_switch_off": off_text, "verdict_with_switch_off": off_verdict,
                                        "layout_saved": store.template(store.account(green)["template"]).to_dict()}

        # ------------------------------------------------ 11: headings on the first page only (Heron)
        from bankledger.samples.generate import variant
        hdir = work / "heron"
        hdir.mkdir(exist_ok=True)
        tr = next(t for t in (variant("heron", seed, hdir, plant_rate=0) for seed in range(700, 720))
                  if t["split_rows"] >= 1)
        heron = store.create_account("Heron test account", "Heron Sample Bank", "")["slug"]
        await page.goto(url + f"#/a/{heron}")
        await ready("#dz")
        await hu.move(540, 300, 10)
        await rec.start()
        await hu.wait(500)
        await hu.to("#dz button", 600)
        await page.set_input_files("#dz input", str(hdir / tr["file"]))
        await ready("#prev .verdict")
        await hu.wait(900)
        await hu.click("#ok", after=300)
        await ready(".rowh .verdict")
        await hu.wait(600)
        await hu.to(".checklist li:last-child b", 600, dx=0.2)
        await hu.wait(1200)
        await hu.scroll_to("#tabs", 40, 900)
        await hu.click(".tab[data-f=note]", after=500)
        await ready(".rnote")
        await hu.to(".rnote", 600, dx=0.3)
        await hu.wait(1200)
        await hu.click("#rows tr[data-n] td:nth-child(3)", after=300)
        await page.wait_for_function("(() => { const i = document.querySelector('.cropline img'); "
                                     "return i && i.complete && i.naturalWidth > 100; })()")
        await hu.to(".cropline img", 700, dx=0.92, dy=0.5)
        await hu.wait(1800)
        await still("11a_page_break_note")
        facts["clips"]["11_page_break_note"] = {"seconds": await rec.stop(out / "11_page_break_note.mp4")}
        hs = (await api(f"accounts/{heron}"))["statements"][0]
        hfull = await api(f"accounts/{heron}/statements/{hs['id']}")
        facts["screens"]["11_heron"] = {**_proof_facts(hfull, f"/api/accounts/{heron}/statements/{hs['id']}"),
                                        "made_by": f"bankledger.samples.generate.variant('heron', seed, plant_rate=0), "
                                                   f"file {tr['file']}",
                                        "rows_with_note": [(r["n"], r["description"], r["note"])
                                                           for r in hfull["rows"] if r.get("note")]}

        # ------------------------------------------------ 9: install and start (real output)
        await page.goto(term_html.resolve().as_uri())
        await hu.move(1000, 1300, 10)
        await rec.start()
        await page.wait_for_function("window.done === true", timeout=60000)
        await hu.wait(800)
        await still("09_install_terminal")
        facts["clips"]["09_install"] = {"seconds": await rec.stop(out / "09_install.mp4")}
        await browser.close()


def _proof_facts(s: dict, source: str) -> dict:
    from bankledger.amounts import indian
    p = s["proof"]
    rows = {r["n"]: r for r in s["rows"]}
    return {"account": s["account"]["name"], "file": s["file"], "period": f"{s['period_from']} to {s['period_to']}",
            "rows": len(s["rows"]), "pages": s["pages"], "verdict": p["verdict"], "opening": indian(p["opening"]),
            "credits": indian(p["credits"]), "n_credits": p["n_credits"], "debits": indian(p["debits"]),
            "n_debits": p["n_debits"], "worked_out_closing": indian(p["closing_computed"]),
            "printed_closing": indian(p["closing_printed"]), "rows_agree": p["rows_ok"],
            "checks": [(c["title"], c["status"], c["detail"]) for c in p["checks"]],
            "failing_rows": [{"n": f["n"], "page": rows[f["n"]]["page"], "date": rows[f["n"]]["date"],
                              "description": rows[f["n"]]["description"], "reason": f["reason"]}
                             for f in p["rows"] if f["status"] == "fail"],
            "seconds_to_read": s["seconds"], "source": source}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="recordings")
    ap.add_argument("--port", type=int, default=8788)
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="bankledger-rec-"))
    steps = install_capture(work)
    (out / "terminal_install.txt").write_text("\n".join(f"$ {c}\n{o}\n" for c, o in steps), encoding="utf-8")
    term = work / "terminal.html"
    term.write_text(terminal_html(steps), encoding="utf-8")
    store = Store(work / "data")
    store.sample_files()      # the sample band shows from the first frame
    srv, url = serve(store, a.port, False, block=False)
    def _order(f: Path):      # 2026-12-08-evaluation.json, then 2026-12-08-evaluation-2.json, and so on
        stem = f.stem.split("-evaluation")
        return stem[0], int(stem[1].lstrip("-") or 1)
    ev = sorted((ROOT / "reports").glob("*-evaluation*.json"), key=_order)
    facts = {"recorded_at": datetime.now().isoformat(timespec="seconds"), "viewport": [W, H], "fps": FPS,
             "data": "invented sample statements from five invented banks (Peacock, Monsoon, Neem Tree, Kite and Lotus "
                     "Pond Sample Bank), plus one invented Heron Sample Bank statement for clip 11, all made by the "
                     "sample maker in this repository; every page says SAMPLE DATA",
             "app_version": __import__("bankledger").__version__, "clips": {}, "screens": {},
             "evaluation": json.loads(ev[-1].read_text())["fixed_total"] if ev else None,
             "evaluation_variants": json.loads(ev[-1].read_text())["variants_total"] if ev else None,
             "evaluation_file": f"reports/{ev[-1].name}" if ev else None}
    try:
        asyncio.run(record(out, url, store, facts, term, work))
    finally:
        srv.shutdown()
        srv.server_close()
    (out / "facts.json").write_text(json.dumps(facts, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v["seconds"] for k, v in facts["clips"].items()}, indent=1))


if __name__ == "__main__":
    main()
