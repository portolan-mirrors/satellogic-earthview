#!/usr/bin/env python3
"""Bring the catalog up to date with the publisher's STAC, rebuilding only changed zones.

    python3 tools/sync.py [--probe-only | --dry-run] [--force-zones 11N,40N] [--port 13601]

`tools/upstream.json` is the state of the last sync: when the publisher's STAC
was read, the ETag of every day catalog, and per UTM zone the item count and a
SHA-256 of its sorted item hrefs. A run goes through these steps and stops at
the first that finds nothing to do.

1. Probe. Read the root, year and month catalogs (about ten small files) and
   send a HEAD request to each day catalog. If the set of day catalogs and
   every ETag match the state, nothing changed: exit 0 and write nothing.
   This costs about 200 requests and reads no item.
2. Diff. Some day catalog is new or changed, so read them all with
   tools/list_items.py and compare each zone's count and href hash with the
   state. The changed zones are the ones whose hash differs, plus new zones.
   A zone that disappears stops the run: removing a published partition needs
   a maintainer, because the uploaders never delete.
3. Rebuild. Fetch the item JSON of the changed zones only and build their
   partitions with tools/build_index.py. Download every other zone's published
   partition and check it against the checksum in tools/stats.json.
4. Regenerate the coverage tiles, tools/stats.json, the catalog, and the
   thumbnail (when a chiitiler server answers on --port; otherwise the
   previous thumbnail stays). Run the catalog gates and the documented
   queries against the rebuilt data.
5. Write tools/upstream.json. Publishing and committing are separate steps in
   .github/workflows/sync.yml, so a failed gate publishes nothing.

An item JSON the publisher edits in place, under the same href and in a day
catalog whose ETag does not move, is not detected. The day catalog is a static
file that lists hrefs only, so that edit leaves no signal short of re-reading
7.1 million items. --force-zones rebuilds the named zones anyway.

The work directory is the parent of `data_dir` in catalog.publish.yaml, so the
uploader and the documented-query test read what this script built. It needs
room for the whole index and the item shards of the changed zones.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
STATE = TOOLS / "upstream.json"
STATS = TOOLS / "stats.json"
PUBLIC = "https://data.source.coop/portolan-mirrors/satellogic-earthview"
PY = sys.executable


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.load(r)


def head_etag(url: str) -> str:
    req = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.headers["ETag"]


def children(doc: dict) -> list[str]:
    return [link["href"] for link in doc["links"] if link["rel"] == "child"]


def run(*args, **env) -> None:
    print("+", " ".join(str(a) for a in args), flush=True)
    subprocess.run([str(a) for a in args], check=True, cwd=ROOT,
                   env={**os.environ, **{k: str(v) for k, v in env.items()}})


def multihash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return "1220" + h.hexdigest()


def output(**kv) -> None:
    """Hand the result to the workflow, when there is one."""
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            for k, v in kv.items():
                f.write(f"{k}={v}\n")


def probe(state: dict) -> dict[str, str]:
    """ETag of every day catalog the publisher's STAC links now."""
    days = []
    for year in children(get(state["root"])):
        for month in children(get(year)):
            days += children(get(month))
    with ThreadPoolExecutor(max_workers=16) as pool:
        return dict(zip(days, pool.map(head_etag, days)))


def download(zone: str, dst: Path, checksum: str) -> None:
    url = f"{PUBLIC}/earthview/index/zone={zone}/items.parquet"
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp")
    with urllib.request.urlopen(url, timeout=600) as r, tmp.open("wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    if multihash(tmp) != checksum:
        tmp.unlink()
        raise SystemExit(f"zone {zone}: the published partition does not match tools/stats.json; "
                         "something other than this job wrote to the bucket")
    tmp.replace(dst)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--probe-only", action="store_true",
                    help="step 1 only: report whether any day catalog changed")
    ap.add_argument("--dry-run", action="store_true",
                    help="steps 1 and 2: report which zones changed, build nothing")
    ap.add_argument("--force-zones", default="", help="comma-separated zones to rebuild anyway")
    ap.add_argument("--port", type=int, default=13601, help="chiitiler port for the thumbnail")
    a = ap.parse_args()
    sys.path.insert(0, str(TOOLS))
    from publish import load_config
    data = (ROOT / load_config(ROOT / "catalog.publish.yaml")["data_dir"]).resolve()
    work = data.parent
    state = json.loads(STATE.read_text())
    forced = {z for z in a.force_zones.split(",") if z}

    # 1. Probe.
    etags = probe(state)
    added = sorted(set(etags) - set(state["etags"]))
    removed = sorted(set(state["etags"]) - set(etags))
    moved = sorted(u for u in etags if u in state["etags"] and etags[u] != state["etags"][u])
    print(f"probe: {len(etags)} day catalogs; {len(added)} new, {len(removed)} gone, "
          f"{len(moved)} with a new ETag")
    if not (added or removed or moved or forced):
        print("nothing changed upstream")
        output(changed="false")
        return 0
    if a.probe_only:
        output(changed="probe")
        return 0

    # 2. Diff.
    days = work / "stac-days"
    run(PY, TOOLS / "list_items.py", days)
    manifest = json.loads((days / "manifest.json").read_text())
    old, new = state["zones"], manifest["zones"]
    gone = sorted(set(old) - set(new))
    changed = sorted({z for z in new if old.get(z) != new[z]} | (forced & set(new)))
    print(f"diff: {len(changed)} zones to rebuild {changed}; {len(gone)} zones gone {gone}")
    if gone:
        raise SystemExit(f"zones {gone} are no longer in the publisher's STAC. Remove their "
                         "partitions from the bucket by hand, then rerun.")
    if a.dry_run:
        output(changed="dry-run")
        return 0
    if not changed:
        # Day catalogs were rewritten with the same items. Record the new ETags
        # so the next probe is quiet, and publish nothing.
        STATE.write_text(json.dumps(manifest, indent=1) + "\n")
        print("no zone changed; tools/upstream.json records the new ETags")
        output(changed="state-only")
        return 0

    # 3. Rebuild the changed zones; download the rest.
    index = data / "earthview" / "index"
    stats = json.loads(STATS.read_text())
    for d in ("sync-items", "sync-build", "sync-index", "build"):
        shutil.rmtree(work / d, ignore_errors=True)
    hrefs = [h for h in (days / "item_hrefs.txt").read_text().split()
             if h.split("/zone=")[1].split("/")[0] in changed]
    (work / "sync-hrefs.txt").write_text("\n".join(hrefs) + "\n")
    run(PY, TOOLS / "fetch_items.py", work / "sync-hrefs.txt", work / "sync-items")
    run(PY, TOOLS / "build_index.py", work / "sync-items", work / "sync-build",
        work / "sync-index", work / "sync-hrefs.txt")
    for z in new:
        dst = index / f"zone={z}" / "items.parquet"
        if z in changed:
            dst.parent.mkdir(parents=True, exist_ok=True)
            (work / "sync-index" / f"zone={z}" / "items.parquet").replace(dst)
        elif not (dst.exists() and multihash(dst) == stats["zones"][z]["file_checksum"]):
            print(f"zone {z}: downloading the published partition", flush=True)
            download(z, dst, stats["zones"][z]["file_checksum"])

    # 4. Regenerate and gate.
    run(PY, TOOLS / "build_coverage.py", data, work / "build")
    run(PY, TOOLS / "compute_stats.py", data, days)
    run(PY, TOOLS / "make_catalog.py")
    try:
        urllib.request.urlopen(f"http://localhost:{a.port}/health", timeout=5)
        up = True
    except OSError:
        up = False
    if up:
        try:
            run(PY, TOOLS / "render_thumbnail.py", data, "--port", a.port)
            run(PY, TOOLS / "make_catalog.py")
        except subprocess.CalledProcessError:
            print("thumbnail: the render failed its gate; the previous image stays")
    else:
        print(f"thumbnail: no chiitiler on port {a.port}; the previous image stays")
    run(PY, ROOT / "tests" / "run_all.py", CI_LIGHT=1)
    run(PY, ROOT / "tests" / "test_queries.py", EARTHVIEW_QUERY_LOCAL=1)

    # 5. Record the state this catalog now reflects.
    STATE.write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"rebuilt zones {changed}; publish with tools/upload_data.py, then tools/publish.py")
    output(changed="true", zones=",".join(changed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
