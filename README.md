# Satellogic EarthView, a git-backed Portolan catalog

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/satellogic-earthview/catalog.json) · [Source repository](https://github.com/portolan-mirrors/satellogic-earthview) · [Report a problem](https://github.com/portolan-mirrors/satellogic-earthview/issues) · [Hosting repository](https://source.coop/portolan-mirrors/satellogic-earthview)

This repository builds and publishes a [Portolan](https://www.portolan-sdi.org/) catalog of
[Satellogic EarthView](https://registry.opendata.aws/satellogic-earthview/): the 1 m,
4-band satellite image tiles that Satellogic captured from July to December 2022 and
released under CC BY 4.0. The catalog is at
<https://data.source.coop/portolan-mirrors/satellogic-earthview/catalog.json>.

The imagery stays in Satellogic's bucket on AWS. The catalog adds:

- a STAC-GeoParquet index of every publisher item, one Hive partition per UTM zone, built
  from the publisher's own item JSON;
- a coverage map (PMTiles) with three styles: imaged share of the area and revisits, month
  of acquisition, and off-nadir angle;
- README and agent guides with queries that CI runs against the published files.

It answers [portolan-data#163](https://github.com/portolan-sdi/portolan-data/issues/163).
The maintainer is [Portolan Mirrors](https://source.coop/portolan-mirrors), nissim@radiant.earth.

## Layout

| Path | What it is |
|---|---|
| `catalog/` | The published tree, synced 1:1 to object storage. Generated, except the `AGENTS.md` files |
| `tools/` | The build: fetch, index, coverage, stats, catalog generator, publish and upload |
| `tests/` | The gates CI runs on every pull request, and the documented-query check |
| `docs/` | COG validation results and conformance notes |
| `catalog.publish.yaml` | Where it publishes, and under what public URL |
| `.github/workflows/sync.yml` | The weekly sync, below |

[AGENTS.md](AGENTS.md) has the design, the rebuild steps and the publishing steps.

## How this mirror stays current

`.github/workflows/sync.yml` runs every Wednesday and by hand. EarthView is a fixed 2022
archive, so a weekly check is enough to catch a new release within days.

1. **Probe.** `tools/sync.py --probe-only` reads the publisher's root, year and month
   catalogs and sends a HEAD request to each day catalog, about 200 requests in all. It
   compares the ETags with `tools/upstream.json`, the state of the last sync. When nothing
   moved, the run ends here and changes nothing. It never lists the 35 million objects in
   the bucket.
2. **Diff.** When a day catalog is new or changed, `tools/list_items.py` reads them all
   and records per UTM zone the item count and a SHA-256 of the sorted item hrefs. Only the
   zones whose hash moved are rebuilt. A zone that disappears stops the run, because the
   uploaders never delete. To remove a zone, first edit every recipe in
   `catalog/**/AGENTS.md` that queries it. For 11N also rewrite the small-area example in
   `coll_readme()` and the 11N guard in `main()` of `tools/make_catalog.py`. Merge that,
   then delete the zone's `earthview/index/zone=<Z>/` and `earthview/zone-<z>/` prefixes
   from the bucket by hand and rerun with `--accept-removed-zones <Z>`. The regenerated
   catalog drops the zone's item.
3. **Rebuild.** It fetches the item JSON of the changed zones only, builds their
   partitions, and downloads the other published partitions, each checked against the
   checksum in `tools/stats.json`. It then regenerates the coverage PMTiles, the stats, the
   catalog and the thumbnail, and runs `tests/run_all.py` and the documented queries on
   the result.
4. **Publish.** With the org-wide OIDC role
   (`arn:aws:iam::939788573396:role/source-coop-portolan-mirrors`, no repository secrets),
   `tools/upload_data.py --force` uploads only the rebuilt partitions and the coverage
   tiles, then `tools/publish.py` the metadata.
5. **Commit.** A separate job with no cloud credentials commits the regenerated `catalog/`,
   `tools/stats.json` and `tools/upstream.json` to `main`. A last job then runs the
   documented queries against the bucket.

A run that fails before the upload publishes nothing. One that fails during the upload or
the commit can leave the bucket ahead of git, and nothing may notice: the next probe is
quiet if the ETags have not moved, and a checksum mismatch is caught only when a later run
downloads that partition for reuse. Recover from the failed run's log straight away: rerun
the workflow with `force_zones` naming the zones it rebuilt (and `accept_removed_zones`, if
it had them).

A failed run opens or comments on one issue labelled `sync-failure`. The dispatch form
takes `force_zones` (rebuild named zones even if unchanged) and `dry_run` (report the
changed zones and stop). An item JSON that the publisher edits in place, under the same
href and without changing its day catalog, leaves no cheap signal and is not detected;
`force_zones` rebuilds a zone on demand. GitHub disables a schedule after 60 days without
repository activity, so the probe job re-enables the workflow on each scheduled run.

Locally, `tools/sync.py --dry-run` prints what changed without building anything.

## Test

```bash
python3 tests/run_all.py
```

| Gate | What it checks |
|---|---|
| `test_links.py` | Every relative link and asset href resolves |
| `test_publish.py` | Nothing outside `catalog/` can be uploaded |
| `test_upload_data.py` | Only staged files with an allowed suffix upload |
| `test_stac_valid.py` | Valid STAC 1.1.0 and declared extensions, via `stac-node-validator` |
| `test_conformance.py` | Portolan conformance, via `rashid` |
| `test_queries.py` | Every SQL recipe in `catalog/**/*.md` returns rows, and every claim check returns none |
| `test_build_index.py` | `tools/build_index.py` keeps values, partitions every item, and rejects bad input, on a fixture |
| `test_sync.py` | `tools/sync.py` probes, diffs, reuses partitions and stages uploads as documented, offline |
| `test_frame.py` | The thumbnail frame stays inside the world and keeps its shape at the edges |
| `test_zone_updated.py` | Zone items keep their time across syncs unless their partition changed |

CI sets `CI_LIGHT=1`, which skips data hrefs and the query check. The weekly `docs-check`
workflow runs the query check against the published bucket.

## License

The tooling and catalog metadata in this repository are under the Apache License 2.0 ([LICENSE](LICENSE)).
The EarthView imagery and item metadata are © Satellogic, under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode).
