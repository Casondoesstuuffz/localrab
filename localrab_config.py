"""LocalRAB configuration shim: reads localrab.toml once and gives every module the same values.

The forecast code came from a single-area setup where the box, the towns, the time zone and the output
folder were constants at the top of each file. In this release those constants are replaced by values
from here (build.py patches the copies), so changing localrab.toml changes the whole pipeline.

    import localrab_config as C
    C.BOX        dict(top, bottom, left, right)      (run.py, sources.py)
    C.BOX_T      (bottom, top, left, right)          (loops.py, jet.py)
    C.POINTS     {town: (lat, lon)}                  (maps, loops, fcstlog)
    C.HOME       the primary town (bold on maps, bulletin page header)
    C.STATIONS   {town: ICAO} for towns with an ASOS (bulletins, verification)
    C.STN_LL     {ICAO: (lat, lon)}                  (verification)
    C.NEIGHBORS  {ICAO: (lat, lon)}                  (verification QC; from tools/find_stations.py)
    C.RAOB       {ICAO: (lat, lon)}                  (verification QC; from tools/find_stations.py)
    C.TZ         zoneinfo.ZoneInfo                   (all times people read)
    C.OUT        output folder (absolute)
    C.loop_on(k) is loop k enabled?

`python localrab_config.py` checks the file (HRRR coverage, towns inside the box, ...) and prints a summary;
`python localrab_config.py --get output.dir` prints one value (used by localrab.sh).
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.environ.get("LOCALRAB_CONFIG", os.path.join(HERE, "localrab.toml"))

try:
    import tomllib as _toml                     # Python 3.11+
except ImportError:                             # 3.9 / 3.10: the tomli package (requirements.txt)
    import tomli as _toml

ALL_LOOPS = ["outage", "severe", "eta", "winter_acc", "ice_acc", "roadice", "sleet_acc", "snow_acc", "hail", "uh",
             "freeze", "flood", "rain_acc", "paint", "gust", "fire", "wchill", "heat", "fog", "lightning", "hailpaint",
             "smoke", "flight", "instab", "jet"]


def _load(path=CONFIG):
    with open(path, "rb") as f:
        return _toml.load(f)


RAW = _load()
_area = RAW.get("area", {})
NAME = _area.get("name", "My area")
NAME_HTML = NAME.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
_missing = [k for k in ("top", "bottom", "left", "right") if k not in _area]
if _missing or not RAW.get("towns"):
    raise SystemExit(f"{CONFIG}: missing " + (", ".join(f"[area] {k}" for k in _missing) or "at least one [[towns]] entry"))
BOX = dict(top=float(_area["top"]), bottom=float(_area["bottom"]), left=float(_area["left"]), right=float(_area["right"]))
BOX_T = (BOX["bottom"], BOX["top"], BOX["left"], BOX["right"])
TZ_NAME = _area.get("timezone", "America/Chicago")
try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo(TZ_NAME)
except Exception:                               # no tz database (rare): plain UTC so nothing crashes
    import datetime as _dt
    TZ = _dt.timezone.utc

TOWNS = RAW.get("towns", [])
POINTS = {t["name"]: (float(t["lat"]), float(t["lon"])) for t in TOWNS}
HOME = _area.get("primary_town") or (TOWNS[0]["name"] if TOWNS else "")

# stations found by tools/find_stations.py (stations.json) fill in what localrab.toml leaves out
_st_path = os.path.join(HERE, "geo", "stations.json")
_ST = json.load(open(_st_path)) if os.path.exists(_st_path) else {}
STATIONS, STN_LL = {}, {}
for t in TOWNS:
    icao = t.get("asos") or _ST.get("towns", {}).get(t["name"], {}).get("asos")
    if icao:
        STATIONS[t["name"]] = icao
        ll = t.get("asos_latlon") or _ST.get("towns", {}).get(t["name"], {}).get("latlon") or POINTS[t["name"]]
        STN_LL[icao] = (float(ll[0]), float(ll[1]))
_v = RAW.get("verify", {})
NEIGHBORS = {k: tuple(v) for k, v in (_v.get("neighbors") or _ST.get("neighbors") or {}).items()}
RAOB = {k: tuple(v) for k, v in (_v.get("raob") or _ST.get("raob") or {}).items()}
ASOS_NETWORKS = _v.get("asos_networks") or _ST.get("networks") or []

_eta = RAW.get("storm_path", {})
ETA_TOWNS = [n for n in _eta.get("towns", list(POINTS)[:7]) if n in POINTS or n in {e["name"] for e in _eta.get("extra", [])}]
ETA_POINTS = {e["name"]: (float(e["lat"]), float(e["lon"])) for e in _eta.get("extra", [])}
ETA_NEAR = [n for n in _eta.get("alert_towns", [HOME]) if n]      # loops.json "eta" counts storms reaching these

_out = RAW.get("output", {})
OUT = os.path.abspath(os.path.join(HERE, os.path.expanduser(_out.get("dir", "output"))))
HOURS = int(_out.get("hours", 36))
KEEP_DAYS = int(_out.get("keep_days", 3))

_loops = RAW.get("loops", {})
_on = _loops.get("enabled", ["all"])
LOOPS_ON = set(ALL_LOOPS) if "all" in _on else set(_on)
LOOPS_ON -= set(_loops.get("disabled", []))
UTIL_NAMES = RAW.get("utility_names", {})          # long HIFLD names -> short names in captions

SCHEDULE = RAW.get("schedule", {})
PUBLIC = RAW.get("public_page", {})
UA = RAW.get("network", {}).get("user_agent", "localrab/1.0 (experimental weather guidance)")


def loop_on(key):
    return key in LOOPS_ON


# ---- checks -----------------------------------------------------------------------------------
# HRRR CONUS grid (NCEP): Lambert conformal, tangent at 38.5N, LoV 97.5W, sphere R = 6371229 m,
# 1799 x 1059 points 3 km apart, first point 21.138123N 122.719528W.
_R, _PHI0, _LAM0 = 6371229.0, math.radians(38.5), math.radians(-97.5)
_N = math.sin(_PHI0)
_F = math.cos(_PHI0) * math.tan(math.pi / 4 + _PHI0 / 2) ** _N / _N
_RHO0 = _R * _F / math.tan(math.pi / 4 + _PHI0 / 2) ** _N


def _lcc(lat, lon):
    rho = _R * _F / math.tan(math.pi / 4 + math.radians(lat) / 2) ** _N
    th = _N * (math.radians(lon) - _LAM0)
    return rho * math.sin(th), _RHO0 - rho * math.cos(th)


_X1, _Y1 = _lcc(21.138123, -122.719528)


def in_hrrr(lat, lon, margin=3):
    """True if (lat, lon) is inside the HRRR CONUS grid with `margin` grid points to spare."""
    x, y = _lcc(lat, lon)
    i, j = (x - _X1) / 3000.0, (y - _Y1) / 3000.0
    return margin <= i <= 1798 - margin and margin <= j <= 1058 - margin


def check(verbose=True):
    """List of problems (empty = fine). Warnings are printed but not returned."""
    err, warn = [], []
    b = BOX
    if not (b["bottom"] < b["top"] and b["left"] < b["right"]):
        err.append("area: need bottom < top and left < right (west longitudes are negative)")
    else:
        edge = [(b["bottom"] + (b["top"] - b["bottom"]) * k / 20, lo) for k in range(21) for lo in (b["left"], b["right"])]
        edge += [(la, b["left"] + (b["right"] - b["left"]) * k / 20) for k in range(21) for la in (b["bottom"], b["top"])]
        out = [p for p in edge if not in_hrrr(*p)]
        if out:
            err.append(f"area: {len(out)} of {len(edge)} edge points are outside the HRRR CONUS grid "
                       f"(e.g. {out[0][0]:.2f}, {out[0][1]:.2f}); HRRR covers the lower 48 only")
        mid = math.radians((b["top"] + b["bottom"]) / 2)
        km2 = (b["top"] - b["bottom"]) * 111.2 * (b["right"] - b["left"]) * 111.2 * math.cos(mid)
        if km2 > 1.5e6:
            err.append(f"area: {km2:,.0f} km2 is too big for this code (keep it under ~1,500,000 km2, about 10 x 14 degrees)")
        elif km2 > 4e5:
            warn.append(f"area: {km2:,.0f} km2 (the original box is ~170,000): downloads, run time and memory grow with area")
        if (b["top"] - b["bottom"]) < 0.6 or (b["right"] - b["left"]) < 0.6:
            warn.append("area: under ~0.6 degrees across; maps will be very zoomed in")
    if not POINTS:
        err.append("towns: list at least one town ([[towns]] name, lat, lon)")
    for n, (la, lo) in POINTS.items():
        if not (b["bottom"] <= la <= b["top"] and b["left"] <= lo <= b["right"]):
            err.append(f"towns: {n} ({la}, {lo}) is outside the area box")
    if HOME and HOME not in POINTS:
        err.append(f"area.primary_town: {HOME!r} is not in the town list")
    unknown = LOOPS_ON - set(ALL_LOOPS)
    if unknown:
        err.append(f"loops: unknown names {sorted(unknown)} (known: {', '.join(ALL_LOOPS)})")
    if PUBLIC.get("enabled") and not (1024 <= int(PUBLIC.get("port", 0)) <= 65535):
        err.append("public_page.port: use a port from 1024 to 65535")
    for c in SCHEDULE.get("cycles", [0, 6, 12, 18]):
        if c not in (0, 6, 12, 18):
            err.append("schedule.cycles: LocalRAB cycles are 0, 6, 12 and 18 (UTC)")
    if not STATIONS:
        warn.append("no ASOS stations: run `python tools/find_stations.py` (or set asos = \"KXXX\" on towns); "
                    "bulletins still work, verification needs stations")
    if not os.path.exists(os.path.join(HERE, "geo", "counties.json")):
        warn.append("geo/counties.json missing: run `python tools/make_geo.py`")
    if verbose:
        for w in warn:
            print("warning:", w)
        for e in err:
            print("ERROR:", e)
    return err


def _get(path):
    v = RAW
    for k in path.split("."):
        v = v[k]
    return v


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--get":
        special = {"output.dir": OUT, "output.hours": HOURS, "output.keep_days": KEEP_DAYS}
        print(special.get(sys.argv[2], None) if sys.argv[2] in special else _get(sys.argv[2]))
        sys.exit(0)
    problems = check()
    print(f"{NAME}: box {BOX['bottom']}..{BOX['top']} N, {BOX['left']}..{BOX['right']} E, time zone {TZ_NAME}")
    print(f"towns ({len(POINTS)}): {', '.join(POINTS)}; primary {HOME}")
    print(f"ASOS: {', '.join(f'{k}={v}' for k, v in STATIONS.items()) or 'none yet'}")
    print(f"loops on ({len(LOOPS_ON)}): {', '.join(k for k in ALL_LOOPS if k in LOOPS_ON)}")
    print(f"output: {OUT}  hours: {HOURS}  keep: {KEEP_DAYS} days")
    print("config OK" if not problems else f"{len(problems)} problem(s)")
    sys.exit(1 if problems else 0)
