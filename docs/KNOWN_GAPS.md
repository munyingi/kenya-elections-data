# Known gaps

What this data set does not cover yet. Every figure that is included traces to an official document; where none
could be used, the gap is listed here instead of being filled from another source.

| Election | What is missing | Where it shows in the data |
|---|---|---|
| 2022 | Presidential results below county level | `results` has county and diaspora rows only |
| 2022 | Candidate votes for governor, senator, woman rep and MP | `winners` has the winners' votes only |
| 2022 | MCA candidate votes; only the winners and their votes were gazetted | `winners` has 2022 MCA winners only |
| 2017 | MCA vote figures that could not be read in 7 wards; West Seme in neither source | `quality_flags`, `result_units.status` |
| 2013 | MCA winners for 12 wards not in the gazette schedule and 3 postponed polls; the party of 2 winners; part of about 40 names. In 55 wards the MCA candidates do not add up to the printed ward total as read | `quality_flags`, `result_units.status` |
| 2007 | Presidential results for North Imenti, Kangema, Sigor and Kanduyi (no sheet) and Kamukunji (blank sheet) | `result_units.status` |
| 2002 | Presidential results below province level | `results` has province rows only |
| 1992 | Vote figures | `national_president` has the winner only |
| 2013 | Nominated members of Parliament (Gazette Notice 3508) | Not on the IEBC website; not included |
| 2013, 2017 | Nominated members of the county assemblies | `nominated_members` has 2022 county lists only |
| 2022 | Registered voters by polling station | Not published in a readable official form; `register_2022` stops at the ward |
| 2026 | 16,774 registered voters that IEBC's release does not place in a county; the register is not yet certified | Check "Register 2026" in `data/CHECKS.md` |

Corrections and additions from official documents are welcome as an issue, with the document and page for each figure.
