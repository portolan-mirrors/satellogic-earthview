#!/usr/bin/env python3
"""Measure the built index and write tools/stats.json.

Every number the generated READMEs and STAC metadata state comes from this
file, and every number in it comes from a query over the built partitions.

    python3 tools/compute_stats.py <data_dir> <stac_days_dir>

<stac_days_dir> is what tools/list_items.py wrote. Its manifest.json gives
`synced`, the `updated` time of the mirror (when the publisher's STAC was
read), and the day catalogs and items that traversal found. The coverage
build must have run first, because the catalog states its counts.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from zone_times import zone_updated  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
data = Path(sys.argv[1])
index = data / "earthview" / "index"
glob = f"{index}/zone=*/items.parquet"


def multihash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return "1220" + h.hexdigest()


# A GitHub runner has 16 GB; tools/sync.py sets a lower limit there.
MEM = os.environ.get("EARTHVIEW_DUCKDB_MEMORY", "32GB")
con = duckdb.connect()
con.execute(f"SET threads=16; SET memory_limit='{MEM}'; SET TimeZone = 'UTC'")
con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{glob}', hive_partitioning=true)")


def one(sql):
    return con.execute(sql).fetchone()


def rows(sql):
    return con.execute(sql).fetchall()


s = {}
s["items"], s["regions"] = one('SELECT count(*), count(DISTINCT "grid:code") FROM t')
s["captures"] = one("SELECT count(DISTINCT regexp_extract(id, '^(\\d{8}_\\d{6}_SN\\d+)', 1)) FROM t")[0]
s["acquisition_days"] = one("SELECT count(DISTINCT datetime::DATE) FROM t")[0]
start, end = one("SELECT min(datetime), max(datetime) FROM t")
s["start"], s["end"] = start.isoformat(), end.isoformat()
s["bbox"] = list(one("SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM t"))
rev = rows('SELECT n, count(*) FROM (SELECT count(*) n FROM t GROUP BY "grid:code") GROUP BY n ORDER BY n')
s["revisits"] = {str(n): c for n, c in rev}
s["regions_revisited"] = sum(c for n, c in rev if n >= 2)
s["max_captures_per_region"] = max(n for n, _ in rev)
s["platforms"] = dict(rows("SELECT platform, count(*) FROM t GROUP BY 1 ORDER BY 1"))
s["months"] = {str(m): c for m, c in rows("SELECT strftime(datetime, '%Y-%m'), count(*) FROM t GROUP BY 1 ORDER BY 1")}
s["product_names"] = dict(rows('SELECT "satl:product_name", count(*) FROM t GROUP BY 1'))
s["gsd"] = dict((str(k), v) for k, v in rows("SELECT gsd, count(*) FROM t GROUP BY 1"))
s["licenses"] = dict(rows("SELECT license, count(*) FROM t GROUP BY 1"))
s["shapes"] = dict((str(k), v) for k, v in rows('SELECT "proj:shape"::VARCHAR, count(*) FROM t GROUP BY 1'))
q = one('SELECT quantile_cont("view:off_nadir", [0.1, 0.5, 0.9]), max("view:off_nadir") FROM t')
s["off_nadir"] = {"p10": q[0][0], "p50": q[0][1], "p90": q[0][2], "max": q[1]}
q = one('SELECT quantile_cont("view:sun_elevation", [0.1, 0.5, 0.9]), min("view:sun_elevation") FROM t')
s["sun_elevation"] = {"p10": q[0][0], "p50": q[0][1], "p90": q[0][2], "min": q[1]}
s["nulls"] = dict(zip(
    ["off_nadir", "sun_elevation", "datetime", "geometry"],
    one('SELECT count(*) FILTER ("view:off_nadir" IS NULL), count(*) FILTER ("view:sun_elevation" IS NULL), '
        'count(*) FILTER (datetime IS NULL), count(*) FILTER (geometry IS NULL) FROM t'),
))

# Guards for what the docs say about id, grid:code and proj:transform.
bad = one(r"""
    SELECT count(*) FROM t
    WHERE NOT regexp_full_match(id, '\d{8}_\d{6}_SN\d+_' || replace("grid:code", '-', '_'))
       OR "proj:transform"[3] != split_part(split_part("grid:code", '-', 2), '_', 1)::DOUBLE
       OR "proj:transform"[6] != split_part(split_part("grid:code", '-', 2), '_', 2)::DOUBLE
       OR "grid:code" NOT LIKE zone || '-%'
       OR strftime(datetime, '%Y%m%d_%H%M%S') != left(id, 15)
""")[0]
if bad:
    raise SystemExit(f"{bad} rows break the documented id or grid:code pattern")

# Each zone's `updated` is when its partition last changed: kept from the
# previous stats when the file is byte-identical, else this build's time.
previous = {}
if (ROOT / "tools" / "stats.json").exists():
    previous = json.loads((ROOT / "tools" / "stats.json").read_text()).get("zones", {})
zones = {}
# What tools/list_items.py measured during its traversal.
manifest = json.loads((Path(sys.argv[2]) / "manifest.json").read_text())
s["day_catalogs"], s["linked_items"] = manifest["day_catalogs"], manifest["items"]
s["synced"] = manifest["listed"]
for z, n, r, x0, y0, x1, y1, t0, t1, epsg in rows("""
    SELECT zone, count(*), count(DISTINCT "grid:code"),
           min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax),
           min(datetime), max(datetime), list(DISTINCT "proj:epsg")
    FROM t GROUP BY zone ORDER BY zone"""):
    f = index / f"zone={z}" / "items.parquet"
    rg = one(f"SELECT count(DISTINCT row_group_id) FROM parquet_metadata('{f}')")[0]
    zones[z] = {
        "items": n, "regions": r, "bbox": [x0, y0, x1, y1],
        "start": t0.isoformat(), "end": t1.isoformat(), "epsg": sorted(epsg),
        "file_size": f.stat().st_size, "file_checksum": multihash(f), "row_groups": rg,
    }
    zones[z]["updated"] = zone_updated(previous.get(z, {}), zones[z]["file_checksum"], s["synced"])
s["zones"] = zones
s["index_bytes"] = sum(z["file_size"] for z in zones.values())

if s["linked_items"] != s["items"]:
    raise SystemExit(f"the day catalogs link {s['linked_items']} items; the index holds {s['items']}")
pm = data / "earthview" / "coverage.pmtiles"
cov = data / "work-coverage-stats.json"
if not (pm.exists() and cov.exists()):
    raise SystemExit("run tools/build_coverage.py first: coverage.pmtiles or its stats is missing")
cov_stats = json.loads(cov.read_text())
built_from = {"tiles": cov_stats.pop("tiles", None),
              "index_checksums": cov_stats.pop("index_checksums", None)}
if built_from != {"tiles": s["items"],
                  "index_checksums": {z: d["file_checksum"] for z, d in zones.items()}}:
    raise SystemExit("coverage.pmtiles was built from a different index; run tools/build_coverage.py again")
pm_checksum = multihash(pm)
if cov_stats.pop("pmtiles_checksum", None) != pm_checksum:
    raise SystemExit("coverage.pmtiles is not the archive its stats describe; run tools/build_coverage.py again")
s["pmtiles"] = {"file_size": pm.stat().st_size, "file_checksum": pm_checksum, **cov_stats}
if set(s["pmtiles"]) != {"file_size", "file_checksum", "locations", "cells"}:
    raise SystemExit(f"unexpected coverage stats: {sorted(s['pmtiles'])}")
if s["pmtiles"]["locations"] != s["regions"]:
    raise SystemExit("the coverage locations layer does not hold one polygon per location")

out = ROOT / "tools" / "stats.json"
out.write_text(json.dumps(s, indent=1, sort_keys=True, default=str) + "\n")
print(f"wrote {out}: {s['items']:,} items, {s['regions']:,} regions, {len(zones)} zones")
