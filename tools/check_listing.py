#!/usr/bin/env python3
"""Compare a listing of the publisher's bucket with the items its STAC links.

    python3 tools/check_listing.py <listing_dir> <item_hrefs.txt>

Fails unless the bucket's item JSON keys are exactly the items the day
catalogs link, and every item has its TOA and VISUAL COG and its two PNGs.
"""
import gzip
import json
import sys
from pathlib import Path

listing, hrefs = Path(sys.argv[1]), Path(sys.argv[2])
BASE = "https://satellogic-earthview.s3.us-west-2.amazonaws.com/"
stac = {h.removeprefix(BASE) for h in hrefs.read_text().split()}
keys = {"json": set(), "png": set(), "tif": set()}
size = {"json": 0, "png": 0, "tif": 0}
for f in sorted(listing.glob("*-zone=*.tsv.gz")):
    kind = f.name.split("-", 1)[0]
    with gzip.open(f, "rt") as fh:
        for line in fh:
            b, k = line.rstrip("\n").split("\t", 1)
            keys[kind].add(k)
            size[kind] += int(b)

problems = []
if keys["json"] != stac:
    problems.append(f"json keys {len(keys['json'])} vs STAC items {len(stac)}; "
                    f"{len(keys['json'] - stac)} only in bucket, {len(stac - keys['json'])} only in STAC")
missing = 0
for k in stac:
    stem = k.removesuffix("_metadata.json")
    tif = stem.replace("data/json/", "data/tif/")
    png = stem.replace("data/json/", "data/png/")
    for need, kind in ((f"{tif}_TOA.tif", "tif"), (f"{tif}_VISUAL.tif", "tif"),
                       (f"{png}_preview.png", "png"), (f"{png}_thumbnail.png", "png")):
        if need not in keys[kind]:
            missing += 1
if missing:
    problems.append(f"{missing} expected COG or PNG objects missing")
extra = {k: len(v) - (2 * len(stac)) for k, v in keys.items() if k != "json"}
report = {"items": len(stac), "objects": {k: len(v) for k, v in keys.items()},
          "bytes": size, "extra_over_two_per_item": extra, "problems": problems}
print(json.dumps(report, indent=1))
sys.exit(1 if problems else 0)
