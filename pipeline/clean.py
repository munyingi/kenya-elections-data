"""Cleaning rules: candidate names, party labels and 2022 gazette lines.

Every rule here is small, named and reported. A cleaned value always travels with the
value as printed, and every row a rule touched gets a flag saying which rule.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------------------------------
# Candidate names
# --------------------------------------------------------------------------------------

# Table headers that the 2013 extraction glued onto the first candidate of a page
HEADER_IN_NAME = [
    re.compile(r"^.*\bCANDIDATES NAMES\s+"),             # "... FOR GOVERNOR. MARCH 4TH CANDIDATES NAMES ABDALLA ..."
    re.compile(r"^MARCH NATIONAL\s*-\s*[\d,]+\s+"),      # "MARCH NATIONAL - 12,194,562 KYALO KIMANTHI"
]
# Letters printed as digits inside a word: MUHS1N, MON1CAH, K1TSAO
DIGIT_FOR_LETTER = {"1": "I", "0": "O"}


def _fix_digits(word: str) -> str:
    if re.search(r"[A-Za-z]", word) and re.search(r"[01]", word):
        return "".join(DIGIT_FOR_LETTER.get(ch, ch) for ch in word)
    return word


def _title(word: str) -> str:
    """KENYATTA -> Kenyatta, NG'ETHE -> Ng'ethe, OLE -> ole is not attempted (names are kept as given)."""
    parts = re.split(r"(-)", word)
    out = []
    for p in parts:
        if p == "-" or not p:
            out.append(p)
        elif re.fullmatch(r"[A-Z]\.?", p):
            out.append(p)
        else:
            out.append(p[0].upper() + p[1:].lower())
    return "".join(out)


def clean_person(raw: str | None) -> tuple[str | None, list[str]]:
    """Return (cleaned name, flags)."""
    flags: list[str] = []
    t = (raw or "").strip()
    for rx in HEADER_IN_NAME:
        if rx.search(t):
            t = rx.sub("", t)
            flags.append("name: table header text removed")
    words = t.replace(",", " ").split()
    fixed = [_fix_digits(w) for w in words]
    if fixed != words:
        flags.append("name: digit read as letter (1 to I, 0 to O)")
    t = " ".join(fixed).strip(" .")
    if not t:
        return None, flags + ["name: not captured by the extraction"]
    return " ".join(_title(w) for w in t.split()), flags


# --------------------------------------------------------------------------------------
# Party labels
# --------------------------------------------------------------------------------------

UNRESOLVED = "unresolved"

# Usual spelling of four county names the 2022 register prints differently
SHORT_COUNTY = {"Nairobi City": "Nairobi", "Tharaka - Nithi": "Tharaka-Nithi", "Elgeyo/Marakwet": "Elgeyo-Marakwet",
                "Taita Taveta": "Taita-Taveta"}

# raw label as printed (after whitespace collapse, upper case) -> (clean label, rule)
PARTY_ALIASES: dict[str, tuple[str | None, str]] = {
    # header text glued onto the label (2013 compendium)
    "2013 GENERAL ELECTION POLITICAL PARTY THE NATIONAL ALLIANCE": ("TNA", "table header text removed"),
    "2013 GENERAL ELECTION ELECTION POLITICAL PARTY VALID THE NATIONAL ALLIANCE": ("TNA", "table header text removed"),
    "4TH 2013 GENERAL ELECTION UNITED REPUBLICAN PARTY": ("URP", "table header text removed"),
    # spelling mistakes in the source
    "ALLIANCE APRTY OF KENYA": ("APK", "spelling corrected"),
    "ORANGE DEMOCTRATIC MOVEMENT": ("ODM", "spelling corrected"),
    "NATIONA VISION PARTY": ("NATIONAL VISION PARTY", "spelling corrected"),
    "NATIONAL AGENDA PARTYOF KENYA": ("NATIONAL AGENDA PARTY OF KENYA", "spelling corrected"),
    "PARTY OF INDEPENNDENT CANDIDATES OF KENYA": ("PARTY OF INDEPENDENT CANDIDATES OF KENYA", "spelling corrected"),
    "PPEOPLES PARTY OF KENYA": ("PEOPLES PARTY OF KENYA", "spelling corrected"),
    "SABASABA ASILI": ("SABA SABA ASILI", "spelling corrected"),
    "INDEPENDEDNT CANDIDATE": ("IND", "spelling corrected"),
    "INDEPENDENY CANDIDATE": ("IND", "spelling corrected"),
    "1ND": ("IND", "digit read as letter"),
    # the same party written another way in the same document
    "INDEPENDENT": ("IND", "variant of the same label"),
    "ALLIANCE FOR REAL CHANGE": ("ARK", "variant of the same label"),
    "FORD P": ("FORD-P", "variant of the same label"),
    "FORD_K": ("FORD-K", "variant of the same label"),
    "KADU A": ("KADU-ASILI", "variant of the same label"),
    "KENYA AFRICAN DEMOCRATIC UNION ASILI": ("KADU-ASILI", "variant of the same label"),
    "NARCK K": ("NARC-K", "variant of the same label"),
    "NARCK K K": ("NARC-K", "variant of the same label"),
    "NARK K": ("NARC-K", "variant of the same label"),
    "NARK KENYA": ("NARC-K", "variant of the same label"),
    "NARC-KENYA": ("NARC-K", "variant of the same label"),
    "SAFINA SAFINA": ("SAFINA", "variant of the same label"),
    "THE NATIONAL VISION PARTY": ("NATIONAL VISION PARTY", "variant of the same label"),
    "NATIONAL VISION PARTY OF KENYA": ("NATIONAL VISION PARTY", "variant of the same label"),
    "THE LABOUR PARTY OF KENYA": ("LABOUR PARTY OF KENYA", "variant of the same label"),
    "NEW DEMOCRATS PARTY OF KENYA": ("NEW DEMOCRATS", "variant of the same label"),
    "SISI KWA SISI PARTY": ("SISI KWA SISI PARTY OF KENYA", "variant of the same label"),
    # a label cut short where the cell wrapped, completed from the only party it can be
    "AGANO": ("AGANO PARTY", "truncated label completed"),
    "AGENDA PARTY": ("NATIONAL AGENDA PARTY OF KENYA", "truncated label completed"),
    "DEMOCRATIC PARTY": ("DEMOCRATIC PARTY OF KENYA", "truncated label completed"),
    "FARMERS P": ("FARMERS PARTY", "truncated label completed"),
    "MAZINGIRA": ("MAZINGIRA GREENS PARTY OF KENYA", "truncated label completed"),
    "MAZINGIRA GREENS": ("MAZINGIRA GREENS PARTY OF KENYA", "truncated label completed"),
    "MWANGAZA": ("MWANGAZA PARTY", "truncated label completed"),
    "MZALENDO": ("MZALENDO SABA SABA PARTY", "truncated label completed"),
    "PEOPLES PARTY": ("PEOPLES PARTY OF KENYA", "truncated label completed"),
    "SHIRIKISHO": ("SHIRIKISHO PARTY OF KENYA", "truncated label completed"),
    # 2022 gazette abbreviations printed inconsistently
    "FORD-": ("FORD-K", "variant of the same label"),
    "D.A.P-K": ("DAP-K", "variant of the same label"),
    "DAPK": ("DAP-K", "variant of the same label"),
}
# Full party names in the 2013 gazette notices, to the abbreviations the 2013 results tables use
GAZETTE_2013_ABBR = {
    "ORANGE DEMOCRATIC MOVEMENT": "ODM", "THE NATIONAL ALLIANCE": "TNA", "UNITED REPUBLICAN PARTY": "URP",
    "WIPER DEMOCRATIC MOVEMENT- KENYA": "WDM", "UNITED DEMOCRATIC FORUM PARTY": "UDF",
    "FORUM FOR RESTORATION OF DEMOCRACY- KENYA": "FORD-K", "KENYA AFRICAN NATIONAL UNION": "KANU",
    "ALLIANCE PARTY OF KENYA": "APK", "INDEPENDENT CANDIDATE": "IND", "NEW FORD KENYA": "NFK", "FEDERAL PARTY OF KENYA": "FPK",
    "NATIONAL RAINBOW COALITION": "NARC", "FORD-PEOPLE": "FORD-P", "KENYA NATIONAL CONGRESS": "KNC", "CHAMA CHA UZALENDO": "CCU",
    "KENYA AFRICAN DEMOCRATIC UNION-ASILI": "KADU-ASILI", "MUUNGANO PARTY": "MUUNGANO", "THE INDEPENDENT PARTY": "TIP",
    "MAENDELEO DEMOCRATIC PARTY": "MDP", "PEOPLES DEMOCRATIC PARTY": "PDP", "NARC-KENYA": "NARC-K",
}

# Only the tail of a wrapped label was captured; several parties end this way, so no guess is made
PARTY_UNRESOLVED_2013 = {"KENYA", "OF KENYA", "N KENYA", "FORD", "FP"}


def clean_party(raw: str | None, year: int) -> tuple[str | None, str]:
    """Return (clean label, rule). Labels are kept as printed unless a rule above applies."""
    t = re.sub(r"\s+", " ", (raw or "").strip()).upper()
    if not t:
        return None, "not printed"
    if year == 2013 and t in PARTY_UNRESOLVED_2013:
        return None, UNRESOLVED
    if t in PARTY_ALIASES:
        return PARTY_ALIASES[t]
    return t, "as printed"


# --------------------------------------------------------------------------------------
# 2022 gazette lines: "001 Mombasa 001 Changamwe Shimbwa Omar Mwinyi Orange Democratic Movement ODM 25,077"
# --------------------------------------------------------------------------------------

# How each party's full name begins in the 2022 gazette notices
PARTY_NAME_2022 = {
    "UDA": "United Democratic Alliance", "ODM": "Orange Democratic Movement", "JP": "Jubilee Party",
    "WDM": "Wiper Democratic Movement", "IND": "Independent", "UDM": "United Democratic Movement",
    "ANC": "Amani National Congress", "FORD-K": "Forum for Restoration", "KANU": "Kenya African National Union",
    "DAP-K": "Democratic Action Party", "PAA": "Pamoja African Alliance", "KUP": "Kenya Union Party",
    "UPA": "United Progressive Alliance", "UPIA": "United Party of Independent", "DP": "Democratic Party",
    "MCCP": "Maendeleo Chap Chap", "TSP": "The Service Party", "NAP-K": "National Agenda Party",
    "NOPEU": "National Ordinary People", "GDDP": "Grand Dream Development", "CCM": "Chama Cha Mashinani",
    "MDG": "Movement for Democracy", "NRA": "National Reconstruction Alliance",
}


def _norm(x: str) -> str:
    return re.sub(r"[^a-z]", "", x.lower())


def _close(a: str, b: str) -> bool:
    """Equal, or one letter added, dropped or changed (the gazette misspells a few unit names)."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1 or min(len(a), len(b)) < 5:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    s, l = sorted((a, b), key=len)
    return any(l[:k] + l[k + 1:] == s for k in range(len(l)))


PARTY_WORDS = {_norm(w) for full in PARTY_NAME_2022.values() for w in full.split()} | {
    "party", "kenya", "of", "the", "democracy", "democracykenya", "movementkenya", "empowerment", "union", "growth"}


def names_from_gazette_line(printed: str, party: str, votes: int, unit_names: list[str]) -> tuple[str | None, str]:
    """Rebuild the elected person's name from a printed gazette line.

    The notices wrap long cells, so a line can read "024 West Pokot 132 Pokot South Pkosing Kenya Union Party
    KUP 28,225 Losiakou": the name is what is left once the codes, the unit names, the party's name and
    abbreviation and the vote figure are taken out, in printed order (surname first)."""
    words = re.sub(r"\s+", " ", printed).strip().split(" ")
    unit_tokens = [_norm(t) for n in unit_names for t in re.split(r"[\s/-]+", n) if _norm(t)] + [_norm(n) for n in unit_names]
    vote_txt = {f"{votes:,}", str(votes), f"{votes:,}".replace(",", ".")}
    abbr = {_norm(party), _norm(party.split("-")[0])} if party else set()
    keep, removed_units = [], 0
    for k, w in enumerate(words):
        n = _norm(w)
        if re.fullmatch(r"\d{3}", w) and k < 4:
            continue
        if w in vote_txt or re.fullmatch(r"[\d,.]+", w):
            continue
        if not n:
            continue
        if any(_close(n, u) for u in unit_tokens) and (k < 8 or not keep or k > len(words) - 4):
            # unit names sit at the start, or wrap to the end of the line
            if not keep or k > len(words) - 4:
                removed_units += 1
                continue
        if n in abbr or n in PARTY_WORDS or (party and w.upper() == w and _norm(party) in n and len(n) <= len(_norm(party)) + 2):
            continue
        keep.append(w.strip(",.()"))
    if len(keep) < 2:
        return None, "name could not be separated from the line"
    return " ".join(keep), "rebuilt from the printed line"
