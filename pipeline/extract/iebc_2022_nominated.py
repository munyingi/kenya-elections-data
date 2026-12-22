"""Extract the 2022 nominated (party-list) members of Parliament and the county assemblies into a bronze CSV.

Inputs : raw/iebc-2022-nominated-parliament-gazette.pdf       Gazette Notice 10537 (7 September 2022): National Assembly
                                                              (12) and Senate (16 women, 2 youth, 2 persons with disabilities)
         raw/iebc-2022-nominated-county-assemblies-gazette.pdf Gazette Notice 10712 (9 September 2022): marginalised and
                                                              gender top-up lists for each county assembly
         transcribed/iebc_2022_nominated_amendments.csv       Notice 10710 (corrigenda) and Notice 11259 (addendum): seats
                                                              filled later and two corrections of sex, read by eye
Output : data/bronze/iebc_2022_nominated.csv

The notices also print a national ID number for each member, usually truncated (*****123) and in two Lamu rows in full,
where the gender column holds the number. No ID is extracted: any run of five or more digits is cut from a name, and a name
that still holds a digit stops the run. Rows are read with
pdftotext -layout. A party's name is printed once against its first member with the number of seats allocated; it
applies to the members below it until the next party, and a long name continues on the following lines.
"""

from __future__ import annotations

import csv
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW, BRONZE, TRANSCRIBED = ROOT / "raw", ROOT / "data" / "bronze", ROOT / "transcribed"

ROW = re.compile(r"^\s*(\d{1,3})\.{0,2}\s+(.*)$")   # a few rows print no dot, or two
SEX = re.compile(r"\b(Male|Female)\b")
ID = re.compile(r"\S*\*{3,}\S*|\b[A-Z]?\d{5,}\b")
UNALLOCATED = re.compile(r"^(not\s+allocated|party\s+list|to\s+re-?\s*submit)", re.I)
COUNTY = re.compile(r"([A-Z][A-Z \-’']+?) COUNTY\s*[—–-]+\s*(\d{2,3})")
NOISE = re.compile(r"KENYA GAZETTE|\[\d{4}|^\s*\d{4}\s*$|TOTAL|Dated|CHEBUKATI|Chairperson|PRINTED")
PARTY_WORD = re.compile(r"[A-Z][A-Za-z\-’']+|of|and|for|-")
HEADER_WORDS = {"No.", "Seats", "Allocated", "Special", "Nature", "Interest", "Name", "Party"}

PARLIAMENT_LIST = {"FIRST SCHEDULE": ("national_assembly", "National Assembly"),
                   "SECOND SCHEDULE": ("senate", "Senate: women"),
                   "THIRD SCHEDULE": ("senate", "Senate: youth"),
                   "FOURTH SCHEDULE": ("senate", "Senate: persons with disabilities")}


def text(path: Path) -> list[tuple[int, str]]:
    out = subprocess.run(["pdftotext", "-layout", str(path), "-"], check=True, capture_output=True, text=True).stdout
    return [(p, ln) for p, page in enumerate(out.split("\f"), start=1) for ln in page.splitlines()]


def parse(lines, county_lists: bool) -> list[dict]:
    rows, groups = [], []
    house = list_name = None
    county = None
    x_party = None
    g = None

    def close():
        nonlocal g
        if g:
            name = re.sub(r"\s+", " ", " ".join(g["party"])).strip()
            name = re.sub(r"\b(Movement|Alliance|Party|Kenya)( \1\b)+", r"\1", name)   # a word repeated where two lines overlap
            for r in g["rows"]:
                r["party"] = name
            groups.append(g)
        g = None

    for pno, ln in lines:
        if not county_lists:
            m = re.search(r"(FIRST|SECOND|THIRD|FOURTH) SCHEDULE", ln)
            if m:
                close()
                house, list_name = PARLIAMENT_LIST[m.group(0)]
                continue
        else:
            m = COUNTY.search(ln)
            if m:
                close()
                county = int(m.group(2))
                continue
            if re.search(r"MARGINALI[SZ]ED LIST", ln):
                close()
                house, list_name = "county_assembly", "marginalised"
                continue
            if re.search(r"GENDER TOP[- ]?UP", ln):
                close()
                house, list_name = "county_assembly", "gender_top_up"
                continue
        if "Name of Party" in ln:
            x_party = ln.find("Name of Party")
            continue
        if NOISE.search(ln):
            continue
        r = ROW.match(ln)
        if not r and rows and rows[-1]["status"] != "nominated" and not rows[-1].get("_done"):
            left = ln[: (x_party - 4) if x_party else len(ln)].strip()
            left = re.sub(r"\s+", " ", left)
            if left and not re.search(r"COUNTY|LIST|No\.|Name|Gender|Allocated|Interest", left):
                rows[-1]["note"] += " " + left
            else:
                rows[-1]["_done"] = True
        if not r:
            if g and x_party and len(ln) > x_party - 4 and ln.strip():
                seg = re.sub(r"\s+\d+\s*$", "", ln[x_party - 4:].strip())
                words = [w for w in seg.split() if PARTY_WORD.fullmatch(w) and w not in HEADER_WORDS]
                if words and len(" ".join(words)) > 2:
                    g["party"].append(" ".join(words))
            continue
        body = r.group(2)
        sex, idn = SEX.search(body), ID.search(body)
        unallocated = bool(UNALLOCATED.match(body.strip()))
        marks = [x for x in (sex, idn) if x]
        if not marks and not unallocated:
            continue
        if unallocated:
            # "Not allocated - <reason>" rows: the reason runs until a lone dash, a sex or the category; the party sits
            # in the party column as on any other row
            runs = [(r.start(2) + c.start(), c.group()) for c in re.finditer(r"\S+(?: \S+)*", body)]
            stop = next((i for i, (_, t) in enumerate(runs) if i and (t in ("-", "Male", "Female") or t.startswith("- ")
                                                                         or (x_party and _ >= x_party - 3))), len(runs))
            name = " ".join(t for _, t in runs[:stop])
            rest_at = runs[stop][0] if stop < len(runs) else len(ln)
        else:
            cut = min(x.start() for x in marks)
            name = re.sub(r"\s+", " ", body[:cut]).strip()
            rest_at = r.start(2) + max(x.end() for x in marks)
        rest = ID.sub(lambda m: " " * len(m.group()), ln[rest_at:])
        seats = re.search(r"\s(\d{1,3})\s*$", rest)
        if seats:
            rest = rest[:seats.start()]
        chunks = [(rest_at + c.start(), c.group()) for c in re.finditer(r"\S+(?: \S+)*", rest)]
        # only the National Assembly schedule and the county marginalised lists have a category column; elsewhere the
        # rows sit left of the header, so everything after the ID is the party
        has_category = list_name in ("National Assembly", "marginalised")
        if x_party and has_category:
            category = " ".join(t for x, t in chunks if x < x_party - 3)
            party_txt = " ".join(t for x, t in chunks if x >= x_party - 3)
        else:
            category, party_txt = "", " ".join(t for _, t in chunks)
        party_txt = " ".join(w for w in party_txt.split() if not re.fullmatch(r"[a-z]{1,4}", w) or w in ("of", "and", "for"))
        if unallocated:
            category = " ".join(t for t in re.sub(r"(^|\s)-(\s|$)", " ", category).split() if t not in ("Male", "Female"))
        if seats:
            close()
            g = {"party": [party_txt] if party_txt else [], "rows": [], "seats": int(seats.group(1))}
        elif g is None or (party_txt and g["seats"] and len(g["rows"]) >= g["seats"]):
            close()
            g = {"party": [party_txt] if party_txt else [], "rows": [], "seats": None}
        elif party_txt:
            g["party"].append(party_txt)
        row = {"house": house, "list": list_name, "county_code": county if county_lists else "", "no": int(r.group(1)),
               "name": "" if unallocated else name, "sex": sex.group(1) if sex and not unallocated else "",
               "category": re.sub(r"^[\s-]+", "", re.sub(r"\s+", " ", category)), "party": "", "seats_allocated_to_party": g["seats"],
               "status": "not allocated in this notice" if unallocated else "nominated", "page": pno, "note": name if unallocated else ""}
        g["rows"].append(row)
        rows.append(row)
    close()
    return rows


def main() -> int:
    parl = parse(text(RAW / "iebc-2022-nominated-parliament-gazette.pdf"), False)
    for r in parl:
        r["source_id"] = "iebc-2022-nominated-parliament-gazette"
        r["notice"] = "10537"
    county = parse(text(RAW / "iebc-2022-nominated-county-assemblies-gazette.pdf"), True)
    for r in county:
        r["source_id"] = "iebc-2022-nominated-county-assemblies-gazette"
        r["notice"] = "10712"
    rows = parl + county
    # the National Assembly's 12th seat is printed as a note, not a numbered row with a sex; add it as not allocated
    if not any(r["house"] == "national_assembly" and r["no"] == 12 for r in rows):
        rows.append({"house": "national_assembly", "list": "National Assembly", "county_code": "", "no": 12, "name": "", "sex": "",
                     "category": "", "party": "Wiper Democratic Movement", "seats_allocated_to_party": 1,
                     "status": "not allocated in this notice", "page": 1, "note": "Not allocated due to an interim court order",
                     "source_id": "iebc-2022-nominated-parliament-gazette", "notice": "10537"})
    with open(TRANSCRIBED / "iebc_2022_nominated_amendments.csv", encoding="utf-8") as f:
        amendments = list(csv.DictReader(f))
    for a in amendments:
        key = (a["house"], a["list"] if a["house"] != "national_assembly" else "National Assembly",
               int(a["county_code"]) if a["county_code"] else "", int(a["no"]))
        hit = [r for r in rows if (r["house"], r["list"], r["county_code"], r["no"]) == key]
        if len(hit) > 1 and a["action"] in ("renumber", "sex_not_printed"):
            hit = [r for r in hit if r["name"] == a["name"]]
        if len(hit) != 1:
            raise SystemExit(f"amendment {a['page_reference']} matches {len(hit)} rows")
        r = hit[0]
        if a["action"] == "gender":
            r["note"] = (r["note"] + "; " if r["note"] else "") + f"sex corrected by Gazette Notice 11259 (was {r['sex']})"
            r["sex"] = a["gender"]
            continue
        if a["action"] == "renumber":
            r["note"] = (r["note"] + "; " if r["note"] else "") + f"printed as no. {r['no']}; renumbered by Gazette Notice 11259"
            r["no"] = int(a["new_no"])
            continue
        if a["action"] == "sex_not_printed":
            r["sex"] = a["gender"]
            r["note"] = (r["note"] + "; " if r["note"] else "") + a["note"]
            continue
        before = r["name"] or r["note"]
        r.update({"name": a["name"], "sex": a["gender"], "category": a["category"] or r["category"],
                  "party": a["party"] or r["party"], "status": "nominated",
                  "note": f"{'seat filled' if a['action'] == 'fill' else 'member replaced'} by Gazette Notice "
                          f"{a['page_reference'].split(';')[0].split()[-1]} (was: {before})",
                  "source_id": a["source_id"]})
    for r in rows:   # tidy "not allocated" reasons: drop a sex or a lone dash printed inside a wrapped reason
        if r["status"] != "nominated" or "(was: " in r["note"]:
            r["note"] = re.sub(r"\s+", " ", re.sub(r"\b(Male|Female)\b|(?<=\s)-(?=\s)", " ", r["note"])).strip()
        r.pop("_done", None)
    seen = {}
    for r in rows:
        seen.setdefault((r["house"], r["list"], r["county_code"], r["no"]), []).append(r)
    for k, rs in seen.items():
        if len(rs) > 1:
            for r in rs[1:]:
                r["note"] = (r["note"] + "; " if r["note"] else "") + f"the notice prints no. {k[3]} twice; this is the later row"
    for r in rows:
        if re.search(r"\d", r["name"]):
            raise SystemExit(f"digit left in a name ({r['list']}, county {r['county_code']}, no. {r['no']}): ID numbers must not be extracted")
    cols = ["house", "list", "county_code", "no", "name", "sex", "category", "party", "seats_allocated_to_party", "status", "note",
            "source_id", "notice", "page"]
    with open(BRONZE / "iebc_2022_nominated.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"data/bronze/iebc_2022_nominated.csv: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
