# Known gaps

What this data set does not cover yet. Every figure that is included traces to an official document; where none
could be used, the gap is listed here instead of being filled from another source.

| Election | What is missing | Where it shows in the data |
|---|---|---|
| 2022 | Presidential results below county level | `results` has county and diaspora rows only |
| 2022 | Candidate votes for governor, senator, woman rep and MP | `winners` has the winners' votes only |
| 2022 | MCA (ward representative) results and winners | No 2022 rows with office `mca` |
| 2017 | MCA winner for 8 wards: one tie as printed, 7 with vote figures that could not be read | `quality_flags`, `result_units.status` |
| 2013 | MCA winners for 12 wards not in the gazette schedule; the party of 5 winners | `quality_flags` |
| 2007 | Presidential results for North Imenti, Kangema, Sigor and Kanduyi (no sheet) and Kamukunji (blank sheet) | `result_units.status` |
| 2002 | Presidential results below province level | `results` has province rows only |
| 1992 | Vote figures | `national_president` has the winner only |
| 2026 | 16,774 registered voters that IEBC's release does not place in a county; the register is not yet certified | Check "Register 2026" in `data/CHECKS.md` |

Corrections and additions from official documents are welcome as an issue, with the document and page for each figure.
