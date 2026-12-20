"""Extract IEBC Form 34C (2022 presidential declaration) into a bronze CSV.

Input : raw/iebc-2022-form34c.pdf (3 pages, text layer)
Output: data/bronze/iebc_2022_form34c_president_county.csv

One row per line of the form: 47 counties, the diaspora and the national total, with the
figures exactly as printed. Nothing is corrected here; reconciliation happens in validation.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "raw" / "iebc-2022-form34c.pdf"
OUT = ROOT / "data" / "bronze" / "iebc_2022_form34c_president_county.csv"

# Column order on the form, left to right
COLUMNS = ["registered", "odinga_raila", "ruto_william_samoei", "waihiga_david_mwaure", "wajackoyah_george_luchiri",
           "valid", "rejected"]
LABEL = re.compile(r"^(?:(\d{3})\s+)?(.+?)\s+(?:COUNTY\s+)?TOTAL$")
GAP = 4.0  # points; the form's text layer splits some numbers ("4" "13"), real columns are 40+ points apart


def to_int(s: str) -> int:
    return int(s.replace(",", ""))


def lines(page) -> list[list[dict]]:
    """Words grouped into printed lines by vertical position."""
    out: list[list[dict]] = []
    for w in sorted(page.extract_words(), key=lambda w: (round(w["top"]), w["x0"])):
        if out and abs(out[-1][0]["top"] - w["top"]) < 3:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(l, key=lambda w: w["x0"]) for l in out]


def numbers(words: list[dict]) -> list[str]:
    """Join number fragments that touch, keep columns apart."""
    out: list[list] = []
    for w in words:
        if out and w["x0"] - out[-1][1] < GAP:
            out[-1] = [out[-1][0] + w["text"], w["x1"]]
        else:
            out.append([w["text"], w["x1"]])
    return [t for t, _ in out]


def extract(src: Path = SRC) -> list[dict]:
    rows = []
    with pdfplumber.open(src) as pdf:
        for pno, page in enumerate(pdf.pages, start=1):
            for ws in lines(page):
                texts = [w["text"] for w in ws]
                if "TOTAL" not in texts or texts[0] in ("REGISTERED",):
                    continue
                i = texts.index("TOTAL")
                m = LABEL.match(" ".join(texts[: i + 1]))
                nums = numbers(ws[i + 1:])
                if not m or len(nums) != 7 or not all(re.fullmatch(r"[\d,]+", n) for n in nums):
                    continue
                code, name = m.groups()
                rows.append({"source_id": "iebc-2022-form34c", "page": pno,
                             "line": "national" if name == "NATIONAL" else ("diaspora" if name == "DIASPORA" else "county"),
                             "county_code": code or "", "name_as_printed": name,
                             **{c: to_int(v) for c, v in zip(COLUMNS, nums)}})
    return rows


def main() -> int:
    rows = extract()
    counties = [r for r in rows if r["line"] == "county"]
    if len(counties) != 47 or sum(r["line"] == "national" for r in rows) != 1:
        print(f"expected 47 counties and 1 national line, got {len(counties)} and "
              f"{sum(r['line'] == 'national' for r in rows)}", file=sys.stderr)
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{OUT.relative_to(ROOT)}: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
