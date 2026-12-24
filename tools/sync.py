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
   a maintainer, because the uploaders never delete. After deleting it, rerun
   with --accept-removed-zones.
3. Rebuild. Fetch the item JSON of the changed zones only and build their
   partitions with tools/build_index.py. Download every other zone's published
   partition and check it against the checksum in tools/stats.json.
4. Regenerate the coverage tiles, tools/stats.json, the catalog, and the
   thumbnail (when a chiitiler server answers on --port; otherwise the
   previous thumbnail stays). Run the catalog gates and the documented
   queries against the rebuilt data.
5. Hard-link the rebuilt partitions and the coverage tiles into a new
   <work>/changed-XXXX directory, for an upload with --force, and write tools/upstream.json.
   Publishing and committing are separate steps in .github/workflows/sync.yml,
   so a failed gate publishes nothing. A failure during or after the upload
   can leave the bucket ahead of git; see "How this mirror stays current" in
   README.md for the recovery.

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
import tempfile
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


def parse_zones(text: str) -> set[str]:
    """--force-zones and --accept-removed-zones: comma-separated, spaces allowed."""
    zones = {z.strip().upper() for z in text.split(",") if z.strip()}
    bad = sorted(z for z in zones if not (len(z) == 3 and z[:2].isdigit() and z[2] in "NS"))
    if bad:
        raise SystemExit(f"not a UTM zone like 11N or 43S: {bad}")
    return zones


def thumbnail(data: Path, port: int) -> None:
    try:
        urllib.request.urlopen(f"http://localhost:{port}/health", timeout=5)
    except OSError:
        print(f"thumbnail: no chiitiler on port {port}; the previous image stays")
        return
    try:
        run(PY, TOOLS / "render_thumbnail.py", data, "--port", port)
    except subprocess.CalledProcessError:
        print("thumbnail: the render failed its gate; the previous image stays")
        return
    # The new image needs its size and checksum in the metadata. A failure
    # here is not a thumbnail problem, so it stops the run.
    run(PY, TOOLS / "make_catalog.py")


def stage_changed(data: Path, work: Path, zones: list[str]) -> Path:
    """Hard-link what this run rebuilt into its own tree, for a forced upload.

    The uploader skips a multipart object whose size matches, so a rebuilt
    file of unchanged size would not upload. The workflow uploads this tree
    with --force instead: every file in it is new, and nothing else is in it.
    """
    changed_dir = Path(tempfile.mkdtemp(prefix="changed-", dir=work))
    rel = [Path("earthview/coverage.pmtiles")] + [
        Path(f"earthview/index/zone={z}/items.parquet") for z in zones]
    for r in rel:
        (changed_dir / r).parent.mkdir(parents=True, exist_ok=True)
        os.link(data / r, changed_dir / r)
    return changed_dir


def main(argv: list[str] | None = None, data: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--probe-only", action="store_true",
                    help="step 1 only: report whether any day catalog changed")
    ap.add_argument("--dry-run", action="store_true",
                    help="steps 1 and 2: report which zones changed, build nothing")
    ap.add_argument("--force-zones", default="", help="comma-separated zones to rebuild anyway")
    ap.add_argument("--accept-removed-zones", default="",
                    help="zones that left the publisher's STAC and whose partitions the "
                         "maintainer has already deleted from the bucket")
    ap.add_argument("--port", type=int, default=13601, help="chiitiler port for the thumbnail")
    a = ap.parse_args(argv)
    if data is None:
        sys.path.insert(0, str(TOOLS))
        from publish import load_config
        data = (ROOT / load_config(ROOT / "catalog.publish.yaml")["data_dir"]).resolve()
    work = data.parent
    state = json.loads(STATE.read_text())
    forced = parse_zones(a.force_zones)
    accepted = parse_zones(a.accept_removed_zones)

    # 1. Probe.
    etags = probe(state)
    added = sorted(set(etags) - set(state["etags"]))
    removed = sorted(set(state["etags"]) - set(etags))
    moved = sorted(u for u in etags if u in state["etags"] and etags[u] != state["etags"][u])
    print(f"probe: {len(etags)} day catalogs; {len(added)} new, {len(removed)} gone, "
          f"{len(moved)} with a new ETag")
    if not (added or removed or moved or forced or accepted):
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
    # Checked against what the publisher links now, so a zone added by a run
    # that failed to commit can be forced, and a vanished zone cannot.
    unknown = sorted(forced - set(new))
    if unknown:
        raise SystemExit(f"--force-zones names zones the publisher's STAC does not hold: {unknown}")
    # An accepted zone that is back upstream is rebuilt: its partition was
    # deleted by hand on the strength of the removal.
    changed = sorted({z for z in new if old.get(z) != new[z]} | forced | (accepted & set(new)))
    print(f"diff: {len(changed)} zones to rebuild {changed}; {len(gone)} zones gone {gone}")
    if set(gone) - accepted:
        raise SystemExit(
            f"zones {sorted(set(gone) - accepted)} are no longer in the publisher's STAC. "
            "Follow 'How this mirror stays current' in README.md: first edit and merge "
            "every recipe in catalog/**/AGENTS.md that queries these zones (for 11N also "
            "coll_readme() and the 11N guard in main() of tools/make_catalog.py); then "
            "delete each zone's earthview/index/zone=<Z>/ and earthview/zone-<z>/ prefixes "
            "from the bucket and rerun with --accept-removed-zones naming them.")
    if a.dry_run:
        output(changed="dry-run")
        return 0
    stats = json.loads(STATS.read_text())
    if not (changed or gone) and manifest["day_catalogs"] == stats["day_catalogs"]:
        # Day catalogs were rewritten with the same items. Record the new ETags
        # so the next probe is quiet, and publish nothing.
        STATE.write_text(json.dumps(manifest, indent=1) + "\n")
        print("no zone changed; tools/upstream.json records the new ETags")
        output(changed="state-only")
        return 0
    # Otherwise a zone changed or went, or the day-catalog count the README
    # states moved. The last needs new metadata but no partition rebuild.

    # compute_stats.py rewrites tools/stats.json before the gates run. Keep the
    # last good copy, so a failed run leaves the next run's decisions as they were.
    good_stats = STATS.read_text()
    try:
        return rebuild(a, data, work, days, manifest, stats, changed, gone, new)
    except BaseException:
        STATS.write_text(good_stats)
        raise


def rebuild(a, data, work, days, manifest, stats, changed, gone, new) -> int:
    # 3. Rebuild the changed zones; download the rest.
    index = data / "earthview" / "index"
    # Its own directories only: the full rebuild in AGENTS.md uses <work>/build.
    for d in ("sync-items", "sync-build", "sync-index", "sync-coverage"):
        shutil.rmtree(work / d, ignore_errors=True)
    for z in gone:
        shutil.rmtree(index / f"zone={z}", ignore_errors=True)
    if changed:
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
    run(PY, TOOLS / "build_coverage.py", data, work / "sync-coverage")
    run(PY, TOOLS / "compute_stats.py", data, days)
    run(PY, TOOLS / "make_catalog.py")
    thumbnail(data, a.port)
    run(PY, ROOT / "tests" / "run_all.py", CI_LIGHT=1)
    run(PY, ROOT / "tests" / "test_queries.py", EARTHVIEW_QUERY_LOCAL=1)
    staged = stage_changed(data, work, changed)

    # 5. Record the state this catalog now reflects.
    STATE.write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"rebuilt zones {changed}; upload {staged} with --force, then publish")
    output(changed="true", zones=",".join(changed), changed_dir=str(staged))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
