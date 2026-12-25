#!/usr/bin/env python3
"""Cut the map outlines for the area in localrab.toml from the national files in geo/national/.

  geo/national/counties_us.json  US Census Bureau cartographic boundary file, counties 1:20,000,000 (2024)
  geo/national/states_us.json    same, states
  ->  geo/counties.json, geo/states.json   (features touching the box + a margin; drawn on every map)
      geo/us_states.json                  (all states; the jet-stream map shows the lower 48)

No network needed. Run it after changing [area] (localrab.sh --prepare does).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import localrab_config as C  # noqa: E402

GEO = os.path.join(HERE, "geo")
MARGIN = 0.5      # degrees around the box


def bbox(geom):
    xs, ys = [], []

    def walk(c):
        if isinstance(c[0], (int, float)):
            xs.append(c[0]); ys.append(c[1])
        else:
            for p in c:
                walk(p)
    walk(geom["coordinates"])
    return min(xs), min(ys), max(xs), max(ys)


def cut(src, dst):
    d = json.load(open(os.path.join(GEO, "national", src)))
    b = C.BOX
    keep = []
    for f in d["features"]:
        x0, y0, x1, y1 = bbox(f["geometry"])
        if x1 >= b["left"] - MARGIN and x0 <= b["right"] + MARGIN and y1 >= b["bottom"] - MARGIN and y0 <= b["top"] + MARGIN:
            keep.append(f)
    json.dump(dict(type="FeatureCollection", source=d.get("source", ""), features=keep),
              open(os.path.join(GEO, dst), "w"), separators=(",", ":"))
    return len(keep)


def main():
    nc = cut("counties_us.json", "counties.json")
    ns = cut("states_us.json", "states.json")
    d = json.load(open(os.path.join(GEO, "national", "states_us.json")))
    json.dump(d, open(os.path.join(GEO, "us_states.json"), "w"), separators=(",", ":"))
    stamp = dict(box=C.BOX)
    json.dump(stamp, open(os.path.join(GEO, "area_stamp.json"), "w"))
    print(f"make_geo: {nc} counties, {ns} states for {C.NAME}")


if __name__ == "__main__":
    main()
