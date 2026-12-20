"""Extract Gazette Notice 7290 (21 June 2022), the certified register of voters, into bronze CSVs.

Input : raw/iebc-2022-register-gazette.pdf (28 pages, text layer)
Output: data/bronze/iebc_2022_register_ward.csv          First Schedule, 1,450 county assembly wards
        data/bronze/iebc_2022_register_constituency.csv  Second Schedule, 290 constituencies
        data/bronze/iebc_2022_register_county.csv        Third Schedule, 47 counties
        data/bronze/iebc_2022_register_prison.csv        Fourth Schedule, prison polling stations
        data/bronze/iebc_2022_register_diaspora.csv      Fifth Schedule, diaspora polling stations
        data/bronze/iebc_2022_register_printed_totals.csv the "Total" line printed under each schedule

Uses pdftotext -layout (poppler) because the schedules are fixed-width tables. Values are kept as printed.
"""

from __future__ import annotations

import csv
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "raw" / "iebc-2022-register-gazette.pdf"
BRONZE = ROOT / "data" / "bronze"
SOURCE_ID = "iebc-2022-register-gazette"

NUM = r"(\d{1,3}(?:,\d{3})*)"
WARD = re.compile(r"^\s*(\d{3})\s{2,}(.+?)\s{2,}(\d{3})\s{2,}(.+?)\s{2,}(\d{4})\s{2,}(.+?)\s{2,}" + NUM + r"\s*$")
CONST = re.compile(r"^\s*(\d{3})\s{2,}(.+?)\s{2,}(\d{3})\s{2,}(.+?)\s{2,}" + NUM + r"\s*$")
COUNTY = re.compile(r"^\s*(\d{3})\s{2,}(.+?)\s{2,}" + NUM + r"\s*$")
PRISON = re.compile(r"^\s*(\d{5})\s+(Prisons)\s+(\d{3})\s+(.+?)\s+(\d{15})\s+(.+?)\s{2,}" + NUM + r"\s*$")
DIASPORA = re.compile(r"^\s*(291)\s+(Diaspora)\s+(\d{5})\s+(\S.*?)\s{2,}(\d{3})\s+(.+?)\s+(\d{15})\s+(.+?)\s{2,}" + NUM + r"\s*$")
TOTAL = re.compile(r"^\s*Total\s{2,}" + NUM + r"\s*$")
PAGE_HEAD = re.compile(r"THE KENYA GAZETTE|^\s*\[?\d{4}\]?\s*$")


def to_int(s: str) -> int:
    return int(s.replace(",", ""))


def layout_pages(src: Path) -> list[str]:
    txt = subprocess.run(["pdftotext", "-layout", str(src), "-"], check=True, capture_output=True, text=True).stdout
    return txt.split("\f")


def extract(src: Path = SRC) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {k: [] for k in ("ward", "constituency", "county", "prison", "diaspora", "printed_totals")}
    schedule = 0
    for pno, page in enumerate(layout_pages(src), start=1):
        lines = page.splitlines()
        for i, line in enumerate(lines):
            if re.search(r"FIRST SCHEDULE", line):
                schedule = 1
            elif re.search(r"SECOND SC?HEDULE", line):
                schedule = 2
            elif re.search(r"THIRD SC?HEDULE", line):
                schedule = 3
            elif re.search(r"FOURTH SC?HEDULE", line):
                schedule = 4
            elif re.search(r"FIFTH SC?HEDULE", line):
                schedule = 5
            base = {"source_id": SOURCE_ID, "page": pno}
            m = TOTAL.match(line)
            if m:
                out["printed_totals"].append({**base, "schedule": schedule, "total": to_int(m.group(1))})
                continue
            if schedule == 1 and (m := WARD.match(line)):
                out["ward"].append({**base, "county_code": m[1], "county_name": m[2], "constituency_code": m[3],
                                    "constituency_name": m[4], "ward_code": m[5], "ward_name": m[6], "registered": to_int(m[7])})
            elif schedule == 2 and (m := CONST.match(line)):
                out["constituency"].append({**base, "county_code": m[1], "county_name": m[2], "constituency_code": m[3],
                                            "constituency_name": m[4], "registered": to_int(m[5])})
            elif schedule == 3 and (m := COUNTY.match(line)):
                out["county"].append({**base, "county_code": m[1], "county_name": m[2], "registered": to_int(m[3])})
            elif schedule == 4 and (m := PRISON.match(line)):
                out["prison"].append({**base, "registration_area_code": m[1], "registration_centre_code": m[3],
                                      "registration_centre_name": m[4], "polling_station_code": m[5],
                                      "polling_station_name": m[6], "registered": to_int(m[7])})
            elif schedule == 5 and (m := DIASPORA.match(line)):
                # long names wrap onto the following lines; the country column is rebuilt from the same character columns
                col = line.index(m[4], line.index(m[3]) + 5)
                country = m[4]
                for nxt in lines[i + 1:i + 4]:
                    if DIASPORA.match(nxt) or not nxt.strip():
                        break
                    piece = nxt[col:col + len(m[4]) + 6].strip().split("  ")[0] if len(nxt) > col else ""
                    if piece and nxt[:col].strip() == "":
                        country += " " + piece
                out["diaspora"].append({**base, "registration_area_code": m[3], "country": country,
                                        "registration_centre_code": m[5], "polling_station_code": m[7],
                                        "registered": to_int(m[9])})
    return out


def main() -> int:
    data = extract()
    expect = {"ward": 1450, "constituency": 290, "county": 47}
    for k, n in expect.items():
        if len(data[k]) != n:
            print(f"{k}: expected {n} rows, got {len(data[k])}", file=sys.stderr)
            return 1
    for k, rows in data.items():
        path = BRONZE / f"iebc_2022_register_{k}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"{path.relative_to(ROOT)}: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
