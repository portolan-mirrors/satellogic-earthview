#!/usr/bin/env python3
"""tools/render_thumbnail.py frames like the skill's frame.py: inside the world, shape kept.

Each edge case is compared with the same box moved, in Web Mercator, to
where no edge is near. Shifting keeps both projected spans; clipping would
shrink one of them.
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import render_thumbnail as r  # noqa: E402

HALF = math.pi * r.R
LAT_MAX = r.inv_my(HALF)
failures = []


def span(f):
    return r.mx(f[2]) - r.mx(f[0]), r.my(f[3]) - r.my(f[1])


def moved(bbox, dx, dy):
    """The bbox translated by dx, dy metres in Web Mercator."""
    w, s, e, n = bbox
    return (r.inv_mx(r.mx(w) + dx), r.inv_my(r.my(s) + dy),
            r.inv_mx(r.mx(e) + dx), r.inv_my(r.my(n) + dy))


def check(ok, what):
    if not ok:
        failures.append(what)
        print(f"error  {what}")


CASES = {
    # name: (bbox at the edge, translation in metres to the middle of the map)
    "west edge": ((-179, 10, -150, 40), (14e6, 0)),
    "east edge": ((150, 10, 179, 40), (-14e6, 0)),
    "south edge": ((-10, -85, 10, -70), (0, 14e6)),
    "north edge": ((-10, 70, 10, 85), (0, -14e6)),
}
for name, (bbox, (dx, dy)) in CASES.items():
    f = r.frame(*bbox)
    check(-180 - 1e-9 <= f[0] and f[2] <= 180 + 1e-9, f"{name}: longitudes {f} leave the world")
    check(-LAT_MAX - 1e-9 <= f[1] and f[3] <= LAT_MAX + 1e-9, f"{name}: latitudes {f} leave the world")
    want = span(r.frame(*moved(bbox, dx, dy)))
    got = span(f)
    check(abs(got[0] - want[0]) < 10 and abs(got[1] - want[1]) < 10,
          f"{name}: span {got} differs from the same box away from the edge {want}")
    # The case really reaches the edge, or it tests nothing.
    edge = {"west edge": abs(f[0] + 180), "east edge": abs(f[2] - 180),
            "south edge": abs(f[1] + LAT_MAX), "north edge": abs(f[3] - LAT_MAX)}[name]
    check(edge < 1e-6, f"{name}: the frame {f} does not touch the edge it tests")

f = r.frame(-180, -85, 180, 85)
check(abs(f[0] + 180) < 1e-6 and abs(f[2] - 180) < 1e-6, f"oversized frame longitudes {f}")
check(abs(f[1] + LAT_MAX) < 1e-6 and abs(f[3] - LAT_MAX) < 1e-6, f"oversized frame latitudes {f}")

if failures:
    print(f"FAIL: {len(failures)} framing check(s)")
    raise SystemExit(1)
print("OK: thumbnail frames stay inside the world and keep their shape")
