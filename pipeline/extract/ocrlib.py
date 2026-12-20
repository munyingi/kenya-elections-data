"""Small OCR helpers for scanned ECK tables: page OCR with word boxes, and digit-only re-reading of a cell."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

NUM = re.compile(r"^\d{1,3}(,\d{3})*$|^\d+$")


def tsv(img: Path, psm: int = 6) -> list[dict]:
    out = subprocess.run(["tesseract", str(img), "stdout", "--psm", str(psm), "tsv"], capture_output=True, text=True).stdout
    rows = []
    for line in out.splitlines()[1:]:
        p = line.split("\t")
        if len(p) < 12 or not p[11].strip():
            continue
        rows.append({"block": int(p[2]), "par": int(p[3]), "line": int(p[4]), "x": int(p[6]), "y": int(p[7]), "w": int(p[8]),
                     "h": int(p[9]), "conf": float(p[10]), "text": p[11].strip()})
    return rows


def lines(words: list[dict], tol: int = 18) -> list[list[dict]]:
    """Group words into visual lines by their vertical centre."""
    ws = sorted(words, key=lambda w: (w["y"] + w["h"] / 2, w["x"]))
    out: list[list[dict]] = []
    for w in ws:
        c = w["y"] + w["h"] / 2
        if out and abs((out[-1][0]["y"] + out[-1][0]["h"] / 2) - c) <= tol:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(l, key=lambda w: w["x"]) for l in out]


def read_digits(im: Image.Image, box: tuple[int, int, int, int], scale: int = 3, psm: int = 7) -> str:
    """Re-read one numeric cell with a digits-only whitelist."""
    x0, y0, x1, y1 = box
    crop = im.crop((max(0, x0), max(0, y0), min(im.width, x1), min(im.height, y1))).convert("L")
    crop = ImageOps.expand(crop, border=20, fill=255).resize(((x1 - x0 + 40) * scale, (y1 - y0 + 40) * scale), Image.LANCZOS)
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        crop.save(f.name)
        r = subprocess.run(["tesseract", f.name, "stdout", "--psm", str(psm), "-c", "tessedit_char_whitelist=0123456789,."],
                           capture_output=True, text=True).stdout.strip()
    return r.replace(" ", "")


def to_int(s: str) -> int | None:
    s = s.replace(".", ",").strip(",")
    if not s or not re.fullmatch(r"[\d,]+", s):
        return None
    if "," in s and not re.fullmatch(r"\d{1,3}(,\d{3})+", s):
        return None
    return int(s.replace(",", ""))


def deskew(path: Path, out: Path, rng: float = 1.5, step: float = 0.05) -> float:
    """Straighten a scanned page by maximising the variance of row ink (projection profile). Returns the angle used."""
    import numpy as np
    im = Image.open(path).convert("L")
    small = im.resize((im.width // 4, im.height // 4))
    a = 255 - np.asarray(small, dtype=np.float32)
    best, ang = -1.0, 0.0
    for t in np.arange(-rng, rng + 1e-9, step):
        r = np.asarray(Image.fromarray(a.astype("uint8")).rotate(t, resample=Image.BILINEAR), dtype=np.float32)
        v = r.sum(axis=1).var()
        if v > best:
            best, ang = v, float(t)
    im.rotate(ang, resample=Image.BICUBIC, fillcolor=255, expand=False).save(out)
    return ang


def options(im: Image.Image, box: tuple[int, int, int, int], token: str = "") -> list[int]:
    """Every plausible integer reading of a numeric cell: the page-level token plus two digits-only re-reads."""
    out = []
    for raw in (token, read_digits(im, box, 3, 7), read_digits(im, box, 2, 8)):
        v = to_int(raw)
        if v is not None and v not in out:
            out.append(v)
    return out
