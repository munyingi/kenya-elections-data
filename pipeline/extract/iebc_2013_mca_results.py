"""IEBC, 4th March 2013 General Election: Election Data, section 11: Member of County Assembly results, every candidate.

Each candidate row carries county, constituency and ward codes and names and a running number; the candidate's name and
the party name are printed over up to three lines around that row, and the votes sit at the right on the row or the
line below it. After a ward's last candidate the ward's total votes are printed on a line of their own.

Every word is placed by its position under the page's own header (CANDIDATE'S NAME, POLITICAL PARTY, TOTAL VOTES). The
text above a row and below it up to its votes belongs to that row. Check: the candidates of every ward add up to the
total printed under it.

Output: data/bronze/iebc_2013_mca_results.csv, data/bronze/iebc_2013_mca_ward_totals.csv
"""

from __future__ import annotations

import csv
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "raw" / "iebc-2013-election-data.pdf"
BRONZE = ROOT / "data" / "bronze"

ANCHOR = re.compile(r"^\s*(\d{2,3})\s+(\D+?)\s+(\d{3})\s+(\D+?)\s+(\d{4})(?=\s)(.*)$")
# Bulla Mpya, a part of Mandera town, is printed beside the Township ward name
EXTRA_PLACE_WORDS = {"BULLA", "MPYA"}
NUM = re.compile(r"^\d{1,3}(?:,\d{3})*$")


def lines():
    txt = subprocess.run(["pdftotext", "-layout", str(PDF), "-"], capture_output=True, text=True, check=True).stdout
    out, on = [], False
    for pno, page in enumerate(txt.split("\f"), start=1):
        for ln in page.splitlines():
            if "RESULTS FOR MEMBER OF COUNTY ASSEMBLY WARD REPRESENTATIVE" in ln:
                on = True
            if on and re.match(r"^\s*12\. Summary of Party Strength", ln):
                return out
            if on:
                out.append((pno, ln))
    return out


def ward_names() -> dict[int, list[str]]:
    with open(BRONZE / "iebc_2022_register_ward.csv", encoding="utf-8") as f:
        return {int(r["ward_code"]): re.findall(r"[A-Z]+", r["ward_name"].upper()) for r in csv.DictReader(f)}


def party_column(L, pno) -> int:
    """Where party names start on a page: the most common start of text-only lines on the right half."""
    starts = {}
    for p, ln in L:
        if p != pno or ANCHOR.match(ln) or not ln.strip():
            continue
        st = len(ln) - len(ln.lstrip())
        if st > 55 and re.fullmatch(r"[A-Z][A-Z ,.'\-()&]+", ln.strip()):
            starts[st] = starts.get(st, 0) + 1
    if not starts:
        return 90
    # names that wrap also leave text-only lines, further left: take the right-most busy column, allowing a few
    # characters of drift around it
    top = max(starts.values())
    busy = sorted(k for k, v in starts.items() if v >= top * 0.25)
    right = busy[-1]
    near = [k for k in busy if right - k <= 6]
    return min(near)


def main() -> int:
    L = lines()
    W = ward_names()
    pages = sorted({p for p, _ in L})
    pcol = {p: party_column(L, p) for p in pages}
    anchors = [i for i, (p, ln) in enumerate(L) if ANCHOR.match(ln)]
    # where names start on each page: the most common start of the first word after the ward name on a row
    ncol: dict[int, int] = {}
    starts: dict[int, dict[int, int]] = {}
    for i in anchors:
        pno, ln = L[i]
        m = ANCHOR.match(ln)
        wt = W.get(int(m.group(5)), [])
        toks = list(re.finditer(r"\S+", ln[m.end(5):]))
        k = 0
        while k < len(toks) and k < len(wt) and re.findall(r"[A-Z]+", toks[k].group().upper())[:1] == wt[k:k + 1]:
            k += 1
        if k < len(toks) and re.fullmatch(r"\d{1,3}", toks[k].group()):
            k += 1
        if k < len(toks):
            x = m.end(5) + toks[k].start()
            if x < pcol[pno] - 3:
                starts.setdefault(pno, {})[x] = starts.setdefault(pno, {}).get(x, 0) + 1
    for pno, d in starts.items():
        ncol[pno] = max(d, key=d.get)
    rows, totals = [], []
    start = anchors[0]
    for n, i in enumerate(anchors):
        pno, ln = L[i]
        nxt = anchors[n + 1] if n + 1 < len(anchors) else len(L)
        x_party = pcol[pno]
        m = ANCHOR.match(ln)
        code = int(m.group(5))
        # on the row: the ward name (as in the register), an optional running number, the name, maybe the party
        toks = list(re.finditer(r"\S+", ln[m.end(5):]))
        wt, k = list(W.get(code, [])), 0
        while k < len(toks) and wt:
            got = re.findall(r"[A-Z]+", toks[k].group().upper())
            if not got or wt[:len(got)] != got and not (len(got) == 1 and wt[0].startswith(got[0])):
                break
            wt = wt[len(got):] if wt[:len(got)] == got else wt[1:]
            k += 1
        name, party, nums, no = [], [], [], None
        for t in toks[k:]:
            st, w = m.end(5) + t.start(), t.group()
            if NUM.match(w) and st >= x_party + 8:
                nums.append(int(w.replace(",", "")))
            elif re.fullmatch(r"\d{1,3}", w) and no is None and not name:
                no = int(w)
            elif st >= x_party - 3:
                party.append(w)
            else:
                name.append(w)
        x_name = ncol.get(pno) or (m.end(5) + (toks[k].start() if k < len(toks) else 0))

        def scan(j):
            for t in re.finditer(r"\S+", L[j][1]):
                st, w = t.start(), t.group()
                if NUM.match(w) and st >= x_party + 8:
                    nums.append(int(w.replace(",", "")))
                elif NUM.match(w):
                    continue                            # a page number
                elif st >= x_party - 3:
                    party.append(w)
                elif st >= x_name - 3:
                    name.append(w)

        above = [j for j in range(start, i) if not re.search(r"CANDIDATE|RESULTS FOR|GENERAL ELECTION|COUNTY|TOTAL|VOTES|NO\.", L[j][1])]
        pre_name, pre_party = [], []
        for j in above:                                 # text above the row goes in front
            for t in re.finditer(r"\S+", L[j][1]):
                st, w = t.start(), t.group()
                if NUM.match(w):
                    continue
                (pre_party if st >= x_party - 3 else pre_name if st >= x_name - 3 else []).append(w)
        name, party = pre_name + name, pre_party + party
        j = i + 1
        while j < nxt and not nums:
            scan(j)
            j += 1
        start = j
        votes = nums[0] if nums else None
        same_ward_next = n + 1 < len(anchors) and int(ANCHOR.match(L[nxt][1]).group(5)) == code
        if not same_ward_next:
            for j2 in range(j, nxt):
                t = L[j2][1].strip()
                if NUM.match(t) and len(L[j2][1]) - len(L[j2][1].lstrip()) >= x_party + 8:
                    totals.append({"ward_code": code, "total_printed": int(t.replace(",", "")), "page": L[j2][0]})
                    start = j2 + 1
                    break
        rows.append({"county_code": int(m.group(1)), "constituency_code": int(m.group(3)), "ward_code": code,
                     "no": no, "name": " ".join(name), "party": " ".join(party), "votes": votes, "page": pno})
    # The ward name and the running number are printed in the name column on some pages, and a ward name that wraps
    # onto the next line ("Matopeni/Spring" on the row, "Valley" below) lands in every candidate's name. Bare numbers
    # are removed from names. A word is removed when every candidate of the ward carries it and it is either close to a
    # word of a ward or constituency name in the county (the PDF spells some differently, or prints a neighbour's
    # name) or printed right before a running number in some candidate's name. Shared personal names stay.
    from difflib import SequenceMatcher
    place_words = {}
    with open(BRONZE / "iebc_2022_register_ward.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            words = re.findall(r"[A-Z]+", (r["ward_name"] + " " + r["constituency_name"]).upper())
            joined = re.sub(r"[^A-Z]", "", r["ward_name"].upper())
            place_words.setdefault(int(r["county_code"]), set()).update(words + [joined])
    def is_place(word, county):
        w = re.sub(r"[^A-Z]", "", word.upper())
        if not w:
            return True
        return any(w == p or len(w) >= 4 and SequenceMatcher(None, w, p).ratio() >= 0.8 or len(w) >= 6 and w in p
                   for p in place_words.get(county, ()))
    by_ward = {}
    for r in rows:
        by_ward.setdefault(r["ward_code"], []).append(r)
    stripped = 0
    for code, rs in by_ward.items():
        toks = [r["name"].split() for r in rs]
        before_num = {t[i].upper() for t in toks for i in range(len(t) - 1) if re.fullmatch(r"\d{1,2}", t[i + 1])}
        common = set(w.upper() for w in toks[0]).intersection(*({w.upper() for w in t} for t in toks[1:])) if len(rs) > 1 else set()
        drop = {w for w in common if w in before_num or is_place(w, rs[0]["county_code"]) or w in EXTRA_PLACE_WORDS}
        grew = True
        while grew:                                     # a shared word printed next to a removed word in every name
            grew = False
            for w in common - drop:
                if all(any(t[i].upper() == w and ((i > 0 and t[i - 1].upper() in drop) or (i + 1 < len(t) and t[i + 1].upper() in drop))
                           for i in range(len(t))) for t in toks):
                    drop.add(w)
                    grew = True
        for r, t in zip(rs, toks):
            kept = [w for w in t if w.upper() not in drop and not re.fullmatch(r"\d{1,3}", w)
                    and not ("/" in w and is_place(w, rs[0]["county_code"]))]
            if len(kept) > 2 and kept[1] == "/" and is_place(kept[0], rs[0]["county_code"]):
                kept = kept[2:]                         # the end of a wrapped ward name, "North /"
            if kept != t:
                stripped += 1
                r["name"] = " ".join(kept)
    print(f"ward names or running numbers removed from {stripped} candidate names")
    # On a few Nairobi pages the name is printed inside the party column ("PAUL GRAND NATIONAL WACHIRA UNION PARTY
    # KARIUKI"). Where the name column is empty, the longest party name printed elsewhere in the section whose words
    # appear in order in that text is the party, and the remaining words are the name.
    parties = sorted({r["party"] for r in rows if r["name"] and r["party"]}, key=lambda x: -len(x.split()))
    def split_party(text):
        t = text.split()
        for party in parties:
            pw, i, used = party.split(), 0, []
            for j, w in enumerate(t):
                if i < len(pw) and w == pw[i]:
                    used.append(j)
                    i += 1
            if i == len(pw) and len(t) > len(pw):
                return party, " ".join(w for j, w in enumerate(t) if j not in used)
        return None
    moved = 0
    for r in rows:
        if not r["name"] and r["party"] and not r["party"].startswith("UNOPPOSED"):
            got = split_party(r["party"])
            if got:
                r["party"], r["name"] = got
                moved += 1
    print(f"names taken out of the party column in {moved} rows")
    for name, data in (("iebc_2013_mca_results.csv", rows), ("iebc_2013_mca_ward_totals.csv", totals)):
        with open(BRONZE / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0]))
            w.writeheader()
            w.writerows(data)
        print(f"data/bronze/{name}: {len(data)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
