"""Command line. The browser app (bankledger app) is the main way to use the tool; these commands are for people
who script it. Both use the same data folder, layouts and history.

    bankledger app                                  the app in your browser (what run.bat and run.sh start)
    bankledger convert STATEMENT.pdf ... [--account NAME] [--out DIR]
    bankledger watch FOLDER --account NAME [--once]
    bankledger samples [--out DIR]
    bankledger evaluate [--variants N]
    bankledger layouts
"""
from __future__ import annotations

import argparse
import getpass
import os
import shutil
import sys
import time
from pathlib import Path

from . import __version__
from .amounts import indian
from .app import DEFAULT_PORT, default_data_dir, serve
from .check import VERDICT_WORDS
from .store import AppError, Store

PW_ENV = "BANKLEDGER_PASSWORD"


def _store(args) -> Store:
    return Store(args.data or default_data_dir())


def _account(st: Store, name: str, bank: str = "") -> str:
    for a in st.accounts():
        if a["name"].lower() == name.lower() or a["slug"] == name:
            return a["slug"]
    return st.create_account(name, bank)["slug"]


def _print_proof(s: dict) -> None:
    p = s["proof"]
    print(f"  {s['period_from']} to {s['period_to']}: {len(s['rows'])} rows, {s['pages']} pages")
    print(f"  Opening {indian(p['opening'])} + credits {indian(p['credits'])} - debits {indian(p['debits'])} "
          f"= {indian(p['closing_computed'])}; printed closing {indian(p['closing_printed'], 'not printed')}")
    for c in p["checks"]:
        mark = {"ok": "agrees ", "fail": "FAILS  ", "missing": "missing", "warn": "look   "}.get(c["status"], c["status"])
        print(f"  [{mark}] {c['title']}: {c['detail']}")
    for r in p["rows"]:
        if r["status"] == "fail":
            print(f"  Row {r['n']}: {r['reason']}")
    print(f"  Result: {VERDICT_WORDS[p['verdict']]}")


def _password(path: Path, ask: bool) -> str | None:
    pw = os.environ.get(PW_ENV)
    if pw:
        return pw
    if ask and sys.stdin.isatty():
        return getpass.getpass(f"Password for {path.name} (not shown, not saved): ")
    return None


def _read_one(st: Store, slug: str, path: Path, yes: bool, interactive: bool = True) -> dict | None:
    tok = st.save_upload(path.name, path.read_bytes())["token"]
    pw = None
    for attempt in range(3):
        r = st.read(slug, tok, pw)
        if r["status"] not in ("password", "wrong_password"):
            break
        if attempt:
            print(f"  {r['message']}")
        pw = _password(path, interactive)
        if pw is None:
            print(f"  {path.name} is locked. Set {PW_ENV} or run this in a terminal to type the password.")
            return None
        tok = st.save_upload(path.name, path.read_bytes())["token"] if not (st.root / "uploads" / tok).exists() else tok
    pw = None
    if r["status"] == "setup":
        prop = st.proposal(r["job"])
        t = prop["template"]
        print(f"  New layout. Columns found from the headings on page {prop['page']}:")
        for c in t["columns"]:
            print(f"    {c['label'] or '(no heading)':<28} {c['role']:<12} x {c['x0']:.1f} to {c['x1']:.1f}")
        pr = prop["proof"]
        if prop.get("problems"):
            print("  " + " ".join(prop["problems"]))
        else:
            print(f"  With these columns: {prop['count']} rows, {VERDICT_WORDS[pr['verdict']]} "
                  f"(running balance agrees on {pr['rows_ok']} of {prop['count']}).")
        if not yes:
            if not (interactive and sys.stdin.isatty()):
                print("  Not saved. Check the columns in the app (bankledger app), or pass --yes to accept them.")
                return None
            if input("  Use this layout and save it? [y/N] ").strip().lower() not in ("y", "yes"):
                print("  Not saved. Open the app to adjust the columns on the page.")
                return None
        r = st.confirm(r["job"], t)
    if r["status"] != "done":
        print(f"  {r.get('message') or r['status']}")
        return None
    return r["statement"]


def cmd_convert(args) -> int:
    st = _store(args)
    slug = _account(st, args.account, args.bank or "")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    worst = 0
    for f in args.pdfs:
        path = Path(f)
        print(f"{path.name}")
        if not path.is_file():
            print("  Not found.")
            worst = max(worst, 1)
            continue
        try:
            s = _read_one(st, slug, path, args.yes)
        except AppError as e:
            print(f"  {e}")
            worst = max(worst, 1)
            continue
        if s is None:
            worst = max(worst, 1)
            continue
        _print_proof(s)
        fails = s["proof"]["verdict"] == "fails"
        if fails and not args.export_with_failures:
            print("  Not exported: it does not tie out. Use --export-with-failures to export with the failing rows marked.")
            worst = max(worst, 2)
            continue
        kinds = ["xlsx", "csv", "report"] + (["tally"] if args.ledger else [])
        for k in kinds:
            r = st.export(slug, s["id"], k, args.export_with_failures, ledger=args.ledger,
                          other_ledger=args.other_ledger, company=args.company)
            shutil.copy2(r["path"], out / r["name"])
            print(f"  Wrote {out / r['name']}")
        if fails:
            worst = max(worst, 2)
    return worst


def cmd_watch(args) -> int:
    """Read every new PDF that appears in a folder, with layouts already approved. The folder is only read."""
    st = _store(args)
    slug = _account(st, args.account)
    folder = Path(args.folder)
    out = Path(args.out) if args.out else None
    seen_file = st.account_dir(slug) / "watch-seen.txt"
    seen = set(seen_file.read_text().split()) if seen_file.exists() else set()
    print(f"Watching {folder} for statement PDFs (read only). Ctrl+C to stop.")
    import hashlib
    while True:
        for p in sorted(folder.glob("*.pdf")) + sorted(folder.glob("*.PDF")):
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            if h in seen:
                continue
            print(p.name)
            try:
                s = _read_one(st, slug, p, yes=False, interactive=False)
            except AppError as e:
                print(f"  {e}")
                s = None
            if s is not None:
                _print_proof(s)
                if out and s["proof"]["verdict"] != "fails":
                    out.mkdir(parents=True, exist_ok=True)
                    for k in ("xlsx", "csv", "report"):
                        r = st.export(slug, s["id"], k)
                        shutil.copy2(r["path"], out / r["name"])
            seen.add(h)
            seen_file.write_text("\n".join(sorted(seen)))
        if args.once:
            return 0
        time.sleep(args.interval)


def cmd_samples(args) -> int:
    from .store import SAMPLES
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for f in SAMPLES.iterdir():
        if f.is_file():
            shutil.copy2(f, out / f.name)
    print(f"Sample statements (invented) written to {out}. The locked one's password is in truth.json and the README.")
    return 0


def cmd_layouts(args) -> int:
    st = _store(args)
    ts = st.templates()
    if not ts:
        print("No layouts saved yet.")
    for t in ts:
        print(f"{t.id}: {t.name}, approved {t.approved or 'not yet'}; columns: " +
              ", ".join(f"{c['label'] or '-'}={c['role']}" for c in t.columns))
    return 0


def cmd_app(args) -> int:
    st = _store(args)
    serve(st, args.port, not args.no_browser, host=args.host)
    return 0


def cmd_evaluate(args) -> int:
    from .evaluate import run
    run(args.out, args.variants)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bankledger", description="Bank statement PDFs to a verified ledger, on your "
                                                                 "own computer. Start with: bankledger app")
    ap.add_argument("--version", action="version", version=f"bankledger {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    def data(p):
        p.add_argument("--data", help=f"data folder (default {default_data_dir()})")

    p = sub.add_parser("app", help="the app in your browser")
    data(p)
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--host", default="127.0.0.1", help=argparse.SUPPRESS)
    p.add_argument("--no-browser", action="store_true")
    p.set_defaults(fn=cmd_app)

    p = sub.add_parser("convert", help="read statement PDFs, check them, write Excel, CSV, report (and Tally XML)")
    data(p)
    p.add_argument("pdfs", nargs="+")
    p.add_argument("--account", default="Command line", help="which bank account these statements belong to")
    p.add_argument("--bank", help="bank name, when the account is new")
    p.add_argument("--out", default="bankledger-out")
    p.add_argument("--yes", action="store_true", help="accept a new layout as found, without asking")
    p.add_argument("--export-with-failures", action="store_true")
    p.add_argument("--ledger", help="bank ledger name in Tally; writes the Tally import file too")
    p.add_argument("--other-ledger", default=None)
    p.add_argument("--company", default=None)
    p.set_defaults(fn=cmd_convert)

    p = sub.add_parser("watch", help="read new PDFs that appear in a folder (layouts already approved)")
    data(p)
    p.add_argument("folder")
    p.add_argument("--account", required=True)
    p.add_argument("--out")
    p.add_argument("--once", action="store_true")
    p.add_argument("--interval", type=int, default=10)
    p.set_defaults(fn=cmd_watch)

    p = sub.add_parser("samples", help="write the invented sample statements to a folder")
    p.add_argument("--out", default="sample-statements")
    p.set_defaults(fn=cmd_samples)

    p = sub.add_parser("layouts", help="list the bank layouts you approved")
    data(p)
    p.set_defaults(fn=cmd_layouts)

    p = sub.add_parser("evaluate", help="measure the reader on invented statements with a known answer")
    p.add_argument("--out", default="reports")
    p.add_argument("--variants", type=int, default=0, help="also make N more statements per layout (needs reportlab)")
    p.set_defaults(fn=cmd_evaluate)

    args = ap.parse_args(argv)
    if not getattr(args, "fn", None):
        args = ap.parse_args(["app"] + (argv or []))
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
