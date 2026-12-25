#!/usr/bin/env python3
"""SPC convective outlooks on the LocalRAB grid (added 2026-12-22), for the storm part of the power-outage index.

Reads the Storm Prediction Center's Day 1 and Day 2 outlooks as GeoJSON (a few kB each):
  categorical  TSTM 2, MRGL 3, SLGT 4, ENH 5, MDT 6, HIGH 8 (the file's DN)
  wind         damaging-wind probability within 25 miles: 5 / 15 / 30 / 45 / 60 %, and SIGN (hatched: 10 % or
               more chance of 75 mph+ gusts)
A run uses the newest outlooks issued before its cycle time: the live files for a run less than 3 hours old,
otherwise the SPC archive (www.spc.noaa.gov/products/outlook/archive/YYYY/, GeoJSON since about 2020), so
replays of past storms see what forecasters had then. Every feature carries VALID/EXPIRE (UTC); a forecast
hour outside every outlook gets 0. Files are cached in output/cache/spc/ and pruned after 7 days.

outlooks(times, lat, lon, as_of, cache) -> dict(wind=[T,y,x] %, sig=[T,y,x] bool, cat=[T,y,x] DN, issued=[...])
Nothing here fails a run: no network, a 404 or a bad file just gives zeros.
"""
import datetime as dt
import json
import os
import time
import urllib.request

import numpy as np
from matplotlib.path import Path
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import localrab_config as C  # LocalRAB: settings from localrab.toml

BASE = "https://www.spc.noaa.gov/products/outlook"
UA = C.UA
# archive file tags (UTC HHMM) and the hour each is actually issued; Day 1 "1200" is the 06Z outlook
D1 = [("0100", 1), ("1200", 6), ("1300", 13), ("1630", 16.5), ("2000", 20)]
D2 = [("0600", 6), ("1730", 17.5)]


def _get(url, path):
    if os.path.exists(path):
        return json.load(open(path))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            b = r.read()
        d = json.loads(b)
    except Exception:
        return None
    open(path, "wb").write(b)
    return d


def _latest(day, as_of):
    """(date, tag) of the newest Day-N outlook issued at or before as_of (searching back two days)."""
    tags = D1 if day == 1 else D2
    for back in range(3):
        d = (as_of - dt.timedelta(days=back)).date()
        for tag, hr in reversed(tags):
            if dt.datetime.combine(d, dt.time()) + dt.timedelta(hours=hr) <= as_of:
                return d, tag
    return None


def _fetch(day, kind, as_of, cache):
    live = (dt.datetime.utcnow() - as_of) < dt.timedelta(hours=3)
    if live:
        name = f"day{day}otlk_{kind}.nolyr.geojson"
        stamp = dt.datetime.utcnow().strftime("%Y%m%d%H")
        return _get(f"{BASE}/{name}", os.path.join(cache, f"live_{stamp}_{name}")), "live"
    lt = _latest(day, as_of)
    if not lt:
        return None, None
    d, tag = lt
    name = f"day{day}otlk_{d:%Y%m%d}_{tag}_{kind}.nolyr.geojson"
    return _get(f"{BASE}/archive/{d:%Y}/{name}", os.path.join(cache, name)), f"{d:%Y-%m-%d} {tag}Z"


def _mask(geom, pts, shp):
    m = np.zeros(len(pts), bool)
    if geom.get("type") not in ("Polygon", "MultiPolygon"):
        return m.reshape(shp)
    coords = geom.get("coordinates") or []
    polys = coords if geom["type"] == "MultiPolygon" else [coords]
    ring = lambda r: (lambda a: a[:, :2] if a.ndim == 2 and a.shape[0] >= 3 and a.shape[1] >= 2 else None)(np.asarray(r, float))
    for poly in polys:                                               # 2026-12-23: skip empty rings instead of failing
        outer = ring(poly[0]) if poly else None                      # the whole run (13 of 42 calibration replays)
        if outer is None:
            continue
        inside = Path(outer).contains_points(pts)
        for hole in poly[1:]:
            h = ring(hole)
            if h is not None:
                inside &= ~Path(h).contains_points(pts)
        m |= inside
    return m.reshape(shp)


def _when(s):
    return dt.datetime.strptime(str(s), "%Y%m%d%H%M")


def outlooks(times, lat, lon, as_of, cache):
    os.makedirs(cache, exist_ok=True)
    for f in os.listdir(cache):                                      # prune
        p = os.path.join(cache, f)
        if time.time() - os.path.getmtime(p) > 7 * 86400:
            os.remove(p)
    shp = lat.shape
    pts = np.column_stack([np.asarray(lon).ravel(), np.asarray(lat).ravel()])
    T = len(times)
    blank = lambda: dict(wind=np.zeros((T,) + shp, np.int16), sig=np.zeros((T,) + shp, bool),
                         cat=np.zeros((T,) + shp, np.int16), covered=np.zeros(T, bool))
    per, issued = {1: blank(), 2: blank()}, []
    for day in (1, 2):
        o = per[day]
        for kind in ("cat", "wind"):
            d, src = _fetch(day, kind, as_of, cache)
            if not d:
                continue
            issued.append(f"day{day} {kind} {src}")
            for ft in d.get("features", []):
                pr = ft.get("properties", {})
                try:
                    v0, v1 = _when(pr["VALID"]), _when(pr["EXPIRE"])
                except Exception:
                    continue
                k = [i for i, t in enumerate(times) if v0 < t <= v1]  # hour ending inside the outlook period
                o["covered"][k] = True
                if not k or not ft.get("geometry"):
                    continue
                try:
                    m = _mask(ft["geometry"], pts, shp)
                except Exception as e:                               # one bad feature never drops the rest
                    print("spc: skipped a feature:", repr(e))
                    continue
                if not m.any():
                    continue
                lab = str(pr.get("LABEL", "")).upper()
                if kind == "cat":
                    val, key = int(pr.get("DN", 0)), "cat"
                elif lab == "SIGN":
                    for i in k:
                        o["sig"][i] |= m
                    continue
                else:
                    try:
                        x = float(lab)
                    except ValueError:
                        continue
                    val, key = int(round(x * 100)) if x < 1 else int(x), "wind"
                for i in k:
                    o[key][i] = np.where(m, np.maximum(o[key][i], val), o[key][i])
    use1 = per[1]["covered"]                                         # Day 1 wins wherever it covers the hour
    out = {k: np.where(use1.reshape((T,) + (1,) * len(shp)), per[1][k], per[2][k]) for k in ("wind", "sig", "cat")}
    out["issued"] = issued
    return out


if __name__ == "__main__":                                           # quick look: python3 spc.py [YYYYmmddHH]
    import sys
    a = dt.datetime.strptime(sys.argv[1], "%Y%m%d%H") if len(sys.argv) > 1 else dt.datetime.utcnow()
    la, lo = np.meshgrid(np.linspace(C.BOX["bottom"], C.BOX["top"], 40), np.linspace(C.BOX["left"], C.BOX["right"], 50), indexing="ij")
    tt = [a + dt.timedelta(hours=h) for h in range(1, 37)]
    o = outlooks(tt, la, lo, a, os.path.join(C.OUT, "cache", "spc"))
    print(o["issued"])
    for i, t in enumerate(tt):
        print(t, "wind max", o["wind"][i].max(), "sig", o["sig"][i].any(), "cat max", o["cat"][i].max())
