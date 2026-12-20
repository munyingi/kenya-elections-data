"""Extract IEBC press release PR050/151226, registered voters at 8 December 2026, into bronze CSVs.

Input : raw/iebc-2026-register-status-2026-12-08.pdf (22 pages, text layer)
Output: data/bronze/iebc_2026_register_county.csv          Annexure 1, 47 counties
        data/bronze/iebc_2026_register_constituency.csv    the constituency annex, 290 constituencies
        data/bronze/iebc_2026_register_printed_totals.csv  the GRAND TOTAL row printed under each annex

Each row gives registered voters aged 18 to 35 and 36 and over, by sex (male, female, others), with sub-totals and a
total. These are status figures, not a certified register. Uses pdftotext -layout. Rows that wrap over two lines
(long constituency names, a page break inside a row) are joined. Values are kept as printed.
"""

from __future__ import annotations

import csv
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "raw" / "iebc-2026-register-status-2026-12-08.pdf"
BRONZE = ROOT / "data" / "bronze"
SOURCE_ID = "iebc-2026-register-status-dec"

COLS = ["age18_35_male", "age18_35_female", "age18_35_others", "age18_35_total",
        "age36plus_male", "age36plus_female", "age36plus_others", "age36plus_total", "total"]
NUM = r"([\d,]+)"
COUNTY = re.compile(r"^\s*(\d{3})\s+(\D+?)\s+" + r"\s+".join([NUM] * 9) + r"\s*$")
GRAND = re.compile(r"^\s*GRAND TOTAL\s+" + r"\s+".join([NUM] * 9) + r"\s*$")
CONST = re.compile(r"^\s*(\d{3})\s+(\D*?)\s*(\d{3})(?=\s|$)(.*)$")
FIGURE = re.compile(r"(?<![\w,])\d{1,3}(?:,\d{3})*(?![\w,])")
PAGE = re.compile(r"Page\s+\d+(\s+of\s+\d+)?")


def to_int(s: str) -> int:
    return int(s.replace(",", ""))


def lines_with_pages(src: Path) -> list[tuple[int, str]]:
    txt = subprocess.run(["pdftotext", "-layout", str(src), "-"], check=True, capture_output=True, text=True).stdout
    return [(pno, ln) for pno, page in enumerate(txt.split("\f"), start=1) for ln in page.splitlines()]


def extract(src: Path = SRC) -> dict[str, list[dict]]:
    lines = lines_with_pages(src)
    out = {"county": [], "constituency": [], "printed_totals": []}
    annex = 0
    i = 0
    while i < len(lines):
        pno, ln = lines[i]
        base = {"source_id": SOURCE_ID, "page": pno}
        if "DISSAGGREGATED BY COUNTIES" in ln or "DISAGGREGATED BY COUNTIES" in ln:
            annex = 1
        elif re.search(r"CONST(ITUENCY)?\s+CODE", ln) and annex == 1:
            annex = 2
        if m := GRAND.match(ln):
            out["printed_totals"].append({**base, "annex": "county" if annex == 1 else "constituency",
                                          **dict(zip(COLS, map(to_int, m.groups())))})
            i += 1
            continue
        if annex == 1 and (m := COUNTY.match(ln)):
            out["county"].append({**base, "county_code": m[1], "county_name": m[2].strip(),
                                  **dict(zip(COLS, map(to_int, m.groups()[2:])))})
        elif annex == 2 and (m := CONST.match(ln)) and 1 <= int(m[3]) <= 290:
            figs = FIGURE.findall(PAGE.sub("", m[4]))
            name = [FIGURE.sub("", PAGE.sub("", m[4])).strip()]
            col = m.start(3)  # text left of the constituency code column on a wrapped line belongs to the county name
            j = i
            while len(figs) < 9:
                j += 1
                if CONST.match(lines[j][1]):
                    raise ValueError(f"page {pno}: constituency {m[3]} has {len(figs)} figures")
                rest = PAGE.sub("", lines[j][1])
                figs += FIGURE.findall(rest)
                name.append(FIGURE.sub("", rest[col:]).strip())
            # a long name is printed on the lines above the codes as well
            k = i - 1
            while k >= 0 and lines[k][1].strip() and not FIGURE.search(lines[k][1]) and not CONST.match(lines[k][1]) \
                    and len(lines[k][1]) - len(lines[k][1].lstrip()) > 30 and "ELECTORAL" not in lines[k][1]:
                name.insert(0, lines[k][1].strip())
                k -= 1
            out["constituency"].append({**base, "county_code": m[1], "constituency_code": m[3],
                                        "constituency_name_as_printed": re.sub(r"\s+", " ", " ".join(x for x in name if x)).strip(),
                                        **dict(zip(COLS, map(to_int, figs[:9])))})
            i = j
        i += 1
    return out


def main() -> int:
    data = extract()
    expect = {"county": 47, "constituency": 290, "printed_totals": 2}
    for k, n in expect.items():
        if len(data[k]) != n:
            print(f"{k}: expected {n} rows, got {len(data[k])}", file=sys.stderr)
            return 1
    for k, rows in data.items():
        path = BRONZE / f"iebc_2026_register_{k}.csv"
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"{path.relative_to(ROOT)}: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
