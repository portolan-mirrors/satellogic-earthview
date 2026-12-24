#!/usr/bin/env python3
"""Each zone item's updated is when its partition last changed, across syncs."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from zone_times import zone_updated  # noqa: E402

failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print(f"error  {what}")


# Two successive syncs: 11N unchanged, 40N rebuilt with new bytes, 12N new.
first = {z: {"file_checksum": f"1220{z}", "updated": "2026-01-01T00:00:00Z"} for z in ("11N", "40N")}
second = {"11N": "122011N", "40N": "1220changed", "12N": "122012N"}
got = {z: zone_updated(first.get(z, {}), c, "2026-02-01T00:00:00Z") for z, c in second.items()}
check(got["11N"] == "2026-01-01T00:00:00Z", f"unchanged zone lost its time: {got['11N']}")
check(got["40N"] == "2026-02-01T00:00:00Z", f"rebuilt zone kept the old time: {got['40N']}")
check(got["12N"] == "2026-02-01T00:00:00Z", f"new zone: {got['12N']}")
check(zone_updated({"file_checksum": "x"}, "x", "t") == "t", "a previous entry with no time")

# The generated items carry the times in tools/stats.json.
stats = json.loads((ROOT / "tools" / "stats.json").read_text())
for z, d in stats["zones"].items():
    item = ROOT / "catalog" / "earthview" / f"zone-{z.lower()}" / f"zone-{z.lower()}.json"
    updated = json.loads(item.read_text())["properties"].get("updated")
    check(updated == d["updated"], f"{item.name}: updated {updated} is not {d['updated']}")

if failures:
    print(f"FAIL: {len(failures)} zone time check(s)")
    raise SystemExit(1)
print("OK: zone items carry when their partition last changed")
