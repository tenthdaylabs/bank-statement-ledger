"""Where everything is kept, and the steps of the job. The browser app and the command line both use this.

    <data>/templates/<id>.yaml                     bank layouts you approved (positions and headings only)
    <data>/accounts/<account>/account.yaml         name, bank, last 4 digits, Tally ledger names, layout
    <data>/accounts/<account>/statements/<from>_<to>/
        source.pdf     a copy of the statement as you gave it (still locked if it was locked)
        read.json      the words, positions and rows read from it
        pages/         pictures of the pages, for the column screen and the crops of rows
        exports/       Excel, CSV, Tally XML and check reports you exported
    <data>/jobs/<job>/                             a statement waiting for its columns to be confirmed
    <data>/sample-statements/                      the invented sample statements, when you ask for them

Passwords are never stored: a password is used to open the PDF once (words and page pictures are taken out
then) and is dropped.
"""
from __future__ import annotations

import json
import re
import secrets
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

import yaml

from . import __version__
from . import pdfread as R
from .check import prove
from .layout import ROLES, Template, headers_of, load_all, propose, today
from .parse import parse

SAMPLES = Path(__file__).parent / "samples" / "files"


class AppError(Exception):
    """A message for the person, shown as it is."""

    def __init__(self, msg: str, code: int = 400, **extra):
        super().__init__(msg)
        self.code, self.extra = code, extra


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s[:48] or "account"


def safe_name(name: str) -> str:
    name = Path((name or "").replace("\\", "/")).name
    name = re.sub(r"[^A-Za-z0-9._ ()-]+", "_", name).strip(" .")
    return name or "statement.pdf"


def sample_hashes() -> dict[str, dict]:
    t = SAMPLES / "truth.json"
    if not t.exists():
        return {}
    data = json.loads(t.read_text(encoding="utf-8"))
    return {s["sha256"]: s for s in data["statements"] if s.get("sha256")}


class Store:
    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()
        for d in ("templates", "accounts", "jobs", "uploads"):
            (self.root / d).mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    # ------------------------------------------------------------------ uploads
    def save_upload(self, filename: str, data: bytes) -> dict:
        if not data:
            raise AppError("The file is empty.")
        token = secrets.token_hex(8)
        d = self.root / "uploads" / token
        d.mkdir(parents=True)
        p = d / safe_name(filename)
        p.write_bytes(data)
        return {"token": token, "name": p.name, "size": len(data), "locked": _locked(p)}

    def upload_path(self, token: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{16}", token or ""):
            raise AppError("Unknown file. Please drop it again.")
        d = self.root / "uploads" / token
        files = list(d.iterdir()) if d.is_dir() else []
        if not files:
            raise AppError("That file is no longer here. Please drop it again.")
        return files[0]

    # ------------------------------------------------------------------ templates
    @property
    def tdir(self) -> Path:
        return self.root / "templates"

    def templates(self) -> list[Template]:
        return load_all(self.tdir)

    def template(self, tid: str) -> Template | None:
        p = self.tdir / f"{tid}.yaml"
        if not tid or not re.fullmatch(r"[a-z0-9-]{1,60}", tid) or not p.exists():
            return None
        return Template.load(p)

    def save_template(self, t: Template) -> Template:
        base = t.id or "layout"
        tid, n = base, 2
        while (self.tdir / f"{tid}.yaml").exists() and (self.template(tid) or t).fingerprint != t.fingerprint:
            tid = f"{base}-{n}"
            n += 1
        t.id = tid
        t.save(self.tdir)
        return t

    # ------------------------------------------------------------------ accounts
    def account_dir(self, slug: str) -> Path:
        if not re.fullmatch(r"[a-z0-9-]{1,48}", slug or ""):
            raise AppError("Unknown bank account.", 404)
        d = self.root / "accounts" / slug
        if not (d / "account.yaml").exists():
            raise AppError("Unknown bank account.", 404)
        return d

    def account(self, slug: str) -> dict:
        d = self.account_dir(slug)
        a = yaml.safe_load((d / "account.yaml").read_text(encoding="utf-8")) or {}
        a["slug"] = slug
        return a

    def _save_account(self, a: dict) -> None:
        d = self.root / "accounts" / a["slug"]
        d.mkdir(parents=True, exist_ok=True)
        keep = {k: a.get(k) for k in ("name", "bank", "last4", "ledger", "other_ledger", "company", "template",
                                      "sample", "created")}
        (d / "account.yaml").write_text("# A bank account in bank-statement-ledger.\n" +
                                        yaml.safe_dump(keep, sort_keys=False, allow_unicode=True), encoding="utf-8")

    def create_account(self, name: str, bank: str = "", last4: str = "", ledger: str = "", other_ledger: str = "",
                       company: str = "", sample: bool = False) -> dict:
        name = (name or "").strip()
        if not name:
            raise AppError("Please type a name for this account, for example 'Current account 4471'.")
        last4 = re.sub(r"\D", "", last4 or "")
        if last4 and len(last4) != 4:
            raise AppError("The last digits of the account number should be 4 digits, or leave it empty.")
        for a in self.accounts():
            if a["name"].lower() == name.lower():
                raise AppError(f"There is already an account called {a['name']}. Open it from the list.")
        slug = base = slugify(name)
        n = 2
        while (self.root / "accounts" / slug).exists():
            slug, n = f"{base}-{n}", n + 1
        a = {"slug": slug, "name": name, "bank": (bank or "").strip(), "last4": last4,
             "ledger": (ledger or "").strip() or name, "other_ledger": (other_ledger or "").strip() or "Suspense A/c",
             "company": (company or "").strip(), "template": "", "sample": bool(sample), "created": today()}
        self._save_account(a)
        (self.root / "accounts" / slug / "statements").mkdir(exist_ok=True)
        return self.account_info(slug)

    def update_account(self, slug: str, **changes) -> dict:
        a = self.account(slug)
        for k in ("ledger", "other_ledger", "company", "bank"):
            if k in changes and changes[k] is not None:
                a[k] = str(changes[k]).strip()
        self._save_account(a)
        return self.account_info(slug)

    def accounts(self) -> list[dict]:
        out = []
        for d in sorted((self.root / "accounts").iterdir()):
            if (d / "account.yaml").exists():
                try:
                    out.append(self.account_info(d.name))
                except (AppError, OSError, ValueError, yaml.YAMLError) as e:
                    out.append({"slug": d.name, "name": d.name, "error": str(e), "statements": []})
        out.sort(key=lambda a: (bool(a.get("sample")), a["name"].lower()))
        return out

    def account_info(self, slug: str) -> dict:
        a = self.account(slug)
        sts = []
        for d in sorted((self.root / "accounts" / slug / "statements").glob("*")):
            if (d / "read.json").exists() and "-replaced-" not in d.name:
                try:
                    sts.append(self._summary(slug, d.name))
                except (OSError, ValueError, KeyError):
                    continue
        sts.sort(key=lambda s: (s["period_from"], s["period_to"]))
        for prev, cur in zip(sts, sts[1:]):
            cur["follows"] = (prev["closing_printed"] if prev["closing_printed"] is not None else prev["closing_computed"]) \
                == cur["opening"]
            cur["follows_from"] = prev["id"]
        t = self.template(a.get("template") or "")
        a.update({"statements": sts, "layout": ({"id": t.id, "name": t.name, "approved": t.approved} if t else None),
                  "folder": str(self.root / "accounts" / slug)})
        return a

    # ------------------------------------------------------------------ reading
    def read(self, slug: str, token: str, password: str | None = None) -> dict:
        """First step for a dropped PDF. Returns one of:
        {"status": "password" | "wrong_password" | "scanned" | "no_table" | "not_pdf", "message"}
        {"status": "setup", "job", ...}   the columns need a look first
        {"status": "done", "statement"}   read with a layout approved before
        """
        a = self.account(slug)
        src = self.upload_path(token)
        t0 = time.time()
        try:
            doc = R.read(src, password)
        except R.NeedsPassword as e:
            return {"status": e.kind, "message": str(e), "file": src.name}
        except R.ReadError as e:
            return {"status": e.kind, "message": str(e), "file": src.name}
        if doc.pages and all(p.scanned or not p.words for p in doc.pages):
            return {"status": "scanned", "file": src.name,
                    "message": "This PDF has no text in it. It looks like a scanned paper statement (pictures of "
                               "pages). Version 0.1 reads only PDFs with text, the kind you download from net "
                               "banking. Please download the statement again from net banking, or ask the bank for "
                               "an e-statement."}
        job = secrets.token_hex(8)
        jd = self.root / "jobs" / job
        jd.mkdir(parents=True)
        shutil.copy2(src, jd / "source.pdf")
        R.render_pages(jd / "source.pdf", jd / "pages", password)   # the last use of the password
        (jd / "doc.json").write_text(json.dumps(doc.to_json()), encoding="utf-8")
        (jd / "job.json").write_text(json.dumps({"account": slug, "file": src.name, "encrypted": doc.encrypted,
                                                 "created": datetime.now().isoformat(timespec="seconds"),
                                                 "read_seconds": round(time.time() - t0, 3)}), encoding="utf-8")
        shutil.rmtree(src.parent, ignore_errors=True)
        hs = headers_of(doc)
        if not hs:
            shutil.rmtree(jd, ignore_errors=True)
            return {"status": "no_table", "file": src.name,
                    "message": "I could not find the column headings (Date, Balance and so on) in this PDF. Version "
                               "0.1 needs a statement table with a Date column and a Balance column on each page."}
        from .parse import fits
        prints = {h.fingerprint for h in hs.values()}
        known = None
        mine = self.template(a.get("template") or "")
        if mine and mine.fingerprint in prints and fits(doc, mine):
            known = mine
        elif not mine:
            known = next((t for t in self.templates() if t.fingerprint in prints and t.approved and fits(doc, t)), None)
        if known:
            return self.finish(job, known, how="known")
        return {"status": "setup", "job": job, "file": src.name,
                "reason": ("This statement's layout is different from the one saved for this account. The bank may "
                           "have changed its design. Please check the columns." if mine else
                           "First statement in this layout. Please check how its columns were read.")}

    def job_dir(self, job: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{16}", job or ""):
            raise AppError("Unknown statement. Please drop it again.", 404)
        d = self.root / "jobs" / job
        if not (d / "doc.json").exists():
            raise AppError("This statement is no longer waiting. Please drop it again.", 404)
        return d

    def job_doc(self, job: str) -> tuple[R.Doc, dict]:
        d = self.job_dir(job)
        return (R.Doc.from_json(json.loads((d / "doc.json").read_text(encoding="utf-8"))),
                json.loads((d / "job.json").read_text(encoding="utf-8")))

    def proposal(self, job: str) -> dict:
        doc, info = self.job_doc(job)
        a = self.account(info["account"])
        t = propose(doc, a.get("bank") or a["name"])
        if t is None:
            raise AppError("No column headings were found in this statement.")
        hs = headers_of(doc)
        first = min(hs)
        page = doc.pages[first - 1]
        out = self.preview(job, t.to_dict())
        out.update({"template": t.to_dict(), "notes": t.notes, "page": first, "page_width": page.width,
                    "page_height": page.height, "header": {"top": hs[first].top, "bottom": hs[first].bottom},
                    "pages": len(doc.pages), "file": info["file"], "account": info["account"]})
        return out

    @staticmethod
    def _template_from(d: dict) -> Template:
        try:
            t = Template.from_dict(d)
        except (ValueError, KeyError, TypeError) as e:
            raise AppError(f"These column settings could not be used: {e}") from None
        for c in t.columns:
            if c["role"] not in ROLES:
                raise AppError("Unknown column type.")
        return t

    def preview(self, job: str, tdict: dict, limit: int = 14) -> dict:
        doc, _ = self.job_doc(job)
        t = self._template_from(tdict)
        probs = t.problems()
        if probs:
            return {"problems": probs, "rows": [], "proof": None, "count": 0}
        from .parse import fit_dates
        if not t.date_format:
            fit_dates(doc, t)
        p = parse(doc, t)
        pr = prove(p)
        rows = [{**_row(r), "status": s["status"]} for r, s in zip(p.rows[:limit], pr["rows"][:limit])]
        return {"problems": [], "rows": rows, "count": len(p.rows), "proof": _short_proof(pr),
                "date_format": t.date_format, "date_fill": t.date_fill, "desc_above": t.desc_above,
                "notes_rows": sum(1 for r in p.rows if r.note)}

    def confirm(self, job: str, tdict: dict, name: str = "") -> dict:
        doc, info = self.job_doc(job)
        t = self._template_from(tdict)
        probs = t.problems()
        if probs:
            raise AppError(" ".join(probs))
        from .parse import fit_dates
        if not t.date_format:
            fit_dates(doc, t)
        if not t.date_format:
            raise AppError("The dates in the Date column could not be read. Check the Date column.")
        hs = headers_of(doc)
        h = hs[min(hs)]
        t.fingerprint, t.labels, t.label_cx = h.fingerprint, h.labels, [c.cx for c in h.cells]
        from .parse import wrap_seen
        t.wrap_seen = wrap_seen(doc, t)
        a = self.account(info["account"])
        t.name = (name or "").strip() or f"{a.get('bank') or a['name']} layout"
        t.id = slugify(t.name)
        t.approved = today()
        with self.lock:
            t = self.save_template(t)
            a["template"] = t.id
            self._save_account(a)
        return self.finish(job, t, how="approved")

    def finish(self, job: str, t: Template, how: str = "known") -> dict:
        jd = self.job_dir(job)
        doc, info = self.job_doc(job)
        slug = info["account"]
        a = self.account(slug)
        t0 = time.time()
        p = parse(doc, t)
        secs = time.time() - t0 + info.get("read_seconds", 0)
        if not p.rows:
            raise AppError("No rows were read from this statement with this layout. Check the columns.",
                           job=job)
        dates = sorted(r.date for r in p.rows if r.date)
        pfrom, pto = (dates[0], dates[-1]) if dates else ("unknown", "unknown")
        sid = f"{pfrom}_{pto}"
        sdir = self.root / "accounts" / slug / "statements" / sid
        with self.lock:
            if sdir.exists():
                sdir.rename(sdir.with_name(f"{sid}-replaced-{datetime.now():%Y%m%d-%H%M%S}"))
            sdir.mkdir(parents=True)
            shutil.move(str(jd / "source.pdf"), sdir / "source.pdf")
            shutil.move(str(jd / "pages"), sdir / "pages")
            data = {"id": sid, "file": info["file"], "sha256": doc.sha256, "encrypted": info.get("encrypted", False),
                    "pages": len(doc.pages), "read_at": datetime.now().isoformat(timespec="seconds"),
                    "tool": __version__, "seconds": round(secs, 3), "period_from": pfrom, "period_to": pto,
                    "template": t.to_dict(), "how": how, "parsed": p.to_dict()}
            (sdir / "read.json").write_text(json.dumps(data), encoding="utf-8")
            shutil.rmtree(jd, ignore_errors=True)
            if doc.sha256 in sample_hashes() and not a.get("sample"):
                a["sample"] = True
                self._save_account(a)
            if not a.get("template"):
                a["template"] = t.id
                self._save_account(a)
        return {"status": "done", "how": how, "statement": self.statement(slug, sid)}

    # ------------------------------------------------------------------ statements
    def statement_dir(self, slug: str, sid: str) -> Path:
        self.account_dir(slug)
        if not re.fullmatch(r"[0-9a-z_-]{1,80}", sid or ""):
            raise AppError("Unknown statement.", 404)
        d = self.root / "accounts" / slug / "statements" / sid
        if not (d / "read.json").exists():
            raise AppError("Unknown statement.", 404)
        return d

    def _load(self, slug: str, sid: str) -> dict:
        return json.loads((self.statement_dir(slug, sid) / "read.json").read_text(encoding="utf-8"))

    def _previous(self, slug: str, pfrom: str) -> dict | None:
        best = None
        for d in (self.root / "accounts" / slug / "statements").glob("*"):
            if "-replaced-" in d.name or not (d / "read.json").exists():
                continue
            try:
                to = d.name.split("_")[1]
            except IndexError:
                continue
            if to < pfrom and (best is None or to > best[0]):
                best = (to, d.name)
        return self._summary(slug, best[1]) if best else None

    def statement(self, slug: str, sid: str) -> dict:
        data = self._load(slug, sid)
        a = self.account(slug)
        from .parse import Found, Parsed, Row
        pd = data["parsed"]
        p = Parsed([Row(**r) for r in pd["rows"]], [Found(**f) for f in pd["found"]], pd["unread"], pd["notes"],
                   pd["pages"], pd["pages_with_rows"], pd["scanned_pages"], pd["account_last4"], pd["table_x0"],
                   pd["table_x1"])
        prev = self._previous(slug, data["period_from"])
        prev_close = None
        if prev:
            prev_close = prev["closing_printed"] if prev["closing_printed"] is not None else prev["closing_computed"]
        pr = prove(p, prev_close, f"the statement {prev['period_from']} to {prev['period_to']}" if prev else "",
                   a.get("last4") or "")
        exports = sorted((x.name for x in (self.statement_dir(slug, sid) / "exports").glob("*")), reverse=True) \
            if (self.statement_dir(slug, sid) / "exports").exists() else []
        return {"id": sid, "account": {"slug": slug, "name": a["name"], "bank": a.get("bank", ""),
                                       "sample": bool(a.get("sample")), "ledger": a.get("ledger", ""),
                                       "other_ledger": a.get("other_ledger", ""), "company": a.get("company", "")},
                "file": data["file"], "sha256": data["sha256"], "pages": data["pages"], "read_at": data["read_at"],
                "seconds": data["seconds"], "period_from": data["period_from"], "period_to": data["period_to"],
                "template": {k: data["template"][k] for k in ("id", "name", "approved")}, "how": data.get("how", ""),
                "rows": [_row(r) for r in p.rows], "proof": pr, "notes": p.notes, "unread": p.unread,
                "encrypted": data.get("encrypted", False), "exports": exports,
                "previous": prev["id"] if prev else None}

    def _summary(self, slug: str, sid: str) -> dict:
        data = self._load(slug, sid)
        from .parse import Found, Parsed, Row
        pd = data["parsed"]
        p = Parsed([Row(**r) for r in pd["rows"]], [Found(**f) for f in pd["found"]], pd["unread"], pd["notes"],
                   pd["pages"], pd["pages_with_rows"], pd["scanned_pages"], pd["account_last4"], pd["table_x0"],
                   pd["table_x1"])
        pr = prove(p)
        return {"id": sid, "file": data["file"], "period_from": data["period_from"], "period_to": data["period_to"],
                "rows": len(p.rows), "verdict": pr["verdict"], "opening": pr["opening"],
                "closing_printed": pr["closing_printed"], "closing_computed": pr["closing_computed"],
                "rows_failed": pr["rows_failed"], "pages": data["pages"], "read_at": data["read_at"]}

    def page_image(self, slug_or_job: str, sid: str | None, n: int) -> Path:
        d = (self.statement_dir(slug_or_job, sid) if sid else self.job_dir(slug_or_job)) / "pages"
        p = d / f"page-{int(n)}.png"
        if not p.exists():
            raise AppError("No such page.", 404)
        return p

    def row_crop(self, slug: str, sid: str, n: int) -> Path:
        d = self.statement_dir(slug, sid)
        out = d / "crops" / f"row-{int(n)}.png"
        if out.exists():
            return out
        data = self._load(slug, sid)
        rows = data["parsed"]["rows"]
        if not 1 <= int(n) <= len(rows):
            raise AppError("No such row.", 404)
        r = rows[int(n) - 1]
        x0, x1 = data["parsed"]["table_x0"], data["parsed"]["table_x1"]
        out.parent.mkdir(exist_ok=True)
        scale = json.loads((d / "pages" / "scale.json").read_text())["scale"] if (d / "pages" / "scale.json").exists() \
            else 2.0
        parts = []
        for k, (page, top, bottom) in enumerate(r["spans"]):
            part = out.with_name(f"row-{int(n)}-part{k}.png") if len(r["spans"]) > 1 else out
            parts.append(R.crop(d / "pages" / f"page-{int(page)}.png", (x0 - 6, top - 16, x1 + 6, bottom + 16), part,
                                scale, mark=(top - 3, bottom + 3)))
        if len(parts) > 1:      # a row that crosses a page break: its parts one under the other
            from PIL import Image
            ims = [Image.open(x).convert("RGB") for x in parts]
            gap = 10
            sheet = Image.new("RGB", (max(i.width for i in ims), sum(i.height for i in ims) + gap * (len(ims) - 1)),
                              (20, 33, 61))
            y = 0
            for im in ims:
                sheet.paste(im, (0, y))
                y += im.height + gap
            sheet.save(out, optimize=True)
            for im, x in zip(ims, parts):
                im.close()
                x.unlink()
        return out

    def export(self, slug: str, sid: str, kind: str, with_failures: bool = False, ledger: str | None = None,
               other_ledger: str | None = None, company: str | None = None) -> dict:
        from . import export as X
        s = self.statement(slug, sid)
        d = self.statement_dir(slug, sid) / "exports"
        d.mkdir(exist_ok=True)
        base = X.base_name(s, with_failures)
        try:
            if kind == "xlsx":
                out = X.write_xlsx(s, d / f"{base}_ledger.xlsx", with_failures)
            elif kind == "csv":
                out = X.write_csv(s, d / f"{base}_ledger.csv", with_failures)
            elif kind == "tally":
                if ledger is not None or other_ledger is not None or company is not None:
                    self.update_account(slug, ledger=ledger, other_ledger=other_ledger, company=company)
                    s = self.statement(slug, sid)
                acc = s["account"]
                out = X.write_tally(s, d / f"{base}_tally.xml", acc["ledger"], acc["other_ledger"], acc["company"],
                                    with_failures)
            elif kind == "report":
                for st in s["proof"]["rows"]:
                    if st["status"] == "fail":
                        self.row_crop(slug, sid, st["n"])
                out = X.write_report(s, d / f"{base}_check-report.html", self.statement_dir(slug, sid) / "crops")
            else:
                raise AppError("Unknown export.")
        except X.Blocked as e:
            raise AppError(str(e), 409) from None
        except ValueError as e:
            raise AppError(str(e)) from None
        return {"name": out.name, "url": f"/files/{slug}/{sid}/{out.name}", "path": str(out)}

    def export_path(self, slug: str, sid: str, name: str) -> Path:
        d = self.statement_dir(slug, sid) / "exports"
        p = (d / safe_name(name)).resolve()
        if p.parent != d.resolve() or not p.exists():
            raise AppError("No such file.", 404)
        return p

    # ------------------------------------------------------------------ samples
    def sample_files(self) -> dict:
        d = self.root / "sample-statements"
        if not (d / "truth.json").exists():
            d.mkdir(parents=True, exist_ok=True)
            for f in SAMPLES.iterdir():
                if f.is_file():
                    shutil.copy2(f, d / f.name)
        truth = json.loads((d / "truth.json").read_text(encoding="utf-8"))
        files = [{"file": s["file"], "bank": s["bank"], "holder": s["holder"], "account": s["account"],
                  "password": s["password"], "pages": s["pages"], "rows": len(s["rows"]),
                  "planted": [i + 1 for i in s["planted"]]} for s in truth["statements"]]
        files += [{"file": f, "bank": "Peacock Sample Bank", "holder": "", "account": "", "password": "", "pages": 0,
                   "rows": 0, "planted": [], "scanned": True} for f in truth.get("scanned", [])]
        return {"folder": str(d), "files": files, "password": next((f["password"] for f in files if f["password"]), "")}

    def sample_upload(self, name: str) -> dict:
        info = self.sample_files()
        if name not in {f["file"] for f in info["files"]}:
            raise AppError("Unknown sample file.", 404)
        p = Path(info["folder"]) / name
        return self.save_upload(p.name, p.read_bytes())

    def has_samples(self) -> bool:
        return (self.root / "sample-statements").exists() or any(a.get("sample") for a in self.accounts())


def _locked(p: Path) -> bool:
    try:
        return R.is_locked(p)
    except R.ReadError:
        return False


def _row(r) -> dict:
    d = r if isinstance(r, dict) else r.__dict__
    return {**{k: d[k] for k in ("n", "date", "description", "reference", "debit", "credit", "balance", "page")},
            "note": d.get("note", "")}


def _short_proof(pr: dict) -> dict:
    return {k: pr[k] for k in ("verdict", "opening", "closing_printed", "closing_computed", "credits", "debits",
                               "n_credits", "n_debits", "rows_ok", "rows_failed", "rows_unchecked")} | \
        {"checks": pr["checks"]}
