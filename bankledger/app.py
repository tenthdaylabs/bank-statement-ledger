"""The whole job in a local web page: bank accounts, statements dropped in, columns confirmed on the real page,
rows, the proof, exports, and each account's past months.

    bankledger app [--data FOLDER] [--port 8766]

The server listens on 127.0.0.1 only, answers only requests addressed to 127.0.0.1 or localhost, refuses changes
that do not come from its own page, makes no outside calls and sends nothing anywhere. Passwords typed in the page
are used to open the PDF once and are never written to disk or to a log.
"""
from __future__ import annotations

import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from . import __version__
from .layout import ROLE_WORDS
from .dates import FORMATS
from .store import AppError, Store

STATIC = Path(__file__).parent / "static"
MAX_UPLOAD = 80 * 1024 * 1024
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
DEFAULT_PORT = 8766


def default_data_dir() -> Path:
    return Path.home() / "bankledger-data"


def make_handler(store: Store, allow_any_host: bool = False):
    class H(BaseHTTPRequestHandler):
        server_version = f"bankledger/{__version__}"

        def log_message(self, *a):   # no request log at all: bodies can hold passwords, paths can hold names
            pass

        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, default=str).encode(), "application/json")

        def _host_ok(self) -> bool:
            if allow_any_host:
                return True
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            return host in LOCAL_HOSTS

        def _route(self, method: str):
            if not self._host_ok():
                return self._send(403, b"This page only answers on 127.0.0.1.", "text/plain")
            u = urlparse(self.path)
            parts = [unquote(p) for p in u.path.strip("/").split("/") if p]
            try:
                if method == "GET":
                    return self._get(parts)
                # a header that a plain web form or another site cannot send without our permission
                if self.headers.get("X-Bankledger") != "1":
                    return self._json({"error": "Refused: request did not come from this page."}, 403)
                return self._post(parts)
            except AppError as e:
                return self._json({"error": str(e), **e.extra}, e.code)
            except Exception as e:  # noqa: BLE001  a bug: say so plainly instead of dropping the connection
                import traceback
                traceback.print_exc()
                return self._json({"error": f"Something went wrong inside the tool ({e.__class__.__name__}). "
                                            "Please report it with the bank's layout (no real data)."}, 500)

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 2 * 1024 * 1024:
                raise AppError("Request too large.")
            try:
                return json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                raise AppError("Bad request.") from None

        def _png(self, p: Path):
            return self._send(200, p.read_bytes(), "image/png")

        def _get(self, parts):
            if not parts or parts == ["index.html"]:
                return self._send(200, (STATIC / "app.html").read_bytes(), "text/html; charset=utf-8")
            if parts[0] == "static" and len(parts) >= 2:
                f = (STATIC / "/".join(parts[1:])).resolve()
                if STATIC.resolve() in f.parents and f.is_file():
                    ctype = "font/woff2" if f.suffix == ".woff2" else (mimetypes.guess_type(f.name)[0] or
                                                                      "application/octet-stream")
                    if ctype.startswith("text/") or ctype == "application/javascript":
                        ctype += "; charset=utf-8"
                    return self._send(200, f.read_bytes(), ctype)
                return self._send(404, b"not found", "text/plain")
            if parts[0] == "img":
                if len(parts) == 4 and parts[1] == "job":
                    return self._png(store.page_image(parts[2], None, int(parts[3])))
                if len(parts) == 5 and parts[1] == "page":
                    return self._png(store.page_image(parts[2], parts[3], int(parts[4])))
                if len(parts) == 5 and parts[1] == "row":
                    return self._png(store.row_crop(parts[2], parts[3], int(parts[4])))
                return self._send(404, b"not found", "text/plain")
            if parts[0] == "files" and len(parts) == 4:
                p = store.export_path(parts[1], parts[2], parts[3])
                ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                disp = "inline" if p.suffix == ".html" else "attachment"
                return self._send(200, p.read_bytes(), ctype,
                                  {"Content-Disposition": f"{disp}; filename*=UTF-8''{quote(p.name)}"})
            if parts[0] != "api":
                return self._send(404, b"not found", "text/plain")
            a = parts[1:]
            if a == ["info"]:
                return self._json({"version": __version__, "data": str(store.root), "samples": store.has_samples(),
                                   "roles": ROLE_WORDS, "date_formats": FORMATS})
            if a == ["accounts"]:
                return self._json({"accounts": store.accounts(), "data": str(store.root),
                                   "samples": store.has_samples()})
            if a == ["samples"]:
                return self._json(store.sample_files())
            if len(a) == 2 and a[0] == "accounts":
                return self._json(store.account_info(a[1]))
            if len(a) == 4 and a[0] == "accounts" and a[2] == "statements":
                return self._json(store.statement(a[1], a[3]))
            if len(a) == 2 and a[0] == "jobs":
                return self._json(store.proposal(a[1]))
            return self._json({"error": "not found"}, 404)

        def _post(self, parts):
            a = parts[1:] if parts and parts[0] == "api" else None
            if a is None:
                return self._json({"error": "not found"}, 404)
            if a == ["upload"]:
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_UPLOAD:
                    raise AppError(f"That file is larger than {MAX_UPLOAD // (1024 * 1024)} MB.")
                name = unquote(self.headers.get("X-Filename") or "statement.pdf")
                return self._json(store.save_upload(name, self.rfile.read(n)))
            b = self._body()
            if a == ["accounts"]:
                return self._json(store.create_account(b.get("name", ""), b.get("bank", ""), b.get("last4", ""),
                                                       b.get("ledger", ""), b.get("other_ledger", ""),
                                                       b.get("company", "")))
            if a == ["samples"]:
                return self._json(store.sample_files())
            if len(a) == 2 and a[0] == "accounts":
                return self._json(store.update_account(a[1], ledger=b.get("ledger"), other_ledger=b.get("other_ledger"),
                                                       company=b.get("company"), bank=b.get("bank")))
            if len(a) == 3 and a[0] == "accounts" and a[2] == "read":
                pw = b.get("password") or None
                try:
                    return self._json(store.read(a[1], b.get("token", ""), pw))
                finally:
                    pw = None   # noqa: F841
                    b.pop("password", None)
            if len(a) == 3 and a[0] == "accounts" and a[2] == "sample":
                return self._json(store.sample_upload(str(b.get("file", ""))))
            if len(a) == 3 and a[0] == "jobs" and a[2] == "preview":
                return self._json(store.preview(a[1], b.get("template") or {}))
            if len(a) == 3 and a[0] == "jobs" and a[2] == "confirm":
                return self._json(store.confirm(a[1], b.get("template") or {}, b.get("name", "")))
            if len(a) == 5 and a[0] == "accounts" and a[2] == "statements" and a[4] == "export":
                return self._json(store.export(a[1], a[3], str(b.get("kind", "")), bool(b.get("with_failures")),
                                               b.get("ledger"), b.get("other_ledger"), b.get("company")))
            return self._json({"error": "not found"}, 404)

    return H


def serve(store: Store, port: int = DEFAULT_PORT, open_browser: bool = True, block: bool = True,
          host: str = "127.0.0.1"):
    srv = ThreadingHTTPServer((host, port), make_handler(store, allow_any_host=host != "127.0.0.1"))
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    if not block:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv, url
    print(f"Bank statement ledger is running at {url}")
    print(f"Your data folder: {store.root}")
    print("Keep this window open while you work. Ctrl+C (or close the window) to stop.")
    if open_browser:
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        srv.server_close()
    return srv, url
