"""Extract IEBC press release PR028/300426, the final report on ECVR Phase 1, into bronze CSVs.

Input : raw/iebc-2026-ecvr-phase1-final.pdf (11 pages, text layer)
Output: data/bronze/iebc_2026_ecvr_phase1_county.csv           annex: new voters (enrolments), transfers and changes of
                                                                particulars by county, 30 March to 28 April 2026
        data/bronze/iebc_2026_ecvr_phase1_printed_totals.csv   the Total row printed under the annex

Uses pdftotext -layout. Values are kept as printed.
"""

from __future__ import annotations

import csv
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "raw" / "iebc-2026-ecvr-phase1-final.pdf"
BRONZE = ROOT / "data" / "bronze"
SOURCE_ID = "iebc-2026-ecvr-phase1-report"

NUM = r"([\d,]+)"
ROW = re.compile(r"^\s*(\d{3})\s+(\D+?)\s+" + NUM + r"\s+" + NUM + r"\s+" + NUM + r"\s*$")
TOTAL = re.compile(r"^\s*Total\s+" + NUM + r"\s+" + NUM + r"\s+" + NUM + r"\s*$")


def to_int(s: str) -> int:
    return int(s.replace(",", ""))


def extract(src: Path = SRC) -> dict[str, list[dict]]:
    txt = subprocess.run(["pdftotext", "-layout", str(src), "-"], check=True, capture_output=True, text=True).stdout
    out = {"county": [], "printed_totals": []}
    in_annex = False
    for pno, page in enumerate(txt.split("\f"), start=1):
        for ln in page.splitlines():
            if re.search(r"County Code\s+County\s+Enrolments", ln):
                in_annex = True
            if not in_annex:
                continue
            base = {"source_id": SOURCE_ID, "page": pno}
            if m := ROW.match(ln):
                out["county"].append({**base, "county_code": m[1], "county_name": m[2].strip(), "enrolments": to_int(m[3]),
                                      "transfers": to_int(m[4]), "changes_of_particulars": to_int(m[5])})
            elif m := TOTAL.match(ln):
                out["printed_totals"].append({**base, "enrolments": to_int(m[1]), "transfers": to_int(m[2]),
                                              "changes_of_particulars": to_int(m[3])})
    return out


def main() -> int:
    data = extract()
    if (len(data["county"]), len(data["printed_totals"])) != (47, 1):
        print(f"expected 47 counties and 1 total, got {len(data['county'])} and {len(data['printed_totals'])}", file=sys.stderr)
        return 1
    for k, rows in data.items():
        path = BRONZE / f"iebc_2026_ecvr_phase1_{k}.csv"
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"{path.relative_to(ROOT)}: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
