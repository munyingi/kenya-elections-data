"""Extract the presidential candidates from Gazette Notice 7995 (1 July 2022), First Schedule.

Input : raw/iebc-2022-candidates-gazette.pdf
Output: data/bronze/iebc_2022_presidential_candidates.csv

Columns are found from the header words on each page (Surname, Other Names, Running Mate Surname,
Running Mate Other Names, Party Code, Political Party Name, Abbrv). A party name that wraps onto the
lines just above and below its row is joined back together. Values are kept as printed.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "raw" / "iebc-2022-candidates-gazette.pdf"
OUT = ROOT / "data" / "bronze" / "iebc_2022_presidential_candidates.csv"
FIELDS = ["surname", "other_names", "running_mate_surname", "running_mate_other_names", "party_code", "party_name", "abbreviation"]


def columns(words):
    """x positions where each column starts, from the header row."""
    hdr = {}
    for w in words:
        if w["text"] == "Surname":
            hdr.setdefault("surname", []).append(w["x0"])
        elif w["text"] == "Other":
            hdr.setdefault("other", []).append(w["x0"])
        elif w["text"] == "Code":
            hdr["party_code"] = w["x0"] - 4
        elif w["text"] == "Political":
            hdr["party_name"] = w["x0"] - 8
        elif w["text"] == "Abbrv":
            hdr["abbreviation"] = w["x0"] - 8
    s, o = sorted(hdr["surname"]), sorted(hdr["other"])
    return [("surname", s[0] - 4), ("other_names", o[0] - 4), ("running_mate_surname", s[1] - 4),
            ("running_mate_other_names", o[1] - 4), ("party_code", hdr["party_code"]), ("party_name", hdr["party_name"]),
            ("abbreviation", hdr["abbreviation"])]


def main() -> int:
    rows = []
    with pdfplumber.open(SRC) as pdf:
        for pno in (1, 2):
            page = pdf.pages[pno - 1]
            text = page.extract_text() or ""
            words = page.extract_words()
            top = next((w["top"] for w in words if w["text"] == "PRESIDENTIAL"), 0) if pno == 1 else 0
            end = next((w["top"] for w in words if w["text"] == "SECOND"), 1e9)
            words = [w for w in words if top < w["top"] < end]
            cols = columns(words)
            starts = [x for _, x in cols]

            def col_of(w):
                return cols[max(i for i, x in enumerate(starts) if w["x0"] >= x)][0] if w["x0"] >= starts[0] else None

            codes = [w for w in words if re.fullmatch(r"\d{3,4}", w["text"]) and col_of(w) == "party_code"]
            for c in codes:
                line = [w for w in words if abs(w["top"] - c["top"]) < 3]
                rec = {f: [] for f in FIELDS}
                for w in sorted(line, key=lambda w: w["x0"]):
                    rec[col_of(w)].append(w["text"])
                wrap = [w for w in words if 0 < abs(w["top"] - c["top"]) < 9 and col_of(w) == "party_name"]
                above = [w["text"] for w in sorted(wrap, key=lambda w: (w["top"], w["x0"])) if w["top"] < c["top"]]
                below = [w["text"] for w in sorted(wrap, key=lambda w: (w["top"], w["x0"])) if w["top"] > c["top"]]
                rec["party_name"] = above + rec["party_name"] + below
                rows.append({"source_id": "iebc-2022-candidates-gazette", "page": pno, "gazette_notice": "7995",
                             **{f: " ".join(v) for f, v in rec.items()}})
    if len(rows) != 4 or not all(r["surname"] and r["party_code"] and r["abbreviation"] for r in rows):
        print(f"expected 4 complete presidential candidates, got {rows}", file=sys.stderr)
        return 1
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{OUT.relative_to(ROOT)}: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
