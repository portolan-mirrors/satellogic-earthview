# Grade pass 1: B

Graded on the local tree at 0d12c60, with `--registry-submission`. Four minor findings in four areas kept five A areas out of reach.

| Area | Grade | Main reason |
|---|---|---|
| Machine contract | B | rashid 0 errors, 1 warning (PTL-CAT-001); all 24 columns described |
| Honesty and drift | B | Counts generated and claim checks hold; the "2 km" release-post limitation quoted one sentence of two |
| Documentation | A | README and AGENTS.md cover every required topic |
| Access | A | 8 of 8 code blocks ran on published URLs, including the s3 partition glob |
| Visuals | B | Good thumbnail and three styles, but the style documents have no description |
| Organization | A | One dataset, one collection, zone partitions as items |
| Maintenance | B | Three GitHub links 404: main not pushed yet |
| Concision | B | READMEs point to AGENTS.md twice in their opening lines |

A requirements: all met (registry waived for a submission). A+: not awarded (PTL-CAT-001 warning; no quantified accuracy exists).

## Findings and fixes

- F1 (maintenance, minor): `tools/build_coverage.py`, `sync.yml`, `docs/cogeo-validation.md` links 404. Fix: push main.
- F2 (honesty, minor): the limitation quotes "STAC tiles are 2 km by 2 km" but not the same post's "384 m by 384 m". Fix: quote both, say which matches the data.
- F3 (visuals, minor): no `metadata.description` in the three style documents. Fix: write it from the generator.
- F4 (concision, minor): README copies of the STAC descriptions repeat the AGENTS.md pointer. Fix: drop it in the README copy.
- F5 (machine contract, minor): PTL-CAT-001. Kept: items are partitions of one table; recorded in `docs/conformance.md`.

## Not checked

The PMTiles archive is not in the local tree (checked at the published URL: 200, CORS `*`). `legend_checks` for `top_month` read the parquet, which lacks that PMTiles-only column; every labelled month holds tiles in `tools/stats.json`. `report.json` has the evidence for each finding. The collected `facts.json` is a working file and is not kept in git.
