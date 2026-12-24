#!/usr/bin/env python3
"""Build earthview/coverage.pmtiles from the tile index.

Two layers, so the map shows where EarthView has imagery at every zoom:

- `cells`: an aggregate grid. 1-degree cells for zooms 0-3, 0.1-degree cells
  for zooms 4-9. Each cell carries the tile and location counts in it, an
  estimate of the share of its area that EarthView locations cover, the month
  with the most tiles, and the median off-nadir angle of its tiles.

`coverage_pct` is an estimate: each distinct location counts 384 x 384 m in
the cell that holds its centre. A location across a cell edge counts wholly
on one side, and overlapping locations count twice, so a cell can exceed
100. It is a density, not a measured union of footprints.
- `locations`: one polygon per distinct 384 m location (`grid:code`), from
  zoom 10, with its capture count, first and last capture dates, and the
  lowest off-nadir angle among its captures.

Every value is an aggregate of index columns. Nothing comes from the pixels.

    python3 tools/build_coverage.py <data_dir> <work_dir>
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import duckdb

# A GitHub runner has 16 GB; tools/sync.py sets a lower limit there.
MEM = os.environ.get("EARTHVIEW_DUCKDB_MEMORY", "40GB")

data, work = Path(sys.argv[1]), Path(sys.argv[2])
work.mkdir(parents=True, exist_ok=True)
glob = f"{data}/earthview/index/zone=*/items.parquet"


def multihash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return "1220" + h.hexdigest()


def index_checksums() -> dict[str, str]:
    return {f.parent.name.split("=")[1]: multihash(f)
            for f in sorted((data / "earthview" / "index").glob("zone=*/items.parquet"))}


out = data / "earthview" / "coverage.pmtiles"
TILE_KM2 = 0.384 * 0.384  # one 384 x 384 px tile at 1 m GSD
CELLS = [(1.0, 0, 3), (0.1, 4, 9)]
LOC_MIN, LOC_MAX = 10, 13

# Taken before the read and checked after it, so a partition replaced while
# DuckDB reads cannot be recorded as the input.
before = index_checksums()
con = duckdb.connect()
con.execute(f"SET threads=16; SET memory_limit='{MEM}'; SET TimeZone = 'UTC'")
con.execute("INSTALL spatial; LOAD spatial")
con.execute(f"""
    CREATE TABLE tiles AS
    SELECT "grid:code" AS grid_code, geometry, datetime,
           "view:off_nadir" AS off_nadir,
           (bbox.xmin + bbox.xmax) / 2 AS lon, (bbox.ymin + bbox.ymax) / 2 AS lat
    FROM read_parquet('{glob}')
""")
con.execute("""
    CREATE TABLE locations AS
    SELECT grid_code, any_value(geometry) AS geometry, any_value(lon) AS lon,
           any_value(lat) AS lat, count(*) AS captures,
           strftime(min(datetime), '%Y-%m-%d') AS first_date,
           strftime(max(datetime), '%Y-%m-%d') AS last_date,
           strftime(min(datetime), '%Y-%m') AS first_month,
           round(min(off_nadir), 1) AS best_off_nadir
    FROM tiles GROUP BY grid_code
""")
con.execute("""
    CREATE TABLE extent AS
    SELECT min(ST_XMin(geometry)) ex0, min(ST_YMin(geometry)) ey0,
           max(ST_XMax(geometry)) ex1, max(ST_YMax(geometry)) ey1 FROM tiles
""")
# What this archive was built from, so compute_stats.py can refuse a
# coverage archive left over from an older index.
stats = {"locations": con.execute("SELECT count(*) FROM locations").fetchone()[0], "cells": {},
         "tiles": con.execute("SELECT count(*) FROM tiles").fetchone()[0],
         "index_checksums": before}
if index_checksums() != before:
    raise SystemExit("a partition changed while the coverage read the index; run again")


def write(path: Path, sql: str, layer: str, zmin: int, zmax: int) -> int:
    """Write the query's rows as GeoJSONSeq with tippecanoe zoom hints."""
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    n = 0
    with path.open("w") as f:
        while batch := cur.fetchmany(100_000):
            for row in batch:
                rec = dict(zip(names, row))
                geom = json.loads(rec.pop("geojson"))
                f.write(json.dumps({
                    "type": "Feature",
                    "tippecanoe": {"layer": layer, "minzoom": zmin, "maxzoom": zmax},
                    "properties": rec, "geometry": geom,
                }, separators=(",", ":")) + "\n")
                n += 1
    return n


files = []
for deg, zmin, zmax in CELLS:
    p = work / f"cells-{deg}.geojsons"
    n = write(p, f"""
        WITH c AS (
            SELECT floor(lon / {deg}::DOUBLE) * {deg}::DOUBLE AS x0, floor(lat / {deg}::DOUBLE) * {deg}::DOUBLE AS y0,
                   count(*) AS tiles, count(DISTINCT grid_code) AS locations,
                   mode(strftime(datetime, '%Y-%m')) AS top_month,
                   round(median(off_nadir), 1) AS median_off_nadir
            FROM tiles GROUP BY 1, 2
        )
        SELECT {deg}::DOUBLE AS cell_deg, tiles, locations, top_month, median_off_nadir,
               -- spherical cell area, R = 6371.0088 km
               round(100 * locations * {TILE_KM2} / (
                   6371.0088::DOUBLE ^ 2 * radians({deg})
                   * abs(sin(radians(y0 + {deg})) - sin(radians(y0)))), 3) AS coverage_pct,
               -- clipped to the extent of the tiles, so the archive's bounds
               -- match the collection's bbox
               ST_AsGeoJSON(ST_MakeEnvelope(greatest(x0, e.ex0), greatest(y0, e.ey0),
                   least(x0 + {deg}, e.ex1), least(y0 + {deg}, e.ey1))) AS geojson
        FROM c, extent e ORDER BY y0, x0
    """, "cells", zmin, zmax)
    stats["cells"][str(deg)] = n
    files.append(p)
p = work / "locations.geojsons"
write(p, """
    SELECT grid_code, captures, first_date, last_date, first_month, best_off_nadir,
           ST_AsGeoJSON(geometry) AS geojson
    FROM locations ORDER BY lat, lon
""", "locations", LOC_MIN, LOC_MAX)
files.append(p)
print(json.dumps(stats), flush=True)

subprocess.run([
    "tippecanoe", "-q", "-o", str(out), "--force", "-Z0", f"-z{LOC_MAX}",
    "--no-tiny-polygon-reduction", "--no-simplification-of-shared-nodes",
    "--maximum-tile-bytes=2000000", "--no-feature-limit", "--detect-shared-borders",
    "-n", "Satellogic EarthView coverage",
    "-N", "Where EarthView tiles exist: aggregate cells (z0-9) and 384 m locations (z10-13)",
    "-A", "Imagery: Satellogic, CC BY 4.0",
    *map(str, files),
], check=True)
stats["pmtiles_checksum"] = multihash(out)
(data / "work-coverage-stats.json").write_text(json.dumps(stats))
for f in files:
    f.unlink()
print(out, out.stat().st_size)
