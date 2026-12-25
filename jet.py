"""Jet-stream loop (added 2026-12-22): 250 mb wind over the lower 48 from the GFS, for jet.gif.

LocalRAB's own members cover only the forecast box, too small to show a jet, so this reads the GFS 0.25°
through the NOMADS filter CGI (filter_gfs_0p25.pl): UGRD/VGRD at 250 mb, cut to 20-55 N, 130-60 W on the
server, ~100 kB per hour (~4 MB per run for 37 hours). Cached in <output>/cache/gfs_jet/ (pruned after 3 days).

Cycle: the newest 00/06/12/18Z GFS that is not after the loop's first hour and whose last needed hour is out.
Map: color = wind speed (mph, from 70 mph [~60 kt]), streamlines = flow, black box = the LocalRAB area.
Called by loops.py (jet_loop); a failure never stops the other loops.
"""
import datetime as dt
import glob
import io
import os
import time

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import maps
from maps import cmap_levels, cst
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import localrab_config as C  # LocalRAB: settings from localrab.toml
import theme_apply as theme  # the look: theme.py

NOMADS = "https://nomads.ncep.noaa.gov"
REGION = dict(toplat=55, bottomlat=20, leftlon=-130, rightlon=-60)
MPH = 2.23694
JET_LEV = [70, 90, 110, 130, 150, 170, 190, 250]
JET_COL = theme.scale("jet", ["#b3e5fc", "#4fc3f7", "#0288d1", "#7cb342", "#fdd835", "#fb8c00", "#d81b60"])
JET = cmap_levels(JET_LEV, JET_COL, "jet")


def _url(c, fh, filt=True):
    d, h = c.strftime("%Y%m%d"), c.strftime("%H")
    f = f"gfs.t{h}z.pgrb2.0p25.f{fh:03d}"
    if not filt:
        return f"{NOMADS}/pub/data/nccf/com/gfs/prod/gfs.{d}/{h}/atmos/{f}.idx"
    q = "&".join(f"{k}={v}" for k, v in REGION.items())
    return (f"{NOMADS}/cgi-bin/filter_gfs_0p25.pl?file={f}&var_UGRD=on&var_VGRD=on&lev_250_mb=on"
            f"&subregion=&{q}&dir=%2Fgfs.{d}%2F{h}%2Fatmos")


def pick_cycle(times, head_ok):
    first, last = times[0], times[-1]
    c = first.replace(hour=first.hour // 6 * 6, minute=0, second=0, microsecond=0)
    for _ in range(6):
        fh = int((last - c).total_seconds() // 3600)
        if fh <= 120 and head_ok(_url(c, fh, filt=False)):
            return c
        c -= dt.timedelta(hours=6)
    return None


def fetch(times, cache):
    import sources
    import run
    os.makedirs(cache, exist_ok=True)
    for p in glob.glob(os.path.join(cache, "gfs_*.grib2")):          # keep 3 days
        if time.time() - os.path.getmtime(p) > 3 * 86400:
            os.remove(p)
    c = pick_cycle(times, sources.head_ok)
    if c is None:
        return None, []
    out = []
    for v in times:
        fh = int((v - c).total_seconds() // 3600)
        p = os.path.join(cache, f"gfs_{c:%Y%m%d%H}_f{fh:03d}.grib2")
        if not os.path.exists(p):
            st, _, body = sources._get(_url(c, fh), timeout=60)
            if not body or not body.startswith(b"GRIB"):
                out.append(None)
                continue
            open(p + ".tmp", "wb").write(body)
            os.replace(p + ".tmp", p)
        d, lat, lon = run.decode(p)
        u, w = run.pick(d, "u", "isobaricInhPa", 250), run.pick(d, "v", "isobaricInhPa", 250)
        out.append(None if u is None or w is None else (lat, lon, u, w))
    return c, out


def jet_loop(odir, times, fhr, label, cache, box, save_gif):
    c, fields = fetch(times, cache)
    if c is None or not any(fields):
        raise RuntimeError("no GFS cycle with these hours on NOMADS")
    lat, lon = next(f for f in fields if f)[:2]
    flip = lat[0, 0] > lat[-1, 0]                                   # GFS runs north to south; streamplot wants rising
    y1 = lat[::-1, 0] if flip else lat[:, 0]
    x1 = lon[0, :]
    fig, ax = maps.fig_map("", f"{label} · GFS {c:%HZ %b %-d} 250 mb wind (jet stream, ~34,000 ft): color = speed, "
                               "lines = flow; black box = LocalRAB area")
    for feat in maps.geo("us_states")["features"]:
        for r in maps.rings(feat):
            ax.plot(r[:, 0], r[:, 1], color=theme.MAP_STATES, lw=0.5, zorder=4)
    b = box
    ax.plot([b[2], b[3], b[3], b[2], b[2]], [b[0], b[0], b[1], b[1], b[0]], color="k", lw=1.4, zorder=6)
    ax.plot(C.POINTS[C.HOME][1], C.POINTS[C.HOME][0], "o", ms=3, color="k", zorder=6)
    ax.set_xlim(x1.min(), x1.max()); ax.set_ylim(y1.min(), y1.max())
    ax.set_aspect(1 / np.cos(np.radians(37)))
    ax.tick_params(labelsize=6)
    mesh = ax.pcolormesh(x1, y1, np.full((len(y1), len(x1)), np.nan), cmap=JET[0], norm=JET[1], shading="auto", zorder=1)
    fig.set_size_inches(8.2, 5.3)                                 # the lower 48 is wide: a shorter frame, no gap
    ax.apply_aspect()
    pos = ax.get_position()
    cax = fig.add_axes([0.16, max(0.02, pos.y0 - 0.1), 0.7, 0.026])
    cb = fig.colorbar(plt.cm.ScalarMappable(cmap=JET[0], norm=JET[1]), cax=cax, orientation="horizontal", extend="max")
    cb.set_ticks(JET_LEV[:-1])
    cb.ax.set_xticklabels([f"{x}" for x in JET_LEV[:-1]], fontsize=7)
    cb.set_label("250 mb wind speed (mph; 100 mph ≈ 87 kt)", fontsize=8)
    t = ax.set_title("", fontsize=11, loc="left", weight="bold", pad=maps.title_pad(ax))
    tx = ax.text(0.99, 0.01, "", transform=ax.transAxes, ha="right", va="bottom", fontsize=8.5, weight="bold", zorder=9,
                 color=theme.MAP_INK, bbox=dict(fc="white", ec="#555", lw=0.5, alpha=0.9))
    near = (lat >= b[0] - 3) & (lat <= b[1] + 3) & (lon >= b[2] - 3) & (lon <= b[3] + 3)
    layers, peaks = [], []
    frames = []
    for k, fld in enumerate(fields):
        for a in layers:
            a.remove()
        layers = []
        if fld is None:
            continue
        _, _, u, w = fld
        spd = np.hypot(u, w) * MPH
        peaks.append(float(spd[near].max()))
        S = spd[::-1] if flip else spd
        mesh.set_array(np.where(S >= JET_LEV[0], S, np.nan))
        U, W = (u[::-1], w[::-1]) if flip else (u, w)
        before = set(ax.patches)
        sp = ax.streamplot(x1[::2], y1[::2], U[::2, ::2], W[::2, ::2], color="#37474f", linewidth=0.5, density=1.6,
                           arrowsize=0.6, zorder=3)
        layers += [sp.lines] + [p for p in ax.patches if p not in before]      # the arrows are separate patches
        t.set_text(f"Jet stream (250 mb wind) · {cst(times[k])}\nf{int(fhr[k]):02d} LocalRAB · GFS f{int((times[k] - c).total_seconds() // 3600):03d}")
        tx.set_text(f"strongest within ~200 mi of the LocalRAB area: {peaks[-1]:.0f} mph")
        buf = io.BytesIO()
        fig.savefig(buf, dpi=80, bbox_inches="tight")
        frames.append(buf.getvalue())
    plt.close(fig)
    dst = os.path.join(odir, "jet.gif")
    save_gif(frames, dst, JET_COL + ["#000000", "#ffffff", "#37474f", "#30343a"], last=2500)
    return dst, c, max(peaks), sum(f is not None for f in fields)
