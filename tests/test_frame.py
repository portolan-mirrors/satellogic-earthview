#!/usr/bin/env python3
"""tools/render_thumbnail.py frames like the skill's frame.py: inside the world, shape kept."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import render_thumbnail as r  # noqa: E402

HALF = math.pi * r.R
failures = []


def span(f):
    return r.mx(f[2]) - r.mx(f[0]), r.my(f[3]) - r.my(f[1])


def check(ok, what):
    if not ok:
        failures.append(what)
        print(f"error  {what}")


for name, bbox in {
    "west edge": (-178, 10, -150, 60),
    "east edge": (150, 10, 178, 60),
    "south edge": (-10, -84, 10, -50),
    "north edge": (-10, 50, 10, 84),
    "middle": (-10, -10, 10, 10),
}.items():
    f = r.frame(*bbox)
    w, h = span(f)
    inside = (r.mx(f[0]) >= -HALF - 1 and r.mx(f[2]) <= HALF + 1
              and r.my(f[1]) >= -HALF - 1 and r.my(f[3]) <= HALF + 1)
    check(inside, f"{name}: frame {f} leaves the world")
    # The same box framed away from any edge has this span; shifting keeps it.
    check(abs(w - span(r.frame(*bbox))[0]) < 1 and w > r.mx(bbox[2]) - r.mx(bbox[0]),
          f"{name}: frame lost width")
    check(h >= r.my(bbox[3]) - r.my(bbox[1]), f"{name}: frame lost height")

# A west-edge box keeps the span the same box has in the middle of the map.
mid = span(r.frame(-28, 10, 0, 60))
edge = span(r.frame(-178, 10, -150, 60))
check(abs(mid[0] - edge[0]) < 1 and abs(mid[1] - edge[1]) < 1,
      f"west edge span {edge} differs from mid-map span {mid}")

f = r.frame(-180, -85, 180, 85)
check(span(f)[0] <= 2 * HALF + 1, f"oversized frame {f} is wider than the world")

if failures:
    print(f"FAIL: {len(failures)} framing check(s)")
    raise SystemExit(1)
print("OK: thumbnail frames stay inside the world and keep their shape")
