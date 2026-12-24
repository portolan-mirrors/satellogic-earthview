#!/usr/bin/env python3
"""Run rashid's data pass against the staged bytes, before publishing.

Adapted from the portolan-migrate skill's reference tool. It builds a
throwaway tree: a copy of catalog/ with the staged index partitions and
coverage.pmtiles symlinked in, and the absolute bucket glob rewritten to a
local relative one. rashid then reads every partition footer and the
PMTiles header. It reports PTL-PRT-002 at /partition:glob because the glob
is relative. That one finding is expected; any other error fails the run.

    python3 tools/validate_with_data.py [data_dir]

data_dir defaults to the `data_dir` key in catalog.publish.yaml.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from publish import load_config  # noqa: E402

COLL = "earthview"


def main() -> int:
    config = load_config()
    data = Path(sys.argv[1]) if len(sys.argv) > 1 else (ROOT / config["data_dir"]).resolve()
    staged = data / COLL
    if not (staged / "index").is_dir():
        print(f"no staged index at {staged / 'index'}")
        return 1
    with tempfile.TemporaryDirectory(prefix="rashid-data-") as tmp:
        tree = Path(tmp) / "catalog"
        shutil.copytree(ROOT / config["publish_dir"], tree)
        (tree / COLL / "index").symlink_to((staged / "index").resolve())
        (tree / COLL / "coverage.pmtiles").symlink_to((staged / "coverage.pmtiles").resolve())
        path = tree / COLL / "collection.json"
        doc = json.loads(path.read_text())
        print(f"rewritten: partition:glob {doc['partition:glob']}")
        doc["partition:glob"] = "./index/zone=*/items.parquet"
        path.write_text(json.dumps(doc, indent=2) + "\n")
        result = subprocess.run(["rashid", "check", str(tree), "--data-scope", "all", "--json"],
                                capture_output=True, text=True)
        try:
            findings = json.loads(result.stdout)["findings"]
        except (ValueError, KeyError) as exc:
            print(result.stdout[-2000:], result.stderr[-2000:])
            print(f"invalid rashid JSON report: {exc}")
            return 1
        expected, other = [], []
        for f in findings:
            if (f["rule_id"] == "PTL-PRT-002" and f.get("json_pointer") == "/partition:glob"
                    and f["severity"] == "error"):
                expected.append(f)
            elif f["severity"] == "error":
                other.append(f)
        for f in findings:
            if f not in expected:
                print(f"{f['severity']:7} {f['rule_id']}  {f.get('path')}: {f.get('message')}")
        if len(expected) != 1:
            print("expected exactly one PTL-PRT-002 at the rewritten glob")
            return 1
        print(f"\n{len(other)} error(s) besides the expected relative-glob finding; "
              f"{sum(f['severity'] == 'warning' for f in findings)} warning(s)")
        return 1 if other else 0


if __name__ == "__main__":
    sys.exit(main())
