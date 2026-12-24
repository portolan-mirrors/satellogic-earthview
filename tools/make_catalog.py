#!/usr/bin/env python3
"""Generate every STAC JSON file, style and README under catalog/.

Inputs: tools/stats.json (measured from the built data by
tools/compute_stats.py) and the constants below. The AGENTS.md files are
written by hand and are not touched here.

Run it twice: the second run must change nothing.

    python3 tools/make_catalog.py [--without-thumbnail]

catalog/earthview/thumbnail.png must exist, because the collection lists it.
`--without-thumbnail` leaves the asset out, for the first run, whose output
the thumbnail renderer reads.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "catalog"
STATS = json.loads((ROOT / "tools" / "stats.json").read_text())

SLUG = "satellogic-earthview"
PUBLIC = f"https://data.source.coop/portolan-mirrors/{SLUG}"
S3_BASE = f"s3://us-west-2.opendata.source.coop/portolan-mirrors/{SLUG}"
ABOUT = f"https://source.coop/portolan-mirrors/{SLUG}"
REPO = f"https://github.com/portolan-mirrors/{SLUG}"
BROWSER = "https://browser.portolan-sdi.org/#/external/"
CONTACT = "nissim@radiant.earth"
COLL = "earthview"
GLOB = f"{S3_BASE}/{COLL}/index/zone=*/items.parquet"

# Publisher sources, each cited where it is used.
UP_STAC = "https://satellogic-earthview.s3.us-west-2.amazonaws.com/stac/catalog.json"
UP_DOCS = "https://satellogic-earthview.s3.us-west-2.amazonaws.com/index.html"
UP_REGISTRY = "https://registry.opendata.aws/satellogic-earthview/"
UP_POST = ("https://satellogic.com/2024/05/01/satellogic-open-source-release-"
           "a-large-dataset-of-high-resolution-imagery-for-ai-model-training/")
UP_PAPER = "https://arxiv.org/abs/2501.08111"
UP_REPO = "https://github.com/satellogic/satellogic-earthview"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/legalcode"
THIRD_PARTY = "https://tech.marksblogg.com/satellogic-open-data-feed.html"
LICENSE_QUOTE = ("Satellogic data is released under a Creative Commons CC-BY 4.0 "
                 "license, allowing for commercial use of the data with attribution.")
ATTRIBUTION = "Satellogic EarthView, © Satellogic, CC BY 4.0"
CITATION = ("Velázquez, D., Rodríguez, P., Alonso, S., Gonfaus, J. M., González, J., "
            "Richarte, G., Marín, J., Bengio, Y. and Lacoste, A. (2025). EarthView: "
            "A Large Scale Remote Sensing Dataset for Self-Supervision. 2025 IEEE/CVF "
            "Winter Conference on Applications of Computer Vision Workshops (WACVW).")

EXT = {
    "portolan": "https://schemas.portolan-sdi.org/portolan/v0.3.0/schema.json",
    "contacts": "https://stac-extensions.github.io/contacts/v1.0.0/schema.json",
    "web-map-links": "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json",
    "table": "https://stac-extensions.github.io/table/v1.2.0/schema.json",
    "partition": "https://schemas.portolan-sdi.org/incubating/partition/v1.0.0/schema.json",
    "file": "https://stac-extensions.github.io/file/v2.1.0/schema.json",
}
PARQUET = "application/vnd.apache.parquet"
STYLE_TYPE = "application/vnd.mapbox.style+json"

S = STATS
N_ITEMS, N_REGIONS = S["items"], S["regions"]
ZONES = S["zones"]
SYNCED = S["synced"]
START, END = S["start"], S["end"]


def iso(ts: str) -> str:
    """An ISO timestamp from the stats, in UTC with a Z suffix."""
    return ts.replace("+00:00", "Z")


def n(x: int) -> str:
    return f"{x:,}"


def browser(path: str) -> str:
    return BROWSER + f"{PUBLIC}/{path}".removeprefix("https://")


def nav_links(path: str, title: str) -> list[dict]:
    """The four navigation links (catalog-navigation contract)."""
    return [
        {"rel": "alternate", "href": browser(path), "type": "text/html",
         "title": f"{title} in the Portolan data browser"},
        {"rel": "vcs", "href": REPO, "type": "text/html", "title": "Source repository"},
        {"rel": "issues", "href": f"{REPO}/issues", "type": "text/html", "title": "Issue tracker"},
        {"rel": "about", "href": ABOUT, "type": "text/html", "title": "Hosting page on Source Cooperative"},
    ]


def nav_line(path: str) -> str:
    return (f"[Open in data browser]({browser(path)}) · [Source repository]({REPO}) · "
            f"[Report a problem]({REPO}/issues) · [Hosting repository]({ABOUT})")


CONTACTS = [{
    "name": "Portolan Mirrors",
    "organization": "Portolan Mirrors",
    "emails": [{"value": CONTACT}],
    "links": [{"rel": "about", "href": ABOUT, "type": "text/html"}],
    "roles": ["host", "maintainer"],
}]

PROVIDERS = [
    {"name": "Satellogic", "roles": ["producer", "processor", "licensor"],
     "url": "https://www.satellogic.com",
     "description": "Captured the imagery with its satellites and published the COGs, "
                    "the item JSON and the static STAC catalog."},
    {"name": "Portolan Mirrors", "roles": ["host"], "url": ABOUT, "email": CONTACT,
     "description": "Maintains this catalog: the tile index, the coverage tiles, the "
                    "STAC metadata and the documentation. It hosts no imagery."},
]

# ---------------------------------------------------------------- columns

COLUMNS = [
    ("type", "string", "STAC object type. `Feature` in every row."),
    ("stac_version", "string", "STAC version the publisher wrote in the item JSON, `1.0.0`."),
    ("stac_extensions", "list<string>", "Schema URLs of the STAC extensions the publisher "
     "declared: projection v1.1.0, eo v1.1.0, view v1.0.0 and grid v1.1.0."),
    ("id", "string", "The publisher's item id, unique per row: "
     "`<YYYYMMDD>_<HHMMSS>_SN<n>_<zone>_<easting>_<northing>`. The date and time are the "
     "acquisition time in UTC, `SN<n>` names the satellite, and the rest repeats `grid:code`."),
    ("geometry", "geometry", "Footprint of the 384 by 384 m tile as a polygon in OGC:CRS84 "
     "longitude and latitude. The publisher reprojected it from the tile's UTM grid, so the "
     "square is slightly rotated."),
    ("bbox", "struct<xmin, ymin, xmax, ymax>", "Bounding box of `geometry`, in degrees. "
     "It is the GeoParquet covering column, so a filter on it skips row groups."),
    ("links", "list<struct<rel, type, href>>", "The publisher's links for the item: "
     "`self` (its item JSON in the publisher's bucket), `parent` (the day catalog) and "
     "`root` (the publisher's STAC root)."),
    ("assets", "struct", "The four assets of the item, as the publisher wrote them. "
     "`analytic` is the top-of-atmosphere (TOA) reflectance COG, 4 bands (red, green, blue, "
     "near-infrared) of UInt16. `visual` is the visual COG, 3 bands (red, green, blue) of "
     "Byte. `preview` is a 128 px PNG and `thumbnail` a 32 px PNG. Each has `href`, `type` "
     "and `roles`. The two COGs also have `eo:bands`. Read the hrefs from "
     "`assets.analytic.href` and `assets.visual.href`."),
    ("gsd", "double", "Ground sample distance in metres. `1.0` in every row."),
    ("proj:epsg", "string", "EPSG code of the tile's UTM zone, the CRS of both COGs, for "
     "example `32611` for zone 11N. The publisher wrote it as a string, not an integer."),
    ("platform", "string", "The Satellogic satellite that captured the tile, for example "
     "`newsat27`."),
    ("grid:code", "string", "The location: `<zone>-<easting>_<northing>`, the UTM zone and "
     "the upper-left corner of the 384 m tile in metres. Every revisit of a location has the "
     "same value, so it is the key for counting locations and revisits."),
    ("satl:altitude", "double", "Satellite altitude at capture, in the unit given by "
     "`satl:altitude_units`."),
    ("satl:altitude_units", "string", "Unit of `satl:altitude`. `km` in every row."),
    ("satl:product_name", "string", "Satellogic product name. `L1` in every row. The "
     "publisher's [dataset page](" + UP_DOCS + ") calls it \"Product name (Satellogic "
     "product)\" and defines it no further."),
    ("view:azimuth", "double", "Viewing azimuth angle in degrees, as the STAC view extension "
     "defines it."),
    ("view:off_nadir", "double", "Off-nadir angle in degrees: the angle between straight down "
     "and the satellite's line of sight. 0 is a vertical view."),
    ("view:sun_azimuth", "double", "Sun azimuth angle in degrees, clockwise from north."),
    ("view:sun_elevation", "double", "Sun elevation angle in degrees above the horizon."),
    ("license", "string", "SPDX licence id the publisher wrote in each item. `CC-BY-4.0` in "
     "every row."),
    ("datetime", "timestamp with time zone", "Acquisition time, UTC."),
    ("providers", "list<struct<name, roles, url, description>>", "The publisher's provider "
     "list: Satellogic (processor, producer, licensor) and Amazon Web Services (host)."),
    ("proj:shape", "list<int64>", "Raster size in pixels, rows then columns. `[384, 384]` in "
     "every row."),
    ("proj:transform", "list<double>", "Affine transform of the COGs in UTM metres, "
     "`[1, 0, easting, 0, -1, northing, 0, 0, 1]`."),
]

# ---------------------------------------------------------------- styles

MONTHS = sorted(S["months"])
MONTH_COLORS = ["#4e79a7", "#59a14f", "#edc948", "#f28e2b", "#e15759", "#b07aa1"]
CELL_LAYER = {"id": "cells", "source": "data", "source-layer": "cells", "maxzoom": 10}
LOC_LAYER = {"id": "locations", "source": "data", "source-layer": "locations", "minzoom": 10}


def readme_text(desc: str) -> str:
    """A STAC description in a README, without the pointer the README's banner already gives."""
    return desc.split(" Read [AGENTS.md](AGENTS.md)")[0]


def style(name: str, cell_color, loc_color) -> dict:
    return {
        "version": 8,
        "name": name,
        "sources": {"data": {"type": "vector", "url": "pmtiles://../coverage.pmtiles",
                             "attribution": ATTRIBUTION}},
        "layers": [
            {**CELL_LAYER, "type": "fill",
             "paint": {"fill-color": cell_color, "fill-opacity": 0.85,
                       "fill-outline-color": "rgba(0,0,0,0.15)"}},
            {**LOC_LAYER, "type": "fill",
             "paint": {"fill-color": loc_color, "fill-opacity": 0.85,
                       "fill-outline-color": "rgba(0,0,0,0.3)"}},
        ],
    }


def month_match(field: str) -> list:
    expr: list = ["match", ["get", field]]
    for m, c in zip(MONTHS, MONTH_COLORS):
        expr += [m, c]
    return expr + ["#bbbbbb"]


STYLES = {
    "coverage": ("Imaged share of the area, and revisits", style(
        "Imaged share of the area, and revisits",
        # Breaks from the measured spread: 1-degree cells (z0-3) have a median
        # near 2%, 0.1-degree cells (z4-9) near 34%.
        ["step", ["get", "coverage_pct"], "#c6dbef", 1, "#6baed6", 5, "#2171b5",
         20, "#08519c", 50, "#08306b"],
        ["step", ["get", "captures"], "#fdd49e", 2, "#fc8d59", 3, "#d7301f", 5, "#7f0000"],
    ), "Below zoom 10, cells are coloured by `coverage_pct`, an estimate of the percentage "
       "of the cell's area that EarthView locations cover. From zoom 10, each 384 m location "
       "is coloured by how many times it was captured."),
    "acquisition-month": ("Month of acquisition", style(
        "Month of acquisition", month_match("top_month"), month_match("first_month"),
    ), "Cells show the month with the most tiles. Locations show the month of their first "
       "capture."),
    "off-nadir": ("Off-nadir angle", style(
        "Off-nadir angle",
        ["step", ["get", "median_off_nadir"], "#1a9850", 5, "#91cf60", 10, "#d9ef8b",
         15, "#fee08b", 20, "#fc8d59", 25, "#d73027"],
        ["step", ["get", "best_off_nadir"], "#1a9850", 5, "#91cf60", 10, "#d9ef8b",
         15, "#fee08b", 20, "#fc8d59", 25, "#d73027"],
    ), "Cells show the median off-nadir angle of their tiles, in degrees. Locations show the "
       "lowest off-nadir angle among their captures."),
}
DEFAULT_STYLE = "coverage"

# ---------------------------------------------------------------- text

DESC_COLL = (
    f"An index of the {n(N_ITEMS)} image tiles in [Satellogic EarthView]({UP_REGISTRY}), "
    f"one row per tile, as a STAC-GeoParquet table. Each tile is a 384 by 384 m chip at "
    f"1 m resolution that Satellogic captured between {START[:10]} and {END[:10]}, over "
    f"{n(N_REGIONS)} distinct locations in {len(ZONES)} UTM zones. Each row links the "
    "tile's two cloud-optimized GeoTIFFs where they sit in the publisher's AWS bucket: "
    "the 4-band top-of-atmosphere reflectance image and the 3-band visual image. The "
    "index is split into one Hive partition per UTM zone. Query all of it at "
    f"`{GLOB}`. The coverage map shows where tiles exist. Read [AGENTS.md](AGENTS.md) "
    "for the column quirks and working queries."
)
DESC_ROOT = (
    f"A Portolan catalog of [Satellogic EarthView]({UP_REGISTRY}): {n(N_ITEMS)} "
    "high-resolution (1 m) multispectral satellite image tiles, captured from July to "
    "December 2022 and released by Satellogic under CC BY 4.0 for AI model training. The "
    "imagery stays in Satellogic's AWS bucket. This catalog adds a searchable tile index "
    "as GeoParquet and a coverage map. Read [AGENTS.md](AGENTS.md) before you query."
)

KEYWORDS = ["satellite imagery", "earth observation", "high resolution", "multispectral",
            "top-of-atmosphere reflectance", "machine learning", "self-supervised learning",
            "Satellogic", "EarthView", "COG", "STAC", "GeoParquet"]


def file_info(path: Path) -> dict:
    """file:size and file:checksum (sha256 multihash) of a local file."""
    data = path.read_bytes()
    return {"file:size": len(data), "file:checksum": "1220" + hashlib.sha256(data).hexdigest()}


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def zone_id(z: str) -> str:
    return f"zone-{z.lower()}"


def bbox_polygon(b: list[float]) -> dict:
    x0, y0, x1, y1 = b
    return {"type": "Polygon",
            "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def zone_name(z: str) -> str:
    return f"UTM zone {int(z[:-1])}{z[-1]}"


def make_items() -> list[dict]:
    # A zone the publisher dropped (tools/sync.py --accept-removed-zones)
    # loses its generated item here too, so no item points at a deleted file.
    # Only the generated item JSON goes, and its directory only if then empty.
    keep = {zone_id(z) for z in ZONES}
    for f in sorted((CATALOG / COLL).glob("zone-*/zone-*.json")):
        if f.parent.name in keep or f.stem != f.parent.name:
            continue
        m = re.fullmatch(r"zone-(0[1-9]|[1-5][0-9]|60)([ns])", f.stem, re.ASCII)
        if not m:
            continue
        try:
            doc = json.loads(f.read_text())
        except ValueError:
            continue
        assets = doc.get("assets") if isinstance(doc, dict) else None
        data = assets.get("data") if isinstance(assets, dict) else None
        if not isinstance(data, dict):
            continue
        data_href = data.get("href")
        zone = f.stem[5:].upper()
        if (doc.get("type") == "Feature" and doc.get("id") == f.stem
                and doc.get("collection") == COLL
                and data_href == f"../index/zone={zone}/items.parquet"):
            f.unlink()
            print(f"removed {f.relative_to(CATALOG)}: its zone is no longer in the index")
            if not any(f.parent.iterdir()):
                f.parent.rmdir()
    links = []
    for z, d in sorted(ZONES.items()):
        iid = zone_id(z)
        epsg = ", ".join(f"EPSG:{e}" for e in d["epsg"])
        item = {
            "type": "Feature",
            "stac_version": "1.1.0",
            "stac_extensions": [EXT["file"], EXT["table"]],
            "id": iid,
            "collection": COLL,
            "bbox": d["bbox"],
            "geometry": bbox_polygon(d["bbox"]),
            "properties": {
                "title": f"EarthView tiles in {zone_name(z)}",
                "description": (
                    f"The index partition for {zone_name(z)}: {n(d['items'])} tiles over "
                    f"{n(d['regions'])} locations, captured {d['start'][:10]} to "
                    f"{d['end'][:10]}. The COGs these rows link to are in {epsg}. The "
                    "partition itself is in OGC:CRS84."),
                "datetime": None,
                # When this zone's partition last changed; a sync reuses
                # unchanged partitions, so it can be older than the collection's.
                "updated": d["updated"],
                "start_datetime": iso(d["start"]),
                "end_datetime": iso(d["end"]),
                "table:row_count": d["items"],
                "table:primary_geometry": "geometry",
                "table:columns": [{"name": c, "type": t, "description": d_}
                                  for c, t, d_ in COLUMNS],
            },
            "links": [
                {"rel": "root", "href": "../../catalog.json", "type": "application/json"},
                {"rel": "parent", "href": "../collection.json", "type": "application/json"},
                {"rel": "collection", "href": "../collection.json", "type": "application/json"},
            ],
            "assets": {
                "data": {
                    "href": f"../index/zone={z}/items.parquet",
                    "type": PARQUET,
                    "roles": ["data"],
                    "title": f"Tile index partition, {zone_name(z)} (STAC-GeoParquet)",
                    "description": f"One row per EarthView tile in {zone_name(z)}, with the "
                                   "publisher's item fields and the URLs of its COGs.",
                    "file:size": d["file_size"],
                    "file:checksum": d["file_checksum"],
                },
            },
        }
        write_json(CATALOG / COLL / iid / f"{iid}.json", item)
        links.append({"rel": "item", "href": f"./{iid}/{iid}.json",
                      "type": "application/geo+json", "title": zone_name(z)})
    return links


def make_collection(item_links: list[dict]) -> dict:
    pm = S["pmtiles"]
    for key, (_, body, desc) in STYLES.items():
        write_json(CATALOG / COLL / "styles" / f"{key}.json",
                   {**body, "metadata": {"description": desc}})
    thumb = CATALOG / COLL / "thumbnail.png"
    assets = {}
    if "--without-thumbnail" not in sys.argv:
        if not thumb.exists():
            raise SystemExit(f"{thumb} is missing: render it, or pass --without-thumbnail")
        assets["thumbnail"] = {
            "href": "./thumbnail.png", "type": "image/png", "roles": ["thumbnail"],
            "title": "Where EarthView tiles exist",
            "description": "The default style, the estimated imaged share of each cell, "
                           "over a basemap at the full extent of the collection.",
            **file_info(thumb)}
    assets.update({
        "coverage": {"href": "./coverage.pmtiles", "type": "application/vnd.pmtiles",
                     "roles": ["visual"],
                     "title": "Coverage tiles (PMTiles, built from the index)",
                     "description": "Vector tiles with two layers: `cells`, an aggregate "
                                    "grid for zooms 0 to 9, and `locations`, one polygon "
                                    "per 384 m location for zooms 10 to 13.",
                     "file:size": pm["file_size"], "file:checksum": pm["file_checksum"]},
    })
    for key, (title, _, desc) in STYLES.items():
        assets[f"style-{key}"] = {
            "href": f"./styles/{key}.json", "type": STYLE_TYPE,
            "roles": ["style", "default"] if key == DEFAULT_STYLE else ["style"],
            "title": title, "description": desc,
            **file_info(CATALOG / COLL / "styles" / f"{key}.json"),
        }
    item_assets = {"data": {"type": PARQUET, "roles": ["data"],
                            "title": "Tile index partition (STAC-GeoParquet)"}}
    coll = {
        "type": "Collection",
        "stac_version": "1.1.0",
        "stac_extensions": [EXT["portolan"], EXT["table"], EXT["partition"], EXT["file"],
                            EXT["contacts"], EXT["web-map-links"]],
        "id": COLL,
        "title": "Satellogic EarthView 1 m tile index, July to December 2022",
        "description": DESC_COLL,
        "license": "CC-BY-4.0",
        "keywords": KEYWORDS,
        "providers": PROVIDERS,
        "contacts": CONTACTS,
        "attribution": ATTRIBUTION,
        "extent": {
            "spatial": {"bbox": [S["bbox"]] + [ZONES[z]["bbox"] for z in sorted(ZONES)]},
            "temporal": {"interval": [[iso(START), iso(END)]]},
        },
        "updated": SYNCED,
        "partition:scheme": "hive",
        "partition:strategy": "attribute",
        "partition:keys": [{"name": "zone", "type": "string",
                            "description": "UTM zone of the tile, for example `11N`. The "
                                           "value is in the path only, not in the files."}],
        "partition:file_count": len(ZONES),
        "partition:glob": GLOB,
        "table:row_count": N_ITEMS,
        "table:primary_geometry": "geometry",
        "table:columns": [{"name": c, "type": t, "description": d} for c, t, d in COLUMNS],
        "item_assets": item_assets,
        "assets": assets,
        "links": [
            {"rel": "root", "href": "../catalog.json", "type": "application/json"},
            {"rel": "parent", "href": "../catalog.json", "type": "application/json"},
            {"rel": "self", "href": f"{PUBLIC}/{COLL}/collection.json",
             "type": "application/json"},
            {"rel": "describedby", "href": "./README.md", "type": "text/markdown",
             "title": "Collection README"},
            {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown",
             "title": "Collection agent guide"},
            {"rel": "via", "href": UP_REGISTRY, "type": "text/html",
             "title": "Satellogic EarthView on the Registry of Open Data on AWS"},
            {"rel": "canonical", "href": UP_STAC, "type": "application/json",
             "title": "The publisher's static STAC catalog, organized by date"},
            {"rel": "license", "href": LICENSE_URL, "type": "text/html",
             "title": "Creative Commons Attribution 4.0 International"},
            {"rel": "cite-as", "href": UP_PAPER, "type": "text/html",
             "title": "EarthView: A Large Scale Remote Sensing Dataset for Self-Supervision"},
            {"rel": "related", "href": UP_DOCS, "type": "text/html",
             "title": "The publisher's EarthView dataset page"},
            {"rel": "related", "href": UP_POST, "type": "text/html",
             "title": "Satellogic's release announcement, with the licence statement"},
            {"rel": "pmtiles", "href": "./coverage.pmtiles", "type": "application/vnd.pmtiles",
             "title": "Coverage tiles", "pmtiles:layers": ["cells", "locations"]},
            *nav_links(f"{COLL}/collection.json", "EarthView tile index"),
            *item_links,
        ],
    }
    write_json(CATALOG / COLL / "collection.json", coll)
    return coll


def make_root(coll: dict) -> None:
    root = {
        "type": "Catalog",
        "stac_version": "1.1.0",
        "stac_extensions": [EXT["portolan"], EXT["contacts"]],
        "id": SLUG,
        "title": "Satellogic EarthView",
        "description": DESC_ROOT,
        "keywords": KEYWORDS[:8],
        "contacts": CONTACTS,
        "updated": SYNCED,
        "links": [
            {"rel": "root", "href": "./catalog.json", "type": "application/json",
             "title": "Satellogic EarthView"},
            {"rel": "self", "href": f"{PUBLIC}/catalog.json", "type": "application/json",
             "title": "Satellogic EarthView"},
            {"rel": "describedby", "href": "./README.md", "type": "text/markdown",
             "title": "Catalog README"},
            {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown",
             "title": "Catalog agent guide"},
            {"rel": "icon", "href": "./_assets/icon.png", "type": "image/png",
             "title": "Satellogic EarthView catalog icon"},
            {"rel": "via", "href": UP_REGISTRY, "type": "text/html",
             "title": "Satellogic EarthView on the Registry of Open Data on AWS"},
            {"rel": "canonical", "href": UP_STAC, "type": "application/json",
             "title": "The publisher's static STAC catalog"},
            {"rel": "license", "href": LICENSE_URL, "type": "text/html",
             "title": "Creative Commons Attribution 4.0 International"},
            *nav_links("catalog.json", "Satellogic EarthView"),
            {"rel": "child", "href": f"./{COLL}/collection.json", "type": "application/json",
             "title": coll["title"]},
        ],
    }
    write_json(CATALOG / "catalog.json", root)


# ---------------------------------------------------------------- READMEs

def zone_table() -> str:
    rows = ["| Zone | Tiles | Locations | First capture | Last capture | Partition |",
            "|---|---:|---:|---|---|---|"]
    for z, d in sorted(ZONES.items()):
        rows.append(f"| {z} | {n(d['items'])} | {n(d['regions'])} | {d['start'][:10]} | "
                    f"{d['end'][:10]} | [items.parquet]({PUBLIC}/{COLL}/index/zone={z}/items.parquet) |")
    return "\n".join(rows)


def schema_table() -> str:
    rows = ["| Column | Type | Description |", "|---|---|---|"]
    for c, t, d in COLUMNS:
        rows.append(f"| `{c}` | `{t}` | {d} |")
    rows.append("| `zone` | `string` | Hive partition key, from the path. UTM zone, for "
                "example `11N`. DuckDB adds it with `hive_partitioning = true`. |")
    return "\n".join(rows)


def month_table() -> str:
    rows = ["| Month | Tiles |", "|---|---:|"]
    rows += [f"| {m} | {n(c)} |" for m, c in sorted(S["months"].items())]
    return "\n".join(rows)


def revisit_line() -> str:
    once = S["revisits"].get("1", 0)
    return (f"{n(once)} locations were captured once and {n(S['regions_revisited'])} "
            f"two or more times, up to {S['max_captures_per_region']} times")


def coll_readme(coll: dict) -> str:
    on = S["off_nadir"]
    return f"""# {coll['title']}

{nav_line(f'{COLL}/collection.json')}

> Agents and scripts: read [AGENTS.md](AGENTS.md) first. It has the column quirks and
> queries that were run against the published files.

{readme_text(coll['description'])}

The images come from [Satellogic](https://www.satellogic.com). The company released them
as part of [EarthView]({UP_PAPER}), a dataset its researchers built with ServiceNow, Mila
and the Computer Vision Center to pre-train self-supervised models for remote sensing. The
licence is CC BY 4.0. Satellogic's [release announcement]({UP_POST}) says: "{LICENSE_QUOTE}"

## What the data shows

Satellogic's satellites capture 1 m imagery in four bands: red, green, blue and
near-infrared. For EarthView, the paper says the authors cropped each capture into
"non-overlapping windows of 384" pixels, starting at the top-left. Each window is one tile:
a 384 by 384 m square of the ground at one moment. A location that was imaged again on
another day has one tile per capture, and all of them share the location's `grid:code`.
{revisit_line()}.

The paper also says that "the acquisition of imagery during the 2nd half of 2022 was
performed on demand by multiple customers", and that "all these captures have a
percentage of clouds below 30%". So the coverage map shows where Satellogic's customers
asked for images in 2022. It is not a systematic global sample.

Each tile has two COGs in the publisher's bucket. The `analytic` COG holds top-of-atmosphere
(TOA) reflectance in 4 bands of UInt16. The `visual` COG holds a 3-band RGB rendering of
Byte. Each is 384 by 384 pixels in the UTM zone of its location, with nodata 0. There is
also a 128 px PNG preview and a 32 px PNG thumbnail. [docs/cogeo-validation.md]({REPO}/blob/main/docs/cogeo-validation.md)
records `rio cogeo validate` and the band layout for one tile per zone. Every COG checked is
valid.

Tiles by month of capture:

{month_table()}

Off-nadir angles run from about 0 to {on['max']:.0f} degrees, with a median of
{on['p50']:.1f}. One in ten tiles was viewed more than {on['p90']:.1f} degrees off vertical.

## Quickstart

Count the tiles in each UTM zone, over all partitions:

```sql
INSTALL httpfs; LOAD httpfs;
SET s3_region = 'us-west-2';
SELECT zone, count(*) AS tiles
FROM read_parquet('{GLOB}', hive_partitioning = true)
GROUP BY zone ORDER BY tiles DESC LIMIT 5;
```

The tiles over a small area, with the URLs of their COGs:

```sql
INSTALL httpfs; LOAD httpfs;
SELECT id, datetime, "view:off_nadir", assets.visual.href AS visual
FROM read_parquet('{PUBLIC}/{COLL}/index/zone=11N/items.parquet')
WHERE bbox.xmin > -119.40 AND bbox.xmax < -119.30
  AND bbox.ymin > 40.60 AND bbox.ymax < 40.70
ORDER BY datetime LIMIT 5;
```

Open a COG with GDAL, rasterio or any COG reader. The bucket allows anonymous reads, range
requests and cross-origin requests. [AGENTS.md](AGENTS.md) has more recipes.

## Suitable uses

- Pre-training and fine-tuning machine learning models on 1 m multispectral imagery. This
  is the use Satellogic released the data for, and the [paper]({UP_PAPER}) reports that
  "pre-training on Satellogic data offers consistent performance improvement".
- Finding the 2022 high-resolution tiles over an area or a date range, and fetching only
  those COGs.
- Selecting tiles by viewing geometry, such as low off-nadir angles, or by sun elevation.
- Studying change over the locations captured more than once.

## Not suitable for

- Surface reflectance analysis. The `analytic` values are top-of-atmosphere, with no
  atmospheric correction, and the publisher gives no scale factor from the UInt16 values to
  reflectance.
- Wall-to-wall mapping of a country or region. Coverage follows customer orders and is
  sparse and clustered.
- Statistics that assume each tile is a distinct place. Revisits repeat locations, and the
  publisher notes overlaps between some regions.
- Any use that needs a cloud mask. The data has no cloud mask or cloud fraction per tile.

## Known limitations

- **Region overlaps.** The publisher's [dataset page]({UP_DOCS}) says: "due to an artifact
  in the region cropping process, a small number of regions present overlaps." The paper
  says most of these overlap by less than 50%.
- **Counts differ between the publisher's documents and the bucket.** The release post
  gives "around 3 million" locations and "6 million images, including location revisits".
  The paper gives 2,967,663 patches and 6,165,992 images. The publisher's STAC and bucket
  hold {n(N_ITEMS)} tiles over {n(N_REGIONS)} locations, and this index has all of them.
  The publisher does not explain the difference.
- **Two tile sizes in the release post.** It describes the dataset as "384 m by 384 m
  Satellogic images", and a later sentence says "STAC tiles are 2 km by 2 km". Every item
  in the publisher's STAC and bucket is 384 by 384 pixels at 1 m, so the 384 m figure is
  the one that matches the data.
- **`visual` declares four bands but has three.** The publisher's item JSON lists red, green,
  blue and NIR in `assets.visual.eo:bands`. The visual COGs checked hold three Byte bands.
- **No reflectance scale factor.** The publisher's documents do not state how to convert the
  UInt16 `analytic` values to reflectance.
- **`proj:epsg` is a string.** Cast it before you compare it with an integer EPSG code.
- **No cloud information.** The paper says captures were below 30% cloud, but no per-tile
  cloud value exists.

## Schema

The index follows [stac-geoparquet](https://github.com/stac-utils/stac-geoparquet): one row
per publisher item, with the item's properties as top-level columns. The values are as the
publisher wrote them in its item JSON.

{schema_table()}

## Partitions

One GeoParquet file per UTM zone, Hive-partitioned on `zone`. Each file is GeoParquet 2.0
with a `bbox` covering column, Hilbert-sorted, in row groups of at most 49,152 rows. The
total is {S['index_bytes'] / 1e6:.0f} MB. In the data browser, each zone is an item of this
collection.

{zone_table()}

## Coverage map

`coverage.pmtiles` has two layers, both built from the index by
[`tools/build_coverage.py`]({REPO}/blob/main/tools/build_coverage.py). `cells` covers zooms
0 to 9: 1-degree cells to zoom 3 ({n(S['pmtiles']['cells']['1.0'])} cells), then 0.1-degree
cells ({n(S['pmtiles']['cells']['0.1'])} cells). Each cell has `tiles`, `locations`,
`coverage_pct`, `top_month` and `median_off_nadir`. `coverage_pct` is an estimate: each
location counts 384 by 384 m in the cell that holds its centre. A location across a cell
edge counts wholly on one side, and overlapping locations count twice, so a cell can pass
100. `locations` covers zooms 10 to 13, with one
polygon per location ({n(S['pmtiles']['locations'])}) and its `captures`, `first_date`,
`last_date`, `first_month` and `best_off_nadir`. Three styles read these: imaged share and
revisits (the default), month of acquisition, and off-nadir angle.

## Provenance

The publisher's [static STAC catalog]({UP_STAC}) has one catalog per day, and each day
catalog links its item JSON files. For the build now published, `tools/list_items.py` read
all {S['day_catalogs']} day catalogs on {SYNCED[:10]} (the collection's `updated` time), and
they link {n(S['linked_items'])} items, the rows of this index. The first build fetched every
item JSON with `tools/fetch_items.py`. By default a later sync fetches again only the items
of the zones whose item list changed, and reuses the other zones' partitions unchanged. A
maintainer can force a rebuild of named zones with the workflow's `force_zones` input, as
the [source repository's README]({REPO}#how-this-mirror-stays-current) explains. `tools/build_index.py` converted the items to STAC-GeoParquet with no change
to any value. It added the `bbox` covering column and split the rows by zone. The build
fails if an item has a field outside the expected schema, if an id repeats, or if the
partitions do not add up to the item count. For the first build, on 2026-12-24, a full
listing of the publisher's bucket (`tools/list_bucket.sh`, compared by
`tools/check_listing.py`) held exactly the 7,095,985 item JSON files the STAC linked, and the
two COGs and two PNGs of each. The weekly sync does not list the bucket again.

A third-party STAC-GeoParquet index of the same items exists at
`s3://satellogic-earthview-stac-geoparquet/` ([described here]({THIRD_PARTY})). It has
the same row count, but it is not from the publisher and its build is not documented, so
this catalog builds its own from the publisher's item JSON. The scripts are in the
[source repository]({REPO}).

## How this catalog stays current

A [weekly job]({REPO}/blob/main/.github/workflows/sync.yml) reads the publisher's root,
year and month catalogs and checks the ETag of every day catalog against the state of the
last sync, kept in the repository as `tools/upstream.json`. When nothing moved, it stops
there. When a day catalog is new or changed, it lists every item again and compares each
UTM zone's item hrefs. It rebuilds only the zones whose items changed, regenerates the
coverage map, the counts and this README, runs the same checks as a pull request, and
publishes the data before the metadata. A run that fails before the upload publishes
nothing. Either way a failed run opens an issue in the [source repository]({REPO}/issues). An item JSON edited in place under the same
href, with no change to its day catalog, is not detected.

## License and citation

CC BY 4.0, [legal code]({LICENSE_URL}). Attribute the data as "{ATTRIBUTION}". The
publisher's [dataset page]({UP_DOCS}) asks that publications cite the paper:

> {CITATION}

Contact for this catalog: {CONTACT}.
"""


def root_readme() -> str:
    return f"""# Satellogic EarthView

{nav_line('catalog.json')}

> Agents and scripts: read [AGENTS.md](AGENTS.md) first.

{readme_text(DESC_ROOT)}

[Satellogic](https://www.satellogic.com) released these images for AI model training. Its
[release announcement]({UP_POST}) says: "{LICENSE_QUOTE}" The images stay in the
publisher's bucket on the [Registry of Open Data on AWS]({UP_REGISTRY}). This catalog links
them in place and hosts only the index, the coverage map and the documentation.

## Collections

| Collection | Holds | Docs |
|---|---|---|
| [{STATS_TITLE}]({browser(f'{COLL}/collection.json')}) | {n(N_ITEMS)} tiles over {n(N_REGIONS)} locations in {len(ZONES)} UTM zones, {START[:10]} to {END[:10]}. A STAC-GeoParquet index partitioned by zone, and a coverage map. | [README]({COLL}/README.md) · [agent guide]({COLL}/AGENTS.md) |

## How this catalog stays current

A weekly job checks the publisher's STAC for new or changed day catalogs and rebuilds only
the UTM zones whose items changed. The [collection README]({COLL}/README.md#how-this-catalog-stays-current)
describes it. Each collection's `updated` time is when the publisher's STAC was read for
the build now published. A sync that publishes nothing leaves it as it was.

## Where the data comes from

- Producer and licensor: [Satellogic](https://www.satellogic.com).
- The publisher's [dataset page]({UP_DOCS}), [static STAC catalog]({UP_STAC}) and
  [notebook repository]({UP_REPO}).
- The paper: [EarthView: A Large Scale Remote Sensing Dataset for Self-Supervision]({UP_PAPER}).

## License

CC BY 4.0, [legal code]({LICENSE_URL}). Attribute as "{ATTRIBUTION}".

## Maintainer

[Portolan Mirrors]({ABOUT}), {CONTACT}. The catalog is built from the
[source repository]({REPO}). Report problems in its [issue tracker]({REPO}/issues).
"""


STATS_TITLE = "Satellogic EarthView 1 m tile index, July to December 2022"


def main() -> None:
    if "11N" not in ZONES:
        # The README's small-area example and recipes in the hand-written
        # guides query 11N. Pick a new zone and area for them first.
        raise SystemExit("zone 11N is gone from the index: rewrite the README example in "
                         "coll_readme() and the catalog/**/AGENTS.md recipes that use it")
    item_links = make_items()
    coll = make_collection(item_links)
    make_root(coll)
    (CATALOG / COLL / "README.md").write_text(coll_readme(coll))
    (CATALOG / "README.md").write_text(root_readme())
    print(f"wrote catalog/ for {len(ZONES)} zones")


if __name__ == "__main__":
    main()
