#!/usr/bin/env python3
"""Find weather stations for the area in localrab.toml, from the Iowa Environmental Mesonet (IEM) station lists.

Writes geo/stations.json:
  towns      {town: {asos, latlon}}  nearest ASOS within 25 km of each town without `asos` in localrab.toml
  neighbors  {ICAO: [lat, lon]}      up to 40 more ASOS in and near the box (verification sanity check)
  raob       {ICAO: [lat, lon]}      the 3 upper-air (balloon) sites nearest the box center
  networks   ["TX_ASOS", ...]        IEM networks of the states the box touches ("current observations" map)

Values set in localrab.toml always win. Needs internet (a few hundred kB). Run after changing [area] or [[towns]].
"""
import json
import math
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import localrab_config as C  # noqa: E402

IEM = "https://mesonet.agron.iastate.edu/geojson/network/{}.geojson"
TOWN_KM = 25
MAX_NEIGHBORS = 40


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": C.UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def states_touching(margin=0.5):
    d = json.load(open(os.path.join(HERE, "geo", "national", "states_us.json")))
    b, out = C.BOX, []
    for f in d["features"]:
        xs, ys = [], []

        def walk(c):
            if isinstance(c[0], (int, float)):
                xs.append(c[0]); ys.append(c[1])
            else:
                for p in c:
                    walk(p)
        walk(f["geometry"]["coordinates"])
        if max(xs) >= b["left"] - margin and min(xs) <= b["right"] + margin and \
                max(ys) >= b["bottom"] - margin and min(ys) <= b["top"] + margin:
            out.append(f["properties"]["STUSPS"])
    return sorted(out)


def icao(sid):
    return sid if len(sid) == 4 else "K" + sid


def main():
    states = states_touching()
    nets = [f"{s}_ASOS" for s in states]
    asos = {}
    for n in nets:
        try:
            for f in get(IEM.format(n))["features"]:
                p = f["properties"]
                if p.get("archive_end"):           # closed station
                    continue
                lo, la = f["geometry"]["coordinates"][:2]
                asos[icao(f["id"])] = (round(la, 4), round(lo, 4))
        except Exception as e:
            print("find_stations: could not read", n, repr(e))
    out = dict(source="Iowa Environmental Mesonet station lists", networks=nets, towns={}, neighbors={}, raob={})
    used = set()
    for t in C.TOWNS:
        if t.get("asos"):
            used.add(t["asos"])
            continue
        p = (float(t["lat"]), float(t["lon"]))
        best = min(asos.items(), key=lambda kv: km(p, kv[1]), default=None)
        if best and km(p, best[1]) <= TOWN_KM:
            out["towns"][t["name"]] = dict(asos=best[0], latlon=list(best[1]))
            used.add(best[0])
            print(f"find_stations: {t['name']} -> {best[0]} ({km(p, best[1]):.0f} km)")
        else:
            print(f"find_stations: {t['name']}: no ASOS within {TOWN_KM} km (bulletin header shows ----)")
    b = C.BOX
    mid = ((b["top"] + b["bottom"]) / 2, (b["left"] + b["right"]) / 2)
    near = sorted((k for k, ll in asos.items() if k not in used and b["bottom"] - 0.3 <= ll[0] <= b["top"] + 0.3
                   and b["left"] - 0.3 <= ll[1] <= b["right"] + 0.3), key=lambda k: km(mid, asos[k]))
    out["neighbors"] = {k: list(asos[k]) for k in near[:MAX_NEIGHBORS]}
    try:
        ra = {}
        for f in get(IEM.format("RAOB"))["features"]:
            p = f["properties"]
            sid = f["id"]
            if p.get("archive_end") or not p.get("online", True) or not (len(sid) == 4 and sid[0] == "K"):
                continue
            lo, la = f["geometry"]["coordinates"][:2]
            ra[sid] = (round(la, 2), round(lo, 2))
        out["raob"] = {k: list(ra[k]) for k in sorted(ra, key=lambda k: km(mid, ra[k]))[:3]}
    except Exception as e:
        print("find_stations: RAOB list failed", repr(e))
    json.dump(out, open(os.path.join(HERE, "geo", "stations.json"), "w"), indent=1)
    print(f"find_stations: {len(out['neighbors'])} neighbor ASOS, RAOB {', '.join(out['raob']) or 'none'}, "
          f"networks {', '.join(nets)}")


if __name__ == "__main__":
    main()
