"""Validate the bronze and gold layers against each other and against the totals printed in the sources.

    python pipeline/validate.py          # writes data/CHECKS.md, exits 1 if any check fails

Every check compares figures to something the source itself prints (a total line, a summary table, a
percentage) or to an arithmetic identity that must hold (wards add up to constituencies). Known defects
in the sources are asserted exactly, so a change in them is caught as well.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BRONZE = ROOT / "data" / "bronze"
GOLD = ROOT / "data" / "gold"
REF = ROOT / "reference"
TRANSCRIBED = ROOT / "transcribed"


def g(name: str) -> pd.DataFrame:
    return pd.read_csv(GOLD / f"{name}.csv", dtype={"unit_code": str, "county_code": "Int64"}, keep_default_na=True)


def b(name: str) -> pd.DataFrame:
    return pd.read_csv(BRONZE / name)


def printed(eid: str, scope: str = "national") -> dict:
    out = {}
    with open(REF / "printed_totals.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["election_id"] == eid and r["scope"] == scope:
                out[r["field"]] = float(r["value"]) if "." in r["value"] else int(r["value"])
    return out


CHECKS: list[tuple[str, str, bool, str]] = []


def check(area: str, name: str):
    def deco(fn):
        def run():
            try:
                ok, detail = fn()
            except Exception as e:  # a crash is a failure, with the reason
                ok, detail = False, f"{type(e).__name__}: {e}"
            detail = re.sub(r"np\.\w+\(([^)]*)\)", r"\1", str(detail))   # same text whatever the numpy version
            CHECKS.append((area, name, bool(ok), detail))
        run.__name__ = fn.__name__
        REGISTRY.append(run)
        return run
    return deco


REGISTRY: list = []

# ----------------------------------------------------------------------------- 2022 register


@check("Register 2022", "1,450 wards, 290 constituencies and 47 counties, each code once")
def _():
    w, c, k = b("iebc_2022_register_ward.csv"), b("iebc_2022_register_constituency.csv"), b("iebc_2022_register_county.csv")
    ok = (len(w), w.ward_code.nunique(), len(c), c.constituency_code.nunique(), len(k), k.county_code.nunique()) == (1450, 1450, 290, 290, 47, 47)
    return ok, f"{len(w)} wards, {len(c)} constituencies, {len(k)} counties"


@check("Register 2022", "Wards add up to every constituency, and constituencies to every county")
def _():
    w, c, k = b("iebc_2022_register_ward.csv"), b("iebc_2022_register_constituency.csv"), b("iebc_2022_register_county.csv")
    wc = w.groupby("constituency_code").registered.sum()
    cc = c.groupby("county_code").registered.sum()
    bad_c = (c.set_index("constituency_code").registered - wc).abs().gt(0).sum()
    bad_k = (k.set_index("county_code").registered - cc).abs().gt(0).sum()
    return bad_c == 0 and bad_k == 0, f"{bad_c} constituencies and {bad_k} counties differ"


@check("Register 2022", "Each schedule adds up to the total printed under it")
def _():
    t = b("iebc_2022_register_printed_totals.csv").set_index("schedule").total
    sums = {1: b("iebc_2022_register_ward.csv").registered.sum(), 2: b("iebc_2022_register_constituency.csv").registered.sum(),
            3: b("iebc_2022_register_county.csv").registered.sum(), 4: b("iebc_2022_register_prison.csv").registered.sum(),
            5: b("iebc_2022_register_diaspora.csv").registered.sum()}
    diffs = {s: int(sums[s] - t[s]) for s in sums}
    return all(v == 0 for v in diffs.values()), f"printed totals {dict(t)}; differences {diffs}"


@check("Register 2022", "Register (in Kenya) plus prisons plus diaspora equals the registered voters on Form 34C")
def _():
    t = b("iebc_2022_register_printed_totals.csv").set_index("schedule").total
    f = b("iebc_2022_form34c_president_county.csv")
    nat = int(f[f.line == "national"].registered.iloc[0])
    s = int(t[3] + t[4] + t[5])
    return s == nat, f"{t[3]:,} + {t[4]:,} + {t[5]:,} = {s:,}; Form 34C {nat:,}"


# ----------------------------------------------------------------------------- 2022 president


@check("President 2022", "Counties and diaspora add up to the national total line of Form 34C in every column")
def _():
    f = b("iebc_2022_form34c_president_county.csv")
    cols = ["registered", "odinga_raila", "ruto_william_samoei", "waihiga_david_mwaure", "wajackoyah_george_luchiri", "valid", "rejected"]
    nat = f[f.line == "national"][cols].iloc[0]
    diff = (f[f.line != "national"][cols].sum() - nat)
    return bool((diff == 0).all()) and len(f[f.line == "county"]) == 47, f"differences: {diff.to_dict()}"


@check("President 2022", "Candidates add up to valid votes except Kilifi (10) and West Pokot (100), as printed")
def _():
    u = g("result_units")
    u = u[(u.election_id == "2022-08-09-general") & (u.office == "president")]
    bad = u[u.valid_printed != u.valid_sum_of_candidates]
    got = dict(zip(bad.unit_name, (bad.valid_printed - bad.valid_sum_of_candidates).astype(int)))
    return got == {"Kilifi": 10, "West Pokot": 100}, f"{got}"


@check("President 2022", "Gold national figures equal Form 34C (Ruto 7,176,141; Odinga 6,942,930)")
def _():
    n = g("national_president")
    n = n[n.election_id == "2022-08-09-general"].set_index("candidate").votes
    return (n["William Samoei Ruto"], n["Raila Odinga"]) == (7176141, 6942930), n.to_dict()


@check("President 2022", "Gazette Notice 7995 lists the four candidates with the parties used in the tables")
def _():
    c = b("iebc_2022_presidential_candidates.csv")
    ref = pd.read_csv(REF / "presidential_candidates.csv")
    ref = ref[ref.election_id == "2022-08-09-general"]
    got = {f"{r.other_names} {r.surname}".split()[-1]: r.abbreviation for r in c.itertuples()}
    want = {r.column_key.split("_")[0].capitalize(): r.party for r in ref.itertuples()}
    return len(c) == 4 and got == want, f"gazette {got}; tables {want}"


@check("Winners 2022", "Gazette notices give one winner for each of 47 governors, 47 senators, 47 woman reps, 290 MPs and 1,450 MCAs, all named")
def _():
    w = g("winners")
    w = w[w.election_id == "2022-08-09-general"]
    counts = w.groupby("office").size().to_dict()
    unnamed = int(w.winner.isna().sum()) + int(w.party.isna().sum())
    return counts == {"governor": 47, "mca": 1450, "mp": 290, "senator": 47, "woman_rep": 47} and unnamed == 0, f"{counts}; {unnamed} missing names or parties"


# ----------------------------------------------------------------------------- 2017


@check("President 2017 (8 Aug)", "Constituency rows against the national line: only Nyando's blank row and the form's own 1-vote slip differ")
def _():
    f = b("iebc_2017_form34c_president_constituency.csv")
    p = printed("2017-08-08-general")
    m = {"reg": "registered", "valid": "valid", "rejected": "rejected"}
    diff = {k: int(p[m.get(k, k)] - f[k].fillna(0).sum()) for k in ["reg", "aukot", "dida", "jirongo", "kaluyu", "kenyatta", "mwaura",
                                                                      "nyagah", "odinga", "valid", "rejected"]}
    expect = {"reg": -34, "aukot": 0, "dida": 0, "jirongo": 0, "kaluyu": 0, "kenyatta": 26, "mwaura": 0, "nyagah": 0, "odinga": 21,
              "valid": 48, "rejected": 0}
    return diff == expect, f"national minus rows: {diff}"


@check("President 2017 (8 Aug)", "Candidates add up to valid votes in every complete row")
def _():
    u = g("result_units")
    u = u[(u.election_id == "2017-08-08-general") & (u.office == "president") & u.valid_printed.notna()]
    bad = int((u.valid_printed != u.valid_sum_of_candidates).sum())
    return bad == 0, f"{len(u)} rows, {bad} differ"


@check("President 2017 (26 Oct)", "County figures add up to IEBC Table 3 for every candidate")
def _():
    r = g("results")
    s = r[r.election_id == "2017-10-26-fresh-presidential"].groupby("candidate").votes.sum()
    p = printed("2017-10-26-fresh-presidential")
    diff = {k: int(s[k] - v) for k, v in p.items()}
    return all(v == 0 for v in diff.values()), f"differences {diff}"


@check("Other offices 2013 and 2017", "One winner per unit: 47 counties; 290 MPs in 2013, 289 in 2017; MCAs 1,435 wards in 2013, 1,449 in 2017")
def _():
    w = g("winners")
    w = w[w.election_id.isin(["2013-03-04-general", "2017-08-08-general"])]
    counts = w.groupby(["election_id", "office"]).size().to_dict()
    expect = {(e, o): 47 for e in ("2013-03-04-general", "2017-08-08-general") for o in ("governor", "senator", "woman_rep")}
    expect |= {("2013-03-04-general", "mp"): 290, ("2017-08-08-general", "mp"): 289,
               ("2013-03-04-general", "mca"): 1435, ("2017-08-08-general", "mca"): 1449}
    dup = int(w.duplicated(["election_id", "office", "unit_code"]).sum())
    return counts == expect and dup == 0, f"{counts}; {dup} duplicates"


@check("MPs 2013", "Seats per party from the results table match Gazette Notice 3159 for all 290 seats")
def _():
    q = g("quality_flags")
    mism = q[(q.table == "winners") & (q.election_id == "2013-03-04-general") & q.record.str.startswith("mp,")]
    w = g("winners")
    w = w[(w.election_id == "2013-03-04-general") & (w.office == "mp")]
    return len(mism) == 0 and w.winner.notna().all(), f"{len(mism)} party disagreements; {int(w.winner.isna().sum())} unnamed"


# ----------------------------------------------------------------------------- 2013


@check("President 2013", "290 constituencies plus the printed diaspora total equal the printed grand total for every candidate")
def _():
    r = g("results")
    s = r[(r.election_id == "2013-03-04-general") & (r.office == "president")].groupby("candidate").votes.sum()
    pc = pd.read_csv(REF / "presidential_candidates.csv")
    key = dict(zip(pc[pc.election_id == "2013-03-04-general"].candidate, pc[pc.election_id == "2013-03-04-general"].column_key))
    grand, dias = printed("2013-03-04-general"), printed("2013-03-04-general", "diaspora")
    diff = {c: int(s[c] + dias[key[c]] - grand[key[c]]) for c in s.index}
    n = r[(r.election_id == "2013-03-04-general") & (r.office == "president")].unit_code.nunique()
    return n == 290 and all(v == 0 for v in diff.values()), f"{n} constituencies; differences {diff}"


# ----------------------------------------------------------------------------- 2007


@check("President 2007", "ECK sheets: 165 add up, 40 do not as printed, 1 blank, 4 missing")
def _():
    u = g("result_units")
    u = u[u.election_id == "2007-12-27-general"]
    st = u.status.value_counts().to_dict()
    expect = {"adds up": 165, "sheet does not add up": 40, "blank sheet": 1, "no page in the ECK file": 4}
    return st == expect and len(u) == 210, f"{st}"


@check("President 2007", "Declared national figures equal the IREC report's table (Kibaki 4,584,721; 46.42 / 44.07 / 8.91)")
def _():
    n = g("national_president")
    n = n[(n.election_id == "2007-12-27-general") & (n.basis.str.startswith("declared"))].set_index("candidate")
    return (int(n.loc["Mwai Kibaki"].votes), list(n.share_pct)) == (4584721, [46.42, 44.07, 8.91]), n[["votes", "share_pct"]].to_dict()


# ----------------------------------------------------------------------------- 1997 and 2002


@check("President 1997", "All 210 constituencies: the 15 candidates equal votes cast minus rejected")
def _():
    u = g("result_units")
    u = u[u.election_id == "1997-12-29-general"]
    bad = int((u.valid_sum_of_candidates != u.votes_cast - u.rejected).sum())
    return len(u) == 210 and bad == 0, f"{len(u)} rows, {bad} differ"


@check("President 1997", "Summed rows reproduce the winner's total and both shares quoted by IREC (Moi 2,500,320, 40.45%; Kibaki 30.83%)")
def _():
    n = g("national_president")
    n = n[n.election_id == "1997-12-29-general"].set_index("candidate")
    p = printed("1997-12-29-general")
    got = (int(n.loc["Daniel arap Moi"].votes), float(n.loc["Daniel arap Moi"].share_pct), float(n.loc["Mwai Kibaki"].share_pct))
    return got == (p["winner_votes"], p["winner_share_pct"], p["runner_up_share_pct"]), f"{got}"


@check("President 2002", "Provinces add up to the printed national row of Appendix 5 in every column")
def _():
    t = pd.read_csv(TRANSCRIBED / "eck2002_president_by_province.csv")
    nat = t[t.province.str.upper().str.startswith("NATIONAL")].iloc[0]
    rows = t[~t.province.str.upper().str.startswith("NATIONAL")]
    cols = [c for c in t.columns if c not in ("province", "turnout_pct")]
    diff = {c: int(rows[c].sum() - nat[c]) for c in cols}
    return all(v == 0 for v in diff.values()), f"differences {diff}"


@check("Seats", "1997 MPs by province add up to 210; 2002 elected MPs add up to 210")
def _():
    s = g("seats_by_party")
    a = int(s[(s.election_id == "1997-12-29-general")].seats.sum())
    c = int(s[(s.election_id == "2002-12-27-general")].seats.sum())
    return (a, c) == (210, 210), f"1997 {a}, 2002 {c}"



# ----------------------------------------------------------------------------- County assemblies (MCAs)

PARTY_KEY = lambda n: re.sub(r"[^A-Z]", "", str(n).upper())[:18]


@check("MCAs 2017", "11,846 candidates in 1,447 wards; running numbers 1 to 11,848 with none repeated")
def _():
    m = b("iebc_2017_mca_results.csv")
    ok = (len(m), m.ward_code.nunique(), m.no.is_unique, int(m.no.max())) == (11846, 1447, True, 11848)
    return ok, f"{len(m)} candidates, {m.ward_code.nunique()} wards, max number {m.no.max()}"


@check("MCAs 2017", "Gazetted winners per party against the report's Table 8 (1,448 seats): 8 parties differ by 1 to 3, as listed")
def _():
    t8 = b("iebc_2017_mca_seats_table8.csv")
    want = {}
    for r in t8.itertuples():
        k = PARTY_KEY("INDEPENDENT" if r.party_as_printed.strip().upper().startswith("INDEPENDENT") else r.party_as_printed)
        want[k] = want.get(k, 0) + r.seats
    res = g("results")
    res = res[(res.office == "mca") & (res.election_id == "2017-08-08-general")]
    full = res.groupby("party").party_as_printed.agg(lambda x: x.mode()[0]).to_dict()
    w = g("winners")
    w = w[(w.election_id == "2017-08-08-general") & (w.office == "mca")]
    got = w.party.map(lambda p: PARTY_KEY(full.get(p, p))).value_counts().to_dict()
    diff = {k: (want.get(k, 0), got.get(k, 0)) for k in sorted(set(want) | set(got)) if want.get(k, 0) != got.get(k, 0)}
    expect = {"CHAMACHAMASHINANI": (11, 12), "FEDERALPARTYOFKENY": (3, 2), "FORUMFORRESTORATIO": (46, 49), "KENYAAFRICANNATION": (37, 35),
              "KENYAPATRIOTSPARTY": (8, 9), "MAENDELEOCHAPCHAPP": (22, 21), "ORANGEDEMOCRATICMO": (339, 340), "THENATIONALVISIONP": (3, 2)}
    return sum(want.values()) == 1448 and diff == expect, f"Table 8 {sum(want.values())} seats, winners {len(w)}; (table, winners): {diff}"


@check("MCAs 2017", "Gazette Notice 8240 against the report's results: the same winner's votes in 1,427 wards; 9 differ in the figure, 2 name another winner")
def _():
    w = g("winners")
    w = w[(w.election_id == "2017-08-08-general") & (w.office == "mca")]
    f = w.quality_flags.fillna("")
    gz = w[w.method.str.startswith("Gazette")]
    same = int((~gz.quality_flags.fillna("").str.contains("results table gives|no winner in the results")).sum())
    figure, other = int(f.str.contains("different figure").sum()), int(f.str.contains("different winner").sum())
    filled = int(f.str.contains("no winner in the results").sum())
    not_gz = int(w.method.str.contains("not in the gazette").sum())
    ok = (len(gz), same, figure, other, filled, not_gz) == (1448, 1427, 9, 2, 10, 1)
    return ok, (f"{len(gz)} gazetted; {same} agree exactly; {figure} same party, different figure; {other} another winner; "
                f"{filled} with no winner in the results; {not_gz} not in the gazette (Bahari)")


@check("MCAs 2013", "Gazette schedule: 1,435 winners (12 wards missing, 3 postponed); per party against section 12.6, differences as listed")
def _():
    s126 = b("iebc_2013_mca_seats_section126.csv")
    want = dict(zip(s126.party_as_printed, s126.seats))
    w = g("winners")
    w = w[(w.election_id == "2013-03-04-general") & (w.office == "mca")]
    got = w.party_as_printed.fillna("(not read)").value_counts().to_dict()
    diff = {k: (want.get(k, 0), got.get(k, 0)) for k in sorted(set(want) | set(got)) if want.get(k, 0) != got.get(k, 0)}
    expect = {"(not read)": (0, 2), "Forum For Restoration of Democracy-Kenya": (41, 39), "Orange Democratic Movement": (382, 377),
              "The National Alliance": (353, 351), "United Republican Party": (248, 243)}
    return len(w) == 1435 and sum(want.values()) == 1447 and diff == expect, f"{len(w)} winners; section 12.6 {sum(want.values())}; {diff}"


@check("MCAs 2022", "A gazetted winner in all 1,450 wards: 1,441 elected and 2 unopposed (Notice 9956), 2 on 29 August (10535), 5 on 8 December (15569)")
def _():
    w = g("winners")
    w = w[(w.election_id == "2022-08-09-general") & (w.office == "mca")]
    by = w.method.value_counts().to_dict()
    unopposed = int(w.elected_unopposed.astype(str).eq("True").sum())
    named = int(w.winner.notna().sum())
    ok = (len(w), w.unit_code.nunique(), by.get("Gazette Notice 9956"), by.get("Gazette Notice 10535"), by.get("Gazette Notice 15569"),
          unopposed, named) == (1450, 1450, 1443, 2, 5, 2, 1450)
    return ok, f"{len(w)} winners in {w.unit_code.nunique()} wards; {by}; {unopposed} unopposed (the 2022 post-election report states 2)"


@check("MCAs 2022", "Notice 9956 prints 7 ward codes that belong to another ward; each is matched to its ward by name, and no ward is left twice")
def _():
    gz = b("gazette_2022_mca.csv")
    moved = gz[gz.flag.fillna("").str.contains("another ward")]
    got = sorted(zip(moved.ward_code_printed.astype(int), moved.ward_code.astype(int)))
    expect = [(603, 604), (604, 605), (605, 603), (789, 879), (1118, 1119), (1119, 1120), (1220, 1118)]
    return got == expect, f"(printed, ward): {got}"



@check("MCAs 2013", "Section 11 results: 9,793 candidates in 1,441 wards; candidates add up to the printed ward total in 1,364 of 1,419 wards")
def _():
    r = b("iebc_2013_mca_results.csv")
    u = g("result_units")
    u = u[(u.election_id == "2013-03-04-general") & (u.office == "mca")]
    st = u.status.value_counts().to_dict()
    ok = (len(r), r.ward_code.nunique(), st.get("adds up"), st.get("does not add up as read")) == (9793, 1441, 1364, 55)
    return ok, f"{len(r)} candidates, {r.ward_code.nunique()} wards; {st}"


@check("MCAs 2013", "The gazetted winner is the results table's leader in 1,386 of 1,422 wards; the other 36 are listed in quality flags")
def _():
    w = g("winners")
    w = w[(w.election_id == "2013-03-04-general") & (w.office == "mca")]
    both = int(w.winner_in_results_table.notna().sum())
    differ = int(w.quality_flags.fillna("").str.contains("most votes went to").sum())
    return (both, differ) == (1422, 36), f"{both} wards with a leader in the results table; {differ} name someone else"


@check("Nominated 2022", "Party lists: 12 National Assembly, 20 Senate (16 women, 2 youth, 2 disability), 726 county assembly "
                         "members, and 3 county seats left unfilled (Lamu marginalised no. 4, Kitui marginalised nos. 1 and 2)")
def _():
    n = g("nominated_members")
    n = n[n.election_id == "2022-08-09-general"]
    m = n[n.status == "nominated"]
    by = m.groupby("house").size().to_dict()
    sen = m[m.house == "senate"].groupby("list").size().to_dict()
    gap = sorted((int(r.county_code), int(r.position)) for r in n[n.status != "nominated"].itertuples())
    return (by == {"county_assembly": 726, "national_assembly": 12, "senate": 20} and int(m.name.notna().sum()) == 758
            and gap == [(5, 4), (15, 1), (15, 2)]
            and sen == {"Senate: persons with disabilities": 2, "Senate: women": 16, "Senate: youth": 2}), f"{by}; {sen}; unfilled {gap}"


@check("Nominated 2017", "Notice 8379: 12 National Assembly and 20 Senate members; each party's members equal the seats it was allocated")
def _():
    n = g("nominated_members")
    n = n[n.election_id == "2017-08-08-general"]
    by = n.groupby("house").size().to_dict()
    off = [(l, p, len(grp), int(grp.seats_allocated_to_party.iloc[0])) for (l, p), grp in n.groupby(["list", "party_as_printed"])
           if len(grp) != grp.seats_allocated_to_party.iloc[0]]
    return by == {"national_assembly": 12, "senate": 20} and not off, f"{by}; lists that differ: {off}"


@check("Nominated", "No ID number or other digit in any name (2017 and 2022); every member has a sex, a party and a unique number on their list")
def _():
    n = g("nominated_members")
    m = n[n.status == "nominated"]
    digits = int(n.name.fillna("").str.contains(r"\d").sum() + n.party_as_printed.fillna("").str.contains(r"\d|\*").sum())
    no_sex, no_party = int(m.sex.isna().sum()), int(n.party.isna().sum())
    dup = int(n.duplicated(["election_id", "house", "list", "county_code", "position"]).sum())
    printed_twice = int(n.note.fillna("").str.contains("prints no.").sum())
    return (digits, no_sex, no_party, dup - printed_twice) == (0, 0, 0, 0), \
        f"{digits} digits; {no_sex} without sex; {no_party} without party; {dup} repeated numbers, {printed_twice} of them printed twice"


@check("Nominated 2022", "Every party's members on each county list equal the seats the notice allocates to it, in all 47 counties")
def _():
    n = g("nominated_members")
    c = n[(n.house == "county_assembly") & (n.election_id == "2022-08-09-general")]
    off = []
    for (cc, l), grp in c.groupby(["county_code", "list"]):
        seats = grp.drop_duplicates(["party_as_printed", "seats_allocated_to_party"]).seats_allocated_to_party.sum()
        if len(grp) != seats:
            off.append((int(cc), l, len(grp), int(seats)))
    return c.county_code.nunique() == 47 and not off, f"{c.county_code.nunique()} counties; lists that differ: {off}"

# ----------------------------------------------------------------------------- 2026 registration


REG26 = ["age18_35_male", "age18_35_female", "age18_35_others", "age18_35_total",
         "age36plus_male", "age36plus_female", "age36plus_others", "age36plus_total", "total"]


@check("Register 2026", "47 counties and 290 constituencies; every row adds up across sex and age")
def _():
    bad, n = 0, {}
    for lvl in ("county", "constituency"):
        t = b(f"iebc_2026_register_{lvl}.csv")
        n[lvl] = len(t)
        bad += int(((t.age18_35_male + t.age18_35_female + t.age18_35_others != t.age18_35_total)
                    | (t.age36plus_male + t.age36plus_female + t.age36plus_others != t.age36plus_total)
                    | (t.age18_35_total + t.age36plus_total != t.total)).sum())
    return n == {"county": 47, "constituency": 290} and bad == 0, f"{n}; {bad} rows do not add up"


@check("Register 2026", "Constituencies add up to every county in every column; names match the 2022 register")
def _():
    c, k = b("iebc_2026_register_constituency.csv"), b("iebc_2026_register_county.csv")
    diff = (c.groupby("county_code")[REG26].sum() - k.set_index("county_code")[REG26]).abs().sum().sum()
    key = lambda x: re.sub(r"[^A-Z]", "", str(x).upper())
    names = c.merge(g("constituencies"), on="constituency_code")
    off = int((names.constituency_name_as_printed.map(key) != names.constituency_name.map(key)).sum())
    off += int((names.county_code_x != names.county_code_y).sum())
    return diff == 0 and off == 0, f"total difference {diff}; {off} names or counties differ"


@check("Register 2026", "Counties are 16,774 short of the printed GRAND TOTAL (25,442,749), the same gap under both annexes")
def _():
    k, t = b("iebc_2026_register_county.csv"), b("iebc_2026_register_printed_totals.csv")
    same = (t[REG26].nunique() == 1).all()
    gap = {c: int(t[c].iloc[0] - k[c].sum()) for c in REG26}
    expect = {"age18_35_male": 2257, "age18_35_female": 786, "age18_35_others": 0, "age18_35_total": 3043,
              "age36plus_male": 10490, "age36plus_female": 3241, "age36plus_others": 0, "age36plus_total": 13731, "total": 16774}
    return same and gap == expect, f"printed minus counties: {gap}"


@check("Register 2026", "The release's own arithmetic: 2022 register plus new voters equals the total; the new voters add up by period")
def _():
    p = printed("register-2026-12-08")
    reg22 = b("iebc_2022_register_printed_totals.csv").set_index("schedule").total
    ok = (p["registered_2022"] + p["new_since_2025_09_29"] == p["registered"]
          and p["cvr_2025_09_29_to_2026_03_30"] + p["ecvr_phase1"] + p["cvr_2026_05_to_12_08"] == p["new_since_2025_09_29"]
          and int(reg22[3] + reg22[4] + reg22[5]) == p["registered_2022"]
          and int(b("iebc_2026_register_printed_totals.csv").total.iloc[0]) == p["registered"])
    return ok, f"{p['registered_2022']:,} + {p['new_since_2025_09_29']:,} = {p['registered']:,}"


@check("Registration drive 2026", "47 county rows add up to the printed Total; enrolments equal the release's own figure")
def _():
    c, t = b("iebc_2026_ecvr_phase1_county.csv"), b("iebc_2026_ecvr_phase1_printed_totals.csv").iloc[0]
    cols = ["enrolments", "transfers", "changes_of_particulars"]
    diff = {x: int(c[x].sum() - t[x]) for x in cols}
    p, q = printed("ecvr-2026-phase1"), printed("register-2026-12-08")
    ok = (len(c) == 47 and all(v == 0 for v in diff.values()) and int(t.enrolments) == p["ecvr_phase1"] == q["ecvr_phase1"]
          and p["cvr_at_iebc_offices"] + p["ecvr_phase1"] == p["new_voters_2025_09_29_to_2026_04_28"])
    return ok, f"{len(c)} counties; differences {diff}; enrolments {int(t.enrolments):,}"


# ----------------------------------------------------------------------------- 1997 to 2007 constituencies in today's counties


@check("Counties for 1997 to 2007", "All 210 old constituencies placed in a county of the same former province; every county gets one")
def _():
    c = g("constituencies_1997_2007")
    sys.path.insert(0, str(ROOT / "pipeline"))
    from build import county_province
    wrong = int((c.county_code.map(county_province) != c.province).sum())
    how = c.county_match.value_counts().to_dict()
    return len(c) == 210 and wrong == 0 and c.county_code.nunique() == 47, f"{how}; {wrong} in the wrong province"


# ----------------------------------------------------------------------------- gold integrity


@check("Gold tables", "No duplicate candidate rows; votes are whole and not negative; empty only for unread MCA figures (19 in 2017, 16 in 2013)")
def _():
    r = g("results")
    named = r[r.candidate.notna()]
    dup = int(named.duplicated(["election_id", "office", "unit_level", "unit_code", "candidate", "party_as_printed"]).sum())
    neg = int((r.votes < 0).sum())
    empty = r[r.votes.isna()]
    by_year = empty.groupby("election_id").size().to_dict()
    ok_empty = by_year == {"2013-03-04-general": 16, "2017-08-08-general": 19} and set(empty.office) == {"mca"}
    return dup == 0 and neg == 0 and ok_empty, f"{dup} duplicates, {neg} negative, empty by election {by_year}"


@check("Gold tables", "Every county, constituency and ward code in the results exists in the unit tables")
def _():
    r = g("results")
    counties = set(g("counties").county_code)
    cons = set(g("constituencies").constituency_code)
    bad_c = set(r.county_code.dropna()) - counties
    k = r[r.unit_level == "constituency"].unit_code.astype(int)
    bad_k = set(k) - cons
    bad_w = set(r[r.unit_level == "ward"].unit_code.astype(int)) - set(g("wards").ward_code)
    return not bad_c and not bad_k and not bad_w, f"unknown counties {sorted(bad_c)}; constituencies {sorted(bad_k)}; wards {sorted(bad_w)}"


@check("Gold tables", "Each unit's candidate rows add up to its valid_sum_of_candidates")
def _():
    r, u = g("results"), g("result_units")
    s = r.groupby(["election_id", "office", "unit_level", "unit_code"]).votes.sum().rename("s")
    m = u.merge(s, on=["election_id", "office", "unit_level", "unit_code"], how="left")
    m = m[m.valid_sum_of_candidates.notna()]
    bad = int((m.s != m.valid_sum_of_candidates).sum())
    return bad == 0, f"{len(m)} units, {bad} differ"


@check("Gold tables", "Manifest checksums match the files")
def _():
    m = json.loads((GOLD / "manifest.json").read_text())
    bad = [t for t, v in m["tables"].items() if hashlib.sha256((GOLD / f"{t}.csv").read_bytes()).hexdigest() != v["csv_sha256"]]
    return not bad, f"{len(m['tables'])} tables; mismatched {bad}"


def run() -> list[tuple[str, str, bool, str]]:
    CHECKS.clear()
    for fn in REGISTRY:
        fn()
    return list(CHECKS)


def report(results) -> str:
    lines = ["# Checks", "", "Generated by `python pipeline/validate.py`. Each check compares the data to a figure the source itself prints, or to",
             "an identity that must hold. Known defects in the sources are asserted exactly.", "",
             f"**{sum(r[2] for r in results)} of {len(results)} checks pass.**", "", "| Area | Check | Result | Detail |", "|---|---|---|---|"]
    for area, name, ok, detail in results:
        d = str(detail).replace("|", "/").replace("\n", " ")
        lines.append(f"| {area} | {name} | {'pass' if ok else 'FAIL'} | {d[:400]} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    res = run()
    (ROOT / "data" / "CHECKS.md").write_text(report(res), encoding="utf-8")
    for area, name, ok, detail in res:
        print(("ok   " if ok else "FAIL ") + f"{area}: {name}" + ("" if ok else f"\n     {detail}"))
    sys.exit(0 if all(r[2] for r in res) else 1)
