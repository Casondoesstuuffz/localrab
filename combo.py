"""Merged LocalRAB GIF: LocalRAB-SKY cloud cover (gray layer) + LocalRAB-PT precipitation type (color) per hour,
with spotter reports from reports/ (the author's own observations) drawn near their time.

Reads only the newest run's files (summary.json + the cycle NetCDF); never touches run.py output logic.
Usage: combo.py [run_dir]   (default output/latest) -> <run_dir>/combo.gif, combo_HH.png frames are not kept.
Run by localrab.sh after each production run; a failure never changes the run's exit code."""
import datetime as dt
import io
import json
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from scipy.io import netcdf_file

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import localrab_config as C  # LocalRAB: settings from localrab.toml
sys.path.insert(0, HERE)
import maps  # noqa: E402
import theme_apply as theme  # noqa: E402  (the look: theme.py)
from maps import RADAR, cmap_levels, basemap, cst  # noqa: E402

POINTS = dict(C.POINTS)
SWATCH = [c for cols in RADAR.values() for c in cols] + ["#000000", "#ffffff", "#555555"]
SKY = LinearSegmentedColormap.from_list("sky", theme.scale("sky", ["#f7f9fb", "#e6eaee", "#d0d6dc", "#b9c0c7"]))   # light: precip colors stand out
RATE = [0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 100]          # mm/h (0.004-4 in/h), ensemble-mean 1-h precip -> color shade (internal; NetCDF is metric)
REPORT_STYLE = {  # report type -> (marker, color, short label)
    "rain": ("o", "#2e7d32", "RA"), "drizzle": ("o", "#81c784", "DZ"), "mist": ("s", "#90a4ae", "BR"),
    "fog": ("s", "#607d8b", "FG"), "snow": ("*", "#0d47a1", "SN"), "sleet": ("^", "#e65100", "PL"),
    "fzra": ("D", "#c2185b", "FZRA"), "fzdz": ("D", "#f06292", "FZDZ"), "hail": ("h", "#6a1b9a", "GR"),
    "wind": (">", "#37474f", "WND"), "flood": ("v", "#1565c0", "FLD"), "thunder": ("P", "#fbc02d", "TS"),
    "none": ("x", "#455a64", "NONE")}


def ptype_class(ps, pl, pf):
    cls = np.full(ps.shape, "rain", dtype=object)
    cls[ps >= 30] = "mix"; cls[ps >= 70] = "snow"
    cls[pl >= 30] = "sleet"; cls[pf >= 30] = "fzra"
    return cls


def load_reports(hours=48):
    return []                                   # LocalRAB: no spotter-report store


def main(odir):
    s = json.load(open(os.path.join(odir, "summary.json")))
    nc = s.get("guidance", {}).get("files", {}).get("netcdf")
    path = os.path.join(C.OUT, nc) if nc else None
    if not path or not os.path.exists(path):
        raise SystemExit("combo: no NetCDF for this run")
    f = netcdf_file(path, mmap=False)
    V = lambda k: np.asarray(f.variables[k].data, float) * float(getattr(f.variables[k], "scale_factor", 1) or 1)
    lat, lon = V("lat"), V("lon")
    t0 = dt.datetime.strptime(f.variables["time"].units.decode().split("since ")[1], "%Y-%m-%d %H:%M:%S")
    times = [t0 + dt.timedelta(hours=float(h)) for h in V("time")]
    fhr = V("forecast_period")
    sky, pop, q = V("cloud_cover"), V("pop1h"), V("qpf1h")
    ps, pl, pf = V("ptype_prob_snow"), V("ptype_prob_sleet"), V("ptype_prob_fzra")
    reports = load_reports()
    label = s.get("cycle", {}).get("label", "LocalRAB")

    fig, ax = maps.fig_map("", f"{label} · gray = clouds (LocalRAB-SKY), color = precip type (LocalRAB-PT), darker = heavier, "
                               f"{len(s.get('members', []))} members")
    mesh = ax.pcolormesh(lon, lat, sky[0], cmap=SKY, vmin=0, vmax=100, shading="auto", zorder=1)
    basemap(ax, lat, lon, POINTS, C.HOME)
    maps.radar_legend(fig, shift=1)
    title = ax.set_title("", fontsize=11, loc="left", weight="bold", pad=maps.title_pad(ax))
    layers, frames = [], []
    for k, vt in enumerate(times):
        for a in layers:
            a.remove()
        layers = []
        mesh.set_array(sky[k])
        wet = (pop[k] >= 20) & (q[k] >= RATE[0])
        cls = ptype_class(ps[k], pl[k], pf[k])
        for c, cols in RADAR.items():
            z = np.where(wet & (cls == c), q[k], np.nan)
            if np.isfinite(z).any():
                cm, nm = cmap_levels(RATE, cols[1:] + cols[-1:], "q" + c)     # skip the palest shade (too close to cloud gray)
                layers.append(ax.pcolormesh(lon, lat, z, cmap=cm, norm=nm, shading="auto", zorder=2))
        if wet.any():                   # dark outline round every area of falling precipitation
            cs = ax.contour(lon, lat, wet.astype(float), levels=[0.5], colors="#1b1f24", linewidths=0.7, zorder=3)
            layers.append(cs)
        for r in reports:           # reports within ±90 min of this frame (outside the LocalRAB area: not drawn)
            if r.get("in_area") is False:
                continue
            rt = dt.datetime.fromisoformat(r["obs_time"].replace("Z", "+00:00")).replace(tzinfo=None)
            if abs((rt - vt).total_seconds()) <= 5400:
                labs = []
                for n, typ in enumerate(r["types"][:3]):
                    m, col, lab = REPORT_STYLE.get(typ, ("o", "k", typ[:4].upper()))
                    layers.append(ax.plot(r["lon"] + 0.13 * n, r["lat"], m, ms=11, mfc=col, mec="white", mew=1.2, zorder=8)[0])
                    labs.append(lab)
                extra = ((f" {r['sky']}" if r.get("sky") else "") +
                         (f" G{r['gust_mph']:g}" + ("?" if r.get("gust_src") == "estimated" else "") if r.get("gust_mph") else "") +
                         (f" {'MX' if r.get('gust_src') == 'handheld' else 'PK'}{r['peak_gust_mph']:g}" if r.get("peak_gust_mph") else "") +
                         (f' {r["hail_in"]:g}"' if r.get("hail_in") else "") +
                         (f" {r['temp_f']:g}F" if r.get("temp_f") is not None else ""))
                layers.append(ax.text(r["lon"] + 0.13 * len(labs) + 0.02, r["lat"], " ".join(labs) + extra, fontsize=8,
                                      weight="bold", va="center", color="#111", zorder=8,
                                      bbox=dict(fc="#fff59d", ec="#555", lw=0.5, alpha=0.9, pad=1.0)))
        title.set_text(f"Clouds + precip type · {cst(vt)}\n{label.split(' f')[0]} f{int(fhr[k]):02d}")
        buf = io.BytesIO()
        fig.savefig(buf, dpi=80, bbox_inches="tight")
        frames.append(buf.getvalue())
    plt.close(fig)
    dst = os.path.join(odir, "combo.gif")
    n = save_gif(frames, dst, SWATCH)
    print(f"combo: {dst} {n} frames {os.path.getsize(dst) / 1e6:.2f} MB, {len(reports)} report(s)")


def save_gif(frames, dst, swatch, first=1200, step=500, last=1500):
    """PNG frames (bytes) -> looping GIF with one shared palette that always keeps the legend colors."""
    from PIL import Image
    ims = [Image.open(io.BytesIO(b)).convert("RGB") for b in frames]
    SWATCH = list(swatch) + theme.GIF_COLORS
    # one shared palette from a sample of frames plus every legend color, so colors never shift or get lost
    sw = Image.new("RGB", (len(SWATCH) * 4, 4))
    for i, c in enumerate(SWATCH):
        sw.paste(tuple(int(c[j:j + 2], 16) for j in (1, 3, 5)), (i * 4, 0, i * 4 + 4, 4))
    sample = ims[::max(1, len(ims) // 6)]
    w, h = ims[0].size
    mont = Image.new("RGB", (w, h * len(sample) + 120))
    for i, im in enumerate(sample):
        mont.paste(im, (0, i * h))
    mont.paste(sw.resize((w, 120), Image.NEAREST), (0, h * len(sample)))
    pal = mont.quantize(colors=200, method=Image.Quantize.MEDIANCUT)
    out = [im.quantize(palette=pal, dither=Image.Dither.NONE) for im in ims]
    out[0].save(dst + ".tmp", format="GIF", save_all=True, append_images=out[1:],
                duration=[first] + [step] * (len(out) - 2) + [last], loop=0, optimize=True)
    os.replace(dst + ".tmp", dst)
    return len(out)


if __name__ == "__main__":
    main(os.path.realpath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(C.OUT, "latest")))
