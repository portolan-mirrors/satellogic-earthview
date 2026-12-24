# AGENTS.md: Satellogic EarthView

This catalog indexes [Satellogic EarthView](https://registry.opendata.aws/satellogic-earthview/),
1 m multispectral satellite tiles from July to December 2022. Satellogic released them under
CC BY 4.0. The root is `https://data.source.coop/portolan-mirrors/satellogic-earthview/catalog.json`.

## What is here

One collection, [`earthview`](earthview/collection.json): a STAC-GeoParquet index with one row
per tile, split into one Hive partition per UTM zone, and a coverage map as PMTiles. Each
zone's partition is an item of the collection. The imagery is not copied. Each row links the
two COGs of its tile in Satellogic's own bucket, `s3://satellogic-earthview` in `us-west-2`.

Read [earthview/AGENTS.md](earthview/AGENTS.md) next. It has the queries, the column quirks
and the join keys.

## How to start

- To query tiles: read `partition:glob` in `earthview/collection.json` and open it with
  DuckDB, as `earthview/AGENTS.md` shows.
- To get pixels: query the index for `assets.analytic.href` or `assets.visual.href`, then open
  that COG. Do not walk the publisher's bucket or its day-by-day STAC to find tiles. The index
  holds every item they hold.
- To see coverage: the collection's default style draws `earthview/coverage.pmtiles`.

## Structure

Structural links are relative. The root and the collection also carry an absolute `self`
link. The `vcs` link names the repository that generates this catalog, and `issues` its issue
tracker.
