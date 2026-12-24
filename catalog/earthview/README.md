# Satellogic EarthView 1 m tile index, July to December 2022

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/satellogic-earthview/earthview/collection.json) · [Source repository](https://github.com/portolan-mirrors/satellogic-earthview) · [Report a problem](https://github.com/portolan-mirrors/satellogic-earthview/issues) · [Hosting repository](https://source.coop/portolan-mirrors/satellogic-earthview)

> Agents and scripts: read [AGENTS.md](AGENTS.md) first. It has the column quirks and
> queries that were run against the published files.

An index of the 7,095,985 image tiles in [Satellogic EarthView](https://registry.opendata.aws/satellogic-earthview/), one row per tile, as a STAC-GeoParquet table. Each tile is a 384 by 384 m chip at 1 m resolution that Satellogic captured between 2022-07-01 and 2022-12-30, over 2,967,002 distinct locations in 69 UTM zones. Each row links the tile's two cloud-optimized GeoTIFFs where they sit in the publisher's AWS bucket: the 4-band top-of-atmosphere reflectance image and the 3-band visual image. The index is split into one Hive partition per UTM zone. Query all of it at `s3://us-west-2.opendata.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=*/items.parquet`. The coverage map shows where tiles exist.

The images come from [Satellogic](https://www.satellogic.com). The company released them
as part of [EarthView](https://arxiv.org/abs/2501.08111), a dataset its researchers built with ServiceNow, Mila
and the Computer Vision Center to pre-train self-supervised models for remote sensing. The
licence is CC BY 4.0. Satellogic's [release announcement](https://satellogic.com/2024/05/01/satellogic-open-source-release-a-large-dataset-of-high-resolution-imagery-for-ai-model-training/) says: "Satellogic data is released under a Creative Commons CC-BY 4.0 license, allowing for commercial use of the data with attribution."

## What the data shows

Satellogic's satellites capture 1 m imagery in four bands: red, green, blue and
near-infrared. For EarthView, the paper says the authors cropped each capture into
"non-overlapping windows of 384" pixels, starting at the top-left. Each window is one tile:
a 384 by 384 m square of the ground at one moment. A location that was imaged again on
another day has one tile per capture, and all of them share the location's `grid:code`.
1,845,849 locations were captured once and 1,121,153 two or more times, up to 98 times.

The paper also says that "the acquisition of imagery during the 2nd half of 2022 was
performed on demand by multiple customers", and that "all these captures have a
percentage of clouds below 30%". So the coverage map shows where Satellogic's customers
asked for images in 2022. It is not a systematic global sample.

Each tile has two COGs in the publisher's bucket. The `analytic` COG holds top-of-atmosphere
(TOA) reflectance in 4 bands of UInt16. The `visual` COG holds a 3-band RGB rendering of
Byte. Each is 384 by 384 pixels in the UTM zone of its location, with nodata 0. There is
also a 128 px PNG preview and a 32 px PNG thumbnail. [docs/cogeo-validation.md](https://github.com/portolan-mirrors/satellogic-earthview/blob/main/docs/cogeo-validation.md)
records `rio cogeo validate` and the band layout for one tile per zone. Every COG checked is
valid.

Tiles by month of capture:

| Month | Tiles |
|---|---:|
| 2022-07 | 979,363 |
| 2022-08 | 970,216 |
| 2022-09 | 1,158,114 |
| 2022-10 | 1,241,593 |
| 2022-11 | 1,385,867 |
| 2022-12 | 1,360,832 |

Off-nadir angles run from about 0 to 34 degrees, with a median of
11.0. One in ten tiles was viewed more than 21.9 degrees off vertical.

## Quickstart

Count the tiles in each UTM zone, over all partitions:

```sql
INSTALL httpfs; LOAD httpfs;
SET s3_region = 'us-west-2';
SELECT zone, count(*) AS tiles
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=*/items.parquet', hive_partitioning = true)
GROUP BY zone ORDER BY tiles DESC LIMIT 5;
```

The tiles over a small area, with the URLs of their COGs:

```sql
INSTALL httpfs; LOAD httpfs;
SELECT id, datetime, "view:off_nadir", assets.visual.href AS visual
FROM read_parquet('https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=11N/items.parquet')
WHERE bbox.xmin > -119.40 AND bbox.xmax < -119.30
  AND bbox.ymin > 40.60 AND bbox.ymax < 40.70
ORDER BY datetime LIMIT 5;
```

Open a COG with GDAL, rasterio or any COG reader. The bucket allows anonymous reads, range
requests and cross-origin requests. [AGENTS.md](AGENTS.md) has more recipes.

## Suitable uses

- Pre-training and fine-tuning machine learning models on 1 m multispectral imagery. This
  is the use Satellogic released the data for, and the [paper](https://arxiv.org/abs/2501.08111) reports that
  "pre-training on Satellogic data offers consistent performance improvement".
- Finding the 2022 high-resolution tiles over an area or a date range, and fetching only
  those COGs.
- Selecting tiles by viewing geometry, such as low off-nadir angles, or by sun elevation.
- Studying change over the locations captured more than once.

## Not suitable for

- Surface reflectance analysis. The `analytic` values are top-of-atmosphere, with no
  atmospheric correction, and the publisher gives no scale factor from the UInt16 values to
  reflectance.
- Wall-to-wall mapping of a country or region. Coverage follows customer orders and is
  sparse and clustered.
- Statistics that assume each tile is a distinct place. Revisits repeat locations, and the
  publisher notes overlaps between some regions.
- Any use that needs a cloud mask. The data has no cloud mask or cloud fraction per tile.

## Known limitations

- **Region overlaps.** The publisher's [dataset page](https://satellogic-earthview.s3.us-west-2.amazonaws.com/index.html) says: "due to an artifact
  in the region cropping process, a small number of regions present overlaps." The paper
  says most of these overlap by less than 50%.
- **Counts differ between the publisher's documents and the bucket.** The release post
  gives "around 3 million" locations and "6 million images, including location revisits".
  The paper gives 2,967,663 patches and 6,165,992 images. The publisher's STAC and bucket
  hold 7,095,985 tiles over 2,967,002 locations, and this index has all of them.
  The publisher does not explain the difference.
- **Two tile sizes in the release post.** It describes the dataset as "384 m by 384 m
  Satellogic images", and a later sentence says "STAC tiles are 2 km by 2 km". Every item
  in the publisher's STAC and bucket is 384 by 384 pixels at 1 m, so the 384 m figure is
  the one that matches the data.
- **`visual` declares four bands but has three.** The publisher's item JSON lists red, green,
  blue and NIR in `assets.visual.eo:bands`. The visual COGs checked hold three Byte bands.
- **No reflectance scale factor.** The publisher's documents do not state how to convert the
  UInt16 `analytic` values to reflectance.
- **`proj:epsg` is a string.** Cast it before you compare it with an integer EPSG code.
- **No cloud information.** The paper says captures were below 30% cloud, but no per-tile
  cloud value exists.

## Schema

The index follows [stac-geoparquet](https://github.com/stac-utils/stac-geoparquet): one row
per publisher item, with the item's properties as top-level columns. The values are as the
publisher wrote them in its item JSON.

| Column | Type | Description |
|---|---|---|
| `type` | `string` | STAC object type. `Feature` in every row. |
| `stac_version` | `string` | STAC version the publisher wrote in the item JSON, `1.0.0`. |
| `stac_extensions` | `list<string>` | Schema URLs of the STAC extensions the publisher declared: projection v1.1.0, eo v1.1.0, view v1.0.0 and grid v1.1.0. |
| `id` | `string` | The publisher's item id, unique per row: `<YYYYMMDD>_<HHMMSS>_SN<n>_<zone>_<easting>_<northing>`. The date and time are the acquisition time in UTC, `SN<n>` names the satellite, and the rest repeats `grid:code`. |
| `geometry` | `geometry` | Footprint of the 384 by 384 m tile as a polygon in OGC:CRS84 longitude and latitude. The publisher reprojected it from the tile's UTM grid, so the square is slightly rotated. |
| `bbox` | `struct<xmin, ymin, xmax, ymax>` | Bounding box of `geometry`, in degrees. It is the GeoParquet covering column, so a filter on it skips row groups. |
| `links` | `list<struct<rel, type, href>>` | The publisher's links for the item: `self` (its item JSON in the publisher's bucket), `parent` (the day catalog) and `root` (the publisher's STAC root). |
| `assets` | `struct` | The four assets of the item, as the publisher wrote them. `analytic` is the top-of-atmosphere (TOA) reflectance COG, 4 bands (red, green, blue, near-infrared) of UInt16. `visual` is the visual COG, 3 bands (red, green, blue) of Byte. `preview` is a 128 px PNG and `thumbnail` a 32 px PNG. Each has `href`, `type` and `roles`. The two COGs also have `eo:bands`. Read the hrefs from `assets.analytic.href` and `assets.visual.href`. |
| `gsd` | `double` | Ground sample distance in metres. `1.0` in every row. |
| `proj:epsg` | `string` | EPSG code of the tile's UTM zone, the CRS of both COGs, for example `32611` for zone 11N. The publisher wrote it as a string, not an integer. |
| `platform` | `string` | The Satellogic satellite that captured the tile, for example `newsat27`. |
| `grid:code` | `string` | The location: `<zone>-<easting>_<northing>`, the UTM zone and the upper-left corner of the 384 m tile in metres. Every revisit of a location has the same value, so it is the key for counting locations and revisits. |
| `satl:altitude` | `double` | Satellite altitude at capture, in the unit given by `satl:altitude_units`. |
| `satl:altitude_units` | `string` | Unit of `satl:altitude`. `km` in every row. |
| `satl:product_name` | `string` | Satellogic product name. `L1` in every row. The publisher's [dataset page](https://satellogic-earthview.s3.us-west-2.amazonaws.com/index.html) calls it "Product name (Satellogic product)" and defines it no further. |
| `view:azimuth` | `double` | Viewing azimuth angle in degrees, as the STAC view extension defines it. |
| `view:off_nadir` | `double` | Off-nadir angle in degrees: the angle between straight down and the satellite's line of sight. 0 is a vertical view. |
| `view:sun_azimuth` | `double` | Sun azimuth angle in degrees, clockwise from north. |
| `view:sun_elevation` | `double` | Sun elevation angle in degrees above the horizon. |
| `license` | `string` | SPDX licence id the publisher wrote in each item. `CC-BY-4.0` in every row. |
| `datetime` | `timestamp with time zone` | Acquisition time, UTC. |
| `providers` | `list<struct<name, roles, url, description>>` | The publisher's provider list: Satellogic (processor, producer, licensor) and Amazon Web Services (host). |
| `proj:shape` | `list<int64>` | Raster size in pixels, rows then columns. `[384, 384]` in every row. |
| `proj:transform` | `list<double>` | Affine transform of the COGs in UTM metres, `[1, 0, easting, 0, -1, northing, 0, 0, 1]`. |
| `zone` | `string` | Hive partition key, from the path. UTM zone, for example `11N`. DuckDB adds it with `hive_partitioning = true`. |

## Partitions

One GeoParquet file per UTM zone, Hive-partitioned on `zone`. Each file is GeoParquet 2.0
with a `bbox` covering column, Hilbert-sorted, in row groups of at most 49,152 rows. The
total is 382 MB. In the data browser, each zone is an item of this
collection.

| Zone | Tiles | Locations | First capture | Last capture | Partition |
|---|---:|---:|---|---|---|
| 04N | 1,209 | 1,209 | 2022-09-15 | 2022-09-15 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=04N/items.parquet) |
| 08N | 1,407 | 1,407 | 2022-08-31 | 2022-08-31 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=08N/items.parquet) |
| 09N | 1,402 | 1,402 | 2022-07-27 | 2022-07-27 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=09N/items.parquet) |
| 10N | 123,558 | 61,856 | 2022-07-23 | 2022-12-22 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=10N/items.parquet) |
| 11N | 355,553 | 87,514 | 2022-07-01 | 2022-12-26 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=11N/items.parquet) |
| 12N | 168,211 | 20,991 | 2022-07-31 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=12N/items.parquet) |
| 13N | 193,347 | 41,177 | 2022-07-02 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=13N/items.parquet) |
| 14N | 302,963 | 113,226 | 2022-07-01 | 2022-12-28 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=14N/items.parquet) |
| 15N | 86,160 | 50,521 | 2022-07-09 | 2022-12-29 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=15N/items.parquet) |
| 16N | 116,368 | 40,967 | 2022-07-05 | 2022-12-27 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=16N/items.parquet) |
| 17N | 47,257 | 30,152 | 2022-07-06 | 2022-11-29 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=17N/items.parquet) |
| 17S | 11,859 | 4,202 | 2022-10-03 | 2022-12-03 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=17S/items.parquet) |
| 18N | 22,511 | 20,436 | 2022-07-05 | 2022-12-25 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=18N/items.parquet) |
| 18S | 71,602 | 16,819 | 2022-07-24 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=18S/items.parquet) |
| 19N | 26,423 | 20,790 | 2022-07-19 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=19N/items.parquet) |
| 19S | 50,985 | 17,970 | 2022-07-15 | 2022-12-29 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=19S/items.parquet) |
| 20N | 52,348 | 26,607 | 2022-07-17 | 2022-12-10 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=20N/items.parquet) |
| 20S | 126,590 | 65,607 | 2022-07-08 | 2022-12-29 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=20S/items.parquet) |
| 21N | 2,538 | 2,538 | 2022-09-09 | 2022-12-06 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=21N/items.parquet) |
| 21S | 153,223 | 49,765 | 2022-07-01 | 2022-12-21 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=21S/items.parquet) |
| 22S | 19,788 | 18,359 | 2022-07-07 | 2022-12-09 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=22S/items.parquet) |
| 23S | 182,773 | 89,429 | 2022-07-05 | 2022-12-10 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=23S/items.parquet) |
| 24S | 2,802 | 1,526 | 2022-08-04 | 2022-08-04 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=24S/items.parquet) |
| 25S | 2,538 | 1,317 | 2022-09-19 | 2022-10-31 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=25S/items.parquet) |
| 27N | 8,736 | 3,292 | 2022-08-23 | 2022-09-15 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=27N/items.parquet) |
| 28N | 113,632 | 40,429 | 2022-09-02 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=28N/items.parquet) |
| 29N | 122,405 | 37,756 | 2022-07-01 | 2022-12-28 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=29N/items.parquet) |
| 30N | 271,348 | 69,115 | 2022-07-04 | 2022-12-29 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=30N/items.parquet) |
| 31N | 165,370 | 56,029 | 2022-07-01 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=31N/items.parquet) |
| 32N | 51,963 | 26,318 | 2022-07-03 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=32N/items.parquet) |
| 32S | 7,979 | 6,859 | 2022-07-06 | 2022-07-27 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=32S/items.parquet) |
| 33N | 145,555 | 64,820 | 2022-07-01 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=33N/items.parquet) |
| 33S | 49,442 | 37,960 | 2022-07-08 | 2022-11-08 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=33S/items.parquet) |
| 34N | 219,126 | 155,555 | 2022-07-11 | 2022-12-28 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=34N/items.parquet) |
| 34S | 13,264 | 8,674 | 2022-08-02 | 2022-12-06 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=34S/items.parquet) |
| 35N | 53,814 | 35,505 | 2022-07-01 | 2022-12-28 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=35N/items.parquet) |
| 35S | 29,605 | 15,805 | 2022-07-28 | 2022-12-24 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=35S/items.parquet) |
| 36N | 155,653 | 118,861 | 2022-07-01 | 2022-12-29 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=36N/items.parquet) |
| 36S | 38,153 | 12,667 | 2022-07-13 | 2022-11-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=36S/items.parquet) |
| 37N | 141,067 | 84,539 | 2022-07-02 | 2022-12-24 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=37N/items.parquet) |
| 37S | 1,258 | 1,258 | 2022-12-19 | 2022-12-19 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=37S/items.parquet) |
| 38N | 314,161 | 121,011 | 2022-07-08 | 2022-12-29 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=38N/items.parquet) |
| 39N | 292,879 | 122,627 | 2022-07-07 | 2022-12-17 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=39N/items.parquet) |
| 40N | 707,263 | 386,518 | 2022-07-04 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=40N/items.parquet) |
| 41N | 135,374 | 16,366 | 2022-08-13 | 2022-12-24 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=41N/items.parquet) |
| 42N | 133,060 | 37,846 | 2022-07-20 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=42N/items.parquet) |
| 43N | 171,240 | 165,061 | 2022-08-14 | 2022-12-26 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=43N/items.parquet) |
| 43S | 1,126 | 1,126 | 2022-07-10 | 2022-07-10 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=43S/items.parquet) |
| 44N | 199,625 | 179,050 | 2022-08-11 | 2022-12-25 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=44N/items.parquet) |
| 45N | 107,990 | 5,233 | 2022-10-15 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=45N/items.parquet) |
| 46N | 63,816 | 4,387 | 2022-08-20 | 2022-12-29 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=46N/items.parquet) |
| 47N | 56,888 | 25,565 | 2022-07-04 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=47N/items.parquet) |
| 48N | 37,683 | 11,703 | 2022-07-07 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=48N/items.parquet) |
| 49N | 24,830 | 22,654 | 2022-07-23 | 2022-12-23 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=49N/items.parquet) |
| 50N | 114,168 | 33,564 | 2022-07-08 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=50N/items.parquet) |
| 50S | 182,270 | 22,094 | 2022-08-14 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=50S/items.parquet) |
| 51N | 30,723 | 27,246 | 2022-08-04 | 2022-12-20 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=51N/items.parquet) |
| 51S | 34,516 | 3,508 | 2022-08-03 | 2022-12-29 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=51S/items.parquet) |
| 52N | 80,805 | 35,167 | 2022-07-03 | 2022-12-29 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=52N/items.parquet) |
| 52S | 2,428 | 2,428 | 2022-07-06 | 2022-10-23 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=52S/items.parquet) |
| 53N | 44,669 | 23,335 | 2022-08-07 | 2022-12-27 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=53N/items.parquet) |
| 53S | 13,096 | 4,424 | 2022-09-03 | 2022-11-08 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=53S/items.parquet) |
| 54N | 50,028 | 9,802 | 2022-07-08 | 2022-12-29 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=54N/items.parquet) |
| 54S | 71,892 | 31,134 | 2022-07-07 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=54S/items.parquet) |
| 55N | 115,569 | 3,823 | 2022-07-21 | 2022-12-30 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=55N/items.parquet) |
| 55S | 50,917 | 27,612 | 2022-07-26 | 2022-12-27 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=55S/items.parquet) |
| 56S | 164,780 | 69,582 | 2022-07-07 | 2022-12-27 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=56S/items.parquet) |
| 57N | 163,625 | 7,504 | 2022-07-12 | 2022-11-26 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=57N/items.parquet) |
| 60S | 18,779 | 5,403 | 2022-07-21 | 2022-10-26 | [items.parquet](https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=60S/items.parquet) |

## Coverage map

`coverage.pmtiles` has two layers, both built from the index by
[`tools/build_coverage.py`](https://github.com/portolan-mirrors/satellogic-earthview/blob/main/tools/build_coverage.py). `cells` covers zooms
0 to 9: 1-degree cells to zoom 3 (1,076 cells), then 0.1-degree
cells (10,587 cells). Each cell has `tiles`, `locations`,
`coverage_pct`, `top_month` and `median_off_nadir`. `coverage_pct` is an estimate: each
location counts 384 by 384 m in the cell that holds its centre. A location across a cell
edge counts wholly on one side, and overlapping locations count twice, so a cell can pass
100. `locations` covers zooms 10 to 13, with one
polygon per location (2,967,002) and its `captures`, `first_date`,
`last_date`, `first_month` and `best_off_nadir`. Three styles read these: imaged share and
revisits (the default), month of acquisition, and off-nadir angle.

## Provenance

The publisher's [static STAC catalog](https://satellogic-earthview.s3.us-west-2.amazonaws.com/stac/catalog.json) has one catalog per day, and each day
catalog links its item JSON files. For the build now published, `tools/list_items.py` read
all 183 day catalogs on 2026-12-24 (the collection's `updated` time), and
they link 7,095,985 items, the rows of this index. The first build fetched every
item JSON with `tools/fetch_items.py`. By default a later sync fetches again only the items
of the zones whose item list changed, and reuses the other zones' partitions unchanged. A
maintainer can force a rebuild of named zones with the workflow's `force_zones` input, as
the [source repository's README](https://github.com/portolan-mirrors/satellogic-earthview#how-this-mirror-stays-current) explains. `tools/build_index.py` converted the items to STAC-GeoParquet with no change
to any value. It added the `bbox` covering column and split the rows by zone. The build
fails if an item has a field outside the expected schema, if an id repeats, or if the
partitions do not add up to the item count. For the first build, on 2026-12-24, a full
listing of the publisher's bucket (`tools/list_bucket.sh`, compared by
`tools/check_listing.py`) held exactly the 7,095,985 item JSON files the STAC linked, and the
two COGs and two PNGs of each. The weekly sync does not list the bucket again.

A third-party STAC-GeoParquet index of the same items exists at
`s3://satellogic-earthview-stac-geoparquet/` ([described here](https://tech.marksblogg.com/satellogic-open-data-feed.html)). It has
the same row count, but it is not from the publisher and its build is not documented, so
this catalog builds its own from the publisher's item JSON. The scripts are in the
[source repository](https://github.com/portolan-mirrors/satellogic-earthview).

This catalog hosts no imagery. Every COG and PNG link points at the publisher's bucket on
AWS.

## How this catalog stays current

A [weekly job](https://github.com/portolan-mirrors/satellogic-earthview/blob/main/.github/workflows/sync.yml) reads the publisher's root,
year and month catalogs and checks the ETag of every day catalog against the state of the
last sync, kept in the repository as `tools/upstream.json`. When nothing moved, it stops
there. When a day catalog is new or changed, it lists every item again and compares each
UTM zone's item hrefs. It rebuilds only the zones whose items changed, regenerates the
coverage map, the counts and this README, runs the same checks as a pull request, and
publishes the data before the metadata. A run that fails before the upload publishes
nothing. Either way a failed run opens an issue in the [source repository](https://github.com/portolan-mirrors/satellogic-earthview/issues). An item JSON edited in place under the same
href, with no change to its day catalog, is not detected.

## License and citation

CC BY 4.0, [legal code](https://creativecommons.org/licenses/by/4.0/legalcode). Attribute the data as "Satellogic EarthView, © Satellogic, CC BY 4.0". The
publisher's [dataset page](https://satellogic-earthview.s3.us-west-2.amazonaws.com/index.html) asks that publications cite the paper:

> Velázquez, D., Rodríguez, P., Alonso, S., Gonfaus, J. M., González, J., Richarte, G., Marín, J., Bengio, Y. and Lacoste, A. (2025). EarthView: A Large Scale Remote Sensing Dataset for Self-Supervision. 2025 IEEE/CVF Winter Conference on Applications of Computer Vision Workshops (WACVW).

Contact for this catalog: nissim@radiant.earth.
