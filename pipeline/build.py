"""Build the gold tables from the bronze layer.

    python pipeline/build.py

Reads only data/bronze/, transcribed/ and reference/ (no PDFs needed), cleans and conforms them, and
writes every gold table as CSV and Parquet with a manifest. Running it twice gives byte-identical CSVs,
which is what CI checks.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import clean  # noqa: E402
import dictionary  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BRONZE = ROOT / "data" / "bronze"
GOLD = ROOT / "data" / "gold"
TRANSCRIBED = ROOT / "transcribed"
REF = ROOT / "reference"

PROVINCE_RANGES = [("Nairobi", 1, 8), ("Coast", 9, 29), ("North Eastern", 30, 40), ("Eastern", 41, 76),
                   ("Central", 77, 105), ("Rift Valley", 106, 154), ("Western", 155, 178), ("Nyanza", 179, 210)]
OFFICE_FEED = {"governor": "governor", "senator": "senator", "woman_rep": "woman-representative", "mp": "member-of-parliament"}
PROVINCE_CODE = {"Nairobi": 1, "Central": 2, "Coast": 3, "Eastern": 4, "North Eastern": 5, "Nyanza": 6, "Rift Valley": 7, "Western": 8}
NO_PAGE_2007 = {51: "North Imenti", 91: "Kangema", 111: "Sigor", 172: "Kanduyi"}


def province_of(code: int) -> str:
    return next(p for p, a, b in PROVINCE_RANGES if a <= code <= b)


def rcsv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(x) -> int | None:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    x = str(x).strip().replace(",", "")
    return int(x) if x not in ("", "None", "nan") else None


class Flags:
    """Collects one row per data-quality issue found or handled while building."""

    def __init__(self):
        self.rows: list[dict] = []

    def add(self, table, election_id, unit, issue, handling, source_id):
        self.rows.append({"table": table, "election_id": election_id, "record": unit, "issue": issue,
                          "handling": handling, "source_id": source_id})


# ------------------------------------------------------------------------------------------------
# Dimensions and the 2022 register
# ------------------------------------------------------------------------------------------------

def build_units():
    reg = {k: rcsv(BRONZE / f"iebc_2022_register_{k}.csv") for k in ("county", "constituency", "ward", "prison", "diaspora")}
    counties = pd.DataFrame([{"county_code": int(r["county_code"]), "county_name": clean.SHORT_COUNTY.get(r["county_name"], r["county_name"]),
                              "county_name_as_printed": r["county_name"]} for r in reg["county"]])
    constituencies = pd.DataFrame([{"constituency_code": int(r["constituency_code"]), "constituency_name": r["constituency_name"],
                                    "county_code": int(r["county_code"])} for r in reg["constituency"]])
    wards = pd.DataFrame([{"ward_code": int(r["ward_code"]), "ward_name": r["ward_name"], "constituency_code": int(r["constituency_code"]),
                           "county_code": int(r["county_code"])} for r in reg["ward"]])
    register = []
    for lvl, key, name in (("county", "county_code", "county_name"), ("constituency", "constituency_code", "constituency_name"),
                           ("ward", "ward_code", "ward_name")):
        for r in reg[lvl]:
            register.append({"unit_level": lvl, "unit_code": r[key], "unit_name": r[name], "county_code": r["county_code"],
                             "constituency_code": r.get("constituency_code", ""), "registered": int(r["registered"]),
                             "source_id": r["source_id"], "source_page": int(r["page"])})
    for r in reg["prison"]:
        register.append({"unit_level": "prison_polling_station", "unit_code": r["polling_station_code"],
                         "unit_name": r["polling_station_name"], "county_code": "", "constituency_code": "",
                         "registered": int(r["registered"]), "source_id": r["source_id"], "source_page": int(r["page"])})
    for r in reg["diaspora"]:
        register.append({"unit_level": "diaspora_polling_station", "unit_code": r["polling_station_code"],
                         "unit_name": r["country"], "county_code": "", "constituency_code": "",
                         "registered": int(r["registered"]), "source_id": r["source_id"], "source_page": int(r["page"])})
    return counties, constituencies, wards, pd.DataFrame(register)


# ------------------------------------------------------------------------------------------------
# Results: one row per candidate per unit (results), one row per unit (result_units)
# ------------------------------------------------------------------------------------------------

def presidential_candidates() -> dict[tuple[str, str], dict]:
    return {(r["election_id"], r["column_key"]): r for r in rcsv(REF / "presidential_candidates.csv")}


def cand_row(eid, office, level, code, name, county_code, key_or_person, party_printed, votes, source_id, page, flags=(),
             person_printed=None, party=None, party_rule="as printed"):
    return {"election_id": eid, "office": office, "unit_level": level, "unit_code": code, "unit_name": name,
            "county_code": county_code, "candidate": key_or_person, "candidate_as_printed": person_printed,
            "party": party, "party_as_printed": party_printed, "party_rule": party_rule, "votes": votes,
            "source_id": source_id, "source_page": page, "quality_flags": "; ".join(flags)}


def unit_row(eid, office, level, code, name, county_code, registered, cast, rejected, valid_printed, valid_sum, status, source_id, page,
             note=""):
    return {"election_id": eid, "office": office, "unit_level": level, "unit_code": code, "unit_name": name, "county_code": county_code,
            "registered": registered, "votes_cast": cast, "rejected": rejected, "valid_printed": valid_printed,
            "valid_sum_of_candidates": valid_sum, "status": status, "source_id": source_id, "source_page": page, "note": note}


def results_2022(cands, units, pc, counties, F):
    eid, src = "2022-08-09-general", "iebc-2022-form34c"
    keys = ["odinga_raila", "ruto_william_samoei", "waihiga_david_mwaure", "wajackoyah_george_luchiri"]
    cname = dict(zip(counties.county_code, counties.county_name))
    for r in rcsv(BRONZE / "iebc_2022_form34c_president_county.csv"):
        if r["line"] == "national":
            continue
        level = "county" if r["line"] == "county" else "diaspora"
        code = int(r["county_code"]) if r["county_code"] else 0
        name = cname.get(code, "Diaspora")
        vs = [int(r[k]) for k in keys]
        for k, v in zip(keys, vs):
            c = pc[(eid, k)]
            cands.append(cand_row(eid, "president", level, code, name, code or None, c["candidate"], None, v, src, int(r["page"]),
                                  party=c["party"], party_rule="from the nomination gazette"))
        valid, rej = int(r["valid"]), int(r["rejected"])
        status = "adds up" if sum(vs) == valid else "form does not add up"
        if status != "adds up":
            F.add("results_units", eid, f"president, {name}", f"Form 34C prints {valid:,} valid votes; the candidates add up to {sum(vs):,}.",
                  "Kept as printed. Shares should use the candidates' sum.", src)
        units.append(unit_row(eid, "president", level, code, name, code or None, int(r["registered"]), valid + rej, rej, valid, sum(vs),
                              status, src, int(r["page"]),
                              note="Registered voters on Form 34C include prison voters held in the county." if level == "county" else ""))


def winners_2022(winners, counties, constituencies, F):
    eid = "2022-08-09-general"
    cty = dict(zip(counties.county_code, counties.county_name_as_printed))
    cshort = dict(zip(counties.county_code, counties.county_name))
    con = {r.constituency_code: (r.county_code, r.constituency_name) for r in constituencies.itertuples()}
    gaz = {"governor": "9949", "mp": "9950", "woman_rep": "9951", "senator": "9955"}
    for office in ("governor", "senator", "woman_rep", "mp"):
        for r in rcsv(BRONZE / f"gazette_2022_{office}.csv"):
            code = int(r["code"])
            party, rule = clean.clean_party(r["party"], 2022)
            units = [cty[code]] if office != "mp" else [cty[con[code][0]], con[code][1]]
            name, how = clean.names_from_gazette_line(r["printed"], party, num(r["votes"]) or 0, units)
            later = r["status"] == "elected_29_aug"
            src = "iebc-2022-postponed-results-gazette" if later else (
                "iebc-2022-senators-gazette" if office == "senator" else "iebc-2022-postponed-and-elected-gazette")
            notice = "10535" if later else gaz[office]
            flags = []
            if rule != "as printed":
                flags.append(f"party: {rule}")
            if office == "governor":
                flags.append("names: governor and deputy governor printed together, surname first")
            if name is None:
                F.add("winners", eid, f"{office} {code}", "Name could not be separated from the printed line.", "Name left empty; line kept.", src)
            winners.append({"election_id": eid, "office": office, "unit_level": "constituency" if office == "mp" else "county",
                            "unit_code": code, "unit_name": con[code][1] if office == "mp" else cshort[code],
                            "county_code": con[code][0] if office == "mp" else code, "winner": name, "party": party,
                            "party_as_printed": r["party"], "votes": num(r["votes"]),
                            "declared": "29 August 2022 (postponed poll)" if later else "declared 9 to 22 August 2022",
                            "elected_unopposed": r["status"] == "uncontested", "method": f"Gazette Notice {notice}",
                            "source_id": src, "line_as_printed": r["printed"], "quality_flags": "; ".join(flags)})


def results_2017_aug(cands, units, pc, constituencies, F):
    eid, src = "2017-08-08-general", "iebc-2017-form34c-august"
    keys = ["aukot", "dida", "jirongo", "kaluyu", "kenyatta", "mwaura", "nyagah", "odinga"]
    cname = dict(zip(constituencies.constituency_code, constituencies.constituency_name))
    for r in rcsv(BRONZE / "iebc_2017_form34c_president_constituency.csv"):
        code = int(r["const_code"])
        level = "diaspora" if code == 291 else "constituency"
        name = cname.get(code, "Diaspora")
        cc = int(r["county_code"]) if level == "constituency" else None
        vs = [num(r[k]) for k in keys]
        if all(v is None for v in vs):
            F.add("results_units", eid, f"president, {name}", "The constituency row on Form 34C is blank.",
                  "No candidate rows. The national total line includes 48 valid votes not in any printed row.", src)
            units.append(unit_row(eid, "president", level, code, name, cc, num(r["reg"]), None, None, None, None, "blank on the form", src, None))
            continue
        for k, v in zip(keys, vs):
            c = pc[(eid, k)]
            cands.append(cand_row(eid, "president", level, code, name, cc, c["candidate"], None, v, src, None, party=c["party"],
                                  party_rule="from IEBC Data Report Table 2"))
        valid, rej = num(r["valid"]), num(r["rejected"])
        if rej is None:
            F.add("results_units", eid, f"president, {name}", "Rejected ballots are blank on the form.", "Left empty.", src)
        units.append(unit_row(eid, "president", level, code, name, cc, num(r["reg"]), valid + rej if rej is not None else None, rej, valid,
                              sum(vs), "adds up" if sum(vs) == valid else "form does not add up", src, None))


def results_feed(cands, units, winners, feed, eid, office, level, counties, constituencies, pc, F, year):
    d = json.load(open(BRONZE / feed, encoding="utf-8"))
    sd = d["source_document"]
    src, page = sd["id"], sd.get("page_reference")
    cname = dict(zip(counties.county_code, counties.county_name))
    kname = dict(zip(constituencies.constituency_code, constituencies.constituency_name))
    kcounty = dict(zip(constituencies.constituency_code, constituencies.county_code))
    for c in d["contests"]:
        code = c["unit_code"]
        lvl = c.get("unit_level") if c.get("unit_level") == "diaspora" else level
        name = "Diaspora" if lvl == "diaspora" else (cname[code] if level == "county" else kname[code])
        cc = None if lvl == "diaspora" else (code if level == "county" else kcounty[code])
        rows = []
        for x in c["candidates"]:
            flags = []
            if office == "president":
                key = next(k for (e, k), v in pc.items() if e == eid and (v["candidate"] == x["person"] or k == x["person"]
                                                                         or v["candidate"].split()[-1].upper() in x["person"].upper()))
                person, printed, party, rule = pc[(eid, key)]["candidate"], None, pc[(eid, key)]["party"] or None, "from the candidate list"
            else:
                person, fl = clean.clean_person(x["person"])
                flags += fl
                party, rule = clean.clean_party(x["party"], year)
                printed = x["person"]
                if rule == clean.UNRESOLVED:
                    flags.append("party: only the end of a wrapped label was captured, not resolved")
                elif rule not in ("as printed", "not printed"):
                    flags.append(f"party: {rule}")
            rows.append(cand_row(eid, office, lvl, code, name, cc, person, x.get("party_full") or x["party"], x["votes"], src, page,
                                 flags, person_printed=printed, party=party, party_rule=rule))
        cands.extend(rows)
        s = sum(r["votes"] for r in rows)
        if office == "president":
            reg, rej = c.get("registered"), c.get("rejected")
            no_poll = c.get("no_poll")
            units.append(unit_row(eid, office, lvl, code, name, cc, reg, None if no_poll else (s + (rej or 0)), None if no_poll else rej,
                                  None, s, "no poll held" if no_poll else "adds up", src, page))
            if no_poll:
                F.add("results_units", eid, f"president, {name}", "No poll took place; the source prints the register and no votes.",
                      "Kept with zero votes and status 'no poll held'; never read as a result.", src)
        else:
            units.append(unit_row(eid, office, lvl, code, name, cc, None, None, None, None, s, "votes only", src, page,
                                  note="The source prints candidate votes only: no registered voters or rejected ballots for this office."))
            top = max(rows, key=lambda r: r["votes"])
            tied = [r for r in rows if r["votes"] == top["votes"]]
            winners.append({"election_id": eid, "office": office, "unit_level": level, "unit_code": code, "unit_name": name,
                            "county_code": cc, "winner": top["candidate"], "party": top["party"], "party_as_printed": top["party_as_printed"],
                            "votes": top["votes"], "declared": "", "elected_unopposed": len(rows) == 1,
                            "method": "most votes in the results table" + (" (tie)" if len(tied) > 1 else ""),
                            "source_id": src, "line_as_printed": "", "quality_flags": top["quality_flags"]})


def mp_names_2013(winners, F):
    """Replace 2013 MP winners' names with the full names in Gazette Notice 3159, after checking the party agrees."""
    gz = {int(r["constituency_code"]): r for r in rcsv(BRONZE / "iebc_2013_elected_mps.csv")}
    for w in winners:
        if w["election_id"] != "2013-03-04-general" or w["office"] != "mp":
            continue
        g = gz[w["unit_code"]]
        gparty = clean.GAZETTE_2013_ABBR.get(re.sub(r"\s+", " ", g["party_as_printed"]).upper())
        if gparty != w["party"]:
            F.add("winners", w["election_id"], f"mp, {w['unit_name']}",
                  f"Results table gives {w['party']}, Gazette Notice 3159 gives {g['party_as_printed']}.", "Gazette party used.",
                  "iebc-2013-election-data")
            w["party"] = gparty
        w["winner_in_results_table"] = w["winner"]
        w["winner"] = g["member_as_printed"]
        w["method"] = "most votes in the results table; name and party from Gazette Notice 3159"


def results_2007(cands, units, pc, F):
    eid, src = "2007-12-27-general", "eck-2007-presidential-results"
    keys = ["KIBAKI", "KUKUBO", "MATIBA", "MUSYOKA", "MWANGI", "NGACHA", "NGETHE", "ODINGA", "RAJPUT"]
    rows = {int(r["code"]): r for r in rcsv(TRANSCRIBED / "eck2007_president_by_constituency.csv")}
    for code in range(1, 211):
        r = rows.get(code)
        if r is None:
            F.add("results_units", eid, f"president, {NO_PAGE_2007[code]}", "No page for this constituency in the ECK file.", "No figures.", src)
            units.append(unit_row(eid, "president", "constituency_1997_2007", code, NO_PAGE_2007[code], None, None, None, None, None, None,
                                  "no page in the ECK file", src, None))
            continue
        if not r["KIBAKI"]:
            F.add("results_units", eid, f"president, {r['name']}", "The ECK page is blank.", "No figures.", src)
            units.append(unit_row(eid, "president", "constituency_1997_2007", code, r["name"], None, num(r["registered"]), None, None, None,
                                  None, "blank sheet", src, int(r["page"])))
            continue
        vs = [int(r[k]) for k in keys]
        for k, v in zip(keys, vs):
            c = pc[(eid, k)]
            cands.append(cand_row(eid, "president", "constituency_1997_2007", code, r["name"], None, c["candidate"], None, v, src,
                                  int(r["page"]), party=c["party"], party_rule="printed on the sheet"))
        valid, cast, rej = int(r["valid"]), num(r["cast"]), num(r["rejected"])
        issues = []
        if sum(vs) != valid:
            issues.append(f"candidates add up to {sum(vs):,}, printed valid votes {valid:,}")
        if rej is not None and valid + rej != cast:
            issues.append(f"valid plus rejected is {valid + rej:,}, printed votes cast {cast:,}")
        status = "sheet does not add up" if issues else "adds up"
        if issues:
            F.add("results_units", eid, f"president, {r['name']}", "; ".join(issues).capitalize() + ".", "Kept as printed.", src)
        if rej is None:
            F.add("results_units", eid, f"president, {r['name']}", "Rejected ballots not printed on the sheet.", "Left empty.", src)
        units.append(unit_row(eid, "president", "constituency_1997_2007", code, r["name"], None, num(r["registered"]), cast, rej, valid,
                              sum(vs), status, src, int(r["page"])))


def results_1997(cands, units, pc, F):
    eid, src = "1997-12-29-general", "eck-1997-report"
    keys = ["ODINGA", "NGETHE", "KAIBIRIA", "WAIYAKI", "MAATHAI", "NYOIKE", "MOI", "OLUDHE", "ANYONA", "WAMWERE", "MKANGI", "OYONDI",
            "KIBAKI", "WAMALWA", "NGILU"]
    ocr = {int(r["code"]): r for r in rcsv(BRONZE / "eck1997_president_by_constituency.csv")}
    poll: dict[int, dict] = {}
    for r in rcsv(BRONZE / "eck1997_polling_by_constituency.csv"):
        if r["name"] or int(r["code"]) not in poll:
            poll[int(r["code"])] = r
    ov = {int(r["code"]): r for r in rcsv(TRANSCRIBED / "eck1997_president_overrides.csv")}
    for code in range(1, 211):
        o = ov.get(code)
        if o:
            vs = [int(o[k]) for k in keys]
            reg, cast, rej = int(o["registered"]), int(o["cast"]), int(o["rejected"])
            how = "read by eye (OCR disagreed with the printed figures)"
        else:
            vs = [int(ocr[code][k]) for k in keys]
            reg, cast, rej = int(poll[code]["registered"]), int(poll[code]["cast"]), int(poll[code]["rejected"])
            how = "OCR"
        name = ((ocr.get(code) or {}).get("name") or poll[code]["name"]).strip(" ~+.").title()
        for k, v in zip(keys, vs):
            c = pc[(eid, k)]
            cands.append(cand_row(eid, "president", "constituency_1997_2007", code, name, None, c["candidate"], None, v, src,
                                  "Appendix 6", party=c["party"], party_rule="printed in Appendix 6"))
        units.append(unit_row(eid, "president", "constituency_1997_2007", code, name, None, reg, cast, rej, cast - rej, sum(vs),
                              "adds up" if sum(vs) == cast - rej else "does not add up", src, "Appendices 3 and 6",
                              note=f"Figures read by {how}."))


def results_2002(cands, units, pc):
    eid, src = "2002-12-27-general", "eck-2002-report"
    keys = ["kenyatta_kanu", "kibaki_narc", "nyachae_fordp", "orengo_sdp", "ngethe_ccu"]
    for r in rcsv(TRANSCRIBED / "eck2002_president_by_province.csv"):
        if r["province"].lower().startswith(("total", "national")):
            continue
        vs = [int(r[k]) for k in keys]
        for k, v in zip(keys, vs):
            c = pc[(eid, k)]
            cands.append(cand_row(eid, "president", "province", PROVINCE_CODE[r["province"]], r["province"], None, c["candidate"], None, v, src,
                                  "Appendix 5", party=c["party"], party_rule="printed in Appendix 5"))
        units.append(unit_row(eid, "president", "province", PROVINCE_CODE[r["province"]], r["province"], None, int(r["registered"]), int(r["cast"]),
                              int(r["rejected"]), int(r["valid"]), sum(vs), "adds up" if sum(vs) == int(r["valid"]) else "does not add up",
                              src, "Appendix 5"))


# ------------------------------------------------------------------------------------------------
# National presidential results and seats
# ------------------------------------------------------------------------------------------------

def national_president(cands, units, pc):
    rows = []
    pt = rcsv(REF / "printed_totals.csv")
    printed = {(r["election_id"], r["field"]): (float(r["value"]) if "." in r["value"] else int(r["value"]), r) for r in pt
               if r["scope"] == "national"}

    def add(eid, cand, party, votes, share, basis, src, page, valid=None, rejected=None, cast=None, registered=None, note=""):
        rows.append({"election_id": eid, "candidate": cand, "party": party, "votes": votes, "share_pct": share, "valid": valid,
                     "rejected": rejected, "votes_cast": cast, "registered": registered, "basis": basis, "source_id": src,
                     "source_page": page, "note": note})

    # 2022, 2017 Aug, 2017 Oct, 2013: the printed national figures
    f34 = next(r for r in rcsv(BRONZE / "iebc_2022_form34c_president_county.csv") if r["line"] == "national")
    for k in ["odinga_raila", "ruto_william_samoei", "waihiga_david_mwaure", "wajackoyah_george_luchiri"]:
        c = pc[("2022-08-09-general", k)]
        add("2022-08-09-general", c["candidate"], c["party"], int(f34[k]), round(int(f34[k]) / int(f34["valid"]) * 100, 2),
            "printed national total", "iebc-2022-form34c", "national total line", int(f34["valid"]), int(f34["rejected"]),
            int(f34["valid"]) + int(f34["rejected"]), int(f34["registered"]))
    e = "2017-08-08-general"
    v = printed[(e, "valid")][0]
    for k in ["aukot", "dida", "jirongo", "kaluyu", "kenyatta", "mwaura", "nyagah", "odinga"]:
        c = pc[(e, k)]
        add(e, c["candidate"], c["party"], printed[(e, k)][0], round(printed[(e, k)][0] / v * 100, 2), "printed national total",
            "iebc-2017-form34c-august", "national total line", v, printed[(e, "rejected")][0], v + printed[(e, "rejected")][0],
            printed[(e, "registered")][0], "Nullified by the Supreme Court on 1 September 2017.")
    e = "2017-10-26-fresh-presidential"
    tot = sum(val for (ee, f), (val, _) in printed.items() if ee == e)
    for (ee, k), c in pc.items():
        if ee == e:
            add(e, c["candidate"], c["party"], printed[(e, k)][0], round(printed[(e, k)][0] / tot * 100, 2), "printed national total",
                "iebc-2017-data-report", "Table 3 (PDF p. 6)", tot)
    e = "2013-03-04-general"
    v = printed[(e, "valid")][0]
    for (ee, k), c in pc.items():
        if ee == e:
            add(e, c["candidate"], c["party"] or None, printed[(e, k)][0], round(printed[(e, k)][0] / v * 100, 2),
                "printed national total, including the diaspora", "iebc-2013-election-data", "section 6 (printed p. 86)", v,
                printed[(e, "rejected")][0], printed[(e, "cast")][0], printed[(e, "registered")][0],
                "IEBC's declared percentages (Kenyatta 50.07%) are of all votes cast including rejected ballots; share_pct here is of valid votes.")
    # 2007: declared figures confirmed by IREC, and the sum of the ECK sheets
    e = "2007-12-27-general"
    shares = {"Mwai Kibaki": printed[(e, "winner_share_pct")][0], "Raila Amolo Odinga": printed[(e, "runner_up_share_pct")][0],
              "Stephen Kalonzo Musyoka": printed[(e, "third_share_pct")][0]}
    for name, sh in shares.items():
        c = next(v for (ee, k), v in pc.items() if ee == e and v["candidate"] == name)
        add(e, name, c["party"], printed[(e, "winner_votes")][0] if name == "Mwai Kibaki" else None, sh, "declared, as quoted by IREC",
            "irec-2008-report", "overview table (PDF p. 324)", printed[(e, "valid")][0], None, None, printed[(e, "registered")][0],
            "Disputed. IREC found true results could not be established.")
    sums = pd.DataFrame([c for c in cands if c["election_id"] == e]).groupby(["candidate", "party"], as_index=False)["votes"].sum()
    vs = int(sums.votes.sum())
    for r in sums.sort_values("votes", ascending=False).itertuples():
        add(e, r.candidate, r.party, int(r.votes), round(r.votes / vs * 100, 2), "sum of the ECK constituency sheets (205 of 210)",
            "eck-2007-presidential-results", "every constituency page", vs, None, None, None,
            "Five constituencies have no figures in the ECK file, so this falls short of the declared total.")
    # 1997: sum of the 210 constituency rows, checked against IREC's quote of the winner
    e = "1997-12-29-general"
    sums = pd.DataFrame([c for c in cands if c["election_id"] == e]).groupby(["candidate", "party"], as_index=False)["votes"].sum()
    u = pd.DataFrame([x for x in units if x["election_id"] == e])
    vs = int(sums.votes.sum())
    for r in sums.sort_values("votes", ascending=False).itertuples():
        add(e, r.candidate, r.party, int(r.votes), round(r.votes / vs * 100, 2), "sum of the 210 constituency rows", "eck-1997-report",
            "Appendices 3 and 6", vs, int(u.rejected.sum()), int(u.votes_cast.sum()), int(u.registered.sum()))
    # 2002: the printed national row of Appendix 5
    e = "2002-12-27-general"
    nat = next(r for r in rcsv(TRANSCRIBED / "eck2002_president_by_province.csv") if r["province"].lower().startswith(("total", "national")))
    for k in ["kenyatta_kanu", "kibaki_narc", "nyachae_fordp", "orengo_sdp", "ngethe_ccu"]:
        c = pc[(e, k)]
        add(e, c["candidate"], c["party"], int(nat[k]), round(int(nat[k]) / int(nat["valid"]) * 100, 2), "printed national total",
            "eck-2002-report", "Appendix 5", int(nat["valid"]), int(nat["rejected"]), int(nat["cast"]), int(nat["registered"]))
    # 1992: winner only
    c = pc[("1992-12-29-general", "MOI")]
    add("1992-12-29-general", c["candidate"], None, None, None, "winner as declared in the Kenya Gazette", c["source_id"], c["source_page"],
        note="No official vote figures for 1992 are held in this repository.")
    df = pd.DataFrame(rows)
    df["_d"] = df.election_id.str.slice(0, 10)
    df["_v"] = df.votes.fillna(-1)
    df = df.sort_values(["_d", "basis", "_v", "share_pct"], ascending=[False, True, False, False], kind="stable")
    return df.drop(columns=["_d", "_v"]).reset_index(drop=True)



# ------------------------------------------------------------------------------------------------
# County assembly (MCA): 2017 results for every candidate, 2013 winners
# ------------------------------------------------------------------------------------------------

def _letters(x: str) -> list[str]:
    return re.sub(r"[^A-Z ]", " ", str(x).upper()).split()


def results_mca_2017(cands, units, wards, F) -> dict:
    """IEBC Data Report 2017, section 5.7. Ward names come from the 2022 register (codes unchanged since 2012).
    Returns the candidate with most votes per ward, to check against the gazetted winners."""
    derived = {}
    eid, src, page = "2017-08-08-general", "iebc-2017-data-report", "section 5.7"
    wname = dict(zip(wards.ward_code, wards.ward_name))
    by_ward: dict[int, list[dict]] = {}
    for r in rcsv(BRONZE / "iebc_2017_mca_results.csv"):
        by_ward.setdefault(int(r["ward_code"]), []).append(r)
    for code in sorted(by_ward):
        rs = sorted(by_ward[code], key=lambda r: int(r["no"]))
        name, cc = wname[code], int(rs[0]["county_code"])
        full, printed_ward = _letters(name), _letters(rs[0]["ward"])
        tail = full[len(printed_ward):] if len(full) > len(printed_ward) and full[:len(printed_ward)] == printed_ward else []
        rows = []
        for r in rs:
            flags, raw = [], r["name"]
            words = raw.split()
            if tail and len(words) > len(tail) and _letters(" ".join(words[-len(tail):])) == tail:
                raw = " ".join(words[:-len(tail)])
                flags.append("name: end of a wrapped ward name removed")
            person, fl = clean.clean_person(raw)
            flags += fl
            party, rule = clean.clean_party(r["party_abbr"], 2017)
            if rule not in ("as printed", "not printed"):
                flags.append(f"party: {rule}")
            if r["flag"]:
                flags.append(r["flag"])
            rows.append(cand_row(eid, "mca", "ward", code, name, cc, person, r["party"], num(r["votes"]), src, page, flags,
                                 person_printed=r["name"], party=party, party_rule="abbreviation printed in the source"
                                 if rule == "as printed" else rule))
        cands.extend(rows)
        complete = all(x["votes"] is not None for x in rows)
        s = sum(x["votes"] for x in rows) if complete else None
        units.append(unit_row(eid, "mca", "ward", code, name, cc, None, None, None, None, s,
                              "votes only" if complete else "votes not read for some candidates", src, page,
                              note="The source prints candidate votes only." if complete else
                              "Some vote figures sit in a broken row layout and could not be read; no winner is derived."))
        if not complete:
            F.add("results_units", eid, f"mca, {name}", "Vote figures for some candidates could not be read from the report's row layout.",
                  "Candidates kept with empty votes; the winner comes from the gazette.", src)
            continue
        top = max(x["votes"] for x in rows)
        tops = [x for x in rows if x["votes"] == top]
        if len(tops) > 1:
            F.add("results", eid, f"mca, {name}", f"Two candidates are printed with {top:,} votes each.",
                  "Kept as printed; the winner comes from the gazette.", src)
            continue
        derived[code] = {**tops[0], "county_code": cc, "unit_name": name, "n_candidates": len(rows)}
    return derived


def _mca_row(eid, code, name, cc, winner, party, party_printed, votes, declared, unopposed, method, src, flags, in_results=None):
    return {"election_id": eid, "office": "mca", "unit_level": "ward", "unit_code": code, "unit_name": name, "county_code": cc,
            "winner": winner, "party": party, "party_as_printed": party_printed, "votes": votes, "declared": declared,
            "elected_unopposed": unopposed, "method": method, "source_id": src, "line_as_printed": "",
            "quality_flags": "; ".join(f for f in flags if f), "winner_in_results_table": in_results}


def _gazette_mca(year: int, F) -> dict[int, dict]:
    """The gazetted winner per ward: the main notice, with corrigenda and later polls applied."""
    eid = "2017-08-08-general" if year == 2017 else "2022-08-09-general"
    rows = rcsv(BRONZE / f"gazette_{year}_mca.csv")
    out: dict[int, dict] = {}
    seen = set()
    for r in rows:
        code = int(r["ward_code"])
        key = (code, r["winner"], r["votes"], r["notice"], r["corrigendum"])
        if key in seen:
            F.add("winners", eid, f"mca, ward {code}", f"The ward is printed twice in Gazette Notice {r['notice']}.", "Kept once.", r["source_id"])
            continue
        seen.add(key)
        if r["corrigendum"] == "delete" or r["status"] == "poll postponed":
            continue
        if r["flag"]:
            F.add("winners", eid, f"mca, ward {code}", f"Gazette Notice {r['notice']}: {r['flag']}.", "Read as described.", r["source_id"])
        later = r["corrigendum"] == "insert" or not r["status"] == "elected" and r["status"] != "elected unopposed"
        if code not in out or later:
            out[code] = r
    return out


def winners_mca_2017(winners, derived, wards, F):
    """Winners from Gazette Notice 8240 (with its corrigenda and Notice 11488), checked against the results table."""
    eid = "2017-08-08-general"
    wname = dict(zip(wards.ward_code, wards.ward_name))
    gz = _gazette_mca(2017, F)
    for code in sorted(set(gz) | set(derived)):
        d = derived.get(code)
        if code in gz:
            g = gz[code]
            party, rule = clean.clean_party(g["party_abbr"], 2017)
            flags = [f"party: {rule}"] if rule not in ("as printed", "not printed") else []
            votes = num(g["votes"])
            if d is None:
                flags.append("no winner in the results table (a tie, unread votes or a later poll); gazette used")
            elif d["votes"] != votes:
                same = d["party"] == party
                flags.append(f"results table gives {d['candidate']} ({d['party']}) {d['votes']:,} votes"
                             + ("; same party, different figure" if same else "; a different winner"))
                F.add("winners", eid, f"mca, {wname[code]}", f"Gazette gives {g['winner']} ({party}) {votes:,} votes; the results table gives "
                      f"{d['candidate']} ({d['party']}) {d['votes']:,}.", "Gazette used: it is the declaration.", g["source_id"])
            notice = g["notice"] if g["corrigendum"] != "insert" else "8240 as corrected on 25 August 2017"
            winners.append(_mca_row(eid, code, wname[code], int(g["county_code"]), g["winner"], party, g["party_name_printed"] or None,
                                    votes, "22 August 2017" if g["notice"] == "8240" else "17 November 2017 (later poll)" if g["notice"] == "11488" else "25 August 2017 (corrigendum)",
                                    False, f"Gazette Notice {notice}", g["source_id"], flags, d["candidate"] if d else None))
        else:
            F.add("winners", eid, f"mca, {wname[code]}", "The ward is not in Gazette Notice 8240.", "Winner taken from the results table.",
                  "iebc-2017-data-report")
            winners.append(_mca_row(eid, code, d["unit_name"], d["county_code"], d["candidate"], d["party"], d["party_as_printed"], d["votes"],
                                    "", d["n_candidates"] == 1, "most votes in the results table (not in the gazette)",
                                    "iebc-2017-data-report", [d["quality_flags"]], d["candidate"]))


def winners_mca_2022(winners, wards, F):
    """Gazette Notice 9956 (24 August 2022), Notice 10535 (polls of 29 August) and Notice 15569 (by-elections of 8 December)."""
    eid = "2022-08-09-general"
    wname = dict(zip(wards.ward_code, wards.ward_name))
    for code, g in sorted(_gazette_mca(2022, F).items()):
        party, rule = clean.clean_party(g["party_abbr"], 2022)
        flags = [f"party: {rule}"] if rule not in ("as printed", "not printed") else []
        if g["notice"] != "9956":
            flags.append("poll postponed on 9 August 2022")
        declared = {"9956": "24 August 2022", "10535": "29 August 2022 (postponed poll)", "15569": "8 December 2022 (postponed poll)"}[g["notice"]]
        winners.append(_mca_row(eid, code, wname[code], int(g["county_code"]), g["winner"], party, g["party_name_printed"] or None,
                                num(g["votes"]), declared, g["status"] == "elected unopposed", f"Gazette Notice {g['notice']}",
                                g["source_id"], flags))


def _hyphen(x: str) -> str:
    return re.sub(r"\s*-\s*", "-", re.sub(r"\s+", " ", x.strip().upper()))


def _cap(word: str) -> str:
    return word[:1].upper() + word[1:].lower()


def _complete_2013_name(name: str, ward: str, cands: list[str]) -> tuple[str, str]:
    """Repair a schedule name that lost wrapped first names or picked up words of the ward name.

    Only two faults are repaired, both caused by rows that wrap: words of the ward name inside the member's name, and
    first names printed on the line above. The schedule name, less any ward words, must appear in full inside exactly
    one candidate name printed for the same ward in section 11, and that candidate name must itself be clean (no
    digits, party words or ward words, at most one name more). Names that only differ in order or spelling are left
    as printed. Returns the name to use and, when it changed, the name as the schedule printed it.
    """
    tok = lambda x: re.findall(r"[a-z]+", x.lower().replace("’", "").replace("'", ""))
    party_words = {"the", "alliance", "party", "democratic", "movement", "national", "union", "kenya", "forum", "congress", "of"}
    ward_words = tok(ward)
    is_ward = lambda w: any(w == x or (len(w) >= 2 and w in x) for x in ward_words)
    words = tok(name)
    bleed = [w for w in words if is_ward(w)]
    hits = []
    for c in cands:
        if re.search(r"[\d/()]", c):
            continue
        cw = tok(c)
        if set(cw) & party_words or any(is_ward(w) and w not in words for w in cw):
            continue
        kept = [w for w in words if w in cw or not is_ward(w)]
        if len(kept) >= 2 and all(w in cw for w in kept) and len(cw) <= len(kept) + 2:
            hits.append((c, kept, cw))
    if len(hits) == 1:
        c, kept, cw = hits[0]
        if set(cw) != set(words) and (bleed or len(cw) > len(kept)):
            # keep the schedule's word order for the names it printed; put the names it lost in front
            lost = [w for w in c.split() if tok(w) and tok(w)[0] not in kept]
            printed = [w for w in name.split() if tok(w) and tok(w)[0] in kept]
            return " ".join([_cap(w) for w in lost] + printed), name
    # Fallback: the end of a wrapped ward name ("ma" of Nyang'oma) at the front of the name, with two names left
    if bleed and words and words[0] in bleed and len(words) >= 3 and not any(words[0] in tok(c) for c in cands):
        rest = name.split()[1:]
        return " ".join(rest), name
    return name, ""


def winners_mca_2013(winners, wards, F, top13=None):
    """Gazette schedule of County Assembly Ward Representatives, as reproduced in IEBC 2013 Election Data."""
    eid, src = "2013-03-04-general", "iebc-2013-election-data"
    wname = dict(zip(wards.ward_code, wards.ward_name))
    abbr = {_hyphen(k): v for k, v in clean.GAZETTE_2013_ABBR.items()}
    seen = set()
    # Candidates in section 11 (results by ward), used to complete names that wrap in the schedule rows
    cands13: dict[int, list[str]] = {}
    for c in rcsv(BRONZE / "iebc_2013_mca_results.csv"):
        cands13.setdefault(int(c["ward_code"]), []).append(c["name"])
    for r in rcsv(BRONZE / "iebc_2013_mca_winners.csv"):
        code = int(r["ward_code"])
        seen.add(code)
        r = dict(r)
        r["winner"], fix = _complete_2013_name(r["winner"], wname.get(code, ""), cands13.get(code, []))
        if fix:
            F.add("winners", eid, f"mca, {wname[code]}", f"Schedule row prints the name as '{fix}' (part of the name wraps "
                  "onto the line above, or the ward name runs into it).", f"Name completed from the section 11 results: {r['winner']}.", src)
        if r["flag"] == "poll postponed":
            F.add("winners", eid, f"mca, {wname[code]}", "The schedule prints the poll as postponed.", "No winner.", src)
            continue
        full = r["party"].strip()
        party = abbr.get(_hyphen(full), _hyphen(full)) if full else None
        flags = ["party: could not be read from the schedule"] if not full else []
        if r["flag"] and r["flag"] != "party not read":
            flags.append(f"name: {r['flag']}")
        if fix:
            flags.append("name: completed from the section 11 results (the schedule row wraps)")
        elif len(r["winner"].split()) < 2:
            flags.append("name: only one part of the name could be read where the row wraps")
        t = (top13 or {}).get(code)
        in_results = t["candidate"] if t else None
        if t:
            gw = set(re.findall(r"[a-z]+", r["winner"].lower()))
            if len(gw & set(re.findall(r"[a-z]+", (t["candidate"] or "").lower()))) == 0:
                flags.append(f"results table: most votes went to {t['candidate']} ({t['party']}, {t['votes']:,})")
        if not full:
            F.add("winners", eid, f"mca, {wname[code]}", "The party in this schedule row could not be read (wrapped over several lines).",
                  "Party left empty.", src)
        winners.append({"election_id": eid, "office": "mca", "unit_level": "ward", "unit_code": code, "unit_name": wname[code],
                        "county_code": int(r["county_code"]), "winner": r["winner"], "party": party, "party_as_printed": full or None,
                        "votes": None, "declared": "", "elected_unopposed": None,
                        "method": "gazette schedule of elected County Assembly Ward Representatives", "source_id": src,
                        "line_as_printed": "", "quality_flags": "; ".join(flags), "winner_in_results_table": in_results})
    for code in sorted(set(wname) - seen):
        F.add("winners", eid, f"mca, {wname[code]}", "The ward is not in the gazette schedule.", "No winner.", src)


# ------------------------------------------------------------------------------------------------
# 2026 voter registration (IEBC status figures, not a certified register)
# ------------------------------------------------------------------------------------------------

REG26_COLS = ["age18_35_male", "age18_35_female", "age18_35_others", "age18_35_total",
              "age36plus_male", "age36plus_female", "age36plus_others", "age36plus_total", "total"]


def register_2026(counties, constituencies):
    cname = dict(zip(counties.county_code, counties.county_name))
    kname = dict(zip(constituencies.constituency_code, constituencies.constituency_name))
    rows = []
    for lvl in ("county", "constituency"):
        for r in rcsv(BRONZE / f"iebc_2026_register_{lvl}.csv"):
            code = int(r[f"{lvl}_code"])
            rows.append({"as_at": "2026-12-08", "unit_level": lvl, "unit_code": code,
                         "unit_name": cname[code] if lvl == "county" else kname[code], "county_code": int(r["county_code"]),
                         **{c: int(r[c]) for c in REG26_COLS}, "source_id": r["source_id"], "source_page": int(r["page"])})
    return pd.DataFrame(rows)


def registration_drive_2026(counties):
    cname = dict(zip(counties.county_code, counties.county_name))
    return pd.DataFrame([{"period_start": "2026-03-30", "period_end": "2026-04-28", "county_code": int(r["county_code"]),
                          "county_name": cname[int(r["county_code"])], "enrolments": int(r["enrolments"]),
                          "transfers": int(r["transfers"]), "changes_of_particulars": int(r["changes_of_particulars"]),
                          "source_id": r["source_id"], "source_page": int(r["page"])}
                         for r in rcsv(BRONZE / "iebc_2026_ecvr_phase1_county.csv")])


# ------------------------------------------------------------------------------------------------
# 1997 to 2007 constituencies placed in today's counties
# ------------------------------------------------------------------------------------------------

# Counties by IEBC code, grouped as the eight former provinces
COUNTY_PROVINCE = [("Coast", 1, 6), ("North Eastern", 7, 9), ("Eastern", 10, 17), ("Central", 18, 22), ("Rift Valley", 23, 36),
                   ("Western", 37, 40), ("Nyanza", 41, 46), ("Nairobi", 47, 47)]
# Old constituencies whose name did not survive the 2012 boundaries: ECK code -> county code
COUNTY_BY_HAND = {5: 47, 8: 47, 16: 3, 30: 7, 39: 9, 54: 13, 58: 14, 59: 14, 61: 15, 64: 15, 76: 17, 117: 27, 118: 27, 119: 27,
                  128: 30, 136: 32, 137: 32, 147: 36, 154: 35, 157: 37, 170: 39, 174: 40, 180: 41, 184: 42, 185: 42, 186: 42,
                  190: 43, 195: 44, 198: 43, 199: 43, 200: 44, 203: 45, 207: 45}


def county_province(code: int) -> str:
    return next(p for p, a, b in COUNTY_PROVINCE if a <= code <= b)


def place_in_counties(c97, constituencies):
    """Each 1997 to 2007 constituency lies inside one of today's counties (the counties are the 1992 districts).
    Matched by name to a 2012 constituency, otherwise set by hand; the county must lie in the same former province."""
    key = lambda x: re.sub(r"[^a-z]", "", str(x).lower())
    by_name = {key(n): c for n, c in zip(constituencies.constituency_name, constituencies.county_code)}
    codes, how = [], []
    for r in c97.itertuples():
        if r.constituency_code in COUNTY_BY_HAND:
            cc, h = COUNTY_BY_HAND[r.constituency_code], "set by hand"
        else:
            cc = next((by_name[key(n)] for n in (r.name_1997, r.name_2007) if isinstance(n, str) and key(n) in by_name), None)
            h = "same name as a 2012 constituency"
        if cc is None or county_province(cc) != r.province:
            raise ValueError(f"constituency {r.constituency_code} {r.name_1997}: county {cc}")
        codes.append(cc)
        how.append(h)
    c97["county_code"], c97["county_match"] = codes, how
    return c97



def results_mca_2013(cands, units, wards, F) -> dict:
    """IEBC 2013 Election Data, section 11: every MCA candidate, with the ward total printed under each ward."""
    eid, src, page = "2013-03-04-general", "iebc-2013-election-data", "section 11"
    wname = dict(zip(wards.ward_code, wards.ward_name))
    printed = {int(r["ward_code"]): int(r["total_printed"]) for r in rcsv(BRONZE / "iebc_2013_mca_ward_totals.csv")}
    by: dict[int, list[dict]] = {}
    for r in rcsv(BRONZE / "iebc_2013_mca_results.csv"):
        by.setdefault(int(r["ward_code"]), []).append(r)
    top = {}
    for code in sorted(by):
        rs = by[code]
        cc = int(rs[0]["county_code"])
        rows = []
        for r in rs:
            person, flags = clean.clean_person(r["name"])
            party, rule = clean.clean_party(r["party"], 2013)
            if rule not in ("as printed", "not printed"):
                flags.append(f"party: {rule}")
            rows.append(cand_row(eid, "mca", "ward", code, wname[code], cc, person, r["party"] or None, num(r["votes"]), src, page, flags,
                                 person_printed=r["name"], party=party, party_rule=rule))
        cands.extend(rows)
        complete = all(x["votes"] is not None for x in rows)
        s = sum(x["votes"] for x in rows) if complete else None
        p = printed.get(code)
        if not complete:
            status = "votes not read for some candidates"
        elif p is None:
            status = "votes only"
        elif p == s:
            status = "adds up"
        else:
            status = "does not add up as read"
            F.add("results_units", eid, f"mca, {wname[code]}", f"Candidates add up to {s:,}; the ward total printed is {p:,}.",
                  "Kept as read. The difference may be in the source or in reading its wrapped rows.", src)
        units.append(unit_row(eid, "mca", "ward", code, wname[code], cc, None, None, None, p, s, status, src, page,
                              note="The source prints candidate votes and a ward total only."))
        if complete:
            best = max(rows, key=lambda x: x["votes"])
            if sum(x["votes"] == best["votes"] for x in rows) == 1:
                top[code] = best
    return top


# The special-interest category as printed, to one of a few groups (the printed wording stays in `category`)
CATEGORY_GROUP = [
    (r"disab|pwd", "Persons with disabilities"), (r"youth", "Youth"), (r"minority|ethnic", "Ethnic minority"),
    (r"marginali", "Marginalised"), (r"worker", "Workers"), (r"woman|women", "Women"), (r"special interest", "Special interest"),
]


def category_group(cat: str, lst: str) -> str | None:
    if lst == "Senate: persons with disabilities":
        return "Persons with disabilities"
    if lst == "Senate: youth":
        return "Youth"
    if lst in ("Senate: women", "gender_top_up"):
        return None
    for pat, grp in CATEGORY_GROUP:
        if cat and re.search(pat, cat, re.I):
            return grp
    return None


def nominated_members():
    """2022 party-list members: Gazette Notices 10537 and 10712, with Notices 10710 and 11259 applied (no ID numbers).
    Seats a notice left unfilled, and no later notice filled, are kept with status "not allocated" and no name."""
    rows = []
    for r in rcsv(BRONZE / "iebc_2022_nominated.csv"):
        party_raw = re.sub(r"\s*-\s*", "-", re.sub(r"\s+", " ", r["party"])).strip()
        rows.append({"election_id": "2022-08-09-general", "house": r["house"], "list": r["list"],
                     "county_code": num(r["county_code"]), "position": int(r["no"]),
                     "status": "nominated" if r["status"] == "nominated" else "not allocated", "name": r["name"] or None,
                     "sex": r["sex"] or None, "category": r["category"] or None,
                     "category_group": category_group(r["category"], r["list"]), "party_as_printed": r["party"],
                     "party": PARTY_2022_FULL.get(party_raw.upper(), party_raw), "seats_allocated_to_party": num(r["seats_allocated_to_party"]),
                     "note": r["note"] or None, "source_id": r["source_id"], "source_page": int(r["page"])})
    # 2017 Parliament (Gazette Notice 8379, transcribed by eye; county assembly lists for 2017 are not included)
    for r in rcsv(TRANSCRIBED / "iebc_2017_nominated_parliament.csv"):
        rows.append({"election_id": "2017-08-08-general", "house": r["house"], "list": r["list"], "county_code": None,
                     "position": int(r["no"]), "status": "nominated", "name": r["name"], "sex": r["sex"],
                     "category": r["category"] or None, "category_group": category_group(r["category"], r["list"]),
                     "party_as_printed": r["party"], "party": PARTY_2017_FULL.get(r["party"], r["party"]),
                     "seats_allocated_to_party": int(r["seats_allocated_to_party"]), "note": None,
                     "source_id": "iebc-2017-mca-corrigenda-gazette", "source_page": int(r["page_reference"].rsplit(" ", 1)[-1])})
    return pd.DataFrame(rows)


PARTY_2017_FULL = {"Ford-Kenya": "Forum for Restoration of Democracy-Kenya", "KANU": "Kenya African National Union",
                   "Wiper Democratic Movement-Kenya": "Wiper Democratic Movement", "Wiper Democratic Movement Party": "Wiper Democratic Movement"}


# 2022 party names as printed in the party-list notices, to one spelling
PARTY_2022_FULL = {
    "JUBILEE": "Jubilee Party", "ORANGE DEMOCRATIC PARTY": "Orange Democratic Movement",
    "DEMOCRATIC ACTION PARTY-KENYA": "Democratic Action Party-Kenya", "NARC-KENYA": "National Rainbow Coalition-Kenya",
    "NATIONAL RAINBOW COALITION KENYA": "National Rainbow Coalition-Kenya", "SAFINA": "Safina",
    "FORUM FOR RESTORATION OF DEMOCRACY-KENYA": "Forum for Restoration of Democracy-Kenya",
    "UNITED PARTY OF INDEPENDENT ALLIANCE": "United Party of Independent Alliance", "PROGRESSIVE PARTY OF KENYA": "Progressive Party of Kenya",
    "NATIONAL AGENDA PARTY OF KENYA": "National Agenda Party of Kenya", "DEMOCRATIC PARTY OF KENYA": "Democratic Party of Kenya",
}


def seats_by_party(winners):
    rows = []
    t97 = rcsv(TRANSCRIBED / "eck1997_mps_by_province_party.csv")
    for r in t97:
        if r["party"].lower() == "total":
            continue
        for prov in [p for p, _, _ in PROVINCE_RANGES]:
            if int(r[prov]):
                rows.append({"election_id": "1997-12-29-general", "office": "mp", "scope": prov, "party": r["party"], "seats": int(r[prov]),
                             "method": "printed table", "source_id": "eck-1997-report", "source_page": "Table 13.2"})
    for r in rcsv(TRANSCRIBED / "eck2002_parliament_by_party.csv"):
        if r["party"].lower() == "total" or not int(r["elected"]):
            continue
        rows.append({"election_id": "2002-12-27-general", "office": "mp", "scope": "national", "party": r["party"], "seats": int(r["elected"]),
                     "method": "printed table", "source_id": "eck-2002-report", "source_page": "Appendix 7"})
    w = pd.DataFrame(winners)
    for (eid, office, party, src), n in w.groupby(["election_id", "office", w.party.fillna("unresolved"), "source_id"]).size().items():
        rows.append({"election_id": eid, "office": office, "scope": "national", "party": party, "seats": int(n),
                     "method": "counted from winners", "source_id": src, "source_page": ""})
    df = pd.DataFrame(rows)
    return df.groupby(["election_id", "office", "scope", "party", "method"], as_index=False).agg(
        seats=("seats", "sum"), source_id=("source_id", lambda s: ";".join(sorted(set(s)))), source_page=("source_page", "first"))


# ------------------------------------------------------------------------------------------------
# Write
# ------------------------------------------------------------------------------------------------

def write(tables: dict[str, pd.DataFrame]) -> dict:
    GOLD.mkdir(parents=True, exist_ok=True)
    manifest = {"tables": {}}
    for name, df in tables.items():
        df = df.copy()
        for col in df.columns:
            if df[col].dtype == float and df[col].dropna().map(float.is_integer).all() and col != "share_pct":
                df[col] = df[col].astype("Int64")
            elif df[col].dtype == object:
                vals = df[col].dropna()
                if len(vals) and all(isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer() for v in vals):
                    df[col] = df[col].astype("Int64")
                elif len({type(v) for v in vals}) > 1:
                    df[col] = df[col].map(lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))
        csv_path, pq_path = GOLD / f"{name}.csv", GOLD / f"{name}.parquet"
        df.to_csv(csv_path, index=False, lineterminator="\n")
        df.to_parquet(pq_path, index=False)
        manifest["tables"][name] = {"description": dictionary.TABLES[name][0], "rows": len(df), "columns": list(df.columns),
                                    "csv_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest()}
    (GOLD / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "DATA_DICTIONARY.md").write_text(dictionary.markdown(manifest), encoding="utf-8")
    return manifest


def build() -> dict:
    F = Flags()
    counties, constituencies, wards, register = build_units()
    pc = presidential_candidates()
    cands, units, winners = [], [], []
    results_2022(cands, units, pc, counties, F)
    winners_2022(winners, counties, constituencies, F)
    results_2017_aug(cands, units, pc, constituencies, F)
    results_feed(cands, units, winners, "feed-2017-r2-president.json", "2017-10-26-fresh-presidential", "president", "county",
                 counties, constituencies, pc, F, 2017)
    for office, slug in OFFICE_FEED.items():
        level = "constituency" if office == "mp" else "county"
        results_feed(cands, units, winners, f"feed-2017-{slug}.json", "2017-08-08-general", office, level, counties, constituencies, pc, F, 2017)
        results_feed(cands, units, winners, f"feed-2013-{slug}.json", "2013-03-04-general", office, level, counties, constituencies, pc, F, 2013)
    results_feed(cands, units, winners, "feed-2013-president.json", "2013-03-04-general", "president", "constituency",
                 counties, constituencies, pc, F, 2013)
    mp_names_2013(winners, F)
    derived = results_mca_2017(cands, units, wards, F)
    winners_mca_2017(winners, derived, wards, F)
    top13 = results_mca_2013(cands, units, wards, F)
    winners_mca_2013(winners, wards, F, top13)
    winners_mca_2022(winners, wards, F)
    results_2007(cands, units, pc, F)
    results_2002(cands, units, pc)
    results_1997(cands, units, pc, F)

    F.add("results", "2013-03-04-general", "mp, all constituencies",
          "The results table prints long names over two lines; the extraction keeps the line next to the vote figure, so part of a "
          "candidate's name can be missing (for example 'KIBE MUIGUA' for Amos Kibe Muigua).",
          "Votes and parties are unaffected and reconcile with the printed seat totals. Winners' full names are taken from Gazette "
          "Notice 3159 in the winners table.", "iebc-2013-election-data")
    results = pd.DataFrame(cands)
    for r in results[results.quality_flags != ""].itertuples():
        F.add("results", r.election_id, f"{r.office}, {r.unit_name}, {r.candidate_as_printed or r.candidate}", r.quality_flags,
              "Cleaned value in candidate and party; the printed value kept beside it.", r.source_id)
    c97 = pd.DataFrame([{"constituency_code": u["unit_code"], "name_1997": u["unit_name"], "province": province_of(u["unit_code"])}
                        for u in units if u["election_id"] == "1997-12-29-general"])
    n07 = {u["unit_code"]: u["unit_name"] for u in units if u["election_id"] == "2007-12-27-general"}
    c97["name_2007"] = c97.constituency_code.map(n07)
    c97 = place_in_counties(c97, constituencies)
    aliases = pd.DataFrame([{"party_as_printed": k, "party": v[0], "rule": v[1]} for k, v in clean.PARTY_ALIASES.items()] +
                           [{"party_as_printed": k, "party": None, "rule": "unresolved (2013)"} for k in sorted(clean.PARTY_UNRESOLVED_2013)])
    sort = lambda df, cols: df.sort_values(cols, kind="stable").reset_index(drop=True)
    tables = {
        "elections": pd.DataFrame(rcsv(REF / "elections.csv")),
        "counties": counties,
        "constituencies": constituencies,
        "wards": wards,
        "constituencies_1997_2007": c97,
        "register_2022": register,
        "register_2026": register_2026(counties, constituencies),
        "registration_drive_2026": registration_drive_2026(counties),
        "nominated_members": nominated_members(),
        "results": sort(results, ["election_id", "office", "unit_level", "unit_code"]),
        "result_units": sort(pd.DataFrame(units), ["election_id", "office", "unit_level", "unit_code"]),
        "winners": sort(pd.DataFrame(winners), ["election_id", "office", "unit_code"]),
        "national_president": national_president(cands, units, pc),
        "seats_by_party": sort(seats_by_party(winners), ["election_id", "office", "scope", "seats"]),
        "party_aliases": aliases,
        "quality_flags": pd.DataFrame(F.rows),
    }
    return write(tables)


if __name__ == "__main__":
    m = build()
    for k, v in m["tables"].items():
        print(f"{k:28s} {v['rows']:>7,} rows")
