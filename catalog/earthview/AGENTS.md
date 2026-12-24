# AGENTS.md: Satellogic EarthView tile index

Read this before you query. Each claim here is quoted from a cited source, or comes from a
query you can rerun. The counts, extents and dates are in `collection.json`
(`table:row_count`, `extent`) and in [README.md](README.md). They are not repeated here.

## What a row is

One row is one publisher STAC item: one 384 by 384 pixel tile at 1 m, captured at one time.
The row holds the item's fields as Satellogic wrote them, and the URLs of the item's two
COGs in the publisher's bucket. This catalog hosts no imagery. To get pixels, read the COG
at `assets.analytic.href` (4-band TOA reflectance, UInt16) or `assets.visual.href` (3-band
RGB, Byte).

A location (`grid:code`) can have several rows, one per capture. Count locations with
`count(DISTINCT "grid:code")`, not `count(*)`.

## Where the files are

| What | URL |
|---|---|
| Every partition, for DuckDB, GDAL or fsspec | `s3://us-west-2.opendata.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=*/items.parquet` |
| One partition, over HTTPS | `https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=<ZONE>/items.parquet` |
| Coverage tiles | `https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/coverage.pmtiles` |
| The COGs | `https://satellogic-earthview.s3.us-west-2.amazonaws.com/data/tif/...`, from the `assets` column |

The glob is the bulk path. HTTPS cannot list files, so a glob over `https://` fails. Use the
`s3://` form with `s3_region = 'us-west-2'`. Both buckets allow anonymous reads. Zone values
have two digits and a hemisphere letter, such as `04N`, `11N` and `36S`. The list of zones is
the item list in `collection.json`.

## Recipes

Each query below ran against the published files.

Tiles per UTM zone, which is also the check that the index is complete:

```sql
INSTALL httpfs; LOAD httpfs;
SET s3_region = 'us-west-2';
SELECT zone, count(*) AS tiles, count(DISTINCT "grid:code") AS locations
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=*/items.parquet',
                  hive_partitioning = true)
GROUP BY zone ORDER BY tiles DESC;
```

Tiles in an area, across every zone. The `bbox` filter skips row groups, and the zone filter
skips whole files, so add it when you know the zone:

```sql
INSTALL httpfs; LOAD httpfs;
SET s3_region = 'us-west-2';
SELECT id, zone, datetime, "view:off_nadir", assets.analytic.href AS toa_cog
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=*/items.parquet',
                  hive_partitioning = true)
WHERE zone = '11N'
  AND bbox.xmin > -119.40 AND bbox.xmax < -119.30
  AND bbox.ymin > 40.60 AND bbox.ymax < 40.70
ORDER BY datetime
LIMIT 10;
```

Locations with the most captures in one zone, for change studies:

```sql
INSTALL httpfs; LOAD httpfs;
SET TimeZone = 'UTC';
SELECT "grid:code", count(*) AS captures,
       min(datetime)::DATE AS first, max(datetime)::DATE AS last
FROM read_parquet('https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=11N/items.parquet')
GROUP BY "grid:code"
ORDER BY captures DESC, "grid:code"
LIMIT 5;
```

Near-vertical views in high sun, per month. These are often the cleanest tiles for training:

```sql
INSTALL httpfs; LOAD httpfs;
SET TimeZone = 'UTC';
SELECT strftime(datetime, '%Y-%m') AS month, count(*) AS tiles
FROM read_parquet('https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=40N/items.parquet')
WHERE "view:off_nadir" < 10 AND "view:sun_elevation" > 45
GROUP BY month ORDER BY month;
```

Read the pixels of one tile. The COG is in the UTM CRS of its zone (`proj:epsg`):

```python
import duckdb
import rasterio

con = duckdb.connect()
con.execute("INSTALL httpfs; LOAD httpfs")
href, epsg = con.execute("""
    SELECT assets.analytic.href, "proj:epsg"
    FROM read_parquet('https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=11N/items.parquet')
    LIMIT 1
""").fetchone()
with rasterio.open(href) as src:
    nir = src.read(4, masked=True)  # nodata 0 is masked out of the mean
    print(src.count, src.dtypes[0], src.crs.to_epsg() == int(epsg), nir.mean())
```

The `locations` layer of `coverage.pmtiles` holds these attributes per location, built the
same way in `tools/build_coverage.py` (which adds `first_month` and the footprint). This
shows five locations of one zone:

```sql
INSTALL httpfs; LOAD httpfs;
SET TimeZone = 'UTC';
SELECT "grid:code" AS grid_code, count(*) AS captures,
       strftime(min(datetime), '%Y-%m-%d') AS first_date,
       strftime(max(datetime), '%Y-%m-%d') AS last_date,
       round(min("view:off_nadir"), 1) AS best_off_nadir
FROM read_parquet('https://data.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=04N/items.parquet')
GROUP BY "grid:code"
ORDER BY captures DESC, grid_code
LIMIT 5;
```

## Quirks that produce silently wrong answers

- **Quote the column names with colons.** `"view:off_nadir"`, `"grid:code"`, `"proj:epsg"`.
  Unquoted, DuckDB parses `view:off_nadir` as an alias `view` for a column `off_nadir`, and
  fails with "Referenced column "off_nadir" not found".
- **`zone` is not in the files.** It comes from the path. Pass `hive_partitioning = true` to
  get it from the glob. A query on one partition over HTTPS has no `zone` column; read the
  zone from the first part of `grid:code` instead.
- **`proj:epsg` is a string,** for example `'32611'`. Compare it with a string or cast it.
- **Two CRSs.** `geometry` and `bbox` are OGC:CRS84 longitude and latitude. The COGs are in
  the UTM zone in `proj:epsg`, and `proj:transform` is in UTM metres. Do not mix them.
- **`assets.visual.eo:bands` is wrong.** The publisher lists four bands, including NIR, for
  the visual COG. The visual COGs hold three Byte bands (red, green, blue). Take NIR from
  `analytic`, band 4. See `docs/cogeo-validation.md` in the source repository.
- **No reflectance scale.** `analytic` is UInt16 top-of-atmosphere reflectance, and no
  publisher document gives the factor to convert it. Nodata is 0 in both COGs. Do not average
  zeros into a statistic.
- **Revisits and overlaps inflate counts.** A location can appear many times, and the
  publisher says that "a small number of regions present overlaps". Deduplicate on
  `grid:code` and allow for overlap before you report area.
- **Coverage is not a sample of the Earth.** The [paper](https://arxiv.org/abs/2501.08111)
  says the 2022 captures were made "on demand by multiple customers". Do not read the map as
  where land cover is typical.
- **Times are UTC.** `datetime` is a timestamp with time zone. The date in `id` and in the
  publisher's `date=` path is the UTC date, which can differ from the local date.

<!-- Claim: gsd is 1 m, the shape is 384 x 384, and the licence is CC-BY-4.0 in every row. Rows disprove it.
SELECT id FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=*/items.parquet')
WHERE gsd IS DISTINCT FROM 1.0 OR "proj:shape"::VARCHAR IS DISTINCT FROM '[384, 384]'
   OR license IS DISTINCT FROM 'CC-BY-4.0' LIMIT 5
-->
<!-- Claim: proj:epsg matches the zone in grid:code. Rows disprove it.
SELECT id FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/satellogic-earthview/earthview/index/zone=*/items.parquet')
WHERE "grid:code" IS NULL OR "proj:epsg" IS NULL
   OR "proj:epsg" IS DISTINCT FROM (CASE WHEN split_part("grid:code", '-', 1) LIKE '%N' THEN '326' ELSE '327' END)
                                   || left(split_part("grid:code", '-', 1), 2) LIMIT 5
-->

## Join keys

- `grid:code` is the location key. It equals `grid_code` in the `locations` layer of
  `coverage.pmtiles`. It is not unique in the index: one row per capture.
- `id` is unique, and it is the publisher's item id. The item JSON is the `self` link in
  `links`, and the asset file names start with `id`.
- No other collection in this catalog joins to this one.

## Related

- The publisher's [static STAC catalog](https://satellogic-earthview.s3.us-west-2.amazonaws.com/stac/catalog.json),
  organized by day. Every row here is one of its items.
- The publisher's [dataset page](https://satellogic-earthview.s3.us-west-2.amazonaws.com/index.html)
  and [example notebooks](https://github.com/satellogic/satellogic-earthview).
- The [EarthView paper](https://arxiv.org/abs/2501.08111). It also describes the Sentinel-1,
  Sentinel-2 and NEON parts of EarthView, which are on Hugging Face and not in this catalog.
- How the index was built: `tools/fetch_items.py`, `tools/build_index.py` and
  `tools/compute_stats.py` in the [source repository](https://github.com/portolan-mirrors/satellogic-earthview).
