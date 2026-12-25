#!/usr/bin/env python3
"""Optional: power-grid layers for the outage loop, cut to the area in localrab.toml.

Source: the HIFLD Open archive (US Homeland Infrastructure Foundation-Level Data; HIFLD Open shut down in
Aug 2025) as mirrored by SeerAI on Source Cooperative, released under CC BY 4.0:
  https://source.coop/seerai/hifld   (citation: SeerAI, Inc. (2025). HIFLD Archive.)
  transmission-lines            -> geo/transmission.json   (lines >= 69 kV; property kv)
  electric-retail-service-territories -> geo/utilities.json (property NAME)
Changes made: cut to the box (+0.3 degree), polygons thinned to ~500 m vertex spacing, columns dropped.
The data are mostly 2020-2024 and may be out of date. Distribution lines are not public and not included.

Needs pyarrow (pip install -r requirements-grid.txt) and downloads ~100 MB once (deleted afterwards).
Without these files the outage loop still runs; it just draws no power lines and names no utilities.
"""
import json
import os
import struct
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import localrab_config as C  # noqa: E402

BASE = "https://data.source.coop/seerai/hifld/"
LAYERS = {
    "transmission": "transmission-lines/transmission-lines/transmission-lines.parquet/",
    "utilities": "electric-retail-service-territories/retail-service-territories/retail-service-territories.parquet/",
}
PAD = 0.3
STEP = 0.005          # degrees: drop polygon vertices closer than this to the last kept one


def part_url(prefix):
    """The one data file under a GeoParquet folder (S3-style listing)."""
    import re
    req = urllib.request.Request(BASE.rstrip("/") + "?prefix=" + prefix, headers={"User-Agent": C.UA})
    xml = urllib.request.urlopen(req, timeout=60).read().decode()
    keys = [k for k in re.findall(r"<Key>([^<]+)</Key>", xml) if k.endswith(".parquet") and "/part-" in k]
    if not keys:
        raise SystemExit(f"fetch_grid: no data file found under {prefix}")
    return "https://data.source.coop/seerai/" + keys[0]


# ---- minimal WKB reader (2-D LineString / Polygon and their Multi forms) ------------------------
def wkb(buf, o=0):
    end = "<" if buf[o] == 1 else ">"
    t = struct.unpack_from(end + "I", buf, o + 1)[0] & 0xFFFF
    o += 5
    zdim = t > 1000
    t %= 1000
    dims = 3 if zdim else 2

    def pts(o):
        n = struct.unpack_from(end + "I", buf, o)[0]
        o += 4
        vals = struct.unpack_from(end + "d" * (n * dims), buf, o)
        return [[vals[i * dims], vals[i * dims + 1]] for i in range(n)], o + 8 * n * dims

    if t == 2:
        c, o = pts(o)
        return dict(type="LineString", coordinates=c), o
    if t == 3:
        n = struct.unpack_from(end + "I", buf, o)[0]; o += 4
        rings = []
        for _ in range(n):
            r, o = pts(o)
            rings.append(r)
        return dict(type="Polygon", coordinates=rings), o
    if t in (5, 6):
        n = struct.unpack_from(end + "I", buf, o)[0]; o += 4
        parts = []
        for _ in range(n):
            g, o = wkb(buf, o)
            parts.append(g["coordinates"])
        return dict(type="MultiLineString" if t == 5 else "MultiPolygon", coordinates=parts), o
    return None, len(buf)


def thin(ring):
    out = [ring[0]]
    for p in ring[1:-1]:
        if abs(p[0] - out[-1][0]) >= STEP or abs(p[1] - out[-1][1]) >= STEP:
            out.append(p)
    out.append(ring[-1])
    return out if len(out) >= 4 else ring


def rnd(c):
    return [round(c[0], 4), round(c[1], 4)]


def fetch(name, prefix, cols, tmp):
    import pyarrow.dataset as ds
    import pyarrow.compute as pc
    url = part_url(prefix)
    path = os.path.join(tmp, name + ".parquet")
    print(f"fetch_grid: downloading {name} ({url.rsplit('/', 1)[-1][:40]}...)", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": C.UA})
    with urllib.request.urlopen(req, timeout=600) as r, open(path, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
    b = C.BOX
    d = ds.dataset(path)
    bb = pc.field("bbox")
    flt = ((pc.struct_field(bb, "xmax") >= b["left"] - PAD) & (pc.struct_field(bb, "xmin") <= b["right"] + PAD) &
           (pc.struct_field(bb, "ymax") >= b["bottom"] - PAD) & (pc.struct_field(bb, "ymin") <= b["top"] + PAD))
    t = d.to_table(columns=cols + ["geometry"], filter=flt).to_pylist()
    os.remove(path)
    return t


def main():
    try:
        import pyarrow  # noqa: F401
    except ImportError:
        raise SystemExit("fetch_grid: needs pyarrow:  .venv/bin/pip install -r requirements-grid.txt")
    with tempfile.TemporaryDirectory() as tmp:
        feats = []
        for row in fetch("transmission", LAYERS["transmission"], ["VOLTAGE", "VOLT_CLASS"], tmp):
            g, _ = wkb(row["geometry"]) if row["geometry"] else (None, 0)
            if not g or g["type"] not in ("LineString", "MultiLineString"):
                continue
            try:
                kv = float(row["VOLTAGE"])
            except (TypeError, ValueError):
                kv = 0.0
            if kv <= 0:                                # -999999 = unknown; use the class floor
                kv = {"100-161": 100, "220-287": 220, "345": 345, "500": 500, "735 AND ABOVE": 735}.get(row["VOLT_CLASS"], 0)
            parts = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
            g = dict(type="MultiLineString", coordinates=[[rnd(c) for c in p] for p in parts])
            feats.append(dict(type="Feature", properties=dict(kv=kv), geometry=g))
        json.dump(dict(type="FeatureCollection", source="HIFLD transmission lines (SeerAI archive, CC BY 4.0), cut to the box",
                       features=feats), open(os.path.join(HERE, "geo", "transmission.json"), "w"), separators=(",", ":"))
        print(f"fetch_grid: {len(feats)} transmission lines")
        feats = []
        for row in fetch("utilities", LAYERS["utilities"], ["NAME"], tmp):
            g, _ = wkb(row["geometry"]) if row["geometry"] else (None, 0)
            if not g or g["type"] not in ("Polygon", "MultiPolygon"):
                continue
            polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
            g = dict(type="MultiPolygon", coordinates=[[[rnd(c) for c in thin(r)] for r in p] for p in polys])
            feats.append(dict(type="Feature", properties=dict(NAME=row["NAME"] or "?"), geometry=g))
        json.dump(dict(type="FeatureCollection", source="HIFLD retail service territories (SeerAI archive, CC BY 4.0), cut to the box",
                       features=feats), open(os.path.join(HERE, "geo", "utilities.json"), "w"), separators=(",", ":"))
        print(f"fetch_grid: {len(feats)} utility territories")


if __name__ == "__main__":
    main()
