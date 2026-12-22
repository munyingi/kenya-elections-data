"""Extract the gazetted lists of elected Members of County Assemblies (MCAs), 2017 and 2022, into bronze CSVs.

Inputs : raw/iebc-2022-senators-gazette.pdf             Gazette Notice 9956 (24 August 2022)
         raw/iebc-2022-postponed-results-gazette.pdf    Gazette Notice 10535, Third Schedule: wards polled on 29 August 2022
         raw/iebc-2022-december-polls-gazette.pdf       Gazette Notice 15569: five postponed wards, polled on 8 December 2022
         raw/iebc-2017-elected-mps-and-mcas-gazette.pdf  Gazette Notice 8240 (22 August 2017)
         raw/iebc-2017-mca-corrigenda-gazette.pdf        corrigenda to Notice 8240 (25 August 2017)
         raw/iebc-2017-later-polls-gazette.pdf           Gazette Notice 11488: Masalani and Bogichora (17 November 2017)
Output : data/bronze/gazette_2022_mca.csv, data/bronze/gazette_2017_mca.csv

Each schedule row gives county, constituency and ward codes, the ward name, the member's surname and other names, the
party (2017 also its code), the party abbreviation and the votes garnered. Text is read with pdftotext -layout and
every word is placed in its column by its position under the page's own header (Surname, Political Party, Abbr.,
Votes Garnered), so names, party names and abbreviations that wrap onto the next line are joined back. Values are kept
as printed beside the cleaned value. Ward codes are checked against the ward name printed beside them: a code that
belongs to another ward is replaced by the code of the ward with that name in the same constituency, and flagged.
Needs data/bronze/iebc_2022_register_ward.csv (run iebc_2022_register.py first).
"""

from __future__ import annotations

import csv
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW, BRONZE = ROOT / "raw", ROOT / "data" / "bronze"

ANCHOR = re.compile(r"^\s*(?:(Delete|Insert)[;:]?\s+)?(\d{3})\s+([A-Za-z].*?)\s+(\d{3,4})\s+([A-Za-z].*?)\s+([O0-9]{3,4})(?=\s|$)")
VOTES = re.compile(r"^(\d[\d,.]*\d[-.]?|\d)$")
SKIP = re.compile(r"KENYA GAZETTE|^\s*\d{1,2}(st|nd|rd|th) \w+,? \d{4}|^\s*\d{3,5}\s*$|^\s*Dated|^\s*(Page|Delete|Insert)\b")
# words of party names that, when found in the names column, are a party name that drifted left
PARTY_WORDS = {"Orange", "Movement", "Democratic", "Party", "Peoples", "Alliance", "Coalition", "Rainbow", "Congress", "Forum",
               "Restoration", "Empowerment", "Jubilee", "Independent", "Democracy", "Wiper"}
# abbreviations printed in a variant or cut form, to the label the same notice uses most often for that party
ABBR_VARIANTS = {
    2022: {"FORD-KENYA": "FORD-K", "FK": "FORD-K", "WDM-K": "WDM", "WIPER": "WDM", "NARC-KENYA": "NARC-K", "-DAP-K": "DAP-K",
           "-": "DAP-K", "MCC": "MCCP", "MUUNG-ANO": "MP"},
    2017: {"NARC-": "NARC-KENYA", "MUUN-GANO": "MUUNGANO", "Ford-Kenya": "FORD-KENYA"},
}
COLS = ["year", "source_id", "notice", "page", "county_code", "constituency_code", "ward_code", "ward_code_printed",
        "ward_name_printed", "winner", "party_name_printed", "party_abbr_printed", "party_abbr", "votes", "votes_printed",
        "status", "corrigendum", "flag"]


def letters(x: str) -> list[str]:
    return re.sub(r"[^a-z ]", " ", x.lower().replace("’", "").replace("'", "")).split()


def page_lines(path: Path, start: str, stop: str | None = None) -> list[tuple[int, str]]:
    txt = subprocess.run(["pdftotext", "-layout", str(path), "-"], check=True, capture_output=True, text=True).stdout
    out, on = [], False
    for pno, page in enumerate(txt.split("\f"), start=1):
        for ln in page.splitlines():
            if not on and start in ln:
                on = True
            elif on and stop and stop in ln:
                return out
            if on:
                out.append((pno, ln))
    return out


def wards() -> dict[int, dict]:
    with open(BRONZE / "iebc_2022_register_ward.csv", encoding="utf-8") as f:
        return {int(r["ward_code"]): r for r in csv.DictReader(f)}


def header_columns(lines):
    """Column positions per page from the schedule header lines: surname, party code, party name, abbreviation, votes.
    A header can span several lines, so each keyword is looked for on every header line of the page."""
    keys = {"surname": ("Surname",), "party": ("Political",), "abbr": ("Abbrev", "Abbr"), "party_code": ("Party/",),
            "votes": ("Garnered", "Votes")}
    cols = {}
    for pno, ln in lines:
        hits = len(re.findall(r"Surname|Other Names|Political|Abbr|Garnered|Party/|Votes|CAW|Ward Name|Const", ln))
        if ANCHOR.match(ln) or hits < 2 or ln.strip().startswith("("):
            continue
        c = cols.setdefault(pno, {})
        for k, words in keys.items():
            for w in words:
                pos = ln.find(w)
                if pos >= 0:
                    c[k] = min(c.get(k, 10**6), pos)
                    break
    return cols


def join_abbr(parts: list[str]) -> str:
    caps = [p for p in parts if not re.search(r"[a-z]", p)]
    parts = caps or parts
    parts = [p for k, p in enumerate(parts) if k == 0 or p != parts[k - 1]]
    out = ""
    for p in parts:
        p = p.strip().replace("–", "-")
        if not p:
            continue
        if out and not out.endswith("-") and not p.startswith("-"):
            out += "-"
        out += p
    return out


def resolve_ward(tokens: list[str], code_printed: int, const: int, W: dict[int, dict]):
    """(ward code, how many leading tokens are the ward name, flag)."""
    def used(name):
        wt, k = letters(name), 0
        for t in tokens:
            tl = letters(t)
            if not tl:
                k += 1
                continue
            if wt[:len(tl)] == tl:
                wt = wt[len(tl):]
            elif wt and len(tl) == 1 and len(tl[0]) >= 4 and wt[0][:4] == tl[0][:4]:   # a misspelt word ("Cenrtal")
                wt = wt[1:]
            elif wt and len(tl) == 1 and wt[0].startswith(tl[0]) and len(tl[0]) >= 3:     # a word cut where it wrapped
                wt = [wt[0][len(tl[0]):]] + wt[1:]
                if wt[0] == "":
                    wt = wt[1:]
            else:
                break
            k += 1
            if not wt:
                break
        return k

    def full(name):
        return used(name) >= 1 and letters(" ".join(tokens[:used(name)]))[: len(letters(name))] != [] and \
            "".join(letters(" ".join(tokens[:used(name)]))).startswith("".join(letters(name))[:6])

    w = W.get(code_printed)
    if w and used(w["ward_name"]) and (int(w["constituency_code"]) == const or full(w["ward_name"])):
        return code_printed, used(w["ward_name"]), ""
    for scope in ("constituency_code", "county_code"):
        ref = const if scope == "constituency_code" else (int(w["county_code"]) if w else None)
        scored = sorted(((used(r["ward_name"]), c) for c, r in W.items() if int(r[scope]) == ref and full(r["ward_name"])), reverse=True)
        if scored and (len(scored) == 1 or scored[0][0] > scored[1][0]):
            return scored[0][1], scored[0][0], f"ward code printed as {code_printed}, which is another ward; code taken from the ward name"
    return code_printed, 1, "ward name printed differently from the register; code kept as printed"


def schedule(lines, year, source_id, notice, W) -> list[dict]:
    cols = header_columns(lines)
    c = None
    out = []
    i = 0
    while i < len(lines):
        pno, ln = lines[i]
        if pno in cols and "surname" in cols[pno]:
            c = cols[pno]
        m = ANCHOR.match(ln)
        if not m or c is None:
            i += 1
            continue
        x_sur, x_party = c["surname"], c.get("party", c["surname"] + 30)
        x_abbr, x_votes, x_pcode = c.get("abbr", 10**6), c.get("votes", 10**6), c.get("party_code")
        rest_at = m.end(6)
        f = {"ward": [], "name": [], "party_code": [], "party": [], "abbr": [], "votes": []}

        def place(start, word, first=True):
            if start >= x_votes - 6 and (VOTES.match(word) or word in ("No", "Contest", "Election", "postponed")):
                f["votes"].append(word)
            elif start >= x_abbr - 3:
                f["abbr"].append(word)
            elif x_pcode is not None and start >= x_pcode - 3 and re.fullmatch(r"\d{2,3}|Ind|IND", word) and not f["party"]:
                f["party_code"].append(word)
            elif start >= x_party - 3:
                f["party"].append(word)
            elif start >= x_sur - 3:
                if not first and re.fullmatch(r"[a-z]{1,3}", word) and f["name"]:
                    f["name"][0] += word        # the end of a surname cut where it wrapped ("Mukhwan" / "a")
                else:
                    f["name"].append(word)
            elif first:                      # on a wrapped line this column holds the rest of a county, constituency or ward name
                f["ward"].append(word)

        for t in re.finditer(r"\S+", ln[rest_at:]):
            place(rest_at + t.start(), t.group())
        j = i + 1
        while j < len(lines) and j - i <= 4:
            nl = lines[j][1]
            if ANCHOR.match(nl) or SKIP.search(nl) or "Surname" in nl or "Garnered" in nl or re.match(r"^\s*(County|Code)\b", nl):
                break
            for t in re.finditer(r"\S+", nl):
                place(t.start(), t.group(), False)
            j += 1
        code_printed = int(m.group(6).replace("O", "0"))
        const = int(m.group(4))
        tokens = f["ward"] + f["name"]
        code, k, wflag = resolve_ward(tokens, code_printed, const, W)
        # the ward name comes first and may spill into the names column, or a surname into the ward column
        if wflag.startswith("ward name"):
            k = max(len(f["ward"]), 1)
        name_words = [t for t in tokens[k:] if t != "Ward"]
        flag = [x for x in (wflag,) if x]
        # a party code or party-name words that drifted into the names column end the name
        cut = next((n for n, t in enumerate(name_words) if re.fullmatch(r"\d{2,3}|Ind", t)), None)
        if cut is not None:
            name_words = name_words[:cut]
        while len(name_words) > 2 and name_words[-1] in PARTY_WORDS:
            name_words = name_words[:-1]
        if len(name_words) > 3 and any(t in PARTY_WORDS for t in name_words[2:]):
            name_words = name_words[:2] + [t for t in name_words[2:] if t not in PARTY_WORDS]
        if "O" in m.group(6):
            flag.append("letter O printed for a zero in the ward code")
        if not f["votes"] and f["abbr"] and VOTES.match(f["abbr"][-1]):   # votes printed close to the abbreviation
            f["votes"].append(f["abbr"].pop())
        vtxt = " ".join(f["votes"])
        party = " ".join(f["party"])
        votes, status = None, "elected"
        if "Contest" in vtxt:
            status = "elected unopposed"
        elif "Election" in vtxt or "postponed" in vtxt:
            status = "poll postponed"
        elif f["votes"]:
            v = f["votes"][0]
            if "." in v.rstrip(".") or v.endswith("-"):
                flag.append(f"votes printed as {v}")
            votes = int(re.sub(r"[^\d]", "", v))
        else:
            flag.append("votes not found")
        abbr = join_abbr(f["abbr"])
        if not abbr:                                         # the abbreviation drifted into the party-name column
            caps = [w for w in f["party"] if re.fullmatch(r"[A-Z][A-Z\-]{1,}", w)]
            if caps:
                abbr = caps[-1]
                f["party"] = [w for w in f["party"] if w != abbr]
                party = " ".join(f["party"])
        if abbr in ABBR_VARIANTS.get(year, {}):
            flag.append(f"abbreviation printed as {abbr}")
            abbr = ABBR_VARIANTS[year][abbr]
        if status == "poll postponed":
            name_words, party, abbr = [], "", ""
        elif not abbr:
            if party.lower().startswith("independent"):
                abbr = "IND"
            flag.append("party abbreviation not printed")
        out.append({"year": year, "source_id": source_id, "notice": notice, "page": pno, "county_code": int(m.group(2)),
                    "constituency_code": const, "ward_code": code, "ward_code_printed": m.group(6),
                    "ward_name_printed": " ".join(tokens[:k]), "winner": " ".join(name_words).strip(" -"),
                    "party_name_printed": party, "party_abbr_printed": " ".join(f["abbr"]), "party_abbr": abbr, "votes": votes,
                    "votes_printed": vtxt, "status": status, "corrigendum": (m.group(1) or "").lower(), "flag": "; ".join(flag)})
        i = j
    return out


def later_2022() -> list[dict]:
    """Gazette Notice 10535, Third Schedule: county code, county, constituency NAME, constituency code, ward code, ward, ..."""
    out = []
    lines = page_lines(RAW / "iebc-2022-postponed-results-gazette.pdf", "THIRD SCHEDULE", "Dated the")
    for k, (pno, ln) in enumerate(lines):
        m = re.match(r"^\s*(\d{3})\s+(.+?)\s{2,}(.+?)\s+(\d{3})\s+(\d{4})\s+(.+?)\s{2,}(.+?)\s{2,}(.+?)\s{2,}(\S+)\s+([\d,]+)\s*$", ln)
        if not m:
            continue
        names, party = m.group(7), m.group(8)
        x, xp = ln.index(m.group(7)), ln.index(m.group(8))
        nxt = lines[k + 1][1] if k + 1 < len(lines) else ""
        for t in re.finditer(r"\S+", nxt):
            if x - 2 <= t.start() < xp - 2 and t.group() != "Ward":
                names += " " + t.group()
        flag = []
        if re.search(r"[a-z][A-Z]", names):
            names = re.sub(r"([a-z])([A-Z])", r"\1 \2", names)
            flag.append("no space printed between surname and other names")
        if party.endswith("Independent") and party != "Independent":
            names, party = (names + " " + party[: -len("Independent")]).strip(), "Independent"
        out.append({"year": 2022, "source_id": "iebc-2022-postponed-results-gazette", "notice": "10535", "page": pno,
                    "county_code": int(m.group(1)), "constituency_code": int(m.group(4)), "ward_code": int(m.group(5)),
                    "ward_code_printed": m.group(5), "ward_name_printed": m.group(6).strip(), "winner": re.sub(r"\s+", " ", names).strip(),
                    "party_name_printed": party, "party_abbr_printed": m.group(9), "party_abbr": m.group(9),
                    "votes": int(m.group(10).replace(",", "")), "votes_printed": m.group(10),
                    "status": "elected (poll of 29 August 2022)", "corrigendum": "", "flag": "; ".join(flag)})
    return out


def later_2017() -> list[dict]:
    """Gazette Notice 11488: columns start with surname and other names."""
    out = []
    lines = page_lines(RAW / "iebc-2017-later-polls-gazette.pdf", "MEMBERS OF THE COUNTY ASSEMBLY FOR", "Dated the")
    for k, (pno, ln) in enumerate(lines):
        m = re.match(r"^(\S+)\s+(\S+)\s+(\d{3})\s+(\S+)\s+(\d{3})\s+(\S+)\s+(\d{4})\s+(\S+)\s+(\d{3}|Ind)\s+(\S+)\s+([A-Z\-]+)\s+([\d,]+)", ln)
        if not m:
            continue
        other, x = m.group(2), ln.index(m.group(2))
        nxt = lines[k + 1][1] if k + 1 < len(lines) else ""
        t = re.search(r"\S+", nxt[x - 2:x + 12]) if len(nxt) > x else None
        if t:
            other += " " + t.group()
        out.append({"year": 2017, "source_id": "iebc-2017-later-polls-gazette", "notice": "11488", "page": pno,
                    "county_code": int(m.group(3)), "constituency_code": int(m.group(5)), "ward_code": int(m.group(7)),
                    "ward_code_printed": m.group(7), "ward_name_printed": m.group(8), "winner": f"{m.group(1)} {other}",
                    "party_name_printed": m.group(10), "party_abbr_printed": m.group(11), "party_abbr": m.group(11),
                    "votes": int(m.group(12).replace(",", "")), "votes_printed": m.group(12), "status": "elected (later poll)",
                    "corrigendum": "", "flag": ""})
    return out


def december_2022() -> list[dict]:
    """Gazette Notice 15569: the five wards whose polls were postponed, elected in by-elections on 8 December 2022."""
    out = []
    lines = page_lines(RAW / "iebc-2022-december-polls-gazette.pdf", "MEMBERS OF COUNTY ASSEMBLIES", "Dated the")
    for k, (pno, ln) in enumerate(lines):
        m = re.match(r"^(\S+)\s+(.+?)\s+(\d{2})\s+(\S+)\s+(\d{2,3})\s+(\S+)\s+(\d{3,4})\s+(.+?)\s{2,}(\d{2}|-)\s+(.+?)\s+([A-Z][A-Z\-]+)\s+(\d+)\s*$", ln)
        if not m:
            continue
        other, x = m.group(2).strip(), ln.index(m.group(2))
        nxt = lines[k + 1][1] if k + 1 < len(lines) else ""
        t = re.search(r"\S+(?: \S+)?", nxt[x - 2:x + 14]) if len(nxt) > x else None
        if t:
            other += " " + t.group().strip()
        out.append({"year": 2022, "source_id": "iebc-2022-december-polls-gazette", "notice": "15569", "page": pno,
                    "county_code": int(m.group(3)), "constituency_code": int(m.group(5)), "ward_code": int(m.group(7)),
                    "ward_code_printed": m.group(7), "ward_name_printed": m.group(8).strip(), "winner": f"{m.group(1)} {other}",
                    "party_name_printed": m.group(10).strip(), "party_abbr_printed": m.group(11), "party_abbr": m.group(11),
                    "votes": int(m.group(12)), "votes_printed": m.group(12), "status": "elected (by-election of 8 December 2022)",
                    "corrigendum": "", "flag": ""})
    return out


def extract_2022(W):
    lines = page_lines(RAW / "iebc-2022-senators-gazette.pdf", "DECLARATION OF PERSONS ELECTED AS MEMBERS OF THE COUNTY ASSEMBLIES",
                       "PRINTED AND PUBLISHED")
    return schedule(lines, 2022, "iebc-2022-senators-gazette", "9956", W) + later_2022() + december_2022()


def extract_2017(W):
    main = schedule(page_lines(RAW / "iebc-2017-elected-mps-and-mcas-gazette.pdf",
                               "DECLARATION OF PERSONS ELECTED AS MEMBERS OF THE COUNTY ASSEMBLIES"),
                    2017, "iebc-2017-elected-mps-and-mcas-gazette", "8240", W)
    corr = schedule(page_lines(RAW / "iebc-2017-mca-corrigenda-gazette.pdf",
                               "DECLARATION OF PERSONS ELECTED AS MEMBERS OF THE COUNTY ASSEMBLIES", "Dated the"),
                    2017, "iebc-2017-mca-corrigenda-gazette", "corrigenda to 8240", W)
    return main + corr + later_2017()


def write(name: str, rows: list[dict]) -> None:
    with open(BRONZE / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    print(f"data/bronze/{name}: {len(rows)} rows")


def main() -> int:
    W = wards()
    write("gazette_2022_mca.csv", extract_2022(W))
    write("gazette_2017_mca.csv", extract_2017(W))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
