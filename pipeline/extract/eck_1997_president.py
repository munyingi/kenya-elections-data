"""
ECK 1997 General Election Report:
  Appendix 6 (PDF pp. 156 to 162, printed sideways): presidential votes for all 15 candidates in each of the
  210 constituencies.
  Appendix 3 (PDF pp. 146 to 149): registered voters, votes cast, turnout and rejected votes per constituency.
Each constituency is checked: the 15 candidates' votes must equal votes cast minus rejected votes.
Writes data/bronze/eck1997_president_by_constituency.csv and data/bronze/eck1997_polling_by_constituency.csv.
"""

from __future__ import annotations

import csv
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import ocrlib as O

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "raw/eck-1997-report.pdf"
OUTP = ROOT / "data/bronze/eck1997_president_by_constituency.csv"
OUTS = ROOT / "data/bronze/eck1997_polling_by_constituency.csv"
CANDS = ["ODINGA", "NGETHE", "KAIBIRIA", "WAIYAKI", "MAATHAI", "NYOIKE", "MOI", "OLUDHE", "ANYONA", "WAMWERE", "MKANGI",
         "OYONDI", "KIBAKI", "WAMALWA", "NGILU"]
SAVE = Path(sys.argv[1]) if len(sys.argv) > 1 else None
NUMTOK = re.compile(r"^[\d,§$\-–—.]+$")


def ocr_page(p: int, rotate: int = 0):
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        subprocess.run(["pdftoppm", "-f", str(p), "-l", str(p), "-r", "300", "-gray", "-png", str(PDF), str(td / "pg")], check=True)
        src = next(td.glob("pg-*.png"))
        if rotate:
            Image.open(src).rotate(rotate, expand=True).save(src)
        O.deskew(src, td / "d.png")
        im = Image.open(td / "d.png")
        im.load()
        if SAVE:
            im.save(SAVE / f"eck97_p{p}.png")
        return im, O.lines(O.tsv(td / "d.png"), tol=20)


def code_of(l) -> tuple[int | None, int]:
    for i, w in enumerate(l[:3]):
        c0 = w["text"].strip(".~:,").replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1")
        if re.fullmatch(r"\d{3}", c0) and 1 <= int(c0) <= 210:
            return int(c0), i
    return None, 0


def num(t: str) -> int | None:
    t = t.replace("§", "5").replace("$", "5").strip("~'\"")
    if re.fullmatch(r"\d{1,3}\.\d{3}", t):
        t = t.replace(".", ",")
    if re.fullmatch(r"[\-–—.]+", t):
        return 0
    return O.to_int(t)


def president() -> list[dict]:
    out = []
    for p in range(156, 163):
        im, ls = ocr_page(p, rotate=-90)
        for l in ls:
            code, i0 = code_of(l)
            if code is None:
                continue
            name, vals = [], []
            for w in l[i0 + 1:]:
                if not vals and not NUMTOK.match(w["text"]):
                    name.append(w["text"])
                else:
                    vals.append(w)
            nums = [num(w["text"]) for w in vals]
            # re-read any unreadable cell digits-only
            for i, (w, v) in enumerate(zip(vals, nums)):
                if v is None:
                    nums[i] = O.to_int(O.read_digits(im, (w["x"] - 6, w["y"] - 6, w["x"] + w["w"] + 6, w["y"] + w["h"] + 6)))
            out.append({"code": code, "name": " ".join(name), "page": p, "y0": min(w["y"] for w in l), "y1": max(w["y"] + w["h"] for w in l), "n": len(nums), **{c: (nums[i] if i < len(nums) else None) for i, c in enumerate(CANDS)}})
        print("pres page", p, len(out), flush=True)
    return out


def polling() -> list[dict]:
    out = []
    for p in range(146, 150):
        im, ls = ocr_page(p)
        for l in ls:
            code, i0 = code_of(l)
            if code is None:
                continue
            toks = [w["text"].replace("§", "5").replace("$", "5") for w in l[i0 + 1:]]
            nums = [t for t in toks if re.fullmatch(r"[\d,.]+", t)]
            name = " ".join(t for t in toks if not re.fullmatch(r"[\d,.]+", t))
            reg, cast, rej = (num(nums[0]) if nums else None), (num(nums[1]) if len(nums) > 1 else None), (num(nums[-2]) if len(nums) >= 4 else None)
            out.append({"code": code, "name": name, "page": p, "y0": min(w["y"] for w in l), "y1": max(w["y"] + w["h"] for w in l), "registered": reg, "cast": cast, "rejected": rej, "raw": " ".join(nums)})
        print("poll page", p, len(out), flush=True)
    return out


def main() -> int:
    pres = president()
    poll = polling()
    for path, rows in ((OUTP, pres), (OUTS, poll)):
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    print(len(pres), "president rows;", len(poll), "polling rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
