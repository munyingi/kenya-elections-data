"""The 26 October 2017 fresh presidential election, by county.

    python3 pipeline/extract/iebc_2017_fresh_president.py [--write]

Source: IEBC "Data Report of 2017 Elections", section 5.2, 685pp.

The 8 August result was nullified by the Supreme Court; the presidency was decided
by this re-run, which the ODM candidate withdrew from and called a boycott of. Both
rounds are kept as separate elections, neither replacing the other.

Kenyatta's 98.26% is not a measure of support: it is what a tally looks like when
the main opponent withdraws. The fall from 15.1m valid votes in August to 7.6m in
October is the finding, so both rounds are published.
"""
import json, re, sys, hashlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import county_places as _places  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PDF  = ROOT / 'raw' / 'iebc-2017-data-report.pdf'
OUT  = ROOT / 'data' / 'bronze' / 'feed-2017-r2-president.json'

PAGES = range(21, 27)

# Column order as printed. The header is rendered as rotated text and extracts
# as unusable glyph soup, so the order is taken from Table 3 (same document,
# printed p.6) and then proved by arithmetic: for every county the eight
# candidate columns must sum to the printed valid-votes column.
CANDS = [
    ('John Ekuru Longoggy Aukot',    'THIRDWAY'),
    ('Mohamed Abduba Dida',          'ARK'),
    ('Shakhalaga Khwa Jirongo',      'UDP'),
    ('Japheth Kavinga Kaluyu',       'IND'),
    ('Uhuru Kenyatta',               'JP'),
    ('Michael Wainaina Mwaura',      'IND'),
    ('Joseph William Nthiga Nyagah', 'IND'),
    ('Raila Odinga',                 'ODM'),
]

# Table 3, printed p.6, the blocking check.
NATIONAL = [21333, 14107, 3832, 8261, 7483895, 6007, 5554, 73228]
KENYATTA_25PC_COUNTIES = 45

ROW = re.compile(r'^(.+?)\s+COUNTY\s+TOTAL\s+((?:[\d,]+\s+){10}[\d,]+)\s*$')

# Siaya and Homa Bay print their registration and then nothing: no candidate
# columns, no valid total, no rejected. The election did not proceed there at
# all. That is a fact about the election, not a hole in the table, so those
# counties are carried with zero votes against their real register, which
# means 0% turnout, instead of being dropped and silently implying the
# data is missing.
NOPOLL = re.compile(r'^(.+?)\s+COUNTY\s+TOTAL\s+([\d,]+)\s*$')

# County names differ from the boundary index in punctuation and one alias.
ALIAS = {'NAIROBI CITY': 'NAIROBI', 'THARAKA - NITHI': 'THARAKA-NITHI',
         'ELGEYO/MARAKWET': 'ELGEYO-MARAKWET', 'TAITA TAVETA': 'TAITA-TAVETA'}


def num(s):
    return int(s.replace(',', ''))


def extract():
    import pdfplumber
    rows = []
    with pdfplumber.open(PDF) as pdf:
        for pi in PAGES:
            for raw in (pdf.pages[pi].extract_text() or '').split('\n'):
                line = raw.strip()
                m = ROW.match(line)
                if m:
                    vals = [num(x) for x in m.group(2).split()]
                    if len(vals) != 11:
                        continue
                    rows.append({'county': m.group(1).strip(), 'registered': vals[0],
                                 'votes': vals[1:9], 'valid': vals[9],
                                 'rejected': vals[10], 'polled': True})
                    continue
                m = NOPOLL.match(line)
                if m:
                    rows.append({'county': m.group(1).strip(), 'registered': num(m.group(2)),
                                 'votes': [0] * 8, 'valid': 0, 'rejected': 0, 'polled': False})
    return rows


def main():
    allrows = extract()
    diaspora = [r for r in allrows if r['county'].upper() == 'DIASPORA']
    rows = [r for r in allrows if r['county'].upper() != 'DIASPORA']
    nopoll = [r for r in rows if not r['polled']]
    print(f'counties extracted: {len(rows)}   diaspora rows: {len(diaspora)}')
    if nopoll:
        print(f'  no poll took place in: {", ".join(r["county"].title() for r in nopoll)}'
              f', carried at zero votes against their real register')
    problems = []
    if len(rows) != 47:
        problems.append(f'expected 47 counties, got {len(rows)}')

    # Table 3's national figures include the diaspora, so the check must too,     # while the diaspora itself stays a separate unit, as in the 2022 ingest,
    # because it is not a county and must not be treated as one.
    print('\ncandidate                       counties+diaspora   IEBC Table 3')
    for i, (person, party) in enumerate(CANDS):
        got = sum(r['votes'][i] for r in rows) + sum(r['votes'][i] for r in diaspora)
        exp = NATIONAL[i]
        flag = '' if got == exp else '   <-- MISMATCH'
        print(f'  {person[:28]:<28} {got:>15,} {exp:>15,}{flag}')
        if got != exp:
            problems.append(f'{person}: {got:,} vs {exp:,}')

    # Per-county internal consistency: this is what proves the column order.
    for r in rows:
        if sum(r['votes']) != r['valid']:
            problems.append(f"{r['county']}: candidates sum {sum(r['votes']):,} "
                            f"!= printed valid {r['valid']:,}")
        if r['valid'] + r['rejected'] > r['registered']:
            problems.append(f"{r['county']}: votes cast exceed registered voters")

    total_valid = sum(r['valid'] for r in rows) + sum(r['valid'] for r in diaspora)
    print(f'\n  total valid votes  {total_valid:>12,}   (sum of Table 3: {sum(NATIONAL):,})')
    if total_valid != sum(NATIONAL):
        problems.append('total valid votes do not match Table 3')

    # Article 138(4)(b): at least 25% in at least 24 counties.
    ki = 4      # diaspora is excluded: Table 3 counts counties
    n25 = sum(1 for r in rows if r['valid'] and r['votes'][ki] / r['valid'] >= 0.25)
    print(f'  counties where Kenyatta took ≥25%: {n25}   (IEBC Table 3: {KENYATTA_25PC_COUNTIES})')
    if n25 != KENYATTA_25PC_COUNTIES:
        problems.append(f'25% county count {n25} vs printed {KENYATTA_25PC_COUNTIES}')

    reg = sum(r['registered'] for r in rows)
    cast = sum(r['valid'] + r['rejected'] for r in rows)
    print(f'  registered {reg:,}   cast {cast:,}   turnout {cast/reg:.1%}')

    if problems:
        print(f'\nFAILED, {len(problems)} problem(s):')
        for p in problems[:10]:
            print('  -', p)
        sys.exit(1)
    print('\nAll checks passed.')

    if '--write' in sys.argv:
        places = _places()
        by_name = {p['name'].upper(): p['code'] for p in places if p.get('lvl') == 'county'}
        for p in places:
            if p.get('lvl') == 'county':
                by_name[p['name'].upper().replace('-', ' ').replace('/', ' ')] = p['code']

        contests, unresolved = [], []
        for r in rows:
            key = ALIAS.get(r['county'].upper().strip(), r['county'].upper().strip())
            code = by_name.get(key) or by_name.get(key.replace('-', ' ').replace('/', ' '))
            if code is None:
                unresolved.append(r['county'])
                continue
            contests.append({
                'unit_code': code, 'unit_level': 'county',
                'registered': r['registered'], 'rejected': r['rejected'],
                'candidates': [{'person': p, 'party': q, 'votes': r['votes'][i]}
                               for i, (p, q) in enumerate(CANDS)],
                'no_poll': None if r['polled'] else True,
            })
        if unresolved:
            print('unresolved county names:', unresolved)
            sys.exit(1)
        # the diaspora is kept as its own unit, never drawn as a county
        for r in diaspora:
            contests.append({
                'unit_code': 0, 'unit_level': 'diaspora',
                'registered': r['registered'], 'rejected': r['rejected'],
                'candidates': [{'person': p, 'party': q, 'votes': r['votes'][i]}
                               for i, (p, q) in enumerate(CANDS)],
                'no_poll': None,
            })

        feed = {
            'election': {'year': 2017, 'type': 'fresh_presidential', 'round': 2},
            'seat': 'President', 'status': 'final',
            'source_document': {
                'id': 'iebc-2017-data-report',
                'title': 'IEBC Data Report of 2017 Elections',
                'source_org': 'IEBC', 'doc_type': 'Official results compendium',
                'page_reference': 'Section 5.2, printed pp.21-25',
                'url': 'https://www.iebc.or.ke/uploads/resources/siEABKREDq.pdf',
                'checksum': f'sha256:{hashlib.sha256(PDF.read_bytes()).hexdigest()}',
                'extraction_method': 'pdfplumber row regex, pipeline/extract/iebc_2017_fresh_president.py',
                'context': ('Re-run ordered after the Supreme Court nullified the 8 August '
                            'result. The ODM candidate withdrew and called for a boycott, so '
                            'the turnout and vote shares here are not comparable with a '
                            'contested election and must not be read as one.'),
            },
            'contests': contests,
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(feed, indent=1))
        print(f'wrote {OUT.relative_to(ROOT)}  ({len(contests)} counties)')


if __name__ == '__main__':
    main()
