#!/usr/bin/env python3
"""List every item the publisher's static STAC links, from its day catalogs.

The publisher's STAC is root -> 2022 -> month -> day catalogs, and each day
catalog links its item JSON files. Writes <out_dir>/day-<date>.json for each
day, <out_dir>/item_hrefs.txt with one sorted href per line, and
<out_dir>/manifest.json: when the traversal ran, each day catalog's ETag,
and per UTM zone the item count and a SHA-256 of its sorted hrefs.
tools/sync.py compares that manifest with tools/upstream.json to find the
zones that changed.

A day file already in <out_dir> is reused only when the server answers 304
to a request with its recorded ETag, so a rerun reads only what changed.

    python3 tools/list_items.py <out_dir>
"""
import hashlib
import json
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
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


old = {}
if (out / "manifest.json").exists():
    old = json.loads((out / "manifest.json").read_text()).get("etags", {})
etags = {}


def day_file(u: str) -> Path:
    return out / f"day-{u.rstrip('/').split('/')[-2]}.json"


def fetch_day(url: str) -> list[str]:
    path = day_file(url)
    req = urllib.request.Request(url)
    if path.exists() and url in old:
        req.add_header("If-None-Match", old[url])
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            body = r.read()
            etags[url] = r.headers["ETag"]
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(body)
        tmp.replace(path)
    except urllib.error.HTTPError as e:
        if e.code != 304:
            raise
        etags[url] = old[url]
    doc = json.loads(path.read_text())
    return [link["href"] for link in doc["links"] if link["rel"] == "item"]


listed = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
with ThreadPoolExecutor(max_workers=16) as pool:
    hrefs = [h for day in pool.map(fetch_day, days) for h in day]
if len(hrefs) != len(set(hrefs)):
    raise SystemExit("an item is linked from more than one day catalog")
hrefs.sort()
# A day file that an earlier traversal recorded and the STAC no longer links
# goes. Only files the previous manifest names are removed.
for u in set(old) - set(days):
    day_file(u).unlink(missing_ok=True)
zones = defaultdict(list)
for h in hrefs:
    zones[h.split("/zone=")[1].split("/")[0]].append(h)
(out / "item_hrefs.txt").write_text("\n".join(hrefs) + "\n")
(out / "manifest.json").write_text(json.dumps({
    "root": ROOT_URL, "listed": listed, "day_catalogs": len(days), "items": len(hrefs),
    "etags": dict(sorted(etags.items())),
    "zones": {z: {"items": len(v), "sha256": hashlib.sha256("\n".join(v).encode()).hexdigest()}
              for z, v in sorted(zones.items())},
}, indent=1) + "\n")
print(f"{len(days)} day catalogs, {len(hrefs):,} items, {len(zones)} zones")
