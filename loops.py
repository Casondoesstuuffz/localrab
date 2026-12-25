#!/usr/bin/env python3
"""Extra LocalRAB GIF loops (added 2026-12-17), made after combo.py from the newest run's files:

  instab.gif    surface-based CAPE (color), strong cap (dots where CIN <= -100 J/kg over CAPE >= 100),
                elevated most-unstable CAPE over a stable surface (dashed 100/250/500 where surface CAPE
                < 100). From instab.npz (targets/instab.py, hourly ensemble means).
  rain_acc.gif  precipitation accumulated since the start of the run (ensemble-mean qpf1h summed;
                liquid equivalent, so snow and ice count melted), inches.
  snow_acc.gif  snowfall accumulated since the start: NetCDF snow1h summed (LocalRAB-PT's own hourly
                accumulating snow, so the last frame matches snow_acc.png); older files fall back to 10:1.
Added 2026-12-22 (hazard_loops):
  ice_acc.gif    radial ice accreted so far (NetCDF ice1h summed: the ice.png method), inches.
  sleet_acc.gif  sleet so far (NetCDF sleet1h summed × 2 for pellet depth), inches.
  gust.gif       hourly ensemble-mean surface gust (hazards.npz from targets/hazards.py), mph.
  wchill.gif     hourly wind chill from LocalRAB-T temperature and ensemble-mean 10 m wind, °F (only where <= 40 °F).
  outage.gif     EXPERIMENTAL power-outage risk level 0-5 (outage_index: highest of SPIA ice level, gust level,
                 strong-storm level and wet-snow level); retuned 2026-12-23 on 42 EAGLE-I cases (calib/outage_drivers.py).
  jet.gif        250 mb wind over the lower 48 from the GFS 0.25° (jet.py; ~4 MB of NOMADS filter downloads a run).
  Send floors: jet >= 150 mph within ~200 mi of the box, ice >= 0.02 in, sleet >= 0.1 in, gust >= 45 mph, wind chill <= 15 °F, outage level >= 2.
Added 2026-12-22 (round 4, severe_loops; new HRRR/RRFS records in targets/hazards.py, members without one don't count):
  hail.gif / hailpaint.gif  share of members with 1 in+ hail (dots: a member with 2 in+), and each member's 1 in+ areas
  uh.gif         2-5 km updraft helicity >= 75 m²/s² within ~25 km (share of members) + each member's tracks so far
  lightning.gif  share of members with lightning;  severe.gif  combined level 0-3 (severe_level: wind with storms, hail, UH)
  fire.gif       grassfire weather from LocalRAB-T humidity + gusts;  roadice.gif  skin (or air, for bridges) <= 32 °F with
                 frost, precipitation or freezing rain;  flood.gif  1 in/hr chance + 3-h totals;  flight.gif  VFR..LIFR from
                 median ceiling and visibility;  smoke.gif  HRRR/RAP smoke at 8 m, made only when >= 12 µg/m³ in the box.
  Send floors: hail >= 30 % (or a 2 in member), UH >= 30 %, lightning >= 60 %, severe >= 1, fire >= 2 (critical), road
  ice >= 2, flood >= 30 % or 3-h >= 2 in, IFR over 25 % of the box, smoke >= 35 µg/m³.
  eta.gif        estimated storm paths: main clusters of >= 30 % of members at >= 40 dBZ tracked hour to hour, drawn as
                 cones of uncertainty (members' spread, widening with time) around arrows with local-time markers, this hour's storms in gray / outlined; arrival times at the [storm_path] towns
                 (localrab.toml; extra dots on this loop only: [storm_path] extra). Worth a look when storms reach the alert towns and the
                 paintball storm rule holds (>= 30 % strong echoes where CAPE >= 500).
loops.json says, per loop, its file, its peak value and whether it is worth sending ("relevant":
CAPE >= 250 J/kg, or elevated CAPE >= 100 over a stable surface while snow is forecast; rain >= 0.10 in;
snow >= 0.1 in; anywhere in the LocalRAB box). A notifier
attaches the relevant ones; the localrab CLI / MCP "loops" lists them.

Usage: loops.py [run_dir]   (default output/latest). Run by localrab.sh; a failure never fails the run.
"""
import datetime as dt
import io
import json
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.io import netcdf_file

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import localrab_config as C  # LocalRAB: settings from localrab.toml
CODE = HERE                        # where geo/ lives (replay.py repoints HERE at its replay folder)
sys.path.insert(0, HERE)
import maps  # noqa: E402
import theme_apply as theme  # noqa: E402  (the look: theme.py)
from maps import QPF, SNOW, basemap, cmap_levels, cst  # noqa: E402
from combo import POINTS, save_gif  # noqa: E402

BOX = C.BOX_T
CAPE_LEV = [100, 250, 500, 1000, 1500, 2000, 3000, 4000, 99999]
CAPE_COL = theme.scale("cape", ["#fff59d", "#ffd54f", "#ffb300", "#fb8c00", "#f4511e", "#d32f2f", "#ad1457", "#6a1b9a"])
CAPE = cmap_levels(CAPE_LEV, CAPE_COL, "cape")
REL = dict(instab=250.0, rain_acc=0.10, snow_acc=0.1, ice_acc=0.02, sleet_acc=0.1, gust=45, outage=2, jet=150)
WCHILL_REL = 15.0                 # wind chill at or below this (°F) is worth sending
LINES = dict(instab="⚡ instability loop: peak CAPE {peak} J/kg", rain_acc="🌧️ rain-total loop: up to {peak} in",
             snow_acc="❄️ snowfall loop: up to {peak} in", ice_acc="🧊 ice-accretion loop: up to {peak} in of radial ice",
             sleet_acc="🌨️ sleet loop: up to {peak} in", gust="💨 wind-gust loop: gusts to {peak} mph",
             wchill="🥶 wind-chill loop: as low as {peak} °F",
             outage="🔌 power-outage risk loop (experimental): level {peak} of 5 ({words}), mostly {driver}{utils}",
             jet="🌀 jet-stream loop: {peak} mph at 250 mb near the area",
             winter_acc="🌨️ winter-total loop: up to {peak} in of snow + sleet, {ice} in of ice",
             freeze="🧊 freezing-line loop: up to {peak} h at or below 32 °F (low {tmin} °F)",
             heat="🥵 heat-index loop: up to {peak} °F", fog="🌫️ fog loop: dense fog (under 1/4 mile) in up to {dense} % of members",
             paint="🎨 paintball loop: up to {peak} % of members with strong echoes at once",
             hail="🥎 hail loop: up to {peak} % of members with 1 in+ hail, largest {hmax} in",
             hailpaint="🎨 hail paintball: up to {peak} % of members with 1 in+ hail at once",
             uh="🌪️ rotating-storm loop: up to {peak} % of members with supercell tracks (UH to {uhmax} m²/s²)",
             lightning="⚡ lightning loop: up to {peak} % of members with lightning",
             severe="⛈️ severe-storm loop: level {peak} of 3, mostly {driver}",
             fire="🔥 grassfire-weather loop: level {peak} of 3 (humidity as low as {rhmin} %)",
             roadice="🛣️ road-ice loop: level {peak} of 3 (ground as cold as {skinmin} °F)",
             flood="🌊 heavy-rain loop: up to {peak} % of members with 1 in/hr, 3-h totals to {r3} in",
             flight="✈️ flight-category loop: worst {worst}, IFR or lower over up to {ifr} % of the area",
             smoke="🌫️ smoke loop: up to {peak} µg/m³ near the ground",
             eta="⏱️ storm-path loop: storms reach {arrive_text}")
ORDER = ["outage", "severe", "eta", "winter_acc", "ice_acc", "roadice", "sleet_acc", "snow_acc", "hail", "uh", "freeze", "flood",
         "rain_acc", "paint", "gust", "fire", "wchill", "heat", "fog", "lightning", "hailpaint", "smoke", "flight", "instab",
         "jet"]   # priority order (most important first)
ELEV_REL = 100.0


def in_box(lat, lon):
    return (lat >= BOX[0]) & (lat <= BOX[1]) & (lon >= BOX[2]) & (lon <= BOX[3])


def colorbar(fig, cm_norm, label, ticks_fmt="{:g}", extend="max"):
    cm, nm = cm_norm
    cax = fig.add_axes([0.16, 0.045, 0.7, 0.022])
    cb = fig.colorbar(plt.cm.ScalarMappable(cmap=cm, norm=nm), cax=cax, orientation="horizontal", extend=extend)
    b = list(nm.boundaries)
    cb.set_ticks(b[:-1] if b[-1] > 10 * b[-2] else b)
    top = b[-1] == 101                                   # probability scales end at 101 so 100 % is colored; label it 100
    cb.ax.set_xticklabels([ticks_fmt.format(100 if top and x == 101 else x) for x in cb.get_ticks()], fontsize=7)
    cb.set_label(label, fontsize=8)


def frames_of(draw, n, fig):
    out = []
    for k in range(n):
        draw(k)
        buf = io.BytesIO()
        fig.savefig(buf, dpi=80, bbox_inches="tight")
        out.append(buf.getvalue())
    plt.close(fig)
    return out


def loop_field(odir, name, lat, lon, times, fhr, grids, cm_norm, title, sub, unit, fmt, extra=None, when="through",
               stat="max", extend="max", swatch=()):
    """Generic loop: grids [T, y, x] already in display units (NaN = not drawn). when="through" for running totals,
    "at" for hourly fields; stat="min" reports the area minimum (wind chill). extra(ax, k) draws overlays for frame k
    and returns the artists (removed before the next frame); swatch = their colors, kept in the GIF palette."""
    fig, ax = maps.fig_map("", sub)
    mesh = ax.pcolormesh(lon, lat, grids[0], cmap=cm_norm[0], norm=cm_norm[1], shading="auto", zorder=1)
    basemap(ax, lat, lon, POINTS, C.HOME)
    colorbar(fig, cm_norm, unit, extend=extend)
    t = ax.set_title("", fontsize=11, loc="left", weight="bold", pad=maps.title_pad(ax))
    tx = ax.text(0.99, 0.01, "", transform=ax.transAxes, ha="right", va="bottom", fontsize=8.5, weight="bold", zorder=9,
                 color=theme.MAP_INK, bbox=dict(fc="white", ec="#555", lw=0.5, alpha=0.9))
    agg = np.nanmin if stat == "min" else np.nanmax
    layers = []

    def draw(k):
        nonlocal layers
        for a in layers:
            a.remove()
        layers = list(extra(ax, k)) if extra else []
        g = grids[k]
        mesh.set_array(g if stat == "min" else np.where(g >= cm_norm[1].boundaries[0], g, np.nan))
        t.set_text(f"{title} · {when} {cst(times[k])}\nf{int(fhr[k]):02d}")
        inside = in_box(lat, lon) & np.isfinite(g)
        tx.set_text(f"{stat} in LocalRAB area: {fmt.format(agg(g[inside]))}" if inside.any() else f"{stat} in LocalRAB area: none")
    frames = frames_of(draw, len(times), fig)
    dst = os.path.join(odir, name + ".gif")
    save_gif(frames, dst, list(cm_norm[0].colors) + ["#000000", "#ffffff", "#9aa3ad", "#30343a"] + list(swatch), last=2500)
    return dst


def instab_loop(odir):
    z = np.load(os.path.join(odir, "instab.npz"))
    lat, lon = z["lat"].astype(float), z["lon"].astype(float)
    times = [dt.datetime.fromisoformat(str(v)) for v in z["valid"]]
    sb, cin, mu = z["sbcape"], z["sbcin"], z["mucape"]
    fig, ax = maps.fig_map("", "CAPE = fuel for thunderstorms (color, J/kg) · dots = strong cap (CIN ≤ −100 J/kg) · "
                               "dashed = elevated CAPE over a stable surface (MUCAPE 100/250/500 where surface CAPE < 100)")
    mesh = ax.pcolormesh(lon, lat, sb[0], cmap=CAPE[0], norm=CAPE[1], shading="auto", zorder=1)
    basemap(ax, lat, lon, POINTS, C.HOME)
    colorbar(fig, CAPE, "surface-based CAPE (J/kg), ensemble mean")
    t = ax.set_title("", fontsize=11, loc="left", weight="bold", pad=maps.title_pad(ax))
    tx = ax.text(0.99, 0.01, "", transform=ax.transAxes, ha="right", va="bottom", fontsize=8.5, weight="bold", zorder=9,
                 color=theme.MAP_INK, bbox=dict(fc="white", ec="#555", lw=0.5, alpha=0.9))
    layers = []

    def draw(k):
        nonlocal layers
        for a in layers:
            a.remove()
        layers = []
        mesh.set_array(np.where(sb[k] >= CAPE_LEV[0], sb[k], np.nan))
        capped = ((sb[k] >= 100) & (cin[k] <= -100)).astype(float)
        if capped.any():
            layers.append(ax.contourf(lon, lat, capped, levels=[0.5, 1.5], colors="none", hatches=[".."], zorder=2))
        elev = np.where(sb[k] < 100, mu[k], 0)                    # surface-stable: thundersnow / thundersleet setups
        if (elev >= 100).any():
            cs = ax.contour(lon, lat, elev, levels=[100, 250, 500], colors="#4a148c", linewidths=[0.8, 1.2, 1.6],
                            linestyles="dashed", zorder=3)
            layers.append(cs)
        t.set_text(f"Instability · {cst(times[k])}")
        inside = in_box(lat, lon)
        tx.set_text(f"max in LocalRAB area: CAPE {np.nanmax(np.where(inside, sb[k], np.nan)):.0f}, "
                    f"elevated {np.nanmax(np.where(inside, mu[k], np.nan)):.0f} J/kg")
    frames = frames_of(draw, len(times), fig)
    dst = os.path.join(odir, "instab.gif")
    save_gif(frames, dst, CAPE_COL + ["#000000", "#ffffff", "#9aa3ad", "#30343a", "#4a148c"], last=2500)
    inside = in_box(lat, lon)
    peak = float(np.nanmax(np.where(inside, np.fmax(sb, mu), np.nan)))
    elev = float(np.nanmax(np.where(inside & (sb < 100), mu, np.nan)))      # elevated CAPE over a stable surface
    return dst, peak, elev


# ---------------------------------------------------------------- added 2026-12-22: ice, sleet, gust, wind chill, outage risk
SLEET = cmap_levels([0.05, 0.1, 0.25, 0.5, 1, 2, 3], ["#ffe0b2", "#ffb74d", "#fb8c00", "#e65100", "#bf360c", "#6d1b00"], "sleet")
GUST = cmap_levels([20, 30, 40, 50, 58, 70, 80, 120],
                   ["#e0f2f1", "#80cbc4", "#26a69a", "#fdd835", "#fb8c00", "#e53935", "#8e24aa"], "gust")
WCHILL = cmap_levels([-40, -20, -10, 0, 10, 20, 32, 40],
                     ["#4a148c", "#7b1fa2", "#3949ab", "#1e88e5", "#4fc3f7", "#b3e5fc", "#eceff1"], "wchill")
OUT_COL = theme.scale("outage", ["#fff176", "#ffb300", "#f4511e", "#c2185b", "#4a148c"])
OUTAGE = cmap_levels([1, 2, 3, 4, 5, 6], OUT_COL, "outage")
# Level words from what each level was followed by in the 42-case EAGLE-I check (2026-12-23, typical county share of
# customers out: 1 ~0.6 %, 2 ~0.9 %, 3 ~1.9 %, 4 ~7 %; level 5 never came up in the cases). Durations were dropped:
# EAGLE-I counts customers out, it does not say how long each outage lasted.
OUT_WORDS = {1: "minor, a few scattered", 2: "some outages", 3: "many outages", 4: "widespread", 5: "severe, widespread"}
SLEET_DEPTH = 2.0                 # sleet depth ≈ 2 × its liquid equivalent (ice pellets pack loosely; 2-3 is typical)
# Sperry-Piltz Ice Accumulation Index (SPIA, Sperry & Piltz 2007, NWS Tulsa; 2009 table): rows = radial ice
# (<0.10, 0.10-0.25, 0.25-0.50, 0.50-0.75, 0.75-1.00, 1.00-1.50, >1.50 in), columns = sustained wind
# (<15, 15-25, 25-35, >35 mph)
SPIA_ICE, SPIA_WIND = [0.10, 0.25, 0.50, 0.75, 1.00, 1.50], [15, 25, 35]
SPIA = np.array([[0, 0, 0, 0], [0, 1, 2, 3], [1, 2, 3, 4], [2, 3, 4, 5], [3, 4, 5, 5], [4, 5, 5, 5], [5, 5, 5, 5]])
GUST_LEV = [55, 62, 70, 80, 90]   # ensemble-mean gust (mph) for outage level 1..5 without ice (2026-12-23: was 40/50/58/70/80;
                                  # wind-only flags were mostly false alarms, median 0.6 % of customers out)
STORM_LEV = [(40, 500), (60, 500), (60, 1000)]   # (share of members >= 40 dBZ, CAPE J/kg) for storm level 1 / 2 / 3 (2026-12-23:
                                                 # was >= 50 dBZ 30 % + 500 -> 1, 50 % + 1000 -> 2, no level 3)


def spia(ice_in, wind_mph):
    return SPIA[np.digitize(ice_in, SPIA_ICE), np.digitize(np.nan_to_num(wind_mph), SPIA_WIND)]


SPC_WIND_LEV = [15, 30, 45]          # SPC damaging-wind probability (%) for storm level 1 / 2 / 3; SIGN hatching adds 1


def outage_index(ice, wind, gust, p40, cape, snow, t2c, spc_wind=None, spc_sig=None):
    """Experimental power-outage risk level 0-5 (LocalRAB-OUT x0.2, retuned 2026-12-23 on 42 EAGLE-I cases, still rough),
    per grid point, one hour: the highest of
      ice      SPIA level from ice accreted so far and this hour's sustained wind
      wind     ensemble-mean gust: 55 / 62 / 70 / 80 / 90 mph -> 1..5
      storms   strong echoes in the models (share of members >= 40 dBZ) with CAPE: 40 % and 500 J/kg -> 1,
               60 % and 500 J/kg -> 2, 60 % and 1000 J/kg -> 3 (models cannot place a damaging downburst);
               or the SPC Day 1/2 damaging-wind probability: 15 / 30 / 45 % -> 1 / 2 / 3, +1 inside SIGN hatching
               (spc.py, added 2026-12-22), whichever is higher
      wet snow snow so far >= 4 in (8 in) with the temperature >= 30 °F (heavy, sticky snow on limbs) -> 1 (2)
    Returns (level, driver) with driver 0 none, 1 ice, 2 wind, 3 storms, 4 wet snow."""
    z = np.zeros(ice.shape, int)
    lv_ice = spia(ice, wind)
    lv_wind = np.digitize(np.nan_to_num(gust), GUST_LEV)
    pp, cc = np.nan_to_num(p40), np.nan_to_num(cape)
    lv_storm = np.zeros(ice.shape, int)
    for k, (p, c) in enumerate(STORM_LEV, 1):
        lv_storm = np.where((pp >= p) & (cc >= c), k, lv_storm)
    if spc_wind is not None:
        lv_spc = np.digitize(spc_wind, SPC_WIND_LEV)
        lv_spc = np.where((lv_spc > 0) & np.asarray(spc_sig, bool), np.minimum(lv_spc + 1, 4), lv_spc)
        lv_storm = np.maximum(lv_storm, lv_spc)
    tf = np.nan_to_num(t2c, nan=-99) * 9 / 5 + 32
    lv_snow = np.where(tf >= 30, np.digitize(snow, [4, 8]), 0)
    L = np.stack([z, lv_ice, lv_wind, lv_storm, lv_snow])
    return L.max(axis=0), np.where(L.max(axis=0) > 0, L.argmax(axis=0), 0)


def align(src_times, want):
    """Index into src for each wanted time (-1 if missing)."""
    pos = {t: i for i, t in enumerate(src_times)}
    return np.array([pos.get(t, -1) for t in want])


def take(arr, idx, shape):
    out = np.full((len(idx),) + shape, np.nan, np.float32)
    ok = idx >= 0
    out[ok] = arr[idx[ok]]
    return out


GRID_SRC = "HIFLD transmission lines and retail service territories (archived copy, data mostly 2020-2024)"
UTIL_NAMES = dict(C.UTIL_NAMES)                  # localrab.toml [utility_names]


def util_name(n):
    if n in UTIL_NAMES:
        return UTIL_NAMES[n]
    n = n.split(" - (")[0].replace(" ELEC COOP", " Electric Coop").replace(" ELECTRIC COOP", " Electric Coop")
    return " ".join(w if w in ("Electric", "Coop") else ("of" if w == "OF" else w.capitalize()) for w in n.replace(",", "").replace(" INC", "")
                    .replace(" CORP", "").replace(" LLC", "").split())


def grid_lines(ax):
    """Transmission lines (HIFLD, geo/transmission.json, from tools/fetch_grid.py): 100-230 kV thin, 345 kV+ thick. Under 100 kV skipped."""
    from matplotlib.collections import LineCollection
    if not os.path.exists(os.path.join(CODE, "geo", "transmission.json")):      # optional: tools/fetch_grid.py
        return
    d = json.load(open(os.path.join(CODE, "geo", "transmission.json")))
    segs = {False: [], True: []}
    for ft in d["features"]:
        kv = ft["properties"].get("kv") or 0
        if kv < 100:
            continue
        g = ft["geometry"]
        geoms = g.get("geometries", [g]) if g["type"] == "GeometryCollection" else [g]
        for gg in geoms:
            parts = [gg["coordinates"]] if gg["type"] == "LineString" else gg["coordinates"] if gg["type"] == "MultiLineString" else []
            segs[kv >= 300] += [c for c in parts if len(c) >= 2]
    ax.add_collection(LineCollection(segs[False], colors="#8d6e63", linewidths=0.45, zorder=4))
    ax.add_collection(LineCollection(segs[True], colors="#4e342e", linewidths=1.1, zorder=4))


def utility_levels(lat, lon, level):
    """[(utility, highest level in its area inside the LocalRAB box), ...] for level >= 1, highest first."""
    import spc
    if not os.path.exists(os.path.join(CODE, "geo", "utilities.json")):        # optional: tools/fetch_grid.py
        return []
    d = json.load(open(os.path.join(CODE, "geo", "utilities.json")))
    inside = in_box(lat, lon)
    pts = np.column_stack([lon.ravel(), lat.ravel()])
    top = level.max(axis=0)
    out = []
    for ft in d["features"]:
        g = ft["geometry"]
        if g["type"] not in ("Polygon", "MultiPolygon"):
            continue
        m = spc._mask(g, pts, lat.shape) & inside
        if m.sum() < 4:
            continue
        lv = int(top[m].max())
        if lv >= 1:
            out.append((util_name(ft["properties"]["NAME"]), lv, int((top[m] == lv).sum())))
    out.sort(key=lambda x: (-x[1], -x[2]))
    return [(n, lv) for n, lv, _ in out]


def outage_loop(odir, lat, lon, times, fhr, label, level, driver, sub_extra=""):
    fig, ax = maps.fig_map("", f"{label} · EXPERIMENTAL, roughly checked against 42 past events. Highest of: ice "
                               "(Sperry-Piltz ice index from ice so far + sustained wind), gusts, strong storms "
                               "(echoes ≥ 40 dBZ with CAPE, or the SPC damaging-wind outlook), heavy wet snow. Hatched = ice-driven. "
                               "Brown lines = transmission (thick = 345 kV)." + sub_extra)
    mesh = ax.pcolormesh(lon, lat, np.where(level[0] >= 1, level[0], np.nan), cmap=OUTAGE[0], norm=OUTAGE[1],
                         shading="auto", zorder=1)
    basemap(ax, lat, lon, POINTS, C.HOME)
    try:
        grid_lines(ax)
    except Exception as e:
        print("loops: grid lines failed", repr(e))
    cax = fig.add_axes([0.16, 0.045, 0.7, 0.022])
    cb = fig.colorbar(plt.cm.ScalarMappable(cmap=OUTAGE[0], norm=OUTAGE[1]), cax=cax, orientation="horizontal")
    cb.set_ticks([1.5, 2.5, 3.5, 4.5, 5.5])
    cb.ax.set_xticklabels([f"{k} {OUT_WORDS[k]}" for k in range(1, 6)], fontsize=6.5)
    cb.set_label("power-outage risk level (how many outages to expect)", fontsize=8)
    t = ax.set_title("", fontsize=11, loc="left", weight="bold", pad=maps.title_pad(ax))
    tx = ax.text(0.99, 0.01, "", transform=ax.transAxes, ha="right", va="bottom", fontsize=8.5, weight="bold", zorder=9,
                 color=theme.MAP_INK, bbox=dict(fc="white", ec="#555", lw=0.5, alpha=0.9))
    inside = in_box(lat, lon)
    names = {1: "ice", 2: "wind", 3: "storms", 4: "wet snow"}
    layers = []

    def draw(k):
        nonlocal layers
        for a in layers:
            a.remove()
        layers = []
        L = level[k].astype(float)
        mesh.set_array(np.where(L >= 1, L, np.nan))
        icy = ((driver[k] == 1) & (L >= 1)).astype(float)
        if icy.any():
            layers.append(ax.contourf(lon, lat, icy, levels=[0.5, 1.5], colors="none", hatches=["//"], zorder=2))
        t.set_text(f"Power-outage risk (experimental) · {cst(times[k])}\nf{int(fhr[k]):02d}")
        m = int(L[inside].max())
        if m:
            d = np.bincount(driver[k][inside & (level[k] == m)], minlength=5)[1:]
            tx.set_text(f"highest in LocalRAB area: level {m} ({names[int(d.argmax()) + 1]})")
        else:
            tx.set_text("highest in LocalRAB area: below level 1")
    frames = frames_of(draw, len(times), fig)
    dst = os.path.join(odir, "outage.gif")
    save_gif(frames, dst, OUT_COL + ["#000000", "#ffffff", "#9aa3ad", "#30343a", "#8d6e63", "#4e342e"], last=2500)
    return dst


def hazard_loops(odir, f, V, lat, lon, times, fhr, label, snow, out):
    """Ice, sleet, gust, wind chill and outage-risk loops (2026-12-22). Each is isolated: one failing never stops the rest."""
    inside = in_box(lat, lon)
    shp = lat.shape
    ice = sleet = None
    if "ice1h" in f.variables:
        ice = np.cumsum(np.clip(np.nan_to_num(V("ice1h")), 0, None), axis=0)
        sleet = np.cumsum(np.clip(np.nan_to_num(V("sleet1h")), 0, None), axis=0) * SLEET_DEPTH
        try:
            dst = loop_field(odir, "ice_acc", lat, lon, times, fhr, ice, maps.ICE, "Ice accretion so far",
                             f"{label} · radial ice on wires and limbs, same method as the ice map (simplified FRAM: "
                             "0.6 × freezing-rain liquid where it is 32 °F or colder)", "inches of radial ice", "{:.2f} in")
            out["ice_acc"] = dict(file=os.path.basename(dst), peak=max(0.0, round(float(ice[-1][inside].max()), 2)), unit="in")
        except Exception as e:
            _failed("ice_acc", e)
        try:
            dst = loop_field(odir, "sleet_acc", lat, lon, times, fhr, sleet, SLEET, "Sleet so far",
                             f"{label} · ice-pellet depth ≈ {SLEET_DEPTH:g} × its liquid (precipitation × LocalRAB-PT "
                             "sleet chance)", "inches of sleet on the ground (no melting)", "{:.2f} in")
            out["sleet_acc"] = dict(file=os.path.basename(dst), peak=max(0.0, round(float(sleet[-1][inside].max()), 2)), unit="in")
        except Exception as e:
            _failed("sleet_acc", e)
    hz = os.path.join(odir, "hazards.npz")
    if not os.path.exists(hz):
        return
    z = np.load(hz)
    ht = [dt.datetime.fromisoformat(str(v)) for v in z["valid"]]
    ix = align(ht, times)
    gust, wind = take(z["gust_mean"], ix, shp), take(z["wind_mean"], ix, shp)
    p40 = take(z["p_refc40"], ix, shp)
    if np.isfinite(gust).any():
        try:
            dst = loop_field(odir, "gust", lat, lon, times, fhr, gust, GUST, "Wind gusts",
                             f"{label} · ensemble-mean peak gust in the hour (HRRR/RAP/RRFS surface gust); "
                             "58 mph = severe-thunderstorm criterion", "mph", "{:.0f} mph", when="at")
            out["gust"] = dict(file=os.path.basename(dst), peak=round(float(np.nanmax(np.where(inside, gust, np.nan)))),
                               unit="mph")
        except Exception as e:
            _failed("gust", e)
    t2 = V("t2m_corrected") if "t2m_corrected" in f.variables else None
    if t2 is not None:
        t2 = np.where(t2 < -100, np.nan, t2)
    if t2 is not None and np.isfinite(wind).any():
        try:
            tf = t2 * 9 / 5 + 32
            mph = np.nan_to_num(wind)
            wc = 35.74 + 0.6215 * tf - 35.75 * mph ** 0.16 + 0.4275 * tf * mph ** 0.16
            wc = np.where((tf <= 50) & (mph >= 3), wc, tf)
            wc = np.where(wc < 40, wc, np.nan)                   # only where it feels colder than 40 °F
            dst = loop_field(odir, "wchill", lat, lon, times, fhr, wc, WCHILL, "Wind chill",
                             f"{label} · NWS wind-chill formula from LocalRAB-T temperature and ensemble-mean 10 m wind; "
                             "blank = above 40 °F", "°F (feels-like)", "{:.0f} °F", when="at", stat="min", extend="min")
            v = np.where(inside, wc, np.nan)
            out["wchill"] = dict(file=os.path.basename(dst), unit="°F",
                                 peak=None if np.all(np.isnan(v)) else round(float(np.nanmin(v))))
        except Exception as e:
            _failed("wchill", e)
    try:
        cape = np.zeros((len(times),) + shp, np.float32)
        ip = os.path.join(odir, "instab.npz")
        if os.path.exists(ip):
            zi = np.load(ip)
            ii = align([dt.datetime.fromisoformat(str(v)) for v in zi["valid"]], times)
            cape = np.fmax(take(zi["sbcape"], ii, shp), take(zi["mucape"], ii, shp))
        ice0 = ice if ice is not None else np.zeros((len(times),) + shp)
        S = None
        try:                                                      # SPC outlooks issued before this cycle (spc.py)
            import spc
            S = spc.outlooks(times, lat, lon, times[0] - dt.timedelta(hours=float(fhr[0])),
                             os.path.join(C.OUT, "cache", "spc"))
        except Exception as e:
            print("loops: SPC outlooks failed", repr(e))
        lev, drv = zip(*[outage_index(ice0[k], wind[k], gust[k], p40[k], cape[k], snow[k],
                                      t2[k] if t2 is not None else np.full(shp, np.nan),
                                      S["wind"][k] if S else None, S["sig"][k] if S else None) for k in range(len(times))])
        lev, drv = np.array(lev), np.array(drv)
        np.savez_compressed(os.path.join(odir, "outage.npz"), level=lev.astype(np.int8), driver=drv.astype(np.int8),
                            valid=np.array([t.strftime("%Y-%m-%dT%H:00") for t in times]), lat=lat.astype(np.float32),
                            lon=lon.astype(np.float32))           # hourly grids, for calib/outage_calib.py
        dst = outage_loop(odir, lat, lon, times, fhr, label, lev, drv)
        m = int(lev[:, inside].max())
        drivers = {1: "ice", 2: "wind", 3: "storms", 4: "wet snow"}
        dm = drv[:, inside][lev[:, inside] == m] if m else np.array([], int)
        out["outage"] = dict(file=os.path.basename(dst), peak=m, unit="level", words=OUT_WORDS.get(m, "none expected"),
                             driver=drivers[int(np.bincount(dm, minlength=5)[1:].argmax()) + 1] if m else None,
                             experimental=True, spc=S["issued"] if S else [],
                             spc_wind=int(S["wind"][:, inside].max()) if S else None)
        try:
            out["outage"]["utilities"] = [f"{n} {lv}" for n, lv in utility_levels(lat, lon, lev)[:6]]
        except Exception as e:
            print("loops: utility levels failed", repr(e))
    except Exception as e:
        _failed("outage", e)


# ---------------------------------------------------------------- added 2026-12-22 (round 3): winter total, freeze, heat, fog, paintball
FRZH = cmap_levels([1, 3, 6, 12, 24, 36, 48, 999], ["#e1f5fe", "#81d4fa", "#29b6f6", "#0288d1", "#01579b", "#311b92", "#1a0033"],
                   "frzh")
HEAT = cmap_levels([80, 90, 100, 105, 110, 115, 125], ["#fff59d", "#ffcc80", "#ff9800", "#f4511e", "#c62828", "#880e4f"], "heat")
FOG = cmap_levels([10, 30, 50, 70, 90, 100], ["#eceff1", "#b0bec5", "#78909c", "#546e7a", "#263238"], "fog")
PAINT_COL = theme.scale("members", ["#e41a1c", "#377eb8", "#4daf4a", "#984ea3", "#ff7f00", "#a65628", "#f781bf", "#17becf", "#bcbd22", "#666666",
             "#1b9e77", "#d95f02"])
HEAT_REL, FOG_REL, FREEZE_HOURS_REL, PAINT_REL = 105.0, 40.0, 24, 30.0
FOG_AREA = 10                     # "dense" = the 10th-highest point in the box (~90 km² of 3 km cells), not one stray cell


def heat_index(tf, rh):
    """NWS heat index (°F): Steadman's simple form, Rothfusz regression where that is >= 80 °F, with the NWS adjustments."""
    hi = 0.5 * (tf + 61 + (tf - 68) * 1.2 + rh * 0.094)
    r = (-42.379 + 2.04901523 * tf + 10.14333127 * rh - 0.22475541 * tf * rh - 0.00683783 * tf ** 2 - 0.05481717 * rh ** 2
         + 0.00122874 * tf ** 2 * rh + 0.00085282 * tf * rh ** 2 - 0.00000199 * tf ** 2 * rh ** 2)
    dry = (rh < 13) & (tf >= 80) & (tf <= 112)
    r = np.where(dry, r - (13 - rh) / 4 * np.sqrt(np.clip(17 - np.abs(tf - 95), 0, None) / 17), r)
    wet = (rh > 85) & (tf >= 80) & (tf <= 87)
    r = np.where(wet, r + (rh - 85) / 10 * (87 - tf) / 5, r)
    return np.where((hi + tf) / 2 >= 80, r, hi)


def rh_of(tc, tdc):
    es = lambda x: 6.112 * np.exp(17.67 * x / (x + 243.5))
    return np.clip(100 * es(np.minimum(tdc, tc)) / es(tc), 0, 100)


def cape_grid(odir, times, shp):
    ip = os.path.join(odir, "instab.npz")
    if not os.path.exists(ip):
        return np.zeros((len(times),) + shp, np.float32)
    zi = np.load(ip)
    ii = align([dt.datetime.fromisoformat(str(v)) for v in zi["valid"]], times)
    return np.fmax(take(zi["sbcape"], ii, shp), take(zi["mucape"], ii, shp))


def more_loops(odir, f, V, lat, lon, times, fhr, label, snow, out):
    """Winter total, freezing line, heat index, fog and paintball loops (2026-12-22, round 3). Each is isolated."""
    inside = in_box(lat, lon)
    shp = lat.shape
    t2 = V("t2m_corrected") if "t2m_corrected" in f.variables else None
    if t2 is not None:
        t2 = np.where(t2 < -100, np.nan, t2)
    if "ice1h" in f.variables:                                     # winter total: snow + sleet on the ground, ice lines
        try:
            ice = np.cumsum(np.clip(np.nan_to_num(V("ice1h")), 0, None), axis=0)
            sleet = np.cumsum(np.clip(np.nan_to_num(V("sleet1h")), 0, None), axis=0) * SLEET_DEPTH
            depth = snow + sleet
            ICE_LINES = [0.1, 0.25, 0.5]

            def ice_lines(ax, k):
                if ice[k].max() < ICE_LINES[0]:
                    return []
                cs = ax.contour(lon, lat, ice[k], levels=ICE_LINES, colors="#c2185b", linewidths=[1.0, 1.6, 2.2], zorder=4)
                return [cs]
            dst = loop_field(odir, "winter_acc", lat, lon, times, fhr, depth, SNOW, "Winter weather so far",
                             f"{label} · snow + sleet on the ground (color, the snow and sleet loops added up); magenta "
                             "lines = radial ice 0.10 / 0.25 / 0.50 in", "inches of snow + sleet", "{:.1f} in",
                             extra=ice_lines, swatch=["#c2185b"])
            pk = lambda a: float(a[-1][inside].max())
            kinds = sum([pk(snow) >= 0.1, pk(sleet) >= 0.1, pk(ice) >= 0.02])
            out["winter_acc"] = dict(file=os.path.basename(dst), peak=max(0.0, round(pk(depth), 1)), unit="in",
                                     ice=max(0.0, round(pk(ice), 2)), kinds=kinds)
        except Exception as e:
            _failed("winter_acc", e)
    if t2 is not None:
        tf = t2 * 9 / 5 + 32
        try:                                                       # freezing line + hours at or below 32 °F so far
            hrs = np.cumsum(np.nan_to_num(tf, nan=99) <= 32, axis=0).astype(float)
            from scipy.ndimage import gaussian_filter                # lines from a lightly smoothed field (~6 km), so a
            tfs = np.array([gaussian_filter(np.nan_to_num(x, nan=np.nanmean(x)), 2) for x in tf])   # 31.9/32.1 checkerboard draws no rings

            def lines(ax, k):
                if np.isnan(tf[k]).all() or not ((tfs[k].min() <= 32) and (tfs[k].max() >= 28)):
                    return []
                return [ax.contour(lon, lat, tfs[k], levels=[28, 32], colors=["#1a237e", "#0d47a1"], linewidths=[1.2, 2.4],
                                   linestyles=["dashed", "solid"], zorder=4)]
            dst = loop_field(odir, "freeze", lat, lon, times, fhr, hrs, FRZH, "Freezing line",
                             f"{label} · solid blue = 32 °F now, dashed = 28 °F (hard freeze), LocalRAB-T temperature; color = "
                             "hours at or below 32 °F so far", "hours at or below freezing since the start", "{:.0f} h",
                             extra=lines, swatch=["#1a237e", "#0d47a1"])
            v = np.where(inside, tf, np.nan)
            out["freeze"] = dict(file=os.path.basename(dst), peak=int(hrs[-1][inside].max()), unit="h",
                                 tmin=None if np.isnan(v).all() else round(float(np.nanmin(v))))
        except Exception as e:
            _failed("freeze", e)
        if "d2m_corrected" in f.variables:
            try:                                                   # heat index, only where it is 80 °F or more
                td = V("d2m_corrected")
                td = np.where(td < -100, np.nan, td)
                hi = heat_index(tf, rh_of(t2, td))
                hi = np.where(hi >= 80, hi, np.nan)
                if np.isfinite(hi[:, inside]).any():
                    dst = loop_field(odir, "heat", lat, lon, times, fhr, hi, HEAT, "Heat index",
                                     f"{label} · NWS heat index from LocalRAB-T temperature and dewpoint; blank = under 80 °F; "
                                     "105 °F = a common heat-advisory level", "°F (feels-like)", "{:.0f} °F", when="at")
                    out["heat"] = dict(file=os.path.basename(dst), unit="°F",
                                       peak=round(float(np.nanmax(np.where(inside, hi, np.nan)))))
            except Exception as e:
                _failed("heat", e)
    hz = os.path.join(odir, "hazards.npz")
    if not os.path.exists(hz):
        return
    z = np.load(hz)
    ix = align([dt.datetime.fromisoformat(str(v)) for v in z["valid"]], times)
    if "p_vis1" in z.files and (z["members_vis"] > 0).any():
        try:                                                       # fog / low visibility
            p1, p025 = take(z["p_vis1"], ix, shp), take(z["p_vis025"], ix, shp)
            wet = np.nan_to_num(V("pop1h")) >= 20                # low visibility in rain or storms is not fog: left out
            p1, p025 = np.where(wet, np.nan, p1), np.where(wet, 0, p025)

            def dense(ax, k):
                m = np.nan_to_num(p025[k]) >= 50
                if not m.any():
                    return []
                return [ax.contourf(lon, lat, m.astype(float), levels=[0.5, 1.5], colors="none", hatches=[".."], zorder=2)]
            dst = loop_field(odir, "fog", lat, lon, times, fhr, p1, FOG, "Fog / low visibility",
                             f"{label} · share of members with surface visibility under 1 mile (color); dots = half or "
                             "more under 1/4 mile (dense fog); blank where 20 % or more of members have rain that hour", "% of members under 1 mile", "{:.0f} %", when="at",
                             swatch=["#000000"], extend="neither")
            out["fog"] = dict(file=os.path.basename(dst), unit="%",
                              peak=round(float(np.nanmax(np.where(inside, p1, np.nan)))) if np.isfinite(p1).any() else 0,
                              dense=round(float(max(np.sort(np.nan_to_num(p025[k][inside]))[-FOG_AREA] for k in range(len(times))))))
        except Exception as e:
            _failed("fog", e)
    if "p_refc40" in z.files and (np.nan_to_num(z["p_refc40"]) >= ETA_SHARE).any():
        try:                                                       # estimated storm timing (2026-12-22)
            dst, when, fh = eta_loop(odir, z, ix, lat, lon, times, fhr, label)
            near = {n: w for n, w in when.items() if w and n in C.ETA_NEAR}
            out["eta"] = dict(file=os.path.basename(dst), peak=fh.get(C.HOME), unit=f"forecast hour storms reach {C.HOME}",
                              arrive=when, towns=len(near),
                              arrive_text=", ".join(f"{n} ~{w}" for n, w in near.items()) or "none of " + ", ".join(C.ETA_NEAR))
        except Exception as e:
            _failed("eta", e)
    if "paint" in z.files and z["paint"].any():
        try:
            dst, peak, storm = paint_loop(odir, z, ix, lat, lon, times, fhr, label, cape_grid(odir, times, shp))
            out["paint"] = dict(file=os.path.basename(dst), peak=peak, unit="% of members", storm=storm)
        except Exception as e:
            _failed("paint", e)


def paint_loop(odir, z, ix, lat, lon, times, fhr, label, cape, key="paint", name="paint", title="Paintball (strong echoes)",
               sub="each color = one member's strong echoes (composite reflectivity ≥ 40 dBZ, heavy rain or storms)"):
    """Paintball: every member's >= 40 dBZ composite-reflectivity area, one color per member (key = another per-member
    mask in hazards.npz, e.g. hail_paint, 2026-12-22)."""
    P, names = z[key], [str(n) for n in z["paint_members"]]
    cols = (PAINT_COL * 3)[:len(names)]
    fig, ax = maps.fig_map("", f"{label} · {sub}; where the colors pile up, the members agree")
    basemap(ax, lat, lon, POINTS, C.HOME)
    from matplotlib.patches import Patch
    fig.legend(handles=[Patch(color=c, label=n) for c, n in zip(cols, names)], loc="lower center", ncol=min(6, len(names)),
               fontsize=7, frameon=False, labelcolor=theme.MAP_FRAME_TEXT, bbox_to_anchor=(0.5, -0.01))
    t = ax.set_title("", fontsize=11, loc="left", weight="bold", pad=maps.title_pad(ax))
    tx = ax.text(0.99, 0.01, "", transform=ax.transAxes, ha="right", va="bottom", fontsize=8.5, weight="bold", zorder=9,
                 color=theme.MAP_INK, bbox=dict(fc="white", ec="#555", lw=0.5, alpha=0.9))
    inside = in_box(lat, lon)
    layers = []
    share = np.zeros((len(times),) + lat.shape)

    def draw(k):
        nonlocal layers
        for a in layers:
            a.remove()
        layers = []
        i = ix[k]
        n = 0
        if i >= 0:
            for j, c in enumerate(cols):
                m = P[i, j]
                if m.any():
                    n += 1
                    layers.append(ax.contourf(lon, lat, m.astype(float), levels=[0.5, 1.5], colors=[c], alpha=0.55, zorder=2))
            share[k] = 100 * P[i].mean(axis=0)
        t.set_text(f"{title} · {cst(times[k])}\nf{int(fhr[k]):02d}")
        tx.set_text(f"members with it in LocalRAB area: {int(P[i][:, inside].any(axis=1).sum()) if i >= 0 else 0}"
                    f" of {len(names)}")
    frames = frames_of(draw, len(times), fig)
    dst = os.path.join(odir, name + ".gif")
    save_gif(frames, dst, cols + ["#000000", "#ffffff", "#9aa3ad", "#30343a"], last=2500)
    peak = round(float(share[:, inside].max()))
    storm = bool(((share >= PAINT_REL) & (np.nan_to_num(cape) >= 500))[:, inside].any())
    return dst, peak, storm


# ---------------------------------------------------------------- added 2026-12-22 (round 4): severe storms, fire, road ice,
# flood, flight categories, smoke. Fields from hazards.npz (targets/hazards.py) and the NetCDF; each loop is isolated.
PROB_COL = theme.scale("hailp", ["#c8e6c9", "#81c784", "#fdd835", "#fb8c00", "#e53935", "#8e24aa"])
HAILP = cmap_levels([10, 20, 30, 50, 70, 90, 101], PROB_COL, "hailp")
UHP = cmap_levels([10, 20, 30, 50, 70, 90, 101], ["#e1bee7", "#ba68c8", "#8e24aa", "#e53935", "#b71c1c", "#3e0000"], "uhp")
LTNGP = cmap_levels([10, 30, 50, 70, 90, 101], ["#fff9c4", "#ffee58", "#fbc02d", "#f57f17", "#bf360c"], "ltngp")
FLOODP = cmap_levels([5, 10, 20, 30, 50, 70, 101], ["#bbdefb", "#64b5f6", "#1e88e5", "#3949ab", "#7b1fa2", "#c2185b"], "floodp")
SMOKE = cmap_levels([5, 12, 35, 55, 150, 250, 500], ["#eceff1", "#cfd8dc", "#a1887f", "#8d6e63", "#6d4c41", "#3e2723"], "smoke")
SEV_COL = theme.scale("severe", ["#ffeb3b", "#fb8c00", "#d50000"])
SEVERE = cmap_levels([1, 2, 3, 4], SEV_COL, "severe")
SEV_WORDS = {1: "isolated severe", 2: "scattered severe", 3: "significant severe"}
FIRE_COL = theme.scale("fire", ["#ffcc80", "#ef6c00", "#b71c1c"])
FIRE = cmap_levels([1, 2, 3, 4], FIRE_COL, "fire")
FIRE_WORDS = {1: "elevated", 2: "critical (Red Flag-like)", 3: "extreme"}
ROAD_COL = theme.scale("road", ["#b3e5fc", "#4fc3f7", "#d81b60"])
ROAD = cmap_levels([1, 2, 3, 4], ROAD_COL, "road")
ROAD_WORDS = {1: "frost / black ice possible", 2: "wet roads freezing", 3: "freezing rain glaze"}
FLT_COL = theme.scale("flight", ["#43a047", "#1e88e5", "#e53935", "#d81b60"])
FLIGHT = cmap_levels([0, 1, 2, 3, 4], FLT_COL, "flight")
FLT_WORDS = ["VFR", "MVFR", "IFR", "LIFR"]
HAIL_REL, UH_REL, LTNG_REL, FLOOD_REL, FLOOD3_REL, SMOKE_REL, SMOKE_MIN = 30.0, 30.0, 60.0, 30.0, 2.0, 35.0, 12.0
FLIGHT_AREA = 0.25                # IFR or worse over a quarter of the box = worth sending
SEV_AREA = 4                      # severe / fire / road levels count only over >= 4 cells (~36 km²), not one stray cell


def area_peak(level, inside, n=SEV_AREA):
    """Highest level reached over at least n grid cells inside the box, in any hour."""
    best = 0
    for L in level:
        v = np.sort(np.nan_to_num(L[inside]).ravel())
        if v.size >= n:
            best = max(best, int(v[-n]))
    return best


def severe_level(gust_mean, gust_p90, p40, p_hail1, p_hail2, p_uh75, uh_max):
    """Combined severe-storm level 0-3 for one hour (2026-12-22), highest of
      wind  (only with storms: >= 20 % of members >= 40 dBZ) gust p90 >= 58 mph -> 1, mean >= 58 -> 2, mean >= 75 -> 3
      hail  >= 30 % of members with 1 in+ -> 1, >= 30 % with 2 in+ -> 2, >= 60 % with 2 in+ -> 3
      UH    >= 30 % of members with 2-5 km UH >= 75 m²/s² nearby -> 1, >= 60 % -> 2, >= 60 % and a member >= 150 -> 3
    Returns (level, driver) with driver 0 none, 1 wind, 2 hail, 3 rotating storms (UH)."""
    n = lambda a: np.nan_to_num(a)
    storms = n(p40) >= 20
    w = np.where(storms, np.where(n(gust_mean) >= 75, 3, np.where(n(gust_mean) >= 58, 2, np.where(n(gust_p90) >= 58, 1, 0))), 0)
    h = np.where(n(p_hail2) >= 60, 3, np.where(n(p_hail2) >= 30, 2, np.where(n(p_hail1) >= 30, 1, 0)))
    u = np.where((n(p_uh75) >= 60) & (n(uh_max) >= 150), 3, np.where(n(p_uh75) >= 60, 2, np.where(n(p_uh75) >= 30, 1, 0)))
    L = np.stack([np.zeros_like(w), w, h, u])
    return L.max(axis=0), np.where(L.max(axis=0) > 0, L.argmax(axis=0), 0)


def level_loop(odir, name, lat, lon, times, fhr, level, cm_norm, cols, words, title, sub, cb_label, extra=None, swatch=()):
    """Category loop (levels 1..n, blank below 1) with a worded color bar."""
    fig, ax = maps.fig_map("", sub)
    mesh = ax.pcolormesh(lon, lat, np.where(level[0] >= 1, level[0], np.nan), cmap=cm_norm[0], norm=cm_norm[1],
                         shading="auto", zorder=1)
    basemap(ax, lat, lon, POINTS, C.HOME)
    cax = fig.add_axes([0.16, 0.045, 0.7, 0.022])
    cb = fig.colorbar(plt.cm.ScalarMappable(cmap=cm_norm[0], norm=cm_norm[1]), cax=cax, orientation="horizontal")
    b = list(cm_norm[1].boundaries)
    cb.set_ticks([(x + y) / 2 for x, y in zip(b, b[1:])])
    cb.ax.set_xticklabels([words[int(x)] for x in b[:-1]], fontsize=7)
    cb.set_label(cb_label, fontsize=8)
    t = ax.set_title("", fontsize=11, loc="left", weight="bold", pad=maps.title_pad(ax))
    tx = ax.text(0.99, 0.01, "", transform=ax.transAxes, ha="right", va="bottom", fontsize=8.5, weight="bold", zorder=9,
                 color=theme.MAP_INK, bbox=dict(fc="white", ec="#555", lw=0.5, alpha=0.9))
    inside = in_box(lat, lon)
    lo = b[0]
    layers = []

    def draw(k):
        nonlocal layers
        for a in layers:
            a.remove()
        layers = list(extra(ax, k)) if extra else []
        L = level[k].astype(float)
        mesh.set_array(np.where(L >= 1 if lo >= 1 else np.isfinite(L), L, np.nan))
        t.set_text(f"{title} · {cst(times[k])}\nf{int(fhr[k]):02d}")
        m = int(np.nanmax(np.where(inside, L, np.nan))) if np.isfinite(L[inside]).any() else -1
        tx.set_text(f"worst in LocalRAB area: {words[m] if m >= max(lo, 0) else 'none'}")
    frames = frames_of(draw, len(times), fig)
    dst = os.path.join(odir, name + ".gif")
    save_gif(frames, dst, list(cols) + ["#000000", "#ffffff", "#9aa3ad", "#30343a"] + list(swatch), last=2500)
    return dst


def severe_loops(odir, f, V, lat, lon, times, fhr, label, out):
    """Hail, hail paintball, UH tracks, lightning, combined severe, fire weather, road ice, flood, flight categories and
    smoke loops (2026-12-22, round 4). Each is isolated: one failing never stops the rest."""
    inside = in_box(lat, lon)
    shp = lat.shape
    nT = len(times)
    t2 = V("t2m_corrected") if "t2m_corrected" in f.variables else None
    td = V("d2m_corrected") if "d2m_corrected" in f.variables else None
    t2 = None if t2 is None else np.where(t2 < -100, np.nan, t2)
    td = None if td is None else np.where(td < -100, np.nan, td)
    q = np.nan_to_num(V("qpf1h"))
    pop = np.nan_to_num(V("pop1h"))
    hz = os.path.join(odir, "hazards.npz")
    z = np.load(hz) if os.path.exists(hz) else None
    ix = align([dt.datetime.fromisoformat(str(v)) for v in z["valid"]], times) if z is not None else None
    T = lambda k: take(z[k], ix, shp)
    nmem = lambda k: int(z[f"members_{k}"].max()) if z is not None and f"members_{k}" in z.files else 0
    bmax = lambda a: float(np.nanmax(np.where(inside, a, np.nan))) if np.isfinite(np.where(inside, a, np.nan)).any() else 0.0

    if nmem("hail"):                                               # hail
        try:
            p1, p2, hm = T("p_hail1"), T("p_hail2"), T("hail_max")

            def big(ax, k):
                m = np.nan_to_num(p2[k]) > 0
                return [ax.contourf(lon, lat, m.astype(float), levels=[0.5, 1.5], colors="none", hatches=[".."], zorder=2)] if m.any() else []
            dst = loop_field(odir, "hail", lat, lon, times, fhr, p1, HAILP, "Hail",
                             f"{label} · share of members with hail of 1 in or larger at the ground in the hour (color; HRRR/RRFS "
                             f"hail size, {nmem('hail')} members have it); dots = at least one member with 2 in+", "% of members with 1 in+ hail",
                             "{:.0f} %", extra=big, when="at", swatch=["#000000"], extend="neither")
            out["hail"] = dict(file=os.path.basename(dst), peak=round(bmax(p1)), unit="% of members", hmax=round(bmax(hm), 1),
                               p2=round(bmax(p2)))
        except Exception as e:
            _failed("hail", e)
        if z["hail_paint"].any():
            try:
                dst, peak, _ = paint_loop(odir, z, ix, lat, lon, times, fhr, label, np.zeros((nT,) + shp), key="hail_paint",
                                          name="hailpaint", title="Hail paintball (1 in+)",
                                          sub="each color = one member's hail of 1 in or larger in the hour; RAP has no hail field")
                out["hailpaint"] = dict(file=os.path.basename(dst), peak=peak, unit="% of members")
            except Exception as e:
                _failed("hailpaint", e)
    if nmem("uh"):                                                 # updraft helicity: rotating-storm tracks
        try:
            pu, um = T("p_uh75"), T("uh_max")
            UP, names = z["uh_paint"], [str(n) for n in z["paint_members"]]
            cols = (PAINT_COL * 3)[:len(names)]
            track = np.zeros((nT, len(names)) + shp, bool)
            acc = np.zeros((len(names),) + shp, bool)
            for k in range(nT):
                if ix[k] >= 0:
                    acc |= UP[ix[k]]
                track[k] = acc

            def tracks(ax, k):
                arts = []
                for j, c in enumerate(cols):
                    if track[k, j].any():
                        arts.append(ax.contour(lon, lat, track[k, j].astype(float), levels=[0.5], colors=[c], linewidths=1.1, zorder=3))
                return arts
            dst = loop_field(odir, "uh", lat, lon, times, fhr, pu, UHP, "Rotating storms (updraft helicity)",
                             f"{label} · color = share of members with 2-5 km updraft helicity ≥ 75 m²/s² within ~25 km in the hour "
                             "(supercells); lines = each member's tracks so far (one color per member)", "% of members",
                             "{:.0f} %", extra=tracks, when="at", swatch=cols, extend="neither")
            out["uh"] = dict(file=os.path.basename(dst), peak=round(bmax(pu)), unit="% of members", uhmax=round(bmax(um)))
        except Exception as e:
            _failed("uh", e)
    if nmem("ltng"):                                               # lightning
        try:
            pl = T("p_ltng")
            dst = loop_field(odir, "lightning", lat, lon, times, fhr, pl, LTNGP, "Lightning",
                             f"{label} · share of members with lightning in the hour (HRRR/RRFS lightning threat, RAP lightning)",
                             "% of members with lightning", "{:.0f} %", when="at", extend="neither")
            out["lightning"] = dict(file=os.path.basename(dst), peak=round(bmax(pl)), unit="% of members")
        except Exception as e:
            _failed("lightning", e)
    if z is not None and (nmem("hail") or nmem("uh")):             # combined severe
        try:
            g = lambda k: T(k) if k in z.files else np.full((nT,) + shp, np.nan)
            sev = [severe_level(*(x[k] for x in (g("gust_mean"), g("gust_p90"), g("p_refc40"), g("p_hail1"), g("p_hail2"),
                                                 g("p_uh75"), g("uh_max")))) for k in range(nT)]
            lev, drv = np.array([s[0] for s in sev]), np.array([s[1] for s in sev])
            np.savez_compressed(os.path.join(odir, "severe.npz"), level=lev.astype(np.int8), driver=drv.astype(np.int8),
                                valid=np.array([t.strftime("%Y-%m-%dT%H:00") for t in times]))
            dst = level_loop(odir, "severe", lat, lon, times, fhr, lev, SEVERE, SEV_COL, SEV_WORDS, "Severe storms",
                             f"{label} · highest of: damaging gusts with storms (58 mph+), hail (1 in / 2 in+) and rotating storms "
                             "(updraft helicity), by how many members agree", "severe-storm level")
            m = area_peak(lev, inside)
            dm = drv[:, inside][lev[:, inside] == m] if m else np.array([], int)
            out["severe"] = dict(file=os.path.basename(dst), peak=m, unit="level",
                                 driver={1: "wind", 2: "hail", 3: "rotating storms"}[int(np.bincount(dm, minlength=4)[1:].argmax()) + 1] if m else None)
        except Exception as e:
            _failed("severe", e)
    if t2 is not None and td is not None and z is not None:       # grassfire weather
        try:
            rh = rh_of(t2, td)
            gust = T("gust_mean")
            gg, dry = np.nan_to_num(gust), np.where(pop >= 20, 101, rh)       # raining = no fire weather
            lev = np.where((dry <= 10) & (gg >= 35), 3, np.where((dry <= 15) & (gg >= 25), 2, np.where((dry <= 25) & (gg >= 20), 1, 0)))
            dst = level_loop(odir, "fire", lat, lon, times, fhr, lev, FIRE, FIRE_COL, FIRE_WORDS, "Grassfire weather",
                             f"{label} · humidity from LocalRAB-T temperature/dewpoint + ensemble-mean gusts: elevated RH ≤ 25 % with "
                             "gusts ≥ 20 mph, critical ≤ 15 % / 25 mph, extreme ≤ 10 % / 35 mph (fuel dryness not included)",
                             "fire-weather level")
            v = np.where(inside, rh, np.nan)
            out["fire"] = dict(file=os.path.basename(dst), peak=area_peak(lev, inside), unit="level",
                               rhmin=None if np.isnan(v).all() else round(float(np.nanmin(v))))
        except Exception as e:
            _failed("fire", e)
    if nmem("skin") and t2 is not None and td is not None:        # road ice / black ice / bridge frost
        try:
            skin = T("skin_mean")                                   # °F
            tf, tdf = t2 * 9 / 5 + 32, td * 9 / 5 + 32
            surf = np.fmin(skin, tf)                                # bridges follow the air temperature
            pf = np.nan_to_num(V("ptype_prob_fzra"))
            pf = pf if pf.max() > 1.5 else pf * 100
            cold = np.nan_to_num(surf, nan=99) <= 32
            wet = q >= 0.254                                        # >= 0.01 in in the hour
            frost = cold & ~wet & (np.nan_to_num(tdf, nan=-99) >= np.nan_to_num(surf, nan=99) - 1)
            lev = np.where(cold & (pf >= 30) & wet, 3, np.where(cold & wet, 2, np.where(frost, 1, 0)))
            dst = level_loop(odir, "roadice", lat, lon, times, fhr, lev, ROAD, ROAD_COL, ROAD_WORDS, "Road ice",
                             f"{label} · surface at or below 32 °F (HRRR/RAP skin temperature, or the air for bridges) with: frost "
                             "(dewpoint at the surface temperature), any precipitation, or freezing rain (LocalRAB-PT ≥ 30 %)",
                             "road-ice level")
            out["roadice"] = dict(file=os.path.basename(dst), peak=area_peak(lev, inside), unit="level",
                                  skinmin=round(-bmax(-skin)) if np.isfinite(skin[:, inside]).any() else None)
        except Exception as e:
            _failed("roadice", e)
    if z is not None and "p_qpf1" in z.files:                      # flash flooding
        try:
            p1 = T("p_qpf1")
            r3 = np.array([q[max(0, k - 2):k + 1].sum(axis=0) for k in range(nT)]) / 25.4     # 3-h total, ensemble mean

            def tot(ax, k):
                if r3[k].max() < 1:
                    return []
                return [ax.contour(lon, lat, r3[k], levels=[1, 2, 3], colors="#0d47a1", linewidths=[0.8, 1.4, 2.0], zorder=4)]
            dst = loop_field(odir, "flood", lat, lon, times, fhr, p1, FLOODP, "Heavy rain / flash flooding",
                             f"{label} · color = share of members with 1 in or more in the hour; blue lines = ensemble-mean "
                             "rain in the last 3 h, 1 / 2 / 3 in (flash-flood guidance not compared yet)", "% of members with 1 in+ in an hour",
                             "{:.0f} %", extra=tot, when="at", swatch=["#0d47a1"], extend="neither")
            out["flood"] = dict(file=os.path.basename(dst), peak=round(bmax(p1)), unit="% of members", r3=round(bmax(r3), 2))
        except Exception as e:
            _failed("flood", e)
    if nmem("ceil") and "vis_med" in z.files:                     # aviation flight categories
        try:
            c, vis = T("ceil_med"), T("vis_med")
            cc, vv = np.where(np.isnan(c), np.inf, c), np.nan_to_num(vis, nan=10)
            cat = np.where((cc < 500) | (vv < 1), 3, np.where((cc < 1000) | (vv < 3), 2, np.where((cc <= 3000) | (vv <= 5), 1, 0)))
            cat = np.where(np.isnan(vis) & np.isnan(c), np.nan, cat).astype(float)
            dst = level_loop(odir, "flight", lat, lon, times, fhr, cat, FLIGHT, FLT_COL, FLT_WORDS, "Flight categories",
                             f"{label} · median member ceiling (HRRR/RAP) and visibility: VFR, MVFR (≤ 3000 ft or ≤ 5 mi), IFR "
                             "(< 1000 ft or < 3 mi), LIFR (< 500 ft or < 1 mi)", "flight category")
            share = [float(np.mean(np.nan_to_num(x[inside]) >= 2)) for x in cat]
            pk = area_peak(cat, inside, 10)
            out["flight"] = dict(file=os.path.basename(dst), peak=pk, unit="category (0 VFR .. 3 LIFR)", worst=FLT_WORDS[pk],
                                 ifr=round(100 * max(share)))
        except Exception as e:
            _failed("flight", e)
    if nmem("smoke"):                                              # wildfire smoke, smoky days only
        try:
            sm = T("smoke_mean")
            if bmax(sm) >= SMOKE_MIN:
                dst = loop_field(odir, "smoke", lat, lon, times, fhr, sm, SMOKE, "Near-surface smoke",
                                 f"{label} · HRRR/RAP smoke at 8 m (µg/m³; 35 ≈ unhealthy for sensitive groups as PM2.5)",
                                 "µg/m³ smoke", "{:.0f} µg/m³", when="at")
                out["smoke"] = dict(file=os.path.basename(dst), peak=round(bmax(sm)), unit="µg/m³")
        except Exception as e:
            _failed("smoke", e)


# ---------------------------------------------------------------- added 2026-12-22: estimated storm timing (storm arrival)
ETA_POINTS = dict(C.ETA_POINTS)   # extra towns on this loop only (localrab.toml [storm_path] extra)
ETA_TOWNS = list(C.ETA_TOWNS)     # arrival times in the caption box ([storm_path] towns)
ETA_SHARE = 30.0                  # "storms arrive" = first hour with >= 30 % of members at >= 40 dBZ (the paintball floor)


ETA_MIN_CELLS = 25                # a storm cluster = >= 25 connected 3 km cells (~225 km²) of strong echoes
ETA_SHIFT = 30                    # a cluster may move up to 30 cells (~90 km, ~55 mph) an hour: see storm_tracks
ETA_MERGE = 8                     # two tracks within 8 cells (~24 km) of each other have merged
ETA_KEEP = 25                     # a track keeps next-hour clusters within 25 cells (~75 km) of its point
ETA_TRACKS = 6                    # draw the biggest 6 tracks
ETA_GRAY = theme.scale("storm_share", ["#e0e0e0", "#bdbdbd", "#9e9e9e", "#757575"])


def storm_tracks(hit, lat, lon, p=None):
    """Track storm clusters by motion matching (2026-12-22): a cluster's area (connected cells of `hit`, >= ETA_MIN_CELLS)
    is shifted by up to ETA_SHIFT cells to where it best overlaps the next hour's storms (weighted by the share of members,
    p); the track point moves by that shift (smooth even when clusters merge or split), and the track keeps the next-hour
    clusters it overlaps (points are (frame, lat, lon, cells, y, x) with y, x in grid cells). A track ends when under 30 % of its shifted area still has storms, or when it runs into a cluster another track
    already follows (ETA_MERGE). Clusters not covered by a live
    track start new tracks. Returns tracks as lists of (frame, lat, lon, cells), biggest first, 3+ hours only."""
    from scipy.ndimage import label, center_of_mass
    ny, nx = lat.shape
    w = hit.astype(float) if p is None else np.where(hit, np.nan_to_num(p), 0.0)
    S = ETA_SHIFT
    coarse = [(dy, dx) for dy in range(-S, S + 1, 3) for dx in range(-S, S + 1, 3) if dy * dy + dx * dx <= S * S]

    def shifted(m, dy, dx):
        o = np.zeros_like(m)
        o[max(dy, 0):ny + min(dy, 0), max(dx, 0):nx + min(dx, 0)] = m[max(-dy, 0):ny + min(-dy, 0), max(-dx, 0):nx + min(-dx, 0)]
        return o

    def latlon(y, x):
        j, i = int(np.clip(round(y), 0, ny - 1)), int(np.clip(round(x), 0, nx - 1))
        return float(lat[j, i]), float(lon[j, i])
    tracks, live = [], []                           # live: [track index, mask, (y, x) in grid units]
    for k in range(len(hit)):
        lab, n = label(hit[k])
        cells = np.bincount(lab.ravel(), minlength=n + 1)
        covered = np.zeros(n + 1, bool)
        nxt = []
        for ti, m, (y, x) in live:                  # continue each live track from hour k-1 into hour k
            ys, xs = np.nonzero(m)

            def score(dy, dx):
                yy, xx = ys + dy, xs + dx
                ok = (yy >= 0) & (yy < ny) & (xx >= 0) & (xx < nx)
                return w[k][yy[ok], xx[ok]].sum() - 1e-3 * (dy * dy + dx * dx)   # ties: the smaller move
            bs = max(coarse, key=lambda s_: score(*s_))                         # 3-cell steps, then refine
            bs = max(((bs[0] + a, bs[1] + b) for a in range(-2, 3) for b in range(-2, 3)), key=lambda s_: score(*s_))
            sm = shifted(m, *bs)
            if (sm & hit[k]).sum() < 0.3 * m.sum():
                continue
            ids = [i for i in np.unique(lab[sm & hit[k]]) if i > 0]
            covered[ids] = True
            y, x = y + bs[0], x + bs[1]
            newm = np.isin(lab, ids) & (np.hypot(*np.indices(lat.shape) - np.array([y, x])[:, None, None]) <= ETA_KEEP)
            dup = next((q for q in nxt if np.hypot(q[2][0] - y, q[2][1] - x) <= ETA_MERGE), None)
            if dup is not None:                     # merged into a cluster another track already follows: the
                if newm.sum() > dup[1].sum():       # bigger one goes on, the other ends at its last point
                    dup[1] = newm
                continue
            tracks[ti].append((k,) + latlon(y, x) + (int(newm.sum()), y, x))
            nxt.append([ti, newm, (y, x)])
        for i in range(1, n + 1):                   # new clusters start new tracks
            if not covered[i] and cells[i] >= ETA_MIN_CELLS:
                m = lab == i
                cy, cx = center_of_mass(m)
                tracks.append([(k,) + latlon(cy, cx) + (int(cells[i]), cy, cx)])
                nxt.append([len(tracks) - 1, m, (cy, cx)])
        live = nxt
    tracks = [t for t in tracks if len(t) >= 3]
    tracks.sort(key=lambda t: -sum(q[3] for q in t))
    return tracks[:ETA_TRACKS]


ETA_CONE_MIN = 15.0               # km: the narrowest cone (start of a track)


def cone_radii(tr, paint, ix, lat, lon):
    """Cone half-width (km) at each point of a track: RMS distance from the track point to each member's own strong-echo
    center nearby (its >= 40 dBZ cells within ETA_KEEP cells), at least ETA_CONE_MIN, never narrowing along the track
    (like a hurricane cone, it widens with lead time). Members with no strong echoes nearby that hour don't count."""
    kx = 111.0 * np.cos(np.radians(lat.mean()))
    iy, ixx = np.indices(lat.shape)
    r, out = ETA_CONE_MIN, []
    for k, la, lo, _, y, x in tr:
        near = np.hypot(iy - y, ixx - x) <= ETA_KEEP
        d = []
        if ix[k] >= 0:
            for m in paint[ix[k]]:
                mm = m & near
                if mm.sum() >= 5:
                    d.append(np.hypot((lat[mm].mean() - la) * 111.0, (lon[mm].mean() - lo) * kx))
        if len(d) >= 2:
            r = max(r, float(np.sqrt(np.mean(np.square(d)))))
        out.append(r)
    return out


def cone_mask(tr, radii, lat, lon):
    """Grid mask of a cone: every cell within the interpolated radius of the center line (10 steps per segment)."""
    kx = 111.0 * np.cos(np.radians(lat.mean()))
    m = np.zeros(lat.shape, bool)
    for (a, ra), (b, rb) in zip(zip(tr, radii), zip(tr[1:], radii[1:])):
        for f in np.linspace(0, 1, 11):
            la, lo, rr = a[1] + f * (b[1] - a[1]), a[2] + f * (b[2] - a[2]), ra + f * (rb - ra)
            m |= np.hypot((lat - la) * 111.0, (lon - lo) * kx) <= rr
    return m


def eta_loop(odir, z, ix, lat, lon, times, fhr, label):
    """Estimated storm paths with cones of uncertainty (2026-12-22, arrows with time markers, then
    hurricane-style cones). Each cone = cone_radii / cone_mask around the ensemble track, from the members' spread. Storms = >= ETA_SHARE %
    of members with composite reflectivity >= 40 dBZ (within ~6 km). Each main cluster's center is tracked hour to
    hour (storm_tracks) and drawn as an arrow with its Central-time hour at each point; gray = share of members with
    strong echoes this hour, black outline = the storms, a dot = where each tracked cluster is now. A path is shown
    from the first frame until its last hour, then hidden (expired). Box: arrival time
    at the alert towns and other towns (first hour with storms within ~10 km)."""
    from scipy.ndimage import maximum_filter
    from matplotlib.colors import BoundaryNorm, ListedColormap
    import matplotlib.patheffects as pe
    p = take(z["p_refc40"], ix, lat.shape)
    yy, xx = np.mgrid[-2:3, -2:3]
    hit = np.array([maximum_filter(np.nan_to_num(x) >= ETA_SHARE, footprint=xx ** 2 + yy ** 2 <= 4.5) for x in p])  # within ~6 km
    nT = len(times)
    first = np.where(hit.any(axis=0), hit.argmax(axis=0), -1)
    tracks = storm_tracks(hit, lat, lon, p)
    short = lambda t: cst(t).split(" / ")[0].rsplit(" ", 1)[0]
    hour = lambda t: " ".join(short(t).split()[1:])                    # "9 PM"
    pts = dict(POINTS, **ETA_POINTS)
    gm = (ListedColormap(ETA_GRAY), BoundaryNorm([10, 30, 50, 70, 101], 4))
    fig, ax = maps.fig_map("", f"{label} · cones = where the main storm clusters may go (center line: areas where "
                               f"≥ {ETA_SHARE:.0f} % of members have ≥ 40 dBZ, followed hour to hour; width: spread of the members' "
                               "own storm positions, widening with time) with Central times; gray = share of members with strong "
                               "echoes this hour, black outline = storms now; a path disappears once its storms are over")
    mesh = ax.pcolormesh(lon, lat, np.full(lat.shape, np.nan), cmap=gm[0], norm=gm[1], shading="auto", zorder=1)
    basemap(ax, lat, lon, POINTS, C.HOME)
    for n, (la, lo) in ETA_POINTS.items():                # labeled below the dot: right of it sit Sherman's and Bonham's
        ax.plot(lo, la, "o", ms=2.5, color="k", zorder=6)
        ax.text(lo - 0.05, la - 0.1, n, fontsize=6.5, zorder=6, color=theme.MAP_INK, bbox=dict(fc="white", ec="none", alpha=0.6, pad=0.6))
    cols = (PAINT_COL * 2)[:max(1, len(tracks))]
    halo = [pe.withStroke(linewidth=2.2, foreground="white")]
    drawn = []                                             # (last frame of the track, its artists): hidden once it has ended
    for tr, c in zip(tracks, cols):                        # each cluster's cone of uncertainty and center line
        arts = []
        try:
            cm_ = cone_mask(tr, cone_radii(tr, z["paint"], ix, lat, lon), lat, lon).astype(float)
            arts.append(ax.contourf(lon, lat, cm_, levels=[0.5, 1.5], colors=[c], alpha=0.22, zorder=2))
            arts.append(ax.contour(lon, lat, cm_, levels=[0.5], colors=[c], linewidths=0.9, zorder=2))
        except Exception as e:
            print("loops: eta cone failed", repr(e))
        xs, ys = [q[2] for q in tr], [q[1] for q in tr]
        arts += ax.plot(xs, ys, "-", color=c, lw=2.0, zorder=7, path_effects=[pe.withStroke(linewidth=3.6, foreground="white")])
        arts.append(ax.annotate("", xy=(xs[-1], ys[-1]), xytext=(xs[-2], ys[-2]), zorder=7,
                                arrowprops=dict(arrowstyle="-|>", color=c, lw=2.0, mutation_scale=16)))
        every = 1 if len(tr) <= 6 else 2
        for m, q in enumerate(tr):
            if m % every == 0 or m == len(tr) - 1:
                arts += ax.plot(q[2], q[1], "o", ms=3.2, color=c, mec="white", mew=0.6, zorder=8)
                arts.append(ax.text(q[2] + 0.03, q[1] + 0.03, hour(times[q[0]]), fontsize=6.3, color=c, weight="bold",
                                    zorder=8, path_effects=halo))
        drawn.append((tr[-1][0], arts))
    cax = fig.add_axes([0.16, 0.045, 0.7, 0.022])
    cb = fig.colorbar(plt.cm.ScalarMappable(cmap=gm[0], norm=gm[1]), cax=cax, orientation="horizontal")
    cb.set_ticks([10, 30, 50, 70, 101])
    cb.ax.set_xticklabels(["10", "30", "50", "70", "100"], fontsize=7)
    cb.set_label("% of members with strong echoes (≥ 40 dBZ) this hour", fontsize=8)
    dy = lambda la, lo: np.hypot((lat - la) * 111.0, (lon - lo) * 111.0 * np.cos(np.radians(la)))
    arrive = {}
    for n in ETA_TOWNS:
        la, lo = pts[n]
        f = first[dy(la, lo) <= 10]
        f = f[f >= 0]
        arrive[n] = int(f.min()) if f.size else None
    box = "storms arrive (est.):\n" + "\n".join(f"{n}: {short(times[k]) if k is not None else 'none in this run'}"
                                                 for n, k in arrive.items())
    ax.text(0.01, 0.01, box, transform=ax.transAxes, ha="left", va="bottom", fontsize=7, zorder=9,
            color=theme.MAP_INK, bbox=dict(fc="white", ec="#555", lw=0.5, alpha=0.9))
    t = ax.set_title("", fontsize=11, loc="left", weight="bold", pad=maps.title_pad(ax))
    layers = []

    def draw(k):
        nonlocal layers
        for a in layers:
            a.remove()
        layers = []
        mesh.set_array(np.where(np.nan_to_num(p[k]) >= 10, p[k], np.nan))
        for end, arts in drawn:                            # paths that have expired by frame k are hidden
            for a in arts:
                a.set_visible(k <= end)
        if hit[k].any():
            layers.append(ax.contour(lon, lat, hit[k].astype(float), levels=[0.5], colors="k", linewidths=1.0, zorder=5))
        for tr, c in zip(tracks, cols):
            now = [q for q in tr if q[0] == k]
            if now:
                layers += ax.plot(now[0][2], now[0][1], "o", ms=9, color=c, mec="k", mew=1.2, zorder=9)
        t.set_text(f"Storm paths (cones of uncertainty) · storms at {cst(times[k])}\nf{int(fhr[k]):02d}")
    frames = frames_of(draw, nT, fig)
    dst = os.path.join(odir, "eta.gif")
    save_gif(frames, dst, ETA_GRAY + cols + ["#000000", "#ffffff", "#9aa3ad", "#30343a"], last=2500)
    return dst, {n: (cst(times[k]).split(" / ")[0] if k is not None else None) for n, k in arrive.items()}, arrive


TITLES = dict(outage="Power-outage risk (experimental)", ice_acc="Ice accretion so far (experimental)", sleet_acc="Sleet so far",
              snow_acc="Snowfall so far", rain_acc="Total precipitation so far", gust="Wind gusts", wchill="Wind chill",
              instab="Instability (CAPE)", jet="Jet stream (GFS 250 mb)", winter_acc="Winter weather so far",
              freeze="Freezing line", heat="Heat index", fog="Fog / low visibility (experimental)", paint="Paintball (strong echoes)",
              hail="Hail (experimental)", hailpaint="Hail paintball (experimental)", uh="Rotating storms (updraft helicity) (experimental)", lightning="Lightning (experimental)",
              severe="Severe storms (experimental)", fire="Grassfire weather (experimental)", roadice="Road ice (experimental)", flood="Heavy rain / flash flooding (experimental)",
              flight="Flight categories (experimental)", smoke="Near-surface smoke (experimental)", eta="Storm paths (cones of uncertainty) (experimental)")


def run_page(odir, out):
    """Loops section on the run page (index.html, written by run.py before loops.py runs); replaced on a rerun."""
    p = os.path.join(odir, "index.html")
    if not os.path.exists(p):
        return
    html = open(p, encoding="utf-8").read()
    a, b = "<!--loops-->", "<!--/loops-->"
    if a in html:
        html = html[:html.index(a)] + html[html.index(b) + len(b):]
    cards = "".join(
        f'<figure style="margin:0"><a href="{v["file"]}"><img src="{v["file"]}" loading="lazy" style="width:100%"></a>'
        f'<figcaption>{TITLES[k]}{" · <b>worth a look</b>" if v["relevant"] else ""}'
        f'{" · peak " + str(v["peak"]) + " " + v["unit"] if v.get("peak") is not None else ""}</figcaption></figure>'
        for k, v in out.items())
    sec = (f'{a}<section id="loops"><h2>Loops</h2><div class="grid">{cards}</div><p class="note">Running totals and hourly '
           'hazards from loops.py; "worth a look" = above the floor that marks a loop worth a look. The outage risk is an '
           f'experimental index (see docs.html), not a utility forecast.</p></section>{b}')
    html = html.replace("</body>", sec + "</body>", 1)
    open(p + ".tmp", "w", encoding="utf-8").write(html)
    os.replace(p + ".tmp", p)


# ---- LocalRAB: loops switched off in localrab.toml [loops] are skipped before any frame is drawn ----------
class LoopOff(Exception):
    def __repr__(self):
        return f"{self.args[0]} off in localrab.toml"


def _failed(name, e):
    print(f"loops: {name} skipped (off in localrab.toml)" if isinstance(e, LoopOff) else f"loops: {name} failed {e!r}")


def _guard(fn, key_of):
    def g(*a, **k):
        key = key_of(a, k)
        if not C.loop_on(key):
            raise LoopOff(key)
        return fn(*a, **k)
    return g


loop_field = _guard(loop_field, lambda a, k: a[1])
level_loop = _guard(level_loop, lambda a, k: a[1])
paint_loop = _guard(paint_loop, lambda a, k: {"hail_paint": "hailpaint"}.get(k.get("key", "paint"), k.get("key", "paint")))
outage_loop = _guard(outage_loop, lambda a, k: "outage")
eta_loop = _guard(eta_loop, lambda a, k: "eta")


def main(odir):
    s = json.load(open(os.path.join(odir, "summary.json")))
    nc = s.get("guidance", {}).get("files", {}).get("netcdf")
    path = None
    for root in (os.path.dirname(odir), os.path.join(C.OUT)):     # the run's own output root first (replays)
        if nc and os.path.exists(os.path.join(root, nc)):
            path = os.path.join(root, nc)
            break
    if not path or not os.path.exists(path):
        raise SystemExit("loops: no NetCDF for this run")
    f = netcdf_file(path, mmap=False)
    V = lambda k: np.asarray(f.variables[k].data, float) * float(getattr(f.variables[k], "scale_factor", 1) or 1)
    lat, lon = V("lat"), V("lon")
    t0 = dt.datetime.strptime(f.variables["time"].units.decode().split("since ")[1], "%Y-%m-%d %H:%M:%S")
    times = [t0 + dt.timedelta(hours=float(h)) for h in V("time")]
    fhr = V("forecast_period")
    q = np.nan_to_num(V("qpf1h"))                                  # mm in the hour, ensemble mean
    psn = np.nan_to_num(V("ptype_prob_snow"))
    psn = psn / 100 if psn.max() > 1.5 else psn                  # % or 0-1
    rain = np.cumsum(q, axis=0) / 25.4                            # inches liquid
    if "snow1h" in f.variables:                                   # LocalRAB-PT's own hourly snow (same as the snow_acc map)
        snow = np.cumsum(np.clip(np.nan_to_num(V("snow1h")), 0, None), axis=0)
        snow_title, snow_sub = "Snowfall so far", "accumulating snow, same method as the snow-total map (Kuchera ratio, melts on warm ground)"
    else:                                                         # older NetCDF without snow1h: plain 10:1
        snow = np.cumsum(q * psn, axis=0) / 25.4 * 10
        snow_title, snow_sub = "Snowfall so far (10:1)", "precipitation × chance it is snow × 10 (no melting on warm ground)"
    inside = in_box(lat, lon)
    label = s.get("cycle", {}).get("label", "LocalRAB")
    out = {}
    try:
        dst = loop_field(odir, "rain_acc", lat, lon, times, fhr, rain, QPF, "Total precipitation so far",
                         f"{label} · ensemble-mean precipitation added up hour by hour (liquid; snow and ice count melted)",
                         "inches since the start of the run", "{:.2f} in")
        out["rain_acc"] = dict(file=os.path.basename(dst), peak=max(0.0, round(float(rain[-1][inside].max()), 2)), unit="in")
    except Exception as e:
        _failed("rain_acc", e)
    try:
        dst = loop_field(odir, "snow_acc", lat, lon, times, fhr, snow, SNOW, snow_title, f"{label} · {snow_sub}",
                         "inches of snow since the start of the run", "{:.1f} in")
        out["snow_acc"] = dict(file=os.path.basename(dst), peak=max(0.0, round(float(snow[-1][inside].max()), 1)), unit="in")
    except Exception as e:
        _failed("snow_acc", e)
    hazard_loops(odir, f, V, lat, lon, times, fhr, label, snow, out)
    more_loops(odir, f, V, lat, lon, times, fhr, label, snow, out)
    severe_loops(odir, f, V, lat, lon, times, fhr, label, out)
    try:                                                          # GFS 250 mb over the lower 48 (jet.py, 2026-12-22)
        if not C.loop_on("jet"):
            raise LoopOff("jet")
        import jet
        dst, gc, peak, n = jet.jet_loop(odir, times, fhr, label, os.path.join(C.OUT, "cache", "gfs_jet"), BOX,
                                        save_gif)
        out["jet"] = dict(file=os.path.basename(dst), peak=round(peak), unit="mph", gfs=f"{gc:%Y-%m-%dT%HZ}", frames=n)
    except Exception as e:
        _failed("jet", e)
    if os.path.exists(os.path.join(odir, "instab.npz")) and C.loop_on("instab"):
        try:
            dst, peak, elev = instab_loop(odir)
            out["instab"] = dict(file=os.path.basename(dst), peak=round(peak), unit="J/kg", elevated=round(elev))
        except Exception as e:
            _failed("instab", e)
    for k, v in out.items():
        if k == "wchill":
            v["relevant"] = v["peak"] is not None and v["peak"] <= WCHILL_REL
        elif k == "winter_acc":                   # only a mixed event: two or more of snow, sleet and ice
            v["relevant"] = v["kinds"] >= 2
        elif k == "freeze":                       # a long freeze, or freezing temperatures with winter precipitation
            v["relevant"] = v["peak"] >= FREEZE_HOURS_REL or (v["peak"] >= 1 and any(
                out.get(w, {}).get("relevant") for w in ("snow_acc", "sleet_acc", "ice_acc")))
        elif k == "heat":
            v["relevant"] = v["peak"] >= HEAT_REL
        elif k == "fog":                          # dense fog: >= 40 % of members under 1/4 mile
            v["relevant"] = v["dense"] >= FOG_REL
        elif k == "paint":                        # >= 30 % of members with strong echoes where CAPE >= 500
            v["relevant"] = v["storm"]
        elif k in ("hail", "hailpaint"):          # >= 30 % of members with 1 in+ hail, or any member with 2 in+
            h = out.get("hail", {})
            v["relevant"] = h.get("peak", 0) >= HAIL_REL or h.get("hmax", 0) >= 2
        elif k == "uh":
            v["relevant"] = v["peak"] >= UH_REL
        elif k == "lightning":
            v["relevant"] = v["peak"] >= LTNG_REL
        elif k in ("severe", "fire"):             # any severe level over 4+ cells; fire weather at critical or worse
            v["relevant"] = v["peak"] >= (1 if k == "severe" else 2)
        elif k == "roadice":                      # precipitation on freezing roads (frost alone is routine in winter)
            v["relevant"] = v["peak"] >= 2
        elif k == "flood":
            v["relevant"] = v["peak"] >= FLOOD_REL or v["r3"] >= FLOOD3_REL
        elif k == "flight":
            v["relevant"] = v["ifr"] >= 100 * FLIGHT_AREA
        elif k == "smoke":
            v["relevant"] = v["peak"] >= SMOKE_REL
        elif k == "eta":                          # storms reach the alert towns, with CAPE (paintball storm rule)
            v["relevant"] = v["towns"] > 0 and out.get("paint", {}).get("storm", False)
        else:
            v["relevant"] = bool(v["peak"] >= REL[k])
    if "instab" in out and out["instab"]["elevated"] >= ELEV_REL and out.get("snow_acc", {}).get("peak", 0) >= 0.1:
        out["instab"]["relevant"] = True          # winter: elevated CAPE with snow around = thundersnow / thundersleet risk
    for k, v in out.items():
        u = v.get("utilities")
        v["line"] = "" if v.get("peak") is None and k != "eta" else LINES[k].format(utils=" (" + ", ".join(u[:4]) + ")" if u else "", **v)       # one-line caption 
    out = {k: out[k] for k in ORDER if k in out}
    json.dump(dict(run=s.get("run"), order=[k for k in ORDER if k in out], generated=dt.datetime.utcnow().isoformat(timespec="seconds") + "Z", loops=out),
              open(os.path.join(odir, "loops.json"), "w"), indent=1)
    try:
        run_page(odir, out)
    except Exception as e:
        print("loops: run page failed", repr(e))
    print("loops:", ", ".join(f"{k} peak {v['peak']} {v['unit']}{' (send)' if v['relevant'] else ''}" for k, v in out.items()))


if __name__ == "__main__":
    main(os.path.realpath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(C.OUT, "latest")))
