#!/usr/bin/env python3
"""List every item the publisher's static STAC links, from its day catalogs.

The publisher's STAC is root -> 2022 -> month -> day catalogs, and each day
catalog links its item JSON files. Writes <out_dir>/day-<date>.json for each
day, <out_dir>/item_hrefs.txt with one sorted href per line, and
<out_dir>/manifest.json with the counts of this traversal.

    python3 tools/list_items.py <out_dir>
"""
import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT_URL = "https://satellogic-earthview.s3.us-west-2.amazonaws.com/stac/catalog.json"
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.load(r)


def children(doc: dict) -> list[str]:
    return [link["href"] for link in doc["links"] if link["rel"] == "child"]


days = []
for year in children(get(ROOT_URL)):
    for month in children(get(year)):
        days += children(get(month))


def fetch_day(url: str) -> list[str]:
    path = out / f"day-{url.rstrip('/').split('/')[-2]}.json"
    if not path.exists():
        with urllib.request.urlopen(url, timeout=300) as r:
            path.write_bytes(r.read())
    doc = json.loads(path.read_text())
    return [link["href"] for link in doc["links"] if link["rel"] == "item"]


with ThreadPoolExecutor(max_workers=16) as pool:
    hrefs = [h for day in pool.map(fetch_day, days) for h in day]
if len(hrefs) != len(set(hrefs)):
    raise SystemExit("an item is linked from more than one day catalog")
(out / "item_hrefs.txt").write_text("\n".join(sorted(hrefs)) + "\n")
# What this traversal read. A cached day file from an earlier run that the
# STAC no longer links is not counted.
(out / "manifest.json").write_text(json.dumps(
    {"root": ROOT_URL, "day_catalogs": len(days), "items": len(hrefs)}, indent=1) + "\n")
print(f"{len(days)} day catalogs, {len(hrefs):,} items")
