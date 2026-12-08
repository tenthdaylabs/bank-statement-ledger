"""Open a statement PDF (with its password if it has one), take out the words with their positions, the ruled
lines, and pictures of the pages.

The password is passed in, used to open the file, and dropped. It is never written to disk or to a log.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


class ReadError(Exception):
    """A message for the person, shown as it is."""

    def __init__(self, msg: str, kind: str = "unreadable"):
        super().__init__(msg)
        self.kind = kind


class NeedsPassword(ReadError):
    def __init__(self, wrong: bool = False):
        super().__init__("That password did not open the file. Please check it and try again." if wrong else
                         "This PDF is locked with a password. Type the password to open it. "
                         "It is used only to read the file and is not saved.", "wrong_password" if wrong else "password")
        self.wrong = wrong


@dataclass
class Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass
class Page:
    n: int                      # 1-based
    width: float
    height: float
    words: list[Word] = field(default_factory=list)
    hrules: list[tuple[float, float, float]] = field(default_factory=list)   # x0, x1, y
    images: int = 0
    vrules: list[tuple[float, float, float]] = field(default_factory=list)   # x, top, bottom

    @property
    def scanned(self) -> bool:
        return len(self.words) < 3 and self.images > 0


@dataclass
class Doc:
    name: str
    sha256: str
    pages: list[Page]
    encrypted: bool = False

    @property
    def scanned_pages(self) -> list[int]:
        return [p.n for p in self.pages if p.scanned]

    def to_json(self) -> dict:
        return {"name": self.name, "sha256": self.sha256, "encrypted": self.encrypted,
                "pages": [{"n": p.n, "width": p.width, "height": p.height, "images": p.images,
                           "hrules": p.hrules, "vrules": p.vrules, "words": [[w.text, w.x0, w.x1, w.top, w.bottom] for w in p.words]}
                          for p in self.pages]}

    @classmethod
    def from_json(cls, d: dict) -> "Doc":
        pages = [Page(p["n"], p["width"], p["height"], [Word(*w) for w in p["words"]],
                      [tuple(r) for r in p["hrules"]], p.get("images", 0),
                      [tuple(r) for r in p.get("vrules", [])]) for p in d["pages"]]
        return cls(d["name"], d["sha256"], pages, d.get("encrypted", False))


def _open_pdfium(path: Path, password: str | None):
    import pypdfium2 as pdfium
    try:
        return pdfium.PdfDocument(str(path), password=password or None)
    except pdfium.PdfiumError as e:
        msg = str(e).lower()
        if "password" in msg:
            raise NeedsPassword(wrong=bool(password)) from None
        if "format" in msg or "file" in msg:
            raise ReadError("This file could not be opened as a PDF. It may be damaged, or it is not a PDF.",
                            "not_pdf") from None
        raise ReadError(f"This PDF could not be opened ({e}).", "not_pdf") from None


def is_locked(path: str | Path) -> bool:
    try:
        _open_pdfium(Path(path), None).close()
        return False
    except NeedsPassword:
        return True


def read(path: str | Path, password: str | None = None) -> Doc:
    """Words with positions (points from the top-left of each page), horizontal rules, image counts."""
    import pdfplumber

    path = Path(path)
    data = path.read_bytes()
    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise ReadError("This file is not a PDF. Please drop the statement PDF the bank gave you.", "not_pdf")
    sha = hashlib.sha256(data).hexdigest()
    _open_pdfium(path, password).close()        # gives a clear password answer before anything else
    encrypted = bool(password) and is_locked(path)
    pages: list[Page] = []
    try:
        pdf = pdfplumber.open(str(path), password=password or "")
    except Exception as e:  # noqa: BLE001  pdfminer wraps its own errors
        raise ReadError(f"The PDF opened but its text could not be read ({e.__class__.__name__}).") from None
    with pdf:
        for i, pg in enumerate(pdf.pages, 1):
            words = [Word(w["text"], round(w["x0"], 2), round(w["x1"], 2), round(w["top"], 2), round(w["bottom"], 2))
                     for w in pg.extract_words(x_tolerance=2, y_tolerance=2, keep_blank_chars=False)
                     if w.get("upright", True)]
            rules, vr = [], []
            for e in pg.edges:
                if e.get("orientation") == "h" and abs(e["x1"] - e["x0"]) > 4:
                    rules.append((round(e["x0"], 2), round(e["x1"], 2), round(e["top"], 2)))
                elif e.get("orientation") == "v" and abs(e["bottom"] - e["top"]) > 4:
                    vr.append((round(e["x0"], 2), round(e["top"], 2), round(e["bottom"], 2)))
            pages.append(Page(i, float(pg.width), float(pg.height), words, sorted(set(rules), key=lambda r: (r[2], r[0])),
                              len(pg.images), sorted(set(vr))))
    if not pages:
        raise ReadError("This PDF has no pages.")
    return Doc(path.name, sha, pages, encrypted)


def render_pages(path: str | Path, out_dir: str | Path, password: str | None = None, scale: float = 2.0) -> list[Path]:
    """PNG pictures of every page, for the column screen and the crops of rows that fail."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = _open_pdfium(Path(path), password)
    outs = []
    try:
        for i in range(len(doc)):
            p = out_dir / f"page-{i + 1}.png"
            doc[i].render(scale=scale).to_pil().convert("RGB").save(p, optimize=True)
            outs.append(p)
    finally:
        doc.close()
    (out_dir / "scale.json").write_text(json.dumps({"scale": scale}), encoding="utf-8")
    return outs


def crop(page_png: str | Path, box: tuple[float, float, float, float], out: str | Path, scale: float = 2.0,
         mark: tuple[float, float] | None = None) -> Path:
    """Cut x0, top, x1, bottom (in points) out of a page picture. mark=(top, bottom) outlines that band (the row)."""
    from PIL import Image, ImageDraw

    with Image.open(page_png) as im:
        im = im.convert("RGB")
        x0, t, x1, b = (max(0, round(v * scale)) for v in box)
        x1, b = min(x1, im.width), min(b, im.height)
        part = im.crop((x0, t, x1, b))
        if mark:
            over = Image.new("RGBA", part.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(over)
            y0, y1 = round(mark[0] * scale) - t, round(mark[1] * scale) - t
            d.rectangle((2, y0, part.width - 3, y1), fill=(61, 220, 151, 60), outline=(20, 33, 61, 255), width=3)
            part = Image.alpha_composite(part.convert("RGBA"), over).convert("RGB")
        part.save(out, optimize=True)
    return Path(out)


def word_dicts(page: Page) -> list[dict]:
    return [asdict(w) for w in page.words]
