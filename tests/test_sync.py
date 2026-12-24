#!/usr/bin/env python3
"""tools/sync.py decides and stages correctly, offline.

The network and every build step are stubbed. The checks cover what the
sync decides: a quiet probe does nothing, only changed zones are fetched,
unchanged partitions are reused or downloaded, a failed gate or a vanished
zone leaves tools/upstream.json as it was, and bad zone names are refused.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sync  # noqa: E402

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    if not ok:
        failures.append(what)
        print(f"error  {what}")


HREF = "https://example.test/data/json/zone={z}/region=1_2/date=2022-07-01/x{i}_metadata.json"
DAY = "https://example.test/stac/2022/07/01/catalog.json"


def zone_entry(z: str, n: int, tag: str = "") -> dict:
    return {"items": n, "sha256": f"{z}{n}{tag}"}


class Env:
    """A temporary work tree, state, stats and stubs for one sync run."""

    def __init__(self, tmp: Path, state_zones: dict, new_zones: dict, etag: str = '"a"',
                 day_catalogs: int = 1, fail_on: str | None = None):
        self.tmp, self.calls, self.fail_on = tmp, [], fail_on
        self.data = tmp / "work" / "publish"
        self.state_path, self.stats_path = tmp / "upstream.json", tmp / "stats.json"
        self.state = {"root": "https://example.test/stac/catalog.json", "day_catalogs": 1,
                      "etags": {DAY: '"a"'}, "zones": state_zones}
        self.state_path.write_text(json.dumps(self.state))
        self.stats_path.write_text(json.dumps({
            "day_catalogs": 1,
            "zones": {z: {"file_checksum": "1220" + hashlib.sha256(z.encode()).hexdigest()} for z in state_zones}}))
        self.manifest = {**self.state, "etags": {DAY: etag}, "zones": new_zones,
                         "day_catalogs": day_catalogs}
        self.downloads = []
        sync.STATE, sync.STATS = self.state_path, self.stats_path
        sync.probe = lambda state: {DAY: etag}
        sync.download = self.download
        sync.run = self.run
        sync.thumbnail = lambda data, port: None

    def download(self, z, dst, checksum):
        self.downloads.append(z)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(z.encode())

    def run(self, *args, **env):
        name = Path(str(args[1])).name
        self.calls.append(name)
        if name == self.fail_on:
            raise subprocess.CalledProcessError(1, name)
        work = self.data.parent
        if name == "list_items.py":
            days = Path(args[2])
            days.mkdir(parents=True, exist_ok=True)
            (days / "manifest.json").write_text(json.dumps(self.manifest))
            hrefs = [HREF.format(z=z, i=i) for z, v in self.manifest["zones"].items()
                     for i in range(v["items"])]
            (days / "item_hrefs.txt").write_text("\n".join(hrefs) + "\n")
        elif name == "fetch_items.py":
            self.fetched = Path(args[2]).read_text().split()
        elif name == "build_index.py":
            for h in self.fetched:
                z = h.split("/zone=")[1].split("/")[0]
                f = work / "sync-index" / f"zone={z}" / "items.parquet"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b"rebuilt " + z.encode())
        elif name == "compute_stats.py":
            # As the real script does: new stats before the gates run.
            st = json.loads(self.stats_path.read_text())
            self.stats_path.write_text(json.dumps({**st, "day_catalogs": 99}))
        elif name == "build_coverage.py":
            self.coverage_work = Path(args[3])
            f = self.data / "earthview" / "coverage.pmtiles"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"PMTiles")

    def go(self, *argv):
        out = Path(self.tmp) / "gh-output"
        out.write_text("")
        sync.os.environ["GITHUB_OUTPUT"] = str(out)
        try:
            code = sync.main(list(argv), data=self.data)
        finally:
            sync.os.environ.pop("GITHUB_OUTPUT")
        return code, dict(line.split("=", 1) for line in out.read_text().split())


def expect_exit(what: str, fn, needle: str) -> None:
    try:
        fn()
    except SystemExit as e:
        check(needle in str(e), f"{what}: expected {needle!r}, got {e}")
        return
    check(False, f"{what}: expected SystemExit")


def main() -> int:
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)

        # A quiet probe runs nothing and writes nothing.
        zones = {"11N": zone_entry("11N", 2), "43S": zone_entry("43S", 1)}
        (tmp / "quiet").mkdir()
        e = Env(tmp / "quiet", zones, zones)
        before = e.state_path.read_text()
        code, out = e.go()
        check(code == 0 and out.get("changed") == "false", f"quiet probe: {out}")
        check(e.calls == [], f"quiet probe ran {e.calls}")
        check(e.state_path.read_text() == before, "quiet probe wrote the state")

        # One zone changed: only it is fetched, the other is downloaded, and
        # the changed tree holds the rebuild and the coverage tiles only.
        (tmp / "one").mkdir()
        new = {"11N": zone_entry("11N", 3), "43S": zone_entry("43S", 1)}
        e = Env(tmp / "one", zones, new, etag='"b"')
        # The full rebuild's scratch directory is not the sync's to clear.
        keep = e.data.parent / "build" / "build.duckdb"
        keep.parent.mkdir(parents=True)
        keep.write_text("full rebuild")
        code, out = e.go()
        check(keep.exists(), "the sync cleared <work>/build")
        check(e.coverage_work.name == "sync-coverage", f"coverage built in {e.coverage_work}")
        check(out.get("changed") == "true" and out.get("zones") == "11N", f"one zone: {out}")
        check(all("zone=11N" in h for h in e.fetched) and len(e.fetched) == 3,
              f"one zone fetched {e.fetched}")
        check(e.downloads == ["43S"], f"one zone downloaded {e.downloads}")
        cdir = Path(out["changed_dir"])
        staged = sorted(p.relative_to(cdir).as_posix() for p in cdir.rglob("*") if p.is_file())
        check(staged == ["earthview/coverage.pmtiles", "earthview/index/zone=11N/items.parquet"],
              f"one zone staged {staged}")
        check(json.loads(e.state_path.read_text())["zones"] == new, "one zone state not written")

        # A partition already on disk with the recorded checksum is reused.
        e2 = Env(tmp / "one", zones, new, etag='"c"')
        e2.go()
        check(e2.downloads == [], f"reuse downloaded {e2.downloads}")

        # A failed gate leaves the state as it was.
        (tmp / "gate").mkdir()
        e = Env(tmp / "gate", zones, new, etag='"b"', fail_on="run_all.py")
        before = e.state_path.read_text()
        try:
            e.go()
            check(False, "failed gate: expected an error")
        except subprocess.CalledProcessError:
            pass
        check(e.state_path.read_text() == before, "failed gate wrote the state")
        check(json.loads(e.stats_path.read_text())["day_catalogs"] == 1,
              "failed gate kept the new stats")

        # ETags moved but no zone and no day count did: state only.
        (tmp / "etag").mkdir()
        e = Env(tmp / "etag", zones, zones, etag='"b"')
        code, out = e.go()
        check(out.get("changed") == "state-only", f"etag only: {out}")
        check("fetch_items.py" not in e.calls and "make_catalog.py" not in e.calls,
              f"etag only ran {e.calls}")

        # The day count moved with no zone: metadata rebuilt, nothing fetched.
        (tmp / "days").mkdir()
        e = Env(tmp / "days", zones, zones, etag='"b"', day_catalogs=2)
        code, out = e.go()
        check(out.get("changed") == "true" and out.get("zones") == "", f"day count: {out}")
        check("fetch_items.py" not in e.calls and "make_catalog.py" in e.calls,
              f"day count ran {e.calls}")

        # A vanished zone stops the run unless accepted.
        (tmp / "gone").mkdir()
        e = Env(tmp / "gone", zones, {"11N": zone_entry("11N", 2)}, etag='"b"')
        before = e.state_path.read_text()
        expect_exit("vanished zone", e.go, "--accept-removed-zones")
        check(e.state_path.read_text() == before, "vanished zone wrote the state")
        code, out = e.go("--accept-removed-zones", "43s")
        check(out.get("changed") == "true", f"accepted removal: {out}")

        # Zone names: spaces and case are fine, unknown or malformed are not.
        (tmp / "force").mkdir()
        e = Env(tmp / "force", zones, zones)
        code, out = e.go("--force-zones", "11n, 43S")
        check(out.get("zones") == "11N,43S", f"forced zones: {out}")
        expect_exit("unknown zone", lambda: e.go("--force-zones", "12N"), "does not hold")
        # A zone new upstream, absent from the recorded state, can be forced.
        (tmp / "newzone").mkdir()
        e = Env(tmp / "newzone", zones, {**zones, "12N": zone_entry("12N", 1)})
        code, out = e.go("--force-zones", "12N")
        check(out.get("zones") == "12N", f"new forced zone: {out}")
        expect_exit("malformed zone", lambda: e.go("--force-zones", "11X"), "not a UTM zone")

    if failures:
        print(f"FAIL: {len(failures)} sync check(s)")
        return 1
    print("OK: tools/sync.py probes, diffs, reuses and stages as documented")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
