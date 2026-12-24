# Grade pass 2: A

Graded on the local tree at 0aa145d, after the pass-1 fixes and with the sync tooling in place, with `--registry-submission`. Seven areas at A raise the one B area (a single rashid warning) to A.

| Area | Grade | Main reason |
|---|---|---|
| Machine contract | B | rashid 0 errors, 1 warning (PTL-CAT-001), recorded in `docs/conformance.md` |
| Honesty and drift | A | Generated counts, passing claim checks, full release-post quotes, dated first-build checks |
| Documentation | A | Every topic the guidance asks for, at both levels |
| Access | A | 8 of 8 code blocks on published URLs, including the s3 glob |
| Visuals | A | Good framed thumbnail; three described data-driven styles |
| Organization | A | One dataset, one collection, zone partitions as items |
| Maintenance | A | Current `updated`, upstream `via`/`canonical`, contact, navigation links; GitHub links resolve |
| Concision | A | No repetition or filler |

A requirements: all met (registry waived for a submission). A+: not awarded (PTL-CAT-001; no quantified accuracy exists).

## Findings

- F1 (machine contract, minor): PTL-CAT-001 on 69 zone items. Kept: they are partitions of one table.

## Not checked

`coverage.pmtiles` is not in the local tree by design; the published object answers 200 with CORS `*`. `report.json` has the evidence.
