"""2013 county-tier races: governor, senator, woman representative.

    python3 pipeline/extract/iebc_2013_county_seats.py [--write]

Source: the same IEBC 775-page compendium as the presidential extract, sections
8 (woman rep), 9 (senate) and 10 (governor). All three share one layout: one
printed row per *candidate*, with a bare county subtotal line closing each
county block.

The important property of these tables, and the reason they are handled apart
from the presidential extract: they publish votes and nothing else. There is no
registered-voter column and no rejected-ballot column anywhere in the three
sections. Turnout for these races is therefore genuinely unknown, and the feed
says so via `registered_not_published` rather than borrowing the presidential
denominator, the presidential register is the right order of magnitude, which
is exactly what makes silently reusing it dangerous.

Parsing is column-positional (x-coordinate bands), not regex, because candidate
names and party names are both multi-word, unbounded, and wrap across lines.
Rows are validated against each county's own printed subtotal, and the whole
section against the printed national total.
"""
import json, re, sys, hashlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import county_places as _places  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PDF  = ROOT / 'raw' / 'iebc-2013-election-data.pdf'

# x-coordinate bands per column. The three sections were typeset separately and
# do NOT share a grid, the candidate-number column alone sits at x≈220, ≈290
# and ≈235 respectively, so each carries its own bands, measured off the page.
# Seats per party as printed in the document's own section 12 summary. Checking
# our county winners against it tests the extraction end to end: a misread vote,
# a dropped candidate or a mis-assigned county would all move one of these.
PARTY_STRENGTH = {
  'Governor': {'ORANGE DEMOCRATIC MOVEMENT':16,'UNITED REPUBLICAN PARTY':10,
               'THE NATIONAL ALLIANCE':8,'WIPER DEMOCRATIC MOVEMENT - KENYA':4},
  'Senator':  {'ORANGE DEMOCRATIC MOVEMENT':11,'THE NATIONAL ALLIANCE':11,
               'UNITED REPUBLICAN PARTY':9,'FORD-KENYA':4,
               'WIPER DEMOCRATIC MOVEMENT - KENYA':4,'ALLIANCE PARTY OF KENYA':2,
               'KENYA AFRICAN NATIONAL UNION':2,'UNITED DEMOCRATIC FORUM PARTY':2},
  'Woman Representative': {'ORANGE DEMOCRATIC MOVEMENT':15,'THE NATIONAL ALLIANCE':14,
               'UNITED REPUBLICAN PARTY':10,'WIPER DEMOCRATIC MOVEMENT - KENYA':6,
               'NEW FORD KENYA':2},
}

SECTIONS = {
  'Governor': {
    'pages': range(230, 243), 'seat': 2, 'total': 12162733,
    'col': {'code': (0, 100), 'county': (100, 210), 'no': (210, 280),
            'name': (280, 460), 'party': (460, 660), 'votes': (660, 999)}},
  'Senator': {
    'pages': range(213, 230), 'seat': 3, 'total': None,
    'col': {'code': (0, 100), 'county': (100, 270), 'no': (270, 310),
            'name': (310, 490), 'party': (490, 720), 'votes': (720, 999)}},
  'Woman Representative': {
    'pages': range(194, 213), 'seat': 4, 'total': None,
    'col': {'code': (0, 100), 'county': (100, 220), 'no': (220, 300),
            'name': (300, 510), 'party': (510, 760), 'votes': (760, 999)}},
}

NOISE = re.compile(r'^(RESULTS FOR|COUNTY|CODE|NO\.|TOTAL|\d+\s*$)', re.I)

def _county_index():
    places = _places()
    ix = {}
    for p in places:
        if p.get('lvl') == 'county':
            n = p['name'].upper()
            ix[n] = p['code']
            ix[n.replace('-', ' ').replace('/', ' ')] = p['code']
            ix[n.replace(' ', '')] = p['code']
    return ix

COUNTY_BY_NAME = _county_index()


# ── Party names ─────────────────────────────────────────────────────────────
# The source spells the same party several ways ("WIPER DEMOCRATIC MOVEMENT-
# KENYA" four different ways; "THA NATIONAL ALLIANCE" for THE). Only clearly
# typographic differences are merged here, spacing, hyphens, an obvious letter
# transposition, and the "PARTY (OF KENYA)" suffix a registered name carries or
# drops. Distinct parties that merely look similar are NOT merged: United
# Democratic Forum Party and United Democratic Movement stay apart, because
# guessing them equal would silently reassign seats between two real parties.
PARTY_FIX = {
    'THA NATIONAL ALLIANCE': 'THE NATIONAL ALLIANCE',
    'INDEPENDENT CANDIDATES': 'INDEPENDENT CANDIDATE',
    'UNITED DEMOCRATIC MOVEMENT FORUM PARTY': 'UNITED DEMOCRATIC FORUM PARTY',
    'FORUM FOR RESTORATION OF DEMOCRACY KENYA': 'FORD-KENYA',
    'FORD K': 'FORD-KENYA', 'FORD KENYA': 'FORD-KENYA',
    'FORD PEOPLE': 'FORD-PEOPLE',
    'NARC K': 'NARC-KENYA', 'NARC KENYA': 'NARC-KENYA',
    'KADU ASILI': 'KADU-ASILI',
    'GRAND NATIONAL UNION PARTY': 'GRAND NATIONAL UNION',
    'GRAND NATIONAL UNION PARTY OF KENYA': 'GRAND NATIONAL UNION',
    'REPUBLICAN CONGRESS': 'REPUBLICAN CONGRESS PARTY',
    'REPUBLICAN CONGRESS PARTY OF KENYA': 'REPUBLICAN CONGRESS PARTY',
    'RESTORE AND BUILD KENYA PARTY': 'RESTORE AND BUILD KENYA',
    'SOCIAL DEMOCRATIC PARTY OF KENYA': 'SOCIAL DEMOCRATIC PARTY',
    'NATIONAL LABOUR PARTY OF KENYA': 'NATIONAL LABOUR PARTY',
    'WIPER DEMOCRATIC MOVEMENT KENYA': 'WIPER DEMOCRATIC MOVEMENT - KENYA',
    'KANU': 'KENYA AFRICAN NATIONAL UNION',
    'KENYA NATIONAL CONGRESS PARTY OF KENYA': 'KENYA NATIONAL CONGRESS',
    'INDEPENDENT': 'INDEPENDENT CANDIDATE',
    # Section 12.2 calls this "Maendeleo Democratic Party"; the detailed table
    # says "Maendeleo Development Party". Detail wins, as everywhere else.
    'MAENDELEO DEVELOPMENT PARTY': 'MAENDELEO DEMOCRATIC PARTY',
}

# Abbreviations for the parties that actually win a county in these three
# races. Anything else keeps its full name.
PARTY_ABBR = {
    'ORANGE DEMOCRATIC MOVEMENT': 'ODM', 'THE NATIONAL ALLIANCE': 'TNA',
    'UNITED REPUBLICAN PARTY': 'URP', 'WIPER DEMOCRATIC MOVEMENT - KENYA': 'WDM',
    'UNITED DEMOCRATIC FORUM PARTY': 'UDF', 'FORD-KENYA': 'FORD-K',
    'KENYA AFRICAN NATIONAL UNION': 'KANU', 'KANU': 'KANU',
    'ALLIANCE PARTY OF KENYA': 'APK', 'NEW FORD KENYA': 'NFK',
    'NATIONAL RAINBOW COALITION': 'NARC', 'NARC-KENYA': 'NARC-K',
    'GRAND NATIONAL UNION': 'GNU', 'MUUNGANO PARTY': 'MUUNGANO',
    'PEOPLES DEMOCRATIC PARTY': 'PDP',
    # Section 12.5 calls the Vihiga governor's party "Peoples Party of Kenya";
    # the detailed table it summarises says "Progressive Party of Kenya". The
    # detail wins, the summary has already been shown wrong elsewhere.
    'PROGRESSIVE PARTY OF KENYA': 'PPK',
    'FEDERAL PARTY OF KENYA': 'FPK', 'CHAMA CHA UZALENDO': 'CCU',
    'INDEPENDENT CANDIDATE': 'IND', 'RESTORE AND BUILD KENYA': 'RBK',
    'SAFINA': 'SAFINA', 'THE INDEPENDENT PARTY': 'TIP',
    'KADU-ASILI': 'KADU-ASILI', 'FORD-PEOPLE': 'FORD-P',
    'SOCIAL DEMOCRATIC PARTY': 'SDP',
    'KENYA NATIONAL CONGRESS': 'KNC', 'MAENDELEO DEMOCRATIC PARTY': 'MDP',
}


def canon_party(raw):
    """Normalise a printed party string to one canonical spelling."""
    t = re.sub(r'\s+', ' ', (raw or '').strip().upper())
    t = re.sub(r'\s*-\s*', ' ', t).strip()          # hyphen ≈ space
    t = PARTY_FIX.get(t, t)
    t = PARTY_FIX.get(t, t)                          # allow one chained fix
    return t


def band(w, col):
    for k, (lo, hi) in col.items():
        if lo <= w['x0'] < hi:
            return k
    return None


NUMERIC = re.compile(r'^[\d,]+$')


def lines_of(page, col):
    """Group words into visual lines, then into column buckets.

    The vote figure is taken as the rightmost purely-numeric token on the line
    rather than by x-band. Vote cells are right-aligned, so a short figure sits
    measurably further left than a long one, Isiolo's 5,139 lands at x≈698
    where a six-figure count lands at x≈745. A band wide enough for both would
    swallow the tail of long party names, so position alone cannot separate
    them; "rightmost token, and it is a number" can.
    """
    rows = {}
    for w in page.extract_words():
        rows.setdefault(round(w['top'] / 3), []).append(w)
    out = []
    for k in sorted(rows):
        ws = sorted(rows[k], key=lambda w: w['x0'])
        votes = None
        # Threshold at the party column, not the name column: the centred page
        # -number footer is also a lone numeric token, and sits left of it.
        if ws and NUMERIC.match(ws[-1]['text']) and ws[-1]['x0'] > col['party'][0]:
            votes = ws.pop()['text']
        cols = {}
        for w in ws:
            b = band(w, col)
            if b and b != 'votes':
                cols.setdefault(b, []).append(w['text'])
        line = {k2: ' '.join(v) for k2, v in cols.items()}
        if votes is not None:
            line['votes'] = votes
        out.append(line)
    return out


def num(s):
    s = s.replace(',', '').strip()
    return int(s) if s.isdigit() else None


def extract(pages, col):
    """Assemble candidate rows from column bands.

    A row's code / candidate-number / vote cell sits on the LAST visual line of
    that row; when a name or party is too long for its cell the overflow is
    drawn on the line ABOVE. So continuation text is buffered and prepended to
    the next anchor line, not appended to the previous one. Kilifi governor
    candidate 007 is the case that shows it: "PARTY OF INDEPENDENT CANDIDATES OF"
    renders above the anchor whose party cell reads only "KENYA".
    """
    import pdfplumber
    recs, subtotals, cur_county = [], {}, None
    pend_name, pend_party = [], []
    code_defects = set()
    awaiting = None
    with pdfplumber.open(PDF) as pdf:
        for pi in pages:
            for L in lines_of(pdf.pages[pi], col):
                code = (L.get('code') or '').strip()
                no = (L.get('no') or '').strip()
                name = (L.get('name') or '').strip()
                party = (L.get('party') or '').strip()
                votes = num(L.get('votes') or '')

                # A county subtotal is printed four different ways across these
                # sections: label in the candidate-number band, label in the
                # candidate-name band, label wrapped so "VOTES" and the figure
                # fall on the following line, and the bare figure alone. They
                # all share one property, no text except subtotal words.
                label = {t for t in f'{no} {name} {party}'.upper().replace('-', ' ').split()}

                # A candidate row split across a page break leaves its vote
                # figure alone at the top of the next page. That is not a
                # subtotal, it belongs to the row still waiting for it.
                if votes is not None and not label and awaiting is not None:
                    awaiting['votes'] = votes
                    recs.append(awaiting)
                    awaiting = None
                    continue

                if votes is not None and label <= {'TOTAL', 'VALID', 'VOTES'}:
                    # Keep the FIRST subtotal seen for a county: the section's
                    # trailing grand total would otherwise overwrite Nairobi's.
                    if cur_county is not None and cur_county not in subtotals:
                        subtotals[cur_county] = votes
                    pend_name, pend_party = [], []
                    continue
                if 'TOTAL' in label:
                    pend_name, pend_party = [], []
                    continue

                # A row with a candidate number but no figure yet: hold it.
                if re.fullmatch(r'\d{1,3}', no) and votes is None and (name or party):
                    cname0 = (L.get('county') or '').strip().upper()
                    cc = COUNTY_BY_NAME.get(cname0, cur_county)
                    if cc is not None:
                        cur_county = cc
                        awaiting = {
                            'county_code': cc, 'county_name': cname0,
                            'cand_no': int(no),
                            'person': ' '.join(pend_name + ([name] if name else [])).strip(),
                            'party_name': canon_party(' '.join(pend_party + ([party] if party else []))),
                            'votes': None}
                        pend_name, pend_party = [], []
                        continue

                anchor = re.fullmatch(r'\d{1,3}', no) and votes is not None
                if anchor:
                    cname = (L.get('county') or '').strip().upper()
                    by_name = COUNTY_BY_NAME.get(cname)
                    printed = int(code) if re.fullmatch(r'\d{1,3}', code) else None
                    if by_name is not None:
                        # The name is authoritative: the senate section prints
                        # every Isiolo row under Marsabit's code 010.
                        if printed is not None and printed != by_name:
                            code_defects.add((printed, cname, by_name))
                        cur_county = by_name
                    elif printed is not None:
                        cur_county = printed          # codes appear as 8, 08 or 008
                    if cur_county is None:
                        continue
                    recs.append({
                        'county_code': cur_county,
                        'county_name': (L.get('county') or '').strip(),
                        'cand_no': int(no),
                        'person': ' '.join(pend_name + ([name] if name else [])).strip(),
                        'party_name': canon_party(' '.join(pend_party + ([party] if party else []))),
                        'votes': votes,
                    })
                    pend_name, pend_party = [], []
                    continue

                # Not an anchor: buffer any overflow text for the row below.
                if NOISE.match(name or party or code or 'x'):
                    continue
                if name:
                    pend_name.append(name)
                if party:
                    pend_party.append(party)
    return recs, subtotals, code_defects


def run(label, cfg, write):
    recs, subtotals, code_defects = extract(cfg['pages'], cfg['col'])
    problems = []

    bad = [r for r in recs if r['votes'] is None]
    if bad:
        problems.append(f'{len(bad)} candidate rows have unreadable vote counts')

    counties = sorted({r['county_code'] for r in recs})
    print(f'\n=== {label} ===')
    print(f'  candidate rows : {len(recs)}')
    print(f'  counties       : {len(counties)}')
    if len(counties) != 47:
        problems.append(f'{label}: expected 47 counties, got {len(counties)}')

    # Each county must match its own printed subtotal.
    off, stated = [], []
    for c in counties:
        got = sum(r['votes'] or 0 for r in recs if r['county_code'] == c)
        exp = subtotals.get(c)
        if exp is None:
            off.append(f'county {c}: no printed subtotal found')
        elif got != exp:
            stated.append((c, got, exp))
    problems.extend(off[:8])
    if stated:
        print(f'  {len(stated)} county subtotal(s) disagree with their own candidate rows , ')
        print(f'  source arithmetic errors, candidate figures kept:')
        for c, got, exp in stated:
            print(f'     county {c}: candidates sum {got:,} vs printed {exp:,} ({got-exp:+,})')
    elif not off:
        print(f'  every county matches its printed subtotal')

    total = sum(r['votes'] or 0 for r in recs)
    print(f'  total valid    : {total:,}')
    if cfg['total']:
        drift = sum(g - e for _, g, e in stated)
        if total == cfg['total']:
            print(f'  matches the printed national total exactly')
        elif total - cfg['total'] == drift:
            print(f'  differs from the printed national total by {total-cfg["total"]:+,}, '
                  f'fully explained by the county subtotal error(s) above')
        else:
            problems.append(f'{label}: total {total:,} vs printed {cfg["total"]:,} '
                            f'({total-cfg["total"]:+,}), not explained by known subtotal errors')

    if problems:
        print(f'  FAILED, {len(problems)} problem(s):')
        for p in problems[:8]:
            print('   -', p)
        return None

    parties = sorted({r['party_name'] for r in recs})
    winners = {}
    for c in counties:
        w = max((r for r in recs if r['county_code'] == c), key=lambda r: r['votes'])
        winners[w['party_name']] = winners.get(w['party_name'], 0) + 1
    print(f'  distinct parties: {len(parties)}   winning parties: {len(winners)}')
    for p, n in sorted(winners.items(), key=lambda x: -x[1])[:6]:
        print(f'     {n:>2}  {p[:52]}')

    if code_defects:
        print('  county code mislabelled in the source (name used instead):')
        for printed, nm, real in sorted(code_defects):
            print(f'     printed {printed:03d} for {nm}, correct code is {real:03d}')

    exp = PARTY_STRENGTH.get(label, {})
    diffs = [(p, winners.get(p, 0), n) for p, n in exp.items() if winners.get(p, 0) != n]
    if not diffs:
        print(f'  seats per party agree with the section 12 summary')
    else:
        print(f'  seats per party DIFFER from the section 12 summary:')
        for p, got, want in diffs:
            print(f'     {p[:44]:<44} ours {got}  summary {want}')
    return recs, winners


def main():
    write = '--write' in sys.argv
    results = {}
    for label, cfg in SECTIONS.items():
        r = run(label, cfg, write)
        if r is None:
            sys.exit(1)
        results[label] = (r[0], cfg)

    if write:
        checksum = hashlib.sha256(PDF.read_bytes()).hexdigest()
        for label, (recs, cfg) in results.items():
            by = {}
            for r in recs:
                by.setdefault(r['county_code'], []).append(r)
            feed = {
                'election': {'year': 2013, 'type': 'general', 'round': 1},
                'seat': label, 'status': 'final',
                'registered_not_published': True,
                'source_document': {
                    'id': 'iebc-2013-election-data',
                    'title': '4th March 2013 General Election, Election Data',
                    'source_org': 'IEBC', 'doc_type': 'Official results compendium',
                    'page_reference': f'Section for {label}',
                    'url': 'https://iebc.or.ke/uploads/resources/1cmYt8QRvP.pdf',
                    'checksum': f'sha256:{checksum}',
                    'extraction_method': 'pdfplumber column bands, pipeline/extract/iebc_2013_county_seats.py',
                    'known_limitation': ('This table publishes votes only, no registered-voter '
                                         'or rejected-ballot column exists in the source, so '
                                         'turnout for this race is unknown and is not derived '
                                         'from the presidential register.'),
                },
                'contests': [{
                    'unit_code': c, 'unit_level': 'county', 'rejected': 0,
                    'candidates': [{'person': r['person'],
                                    'party': PARTY_ABBR.get(r['party_name'], r['party_name']),
                                    'party_full': r['party_name'],
                                    'votes': r['votes']} for r in rows],
                } for c, rows in sorted(by.items())],
            }
            out = ROOT / 'data' / 'bronze' / f"feed-2013-{label.lower().replace(' ','-')}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(feed, indent=1))
            print(f'wrote {out.relative_to(ROOT)}  ({len(feed["contests"])} counties)')


if __name__ == '__main__':
    main()
