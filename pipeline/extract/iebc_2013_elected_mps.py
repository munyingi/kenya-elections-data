"""Extract the elected members of the National Assembly, 2013, with full names.

Input : raw/iebc-2013-election-data.pdf, Gazette Notice 3159 of 13 March 2013 as reproduced in the compendium
Output: data/bronze/iebc_2013_elected_mps.csv

The results tables in section 7 wrap long names over two lines, and the column extraction there can lose
part of a name. The gazette notice prints each elected member on one line, so it is the source for
winners' names. Values are kept as printed.
"""

from __future__ import annotations

import csv
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "raw" / "iebc-2013-election-data.pdf"
OUT = ROOT / "data" / "bronze" / "iebc_2013_elected_mps.csv"
ROW = re.compile(r"^\s*(\d{1,2})\s+(.+?)\s+(\d{3})\s{2,}(.+?)\s{2,}(.+?)\s{2,}(.+?)\s*$")


def norm(x: str) -> str:
    return re.sub(r"[^a-z]", "", x.lower())


def main() -> int:
    known = {int(r["constituency_code"]): r["constituency_name"]
             for r in csv.DictReader(open(ROOT / "data" / "bronze" / "iebc_2022_register_constituency.csv", encoding="utf-8"))}
    pages = subprocess.run(["pdftotext", "-layout", str(SRC), "-"], check=True, capture_output=True, text=True).stdout.split("\f")
    rows, on = [], False
    for pno, page in enumerate(pages, start=1):
        lines = page.splitlines()
        for i, line in enumerate(lines):
            if "GAZETTE N OTICE NO. 3159" in line or "GAZETTE NOTICE NO. 3159" in line:
                on = True
            elif on and re.search(r"GAZETTE N ?OTICE NO\. 3160", line):
                on = False
            if not on:
                continue
            m = ROW.match(line)
            if not m:
                continue
            cname, extra = m[4].strip(), ""
            words = cname.split()
            # the constituency column sometimes runs into the first name ("Nyaribari Chache Nyamaratandi")
            for k in range(len(words) - 1, 0, -1):
                if norm(" ".join(words[:k])) == norm(known[int(m[3])]) and norm(cname) != norm(known[int(m[3])]):
                    cname, extra = " ".join(words[:k]), " ".join(words[k:])
                    break
            cells = re.split(r"\s{2,}", (extra + " " if extra else "") + m[5].strip() + "  " + m[6].strip())
            party = cells[-1]
            name = " ".join(cells[:-1])
            # a long party name wraps: its first part sits alone on the line above, in the party column
            above = lines[i - 1] if i else ""
            if above.strip() and not re.search(r"\d", above) and len(above) - len(above.lstrip()) > 60:
                party = above.strip() + " " + party
            rows.append({"source_id": "iebc-2013-election-data", "page": pno, "gazette_notice": "3159",
                         "county_code": int(m[1]), "county_name": m[2].strip(), "constituency_code": int(m[3]),
                         "constituency_name": cname, "member_as_printed": name, "party_as_printed": party})
    codes = [r["constituency_code"] for r in rows]
    if len(rows) != 290 or len(set(codes)) != 290:
        print(f"expected 290 members, got {len(rows)} ({len(set(codes))} codes)", file=sys.stderr)
        missing = sorted(set(range(1, 291)) - set(codes))
        print("missing", missing[:30], file=sys.stderr)
        return 1
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{OUT.relative_to(ROOT)}: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
