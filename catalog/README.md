# Satellogic EarthView

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/satellogic-earthview/catalog.json) · [Source repository](https://github.com/portolan-mirrors/satellogic-earthview) · [Report a problem](https://github.com/portolan-mirrors/satellogic-earthview/issues) · [Hosting repository](https://source.coop/portolan-mirrors/satellogic-earthview)

> Agents and scripts: read [AGENTS.md](AGENTS.md) first.

A Portolan catalog of [Satellogic EarthView](https://registry.opendata.aws/satellogic-earthview/): 7,095,985 high-resolution (1 m) multispectral satellite image tiles, captured from July to December 2022 and released by Satellogic under CC BY 4.0 for AI model training. The imagery stays in Satellogic's AWS bucket. This catalog adds a searchable tile index as GeoParquet and a coverage map.

[Satellogic](https://www.satellogic.com) released these images for AI model training. Its
[release announcement](https://satellogic.com/2024/05/01/satellogic-open-source-release-a-large-dataset-of-high-resolution-imagery-for-ai-model-training/) says: "Satellogic data is released under a Creative Commons CC-BY 4.0 license, allowing for commercial use of the data with attribution." The images stay in the
publisher's bucket on the [Registry of Open Data on AWS](https://registry.opendata.aws/satellogic-earthview/). This catalog links
them in place and hosts only the index, the coverage map and the documentation.

## Collections

| Collection | Holds | Docs |
|---|---|---|
| [Satellogic EarthView 1 m tile index, July to December 2022](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/satellogic-earthview/earthview/collection.json) | 7,095,985 tiles over 2,967,002 locations in 69 UTM zones, 2022-07-01 to 2022-12-30. A STAC-GeoParquet index partitioned by zone, and a coverage map. | [README](earthview/README.md) · [agent guide](earthview/AGENTS.md) |

## How this catalog stays current

A weekly job checks the publisher's STAC for new or changed day catalogs and rebuilds only
the UTM zones whose items changed. The [collection README](earthview/README.md#how-this-catalog-stays-current)
describes it. Each collection's `updated` time is when the publisher's STAC was read for
the build now published. A sync that finds no change in any zone leaves it as it was.

## Where the data comes from

- Producer and licensor: [Satellogic](https://www.satellogic.com).
- The publisher's [dataset page](https://satellogic-earthview.s3.us-west-2.amazonaws.com/index.html), [static STAC catalog](https://satellogic-earthview.s3.us-west-2.amazonaws.com/stac/catalog.json) and
  [notebook repository](https://github.com/satellogic/satellogic-earthview).
- The paper: [EarthView: A Large Scale Remote Sensing Dataset for Self-Supervision](https://arxiv.org/abs/2501.08111).

## License

CC BY 4.0, [legal code](https://creativecommons.org/licenses/by/4.0/legalcode). Attribute as "Satellogic EarthView, © Satellogic, CC BY 4.0".

## Maintainer

[Portolan Mirrors](https://source.coop/portolan-mirrors/satellogic-earthview), nissim@radiant.earth. The catalog is built from the
[source repository](https://github.com/portolan-mirrors/satellogic-earthview). Report problems in its [issue tracker](https://github.com/portolan-mirrors/satellogic-earthview/issues).
