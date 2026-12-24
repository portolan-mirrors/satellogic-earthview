#!/usr/bin/env python3
"""Build the EarthView tile index: STAC-GeoParquet, one Hive partition per UTM zone.

Input: the publisher's item JSONs, fetched by tools/fetch_items.py into
NDJSON shards. Output: <out>/zone=<ZONE>/items.parquet, Hilbert-sorted,
GeoParquet 2.0 (native geometry statistics) with a bbox covering column, row groups of 49,152 rows.

Columns follow stac-geoparquet: item fields as columns, properties
flattened to top level, assets and links kept as structs. Values are as the
publisher wrote them. Nothing is recomputed.

    python3 tools/build_index.py <shard_dir> <work_dir> <out_dir> <item_hrefs.txt>

<out_dir> must be absent or empty, so no partition from an earlier build
survives. <item_hrefs.txt> is the list tools/list_items.py wrote: the build
fails unless the items' self links are exactly that list.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import duckdb

# A GitHub runner has 16 GB; tools/sync.py sets a lower limit there.
MEM = os.environ.get("EARTHVIEW_DUCKDB_MEMORY", "32GB")

PROPS = [
    "gsd", "proj:epsg", "platform", "grid:code", "satl:altitude",
    "satl:altitude_units", "satl:product_name", "view:azimuth",
    "view:off_nadir", "view:sun_azimuth", "view:sun_elevation", "license",
    "datetime", "providers", "proj:shape", "proj:transform",
]
BUCKET = "https://satellogic-earthview.s3.us-west-2.amazonaws.com"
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
# Every key the publisher's items may hold, at every depth. "num" and "str"
# are leaves; a list holds one element shape. json_group_structure merges the
# shapes of all items, so one pass finds any key outside this tree, and a
# leaf whose type varies between items comes back as JSON and fails too.
BAND = [{"name": "str", "common_name": "str"}]
ASSET = {"href": "str", "type": "str", "roles": ["str"]}
EXPECTED = {
    "id": "str", "type": "str", "stac_version": "str", "stac_extensions": ["str"],
    "bbox": ["num"],
    "geometry": {"type": "str", "coordinates": [[["num"]]]},
    "links": [{"rel": "str", "type": "str", "href": "str"}],
    "assets": {"analytic": {**ASSET, "eo:bands": BAND}, "visual": {**ASSET, "eo:bands": BAND},
               "preview": ASSET, "thumbnail": ASSET},
    "properties": {
        "gsd": "num", "proj:epsg": "str", "platform": "str", "grid:code": "str",
        "satl:altitude": "num", "satl:altitude_units": "str", "satl:product_name": "str",
        "view:azimuth": "num", "view:off_nadir": "num", "view:sun_azimuth": "num",
        "view:sun_elevation": "num", "license": "str", "datetime": "str",
        "providers": [{"name": "str", "roles": ["str"], "url": "str", "description": "str"}],
        "proj:shape": ["num"], "proj:transform": ["num"],
    },
}
NUM = {"DOUBLE", "UBIGINT", "BIGINT", "HUGEINT", "UHUGEINT"}


def structure_problems(seen, want, path="$") -> list[str]:
    """Paths where the merged structure of the items leaves the EXPECTED tree."""
    if isinstance(want, dict):
        if not isinstance(seen, dict):
            return [f"{path}: expected an object, found {seen}"]
        out = [f"{path}.{k}: unexpected key" for k in seen if k not in want]
        for k, sub in want.items():
            if k in seen:
                out += structure_problems(seen[k], sub, f"{path}.{k}")
        return out
    if isinstance(want, list):
        if not isinstance(seen, list):
            return [f"{path}: expected a list, found {seen}"]
        return structure_problems(seen[0], want[0], f"{path}[]") if seen else []
    ok = seen in NUM if want == "num" else seen == "VARCHAR"
    return [] if ok or seen == "NULL" else [f"{path}: expected {want}, found {seen}"]


def main(shards: Path, work: Path, out: Path, hrefs: Path) -> None:
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty; build into a fresh directory")
    work.mkdir(parents=True, exist_ok=True)
    db = work / "build.duckdb"
    db.unlink(missing_ok=True)
    con = duckdb.connect(str(db))
    con.execute(f"SET memory_limit='{MEM}'; SET threads=16; SET preserve_insertion_order=false")
    con.execute("SET TimeZone = 'UTC'")
    con.execute("INSTALL spatial; LOAD spatial")
    src = str(shards / "shard-*.ndjson.gz")

    # Guard 1: no key outside the schema at any depth, so the explicit schema
    # below drops nothing. One shard at a time: json_group_structure over all
    # 7 million items runs out of memory.
    problems = []
    for shard in sorted(shards.glob("shard-*.ndjson.gz")):
        seen = con.execute(f"""
            SELECT json_group_structure(j::JSON)
            FROM read_csv('{shard}', columns={{'j': 'VARCHAR'}}, delim=chr(1),
                          quote='', escape='', header=false)
        """).fetchone()[0]
        problems += [f"{shard.name}: {p}" for p in structure_problems(json.loads(seen), EXPECTED)]
        if len(problems) >= 50:
            break  # enough to report; the rest would only be discarded
    if problems:
        raise SystemExit("items outside the expected schema:\n" + "\n".join(problems[:50]))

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
    # Guard 2: the items are exactly the ones the day catalogs link.
    con.execute(f"""
        CREATE TABLE expected AS SELECT column0 AS href
        FROM read_csv('{hrefs}', header=false, columns={{'column0': 'VARCHAR'}})
    """)
    con.execute("""
        CREATE TABLE got AS
        SELECT list_filter(links, lambda l: l.rel = 'self')[1].href AS href FROM items
    """)
    missing, extra = con.execute("""
        SELECT (SELECT count(*) FROM (SELECT href FROM expected EXCEPT SELECT href FROM got)),
               (SELECT count(*) FROM (SELECT href FROM got EXCEPT SELECT href FROM expected))
    """).fetchone()
    if missing or extra or n[0] != con.execute("SELECT count(*) FROM expected").fetchone()[0]:
        raise SystemExit(f"items differ from {hrefs}: {missing} missing, {extra} unexpected")
    # Guard 3: the self href is the publisher's path for this item, built from
    # its zone, location and UTC date, and the four asset hrefs are exactly the
    # paths that layout gives. Literal comparison, no wildcards. COALESCE turns
    # a missing href into a failure.
    bad = con.execute(f"""
        WITH x AS (
            SELECT *, list_filter(links, lambda l: l.rel = 'self')[1].href AS self,
                   '{BUCKET}/data/' AS b,
                   'zone=' || zone || '/region=' || split_part("grid:code", '-', 2)
                     || '/date=' || strftime(datetime, '%Y-%m-%d') || '/' || id AS p
            FROM items
        )
        SELECT count(*) FROM x
        WHERE NOT COALESCE(
               self = b || 'json/' || p || '_metadata.json'
           AND assets.analytic.href = b || 'tif/' || p || '_TOA.tif'
           AND assets.visual.href = b || 'tif/' || p || '_VISUAL.tif'
           AND assets.preview.href = b || 'png/' || p || '_preview.png'
           AND assets.thumbnail.href = b || 'png/' || p || '_thumbnail.png',
           false)
    """).fetchone()[0]
    if bad:
        raise SystemExit(f"{bad} rows whose self or asset href is missing or differs from the "
                         "publisher's layout for that item")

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
    # Guard 4: the partitions on disk, and only they, hold every item.
    on_disk = con.execute(f"SELECT count(*) FROM read_parquet('{out}/zone=*/items.parquet')").fetchone()[0]
    if sum(counts.values()) != n[0] or on_disk != n[0]:
        raise SystemExit(f"partitions hold {sum(counts.values())} ({on_disk} on disk) of {n[0]} rows")
    (work / "zone_counts.json").write_text(json.dumps(counts, indent=1, sort_keys=True))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
