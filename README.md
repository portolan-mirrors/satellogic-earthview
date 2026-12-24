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

[AGENTS.md](AGENTS.md) has the design, the rebuild steps and the publishing steps.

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

CI sets `CI_LIGHT=1`, which skips data hrefs and the query check. The weekly `docs-check`
workflow runs the query check against the published bucket.

## License

The tooling and catalog metadata in this repository are under the Apache License 2.0 ([LICENSE](LICENSE)).
The EarthView imagery and item metadata are © Satellogic, under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode).
