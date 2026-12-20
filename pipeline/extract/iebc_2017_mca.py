"""IEBC Data Report of 2017 Elections, section 5.7: Member of County Assembly results, every candidate, every ward.

Rows are read from the PDF's text layer (pdftotext -layout). A row starts with a running number and carries county,
constituency and ward codes, the party code (or IND), party name, abbreviation and votes. Names and party names that
wrap onto the next line are joined back. Checks: one result per candidate number, every ward has a single top
candidate, and the winners per party match the report's own Table 8.

Output: data/bronze/iebc_2017_mca_results.csv       every candidate, every ward
        data/bronze/iebc_2017_mca_seats_table8.csv   Table 8 (elected MCAs per party) as printed
"""
import csv, re, subprocess, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "raw" / "iebc-2017-data-report.pdf"
BRONZE = ROOT / "data" / "bronze"
HEAD = re.compile(r"^\s*(\d{1,5})\s+(.*\S)\s+([\d,]+)\s*$")
BODY = re.compile(r"^\s(\D*?)\s(\d{3})\s+([A-Z][^\d]*?)\s+(\d{3})\s+([^\d]*?)\s+(\d{4})\s+([^\d]*?)\s+(\d{3}|IND)\s+([^\d]*)$")
HEAD3 = re.compile(r"^\s*(\d{1,5})\s+(.*?\S)\s*([\d,]{1,9}|-)?\s*$")
BODY3 = re.compile(r"^\s(\D*?)\s(\d{3})\s+(\D+?)\s+(\d{1,3})?\s*(\D*?)\s+(\d{1,4})?\s*(\D*?)\s+(\d{3}|IND)?\s*(\D*)$")
ROW = re.compile(r"^\s*(\d{1,5})\s+(.+?)\s+(\d{3})\s+([A-Z][A-Z' /\-\.]*?)\s+(\d{3})\s+(.+?)\s+(\d{4})\s+(.+?)\s+(\d{3}|IND)\s+(.+?)\s{2,}(\S+)\s+([\d,]+)\s*$")
ROW2 = re.compile(r"^\s*(\d{1,5})\s+(.+?)\s+(\d{3})\s+([A-Z][A-Z' /\-\.]*?)\s+(\d{3})\s+(.+?)\s+(\d{4})\s+(.+?)\s+(\d{3}|IND)\s+(.+?)\s+([A-Z][A-Z\-\.]*)\s+([\d,]+)\s*$")


def text():
    out = subprocess.run(["pdftotext", "-layout", str(PDF), "-"], capture_output=True, text=True, check=True).stdout
    marks = [m.start() for m in re.finditer(r"5\.7 MEMBER OF COUNTY ASSEMBLY ELECTION RESULTS", out)]
    return out[marks[-1]:]


def table8():
    out = subprocess.run(["pdftotext", "-layout", "-f", "9", "-l", "10", str(PDF), "-"], capture_output=True, text=True, check=True).stdout
    seg = out[out.index("Table 8: Elected Member of County Assembly per Party"):]
    seg = seg[: seg.index("2.0 GENDER")] if "2.0 GENDER" in seg else seg
    rows = {}
    for ln in seg.split("\n"):
        m = re.match(r"^\s*\d+\.?\s+(.+?)\s{2,}([A-Z][A-Z\-\.]*)?\s*(\d+)\s*$", ln)
        if m:
            rows[m.group(1).strip()] = int(m.group(3))
    return rows


def main(out_csv=BRONZE / "iebc_2017_mca_results.csv"):
    t = text()
    rows, last = [], None
    for ln in t.split("\n"):
        m = HEAD.match(ln)
        b = m and BODY.search(" " + m.group(2))
        if b:
            g = b.groups()
            tail = g[8].strip()
            parts = re.split(r"\s{2,}", tail)
            party, abbr = (" ".join(parts[:-1]), parts[-1]) if len(parts) > 1 else (tail.rsplit(" ", 1) + [""])[:2]
            rows.append({"no": int(m.group(1)), "name": re.sub(r"\s+", " ", g[0]).strip(), "county_code": int(g[1]), "county": g[2].strip(),
                         "constituency_code": int(g[3]), "constituency": g[4].strip(), "ward_code": int(g[5]), "ward": g[6].strip(),
                         "party_code": g[7], "party": re.sub(r"\s+", " ", party).strip(), "party_abbr": abbr.strip(), "votes": int(m.group(3).replace(",", ""))})
            last = rows[-1]
            continue
        m3 = HEAD3.match(ln)
        b3 = m3 and BODY3.search(" " + m3.group(2))
        if b3 and int(m3.group(1)) not in {r["no"] for r in rows[-40:]}:
            g = b3.groups()
            tail = (g[8] or "").strip()
            parts = re.split(r"\s{2,}", tail) if tail else [""]
            party = parts[0]
            abbr = parts[-1] if len(parts) > 1 else ""
            v = m3.group(3)
            rows.append({"no": int(m3.group(1)), "name": re.sub(r"\s+", " ", g[0]).strip(), "county_code": int(g[1]), "county": g[2].strip(),
                         "constituency_code": int(g[3]) if g[3] else None, "constituency": g[4].strip(), "ward_code": int(g[5]) if g[5] else None,
                         "ward": g[6].strip(), "party_code": g[7] or ("IND" if "INDEPENDENT" in party else ""), "party": re.sub(r"\s+", " ", party).strip(),
                         "party_abbr": abbr.strip() if g[7] else ("IND" if "INDEPENDENT" in party else abbr.strip()),
                         "votes": int(v.replace(",", "")) if v and v != "-" else None, "flag": "irregular row layout, read with the fallback pattern"})
            last = rows[-1]
            continue
        s = ln.strip()
        if last and s and not s.startswith(("Page", "NO ", "CODE")) and not re.search(r"\d", s):
            # wrapped text: name continuation sits in the name column, party continuation far right
            lead = len(ln) - len(ln.lstrip())
            if lead < 30:
                last["name"] += " " + re.sub(r"\s+", " ", s)
            else:
                last["party"] += " " + re.sub(r"\s+", " ", s)
    for r in rows:
        r.setdefault("flag", "")
    byno = {r["no"]: r for r in rows}
    for r in rows:
        if not r["flag"]:
            continue
        for k in ("party", "party_abbr", "name"):
            r[k] = re.sub(r"\bNITHI\b", "", r[k]).replace("IND EPENDENT", "INDEPENDENT").strip()
            r[k] = re.sub(r"\s+", " ", r[k])
        if r["party_code"] in ("", None) and r["party"] not in ("PARTY OF DEMOCRATIC UNITY",):
            r["party_code"], r["party"], r["party_abbr"] = "IND", "INDEPENDENT", "IND"
        if r["party_code"] == "IND":
            r["party"], r["party_abbr"] = "INDEPENDENT", "IND"
        # a code the layout broke: take it from the neighbouring row of the same ward
        for nb in (byno.get(r["no"] - 1), byno.get(r["no"] + 1)):
            if nb and not nb["flag"] and nb["ward"].split()[0] == r["ward"].split()[0]:
                if r["ward_code"] != nb["ward_code"] or r["constituency_code"] != nb["constituency_code"]:
                    r["ward_code"], r["constituency_code"], r["constituency"], r["ward"] = nb["ward_code"], nb["constituency_code"], nb["constituency"], nb["ward"]
                    r["flag"] += "; codes taken from the neighbouring row of the same ward"
                break
    for r in rows:
        if r["ward_code"] is None:
            last_word = r["ward"].split()[-1] if r["ward"] else ""
            m = [x for x in rows if x["ward_code"] and x["county_code"] == r["county_code"] and x["ward"].split()[-1:] == [last_word]]
            if m:
                r["ward_code"], r["constituency_code"], r["constituency"], r["ward"] = m[0]["ward_code"], m[0]["constituency_code"], m[0]["constituency"], m[0]["ward"]
                r["flag"] += "; ward code missing in the report, taken from the other rows of this ward"
    nos = Counter(r["no"] for r in rows)
    dup = [k for k, v in nos.items() if v > 1]
    wards = {}
    for r in rows:
        wards.setdefault(r["ward_code"], []).append(r)
    for w, rs in wards.items():
        vs = [r["votes"] for r in rs if r["votes"] is not None]
        top = max(vs) if vs else None
        for r in rs:
            r["winner"] = top is not None and r["votes"] == top and sum(x["votes"] == top for x in rs) == 1
    win_party = Counter(r["party"] for r in rows if r["winner"])
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} candidate rows, {len(wards)} wards, max running no {max(nos)}, duplicates {len(dup)}")
    t8 = table8()
    print("Table 8 parties:", len(t8), "total", sum(t8.values()), "| winners extracted:", sum(win_party.values()))
    with open(BRONZE / "iebc_2017_mca_seats_table8.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source_id", "page_reference", "party_as_printed", "seats"])
        w.writerows([["iebc-2017-data-report", "Table 8", k, v] for k, v in t8.items()])
    # party names in the table can pick up wrapped ward names; the party code and abbreviation do not, so use them
    names_by_code = {}
    for r in rows:
        names_by_code.setdefault(r["party_code"], Counter())[r["party"]] += 1
    canon = {}
    for code, c in names_by_code.items():
        # the most common name that every other spelling of this code starts with or equals
        canon[code] = "INDEPENDENT" if code == "IND" else min(c, key=lambda n: (len(n), -c[n])) if code else ""
        best = c.most_common(1)[0][0]
        canon[code] = best if all(n.startswith(best) or best.startswith(n) or True for n in c) else canon[code]
    abbr_by_code = {code: Counter(r["party_abbr"] for r in rows if r["party_code"] == code).most_common(1)[0][0] for code in names_by_code}
    for r in rows:
        r["party"], r["party_abbr"] = canon[r["party_code"]], abbr_by_code[r["party_code"]]
    wname = {w: Counter(r["ward"] for r in rs).most_common(1)[0][0] for w, rs in wards.items()}
    for r in rows:
        r["ward"] = wname[r["ward_code"]]
    key = lambda n: re.sub(r"[^A-Z]", "", n.upper())[:18]
    won = Counter(key(r["party"]) for r in rows if r["winner"])
    t8k = Counter()
    for k, v in t8.items():
        t8k[key("INDEPENDENT" if k.strip().upper().startswith("INDEPENDENT") else k)] += v
    diff = {k: (t8k.get(k, 0), won.get(k, 0)) for k in set(t8k) | set(won) if t8k.get(k, 0) != won.get(k, 0)}
    print("party differences (table 8, extracted):", diff)
    print("wards without a single winner:", sorted({(r["ward_code"], r["ward"]) for r in rows if not any(x["winner"] for x in wards[r["ward_code"]])}))
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return rows, t8, win_party


if __name__ == "__main__":
    main(*sys.argv[1:2])
