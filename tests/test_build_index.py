#!/usr/bin/env python3
"""tools/build_index.py on a small synthetic fixture.

Three items in two zones, one location captured twice. The test checks that
nested values survive unchanged, that the partitions hold every item, and
that the build fails on a repeated id, on a key outside the schema at any
depth, on an item list that differs from the day catalogs, and on an output
directory that already holds partitions.

Needs duckdb and gpio (pip install duckdb, and uv tool install geoparquet-io). Fails when they are
absent, so a green run always means the build was exercised.

Run: python3 tests/test_build_index.py
"""
from __future__ import annotations

import copy
import gzip
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "tools" / "build_index.py"
BASE = "https://satellogic-earthview.s3.us-west-2.amazonaws.com/data"

try:
    import duckdb
except ImportError:
    raise SystemExit("error  duckdb is not installed: pip install duckdb, and uv tool install geoparquet-io")
if shutil.which("gpio") is None:
    raise SystemExit("error  gpio is not installed: pip install duckdb, and uv tool install geoparquet-io")


def item(zone: str, e: int, n: int, when: str, sat: str) -> dict:
    """One item shaped like the publisher's, for a 384 m tile at (e, n)."""
    d = f"{when[:4]}{when[5:7]}{when[8:10]}_{when[11:13]}{when[14:16]}{when[17:19]}"
    iid = f"{d}_SN{sat}_{zone}_{e}_{n}"
    loc = f"zone={zone}/region={e}_{n}/date={when[:10]}"
    lon, lat = -119.3 + (e % 7) * 0.01, 40.6 + (n % 5) * 0.01
    ring = [[lon, lat], [lon + 0.0045, lat], [lon + 0.0045, lat + 0.0035],
            [lon, lat + 0.0035], [lon, lat]]
    bands4 = [{"name": b, "common_name": b.lower()} for b in ("Red", "Green", "Blue", "NIR")]
    return {
        "id": iid, "type": "Feature",
        "properties": {
            "gsd": 1.0, "proj:epsg": "326" + zone[:2], "platform": f"newsat{sat}",
            "grid:code": f"{zone}-{e}_{n}", "satl:altitude": 495.9,
            "satl:altitude_units": "km", "satl:product_name": "L1", "view:azimuth": 98.5,
            "view:off_nadir": 19.0, "view:sun_azimuth": 145.4, "view:sun_elevation": 69.5,
            "license": "CC-BY-4.0", "datetime": when,
            "providers": [{"name": "Satellogic", "roles": ["producer"],
                           "url": "https://www.satellogic.com", "description": "x"}],
            "proj:shape": [384, 384],
            "proj:transform": [1.0, 0.0, float(e), 0.0, -1.0, float(n), 0.0, 0.0, 1.0],
        },
        "links": [{"rel": "self", "type": "application/geo+json",
                   "href": f"{BASE}/json/{loc}/{iid}_metadata.json"}],
        "stac_version": "1.0.0", "stac_extensions": ["https://example.invalid/view"],
        "assets": {
            "preview": {"href": f"{BASE}/png/{loc}/{iid}_preview.png", "type": "image/png",
                        "roles": ["overview"]},
            "visual": {"href": f"{BASE}/tif/{loc}/{iid}_VISUAL.tif", "type": "image/tiff",
                       "roles": ["data", "visual"], "eo:bands": bands4},
            "analytic": {"href": f"{BASE}/tif/{loc}/{iid}_TOA.tif", "type": "image/tiff",
                         "roles": ["data", "reflectance"], "eo:bands": bands4},
            "thumbnail": {"href": f"{BASE}/png/{loc}/{iid}_thumbnail.png", "type": "image/png",
                          "roles": ["thumbnail"]},
        },
        "bbox": [lon, lat, lon + 0.0045, lat + 0.0035],
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


GOOD = [
    item("11N", 302226, 4501997, "2022-07-01T19:11:18.753643+00:00", "27"),
    item("11N", 302226, 4501997, "2022-08-03T19:20:01.000000+00:00", "16"),
    item("36S", 500000, 6000000, "2022-12-30T08:00:00.000000+00:00", "9"),
]


def build(tmp: Path, items: list[dict], hrefs: list[str] | None = None,
          out: Path | None = None) -> subprocess.CompletedProcess:
    shards = tmp / "shards"
    shutil.rmtree(shards, ignore_errors=True)
    shards.mkdir()
    # One item per shard, so every check must read past the first shard.
    for i, it in enumerate(items):
        with gzip.open(shards / f"shard-{i:05d}.ndjson.gz", "wt") as f:
            f.write(json.dumps(it) + "\n")
    listed = tmp / "hrefs.txt"
    if hrefs is None:
        hrefs = [it["links"][0]["href"] for it in items]
    listed.write_text("\n".join(sorted(hrefs)) + "\n")
    out = out or Path(tempfile.mkdtemp(dir=tmp)) / "index"
    return subprocess.run([sys.executable, str(BUILD), str(shards), str(tmp / "work"),
                           str(out), str(listed)], capture_output=True, text=True)


errors: list[str] = []


def expect_failure(name: str, proc: subprocess.CompletedProcess, needle: str) -> None:
    if proc.returncode == 0 or needle not in proc.stdout + proc.stderr:
        errors.append(f"{name}: expected a failure naming {needle!r}, got "
                      f"exit {proc.returncode}: {(proc.stdout + proc.stderr)[-300:]}")


with tempfile.TemporaryDirectory() as t:
    tmp = Path(t)
    out = tmp / "good" / "index"
    proc = build(tmp, GOOD, out=out)
    if proc.returncode != 0:
        errors.append(f"good build failed: {(proc.stdout + proc.stderr)[-600:]}")
    else:
        con = duckdb.connect()
        rows = con.execute(f"""
            SELECT zone, id, "proj:epsg", assets.visual."eo:bands"[4].name,
                   "proj:transform"[3], datetime::VARCHAR
            FROM read_parquet('{out}/zone=*/items.parquet', hive_partitioning = true)
            ORDER BY id""").fetchall()
        if [r[0] for r in rows] != ["11N", "11N", "36S"]:
            errors.append(f"zones not as built: {rows}")
        if rows and rows[0][2:5] != ("32611", "NIR", 302226.0):
            errors.append(f"nested values changed: {rows[0]}")
        geo = json.loads(con.execute(f"""SELECT decode(value) FROM parquet_kv_metadata(
            '{out}/zone=11N/items.parquet') WHERE decode(key) = 'geo'""").fetchone()[0])
        if "covering" not in geo["columns"]["geometry"]:
            errors.append("no bbox covering column declared")
        expect_failure("output not empty", build(tmp, GOOD, out=out), "not empty")

    dup = GOOD + [copy.deepcopy(GOOD[0])]
    expect_failure("repeated id", build(tmp, dup), "duplicate")

    nested = copy.deepcopy(GOOD)
    nested[1]["assets"]["visual"]["file:size"] = 1
    expect_failure("nested key", build(tmp, nested), "$.assets.visual.file:size")
    # Only in the last of three shards, and named by its file.
    last = copy.deepcopy(GOOD)
    last[-1]["assets"]["analytic"]["file:size"] = 1
    expect_failure("nested key in the last shard", build(tmp, last),
                   f"shard-{len(GOOD) - 1:05d}.ndjson.gz: $.assets.analytic.file:size")

    deep = copy.deepcopy(GOOD)
    deep[2]["properties"]["providers"][0]["email"] = "x@example.invalid"
    expect_failure("key in a list element", build(tmp, deep), "providers[].email")

    expect_failure("item list differs",
                   build(tmp, GOOD, hrefs=[GOOD[0]["links"][0]["href"]]), "items differ")

    wrong = copy.deepcopy(GOOD)
    wrong[0]["assets"]["analytic"]["href"] = wrong[2]["assets"]["analytic"]["href"]
    expect_failure("asset of another item", build(tmp, wrong), "publisher's layout")

    suffix = copy.deepcopy(GOOD)
    href = suffix[0]["assets"]["analytic"]["href"]
    suffix[0]["assets"]["analytic"]["href"] = href.replace("_TOA.tif", "-TOA.tif")
    expect_failure("near-miss file name", build(tmp, suffix), "publisher's layout")

    gone = copy.deepcopy(GOOD)
    del gone[1]["assets"]["thumbnail"]["href"]
    expect_failure("missing asset href", build(tmp, gone), "publisher's layout")

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
print("OK: build_index.py keeps values, partitions every item, and rejects bad input")
