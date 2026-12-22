"""IEBC, 4th March 2013 General Election: Election Data, the gazetted list of County Assembly Ward Representatives.

Each schedule row gives county, constituency code, ward code, the elected member's names and party. Rows are found by
their 4-digit ward code; the ward name and the member's names share the middle of the row, so the ward name is taken
from the 2022 register's ward list (codes have not changed since 2012) and stripped from the front of the text.
Name fragments printed on the line above or below a row are joined back. Check: winners per party against the
report's own seat table (section 12.6).

Output: data/bronze/iebc_2013_mca_winners.csv           one row per ward in the schedule
        data/bronze/iebc_2013_mca_seats_section126.csv  section 12.6 (MCAs per party) as printed
Needs data/bronze/iebc_2022_register_ward.csv (run iebc_2022_register.py first).
"""
import csv, re, subprocess, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "raw" / "iebc-2013-election-data.pdf"
BRONZE = ROOT / "data" / "bronze"


def _after_ward(tokens: list[str], wname: str) -> list[str]:
    """Drop the leading tokens that spell the ward name ("Moiben/Kuserwo" or "Moiben" "Kuserwo")."""
    want = re.findall(r"[a-z]+", wname.lower())
    k = 0
    while k < len(tokens) and want:
        got = re.findall(r"[a-z]+", tokens[k].lower())
        if not got:                     # a lone "/" or "-" inside the ward name
            k += 1
            continue
        if want[:len(got)] != got:
            break
        want = want[len(got):]
        k += 1
    return tokens[k:]


def main(out_csv=BRONZE / "iebc_2013_mca_winners.csv", wards_csv=BRONZE / "iebc_2022_register_ward.csv"):
    txt = subprocess.run(["pdftotext", "-layout", str(PDF), "-"], capture_output=True, text=True, check=True).stdout.split("\n")
    a = next(i for i, l in enumerate(txt) if "COUNTY ASSEMBLY WARD REPRESENTATIVES" in l)
    b = next(i for i, l in enumerate(txt) if i > a and "5. Summary of Results of Elective Positions" in l)
    lines = txt[a:b]
    wards = {int(r["ward_code"]): r["ward_name"] for r in csv.DictReader(open(wards_csv))}
    seats = table_126(txt)
    parties = sorted(seats, key=len, reverse=True)
    row = re.compile(r"^\s*(\d{1,2})\s+(.+?)\s+(\d{3})\s+(.+?)\s+(\d{4})\s+(.*)$")
    out = []
    for i, ln in enumerate(lines):
        m = row.match(ln)
        if not m:
            continue
        rest = m.group(6)
        nz = lambda x: re.sub(r"[^a-z]", "", x.lower())
        # the party sits after the last run of 2+ spaces; it may continue on the next line, which carries no codes
        segs = re.split(r"\s{2,}", rest.strip())
        tail = segs[-1] if len(segs) > 1 else rest
        def cont(k):
            if 0 <= k < len(lines) and lines[k].strip() and not row.match(lines[k]):
                segs2 = re.split(r"\s{2,}", lines[k].rstrip())
                last = segs2[-1].strip()
                # only text that sits in the party column (far right) counts
                if len(lines[k].rstrip()) - len(last) > 70:
                    return last
            return ""
        prev, nxt = cont(i - 1), cont(i + 1)
        pn = {nz(p): p for p in parties}
        party, tail_is_name = None, False
        for combo in (tail, prev + " " + tail, tail + " " + nxt, prev + " " + tail + " " + nxt):
            if nz(combo) in pn:
                party = pn[nz(combo)]
                break
        if party is None and nz(prev + " " + nxt) in pn:
            party, tail_is_name = pn[nz(prev + " " + nxt)], True
        if party is None:
            c = nz(prev + " " + tail + " " + nxt)
            party = max((p for k2, p in pn.items() if k2 in c or (len(nz(tail)) > 8 and k2.endswith(nz(tail)))), key=len, default=None)
        body = " ".join(segs if tail_is_name else segs[:-1]) if len(segs) > 1 else ""
        wname = wards.get(int(m.group(5)), "")
        name = " ".join(_after_ward(body.split(" "), wname)).strip()
        flag = "" if party else "party not read"
        if "(Postponed)" in rest:
            name, party, flag = "", None, "poll postponed"
        elif not name and party:
            # the name runs into the party name with one space, or sits alone with the party on the lines around it
            whole = re.sub(r"\s+", " ", " ".join(segs)).strip()
            for p_txt in (party, party.split()[0]):
                at = whole.lower().rfind(p_txt.lower())
                if at > 0:
                    whole = whole[:at].strip()
                    break
            name = " ".join(_after_ward(whole.split(), wname))
            # a name printed over several lines: the parts above and below, in the names column, are joined top to bottom
            pwords = set(re.findall(r"[a-z]+", party.lower()))
            def name_part(k):
                if not (0 <= k < len(lines)) or row.match(lines[k]) or re.search(r"\d|Names|Code", lines[k]):
                    return ""
                chunks = [c for c in re.split(r"\s{2,}", lines[k].strip()) if c]
                keep = [c for c in chunks if not set(re.findall(r"[a-z]+", c.lower())) <= pwords
                        and not set(re.findall(r"[a-z]+", c.lower())) <= set(re.findall(r"[a-z]+", wname.lower()))]
                return " ".join(keep)
            above, below = (name_part(i - 1), name_part(i + 1)) if len(name.split()) < 2 else ("", "")
            if above or below:
                name = " ".join(x for x in (above, name, below) if x)
                flag = "name printed over several lines; joined top to bottom"
        out.append({"county_code": int(m.group(1)), "constituency_code": int(m.group(3)), "ward_code": int(m.group(5)), "ward": wname,
                    "winner": name, "party": party or "", "flag": flag})
    with open(BRONZE / "iebc_2013_mca_seats_section126.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source_id", "page_reference", "party_as_printed", "seats"])
        w.writerows([["iebc-2013-election-data", "section 12.6", k, v] for k, v in seats.items()])
    got = Counter(r["party"] for r in out)
    print(len(out), "rows,", len({r["ward_code"] for r in out}), "wards")
    print("differences against section 12.6:", {p: (seats.get(p, 0), got.get(p, 0)) for p in set(seats) | set(got) if seats.get(p, 0) != got.get(p, 0)})
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)


def table_126(txt):
    i = max(k for k, l in enumerate(txt) if l.strip().startswith("12.6. Member of County Assembly"))
    seats = {}
    for l in txt[i:i + 140]:
        m = re.match(r"^\s*\d{1,2}\s+(.+?)\s{2,}(\d+)\s*$", l)
        if m:
            seats[m.group(1).strip()] = int(m.group(2))
        if "Total" in l and seats:
            break
    return seats


if __name__ == "__main__":
    main(*sys.argv[1:3])
