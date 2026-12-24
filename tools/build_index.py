#!/usr/bin/env python3
"""Build the EarthView tile index: STAC-GeoParquet, one Hive partition per UTM zone.

Input: the publisher's item JSONs, fetched by tools/fetch_items.py into
NDJSON shards. Output: <out>/zone=<ZONE>/items.parquet, Hilbert-sorted,
GeoParquet 2.0 (native geometry statistics) with a bbox covering column, row groups of 49,152 rows.

Columns follow stac-geoparquet: item fields as columns, properties
flattened to top level, assets and links kept as structs. Values are as the
publisher wrote them. Nothing is recomputed.

    python3 tools/build_index.py <shard_dir> <work_dir> <out_dir>
"""
import json
import subprocess
import sys
from pathlib import Path

import duckdb

PROPS = [
    "gsd", "proj:epsg", "platform", "grid:code", "satl:altitude",
    "satl:altitude_units", "satl:product_name", "view:azimuth",
    "view:off_nadir", "view:sun_azimuth", "view:sun_elevation", "license",
    "datetime", "providers", "proj:shape", "proj:transform",
]
BANDS = 'STRUCT("name" VARCHAR, common_name VARCHAR)[]'
SCHEMA = {
    "id": "VARCHAR",
    "type": "VARCHAR",
    "properties": (
        'STRUCT(gsd DOUBLE, "proj:epsg" VARCHAR, platform VARCHAR, '
        '"grid:code" VARCHAR, "satl:altitude" DOUBLE, '
        '"satl:altitude_units" VARCHAR, "satl:product_name" VARCHAR, '
        '"view:azimuth" DOUBLE, "view:off_nadir" DOUBLE, '
        '"view:sun_azimuth" DOUBLE, "view:sun_elevation" DOUBLE, '
        'license VARCHAR, datetime TIMESTAMPTZ, '
        'providers STRUCT("name" VARCHAR, roles VARCHAR[], url VARCHAR, '
        'description VARCHAR)[], "proj:shape" BIGINT[], '
        '"proj:transform" DOUBLE[])'
    ),
    "links": 'STRUCT(rel VARCHAR, "type" VARCHAR, href VARCHAR)[]',
    "stac_version": "VARCHAR",
    "stac_extensions": "VARCHAR[]",
    "assets": (
        f'STRUCT(analytic STRUCT(href VARCHAR, "type" VARCHAR, roles VARCHAR[], "eo:bands" {BANDS}), '
        f'visual STRUCT(href VARCHAR, "type" VARCHAR, roles VARCHAR[], "eo:bands" {BANDS}), '
        'preview STRUCT(href VARCHAR, "type" VARCHAR, roles VARCHAR[]), '
        'thumbnail STRUCT(href VARCHAR, "type" VARCHAR, roles VARCHAR[]))'
    ),
    "bbox": "DOUBLE[]",
    "geometry": "JSON",
}
TOP_KEYS = set(SCHEMA)
PROP_KEYS = set(PROPS)
ASSET_KEYS = {"analytic", "visual", "preview", "thumbnail"}


def main(shards: Path, work: Path, out: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(work / "build.duckdb"))
    con.execute("SET memory_limit='32GB'; SET threads=16; SET preserve_insertion_order=false")
    con.execute("INSTALL spatial; LOAD spatial")
    src = str(shards / "shard-*.ndjson.gz")

    # Guard 1: no key outside the schema, so the explicit schema drops nothing.
    keys = con.execute(f"""
        SELECT list_distinct(flatten(list(json_keys(j)))),
               list_distinct(flatten(list(json_keys(j, '$.properties')))),
               list_distinct(flatten(list(json_keys(j, '$.assets'))))
        FROM read_csv('{src}', columns={{'j': 'VARCHAR'}}, delim=chr(1),
                      quote='', escape='', header=false)
    """).fetchone()
    extra = (set(keys[0]) - TOP_KEYS, set(keys[1]) - PROP_KEYS, set(keys[2]) - ASSET_KEYS)
    if any(extra):
        raise SystemExit(f"keys outside the schema: {extra}")

    cols = ", ".join(f"'{k}': '{v}'" for k, v in SCHEMA.items())
    props = ",\n".join(f'properties."{p}" AS "{p}"' for p in PROPS)
    con.execute(f"""
        CREATE OR REPLACE TABLE items AS
        SELECT
            "type", stac_version, stac_extensions, id,
            ST_GeomFromGeoJSON(geometry) AS geometry,
            struct_pack(xmin := bbox[1], ymin := bbox[2],
                        xmax := bbox[3], ymax := bbox[4]) AS bbox,
            links, assets,
            {props},
            split_part(properties."grid:code", '-', 1) AS zone
        FROM read_ndjson('{src}', columns={{{cols}}})
    """)
    n = con.execute("SELECT count(*), count(DISTINCT id) FROM items").fetchone()
    print(f"items: {n[0]:,} rows, {n[1]:,} distinct ids", flush=True)
    if n[0] != n[1]:
        raise SystemExit("duplicate item ids")
    # Guard 2: the zone in grid:code agrees with the zone in every href.
    bad = con.execute("""
        SELECT count(*) FROM items
        WHERE assets.analytic.href NOT LIKE '%/zone=' || zone || '/%'
           OR assets.visual.href NOT LIKE '%/zone=' || zone || '/%'
    """).fetchone()[0]
    if bad:
        raise SystemExit(f"{bad} rows whose href zone differs from grid:code")

    counts = {}
    for (zone,) in con.execute("SELECT DISTINCT zone FROM items ORDER BY 1").fetchall():
        part = out / f"zone={zone}"
        part.mkdir(parents=True, exist_ok=True)
        raw = work / f"raw-{zone}.parquet"
        con.execute(f"""
            COPY (SELECT * EXCLUDE (zone) FROM items WHERE zone = '{zone}')
            TO '{raw}' (FORMAT parquet, COMPRESSION zstd)
        """)
        dst = part / "items.parquet"
        subprocess.run(
            ["gpio", "sort", "hilbert", str(raw), str(dst), "--overwrite",
             "--geoparquet-version", "2.0", "--row-group-size", "49152",
             "--compression", "zstd"],
            check=True,
        )
        raw.unlink()
        rows = con.execute(f"SELECT count(*) FROM read_parquet('{dst}')").fetchone()[0]
        counts[zone] = rows
        print(f"zone {zone}: {rows:,}", flush=True)
    # Guard 3: partitions together hold every item.
    if sum(counts.values()) != n[0]:
        raise SystemExit(f"partitions hold {sum(counts.values())} of {n[0]} rows")
    (work / "zone_counts.json").write_text(json.dumps(counts, indent=1, sort_keys=True))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
