"""Map and page output for LocalRAB (from NTRAB, North Texas Rapid Analysis & Blend)."""
import datetime as dt
import json
import os

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap, LinearSegmentedColormap
import matplotlib.dates as mdates
from matplotlib.ticker import FuncFormatter

import guidance

import theme_apply as theme  # the look: theme.py

import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import localrab_config as C  # LocalRAB: settings from localrab.toml
theme.apply_maps()
_GEO = {}


def geo(name):
    if name not in _GEO:
        _GEO[name] = json.load(open(os.path.join(HERE, "geo", f"{name}.json")))
    return _GEO[name]


def rings(feat):
    g = feat["geometry"]
    polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    for poly in polys:
        for ring in poly:
            yield np.array(ring)


def basemap(ax, lat, lon, points, home):
    for f in geo("counties")["features"]:
        for r in rings(f):
            ax.plot(r[:, 0], r[:, 1], color=theme.MAP_COUNTIES, lw=0.25, zorder=3)
    for f in geo("states")["features"]:
        for r in rings(f):
            ax.plot(r[:, 0], r[:, 1], color=theme.MAP_STATES, lw=1.0, zorder=4)
    for n, (la, lo) in points.items():
        if not (lat.min() < la < lat.max() and lon.min() < lo < lon.max()):
            continue
        big = n == home
        ax.plot(lo, la, "o", ms=4.5 if big else 2.5, color="k", zorder=6)
        ax.text(lo + 0.04, la + 0.03, n, fontsize=8 if big else 6.5, weight="bold" if big else "normal", zorder=6,
                color=theme.MAP_INK, bbox=dict(fc="white", ec="none", alpha=0.6, pad=0.6))
    ax.set_xlim(lon.min(), lon.max()); ax.set_ylim(lat.min(), lat.max())
    ax.set_aspect(1 / np.cos(np.radians(lat.mean())))
    ax.tick_params(labelsize=6)


def fig_map(title, sub):
    """Map figure with a gray subtitle above the axes. The subtitle is wrapped to the map's width: a line wider
    than the map made bbox_inches="tight" widen the whole image, leaving a blank strip right of the map.
    The title sits above however many lines that takes (title_pad(ax) gives the pad for later set_title calls)."""
    fig, ax = plt.subplots(figsize=(8.2, 6.4))
    lines = wrap_to_axes(fig, ax, sub, 7.5)
    ax.localrab_pad = 16 + 9.5 * (len(lines) - 1)
    ax.set_title(title, fontsize=11, loc="left", weight="bold", pad=ax.localrab_pad)
    ax.text(0, 1.012, "\n".join(lines), fontsize=7.5, color=theme.MAP_SUBTITLE, transform=ax.transAxes, va="bottom", linespacing=1.15)
    theme.brand(ax)
    return fig, ax


def title_pad(ax):
    """set_title pad that clears fig_map's (possibly wrapped) subtitle."""
    return getattr(ax, "localrab_pad", 16)


def wrap_to_axes(fig, ax, text, size):
    """Greedy word wrap of text so each line, measured with the real font, fits the axes width."""
    if not text:
        return [""]
    r = fig.canvas.get_renderer()
    width = ax.get_window_extent(r).width
    probe = fig.text(0, 0, "", fontsize=size)
    fits = lambda s: (probe.set_text(s), probe.get_window_extent(r).width <= width)[1]
    lines, cur = [], ""
    for w in text.split(" "):
        t = f"{cur} {w}" if cur else w
        if cur and not fits(t):
            lines.append(cur)
            cur = w
        else:
            cur = t
    lines.append(cur)
    probe.remove()
    return lines


def cst(t):
    """Naive-UTC time -> 'Tue 3 PM CST / 2100Z' (12-hour Central beside 24-hour UTC; CDT in summer)."""
    return guidance.both(t)


def time_axis(ax):
    """x ticks on a UTC date axis -> two lines, 'Tue 3 PM' over '2100Z' (Central first)."""
    def f(x, _):
        t = mdates.num2date(x).replace(tzinfo=None)
        return f"{guidance.ct(t)}\n{t:%H%M}Z"
    lo, hi = ax.get_xlim()                               # call after plotting: 6-hourly ticks, 2-hourly on short runs
    ax.xaxis.set_major_locator(mdates.HourLocator(byhour=range(0, 24, 6 if (hi - lo) * 24 >= 18 else 2)))
    ax.xaxis.set_major_formatter(FuncFormatter(f))


def mrms_when(w):
    """MRMS 'YYYYMMDD HHMMZ' -> 'Mon 3:04 PM CST / 2104Z' (as given if it does not parse)."""
    try:
        return cst(dt.datetime.strptime(w, "%Y%m%d %H%MZ"))
    except (TypeError, ValueError):
        return w


def iso_both(s):
    """'2026-12-14T18:00:00Z' -> '2026-12-14 Mon 12 PM CST / 1800Z' (as given when it does not parse)."""
    try:
        t = dt.datetime.fromisoformat(str(s).rstrip("Z"))
    except ValueError:
        return s
    return f"{t:%Y-%m-%d} {cst(t)}"


def cyc_label(info, vt=None, product="LocalRAB"):
    """'LocalRAB-PT v2.0 18Z (12 PM CST) f06, valid Mon 6 PM CST / 0000Z' or '' when the run has no cycle."""
    c = info.get("cycle") if info else None
    if c is None:
        return ""
    v = (info.get("versions") or {}).get(product, {}).get("version")
    name = f"{product} v{v}" if v else product
    para = " PARA" if info.get("para") else ""
    if vt is None:
        a, b = info["valid"]
        f = lambda t: int(round((t - c).total_seconds() / 3600))
        return f"{name}{para} {guidance.cycle_name(c)} cycle f{f(a):02d}–f{f(b):02d}"
    f = int(round((vt - c).total_seconds() / 3600))
    return f"{name}{para} {guidance.cycle_name(c)} f{f:02d}, valid {cst(vt)}"


def save(fig, odir, name):
    p = os.path.join(odir, name)
    fig.savefig(p, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return name


# ------------------------------------------------------------------ color maps
def cmap_levels(levels, colors, name):
    colors = theme.scale(name, colors)
    cm = ListedColormap(colors, name=name)
    cm.set_under((1, 1, 1, 0)); cm.set_over(colors[-1])
    return cm, BoundaryNorm(levels, cm.N)


QPF = cmap_levels([0.01, 0.05, 0.1, 0.25, 0.5, 0.75, 1, 1.5, 2, 3],
                  ["#c8e6c9", "#81c784", "#43a047", "#1b5e20", "#fff176", "#ffb300", "#f4511e", "#c62828", "#6a1b9a"], "qpf")
SNOW = cmap_levels([0.1, 0.5, 1, 2, 3, 4, 6, 8, 12, 18],
                   ["#bbdefb", "#64b5f6", "#1e88e5", "#0d47a1", "#7e57c2", "#4a148c", "#ec407a", "#ad1457", "#880e4f"], "snow")
ICE = cmap_levels([0.01, 0.05, 0.1, 0.25, 0.5, 0.75, 1.0],
                  ["#f8bbd0", "#f06292", "#e91e63", "#ad1457", "#6a1b9a", "#311b92"], "ice")
PROB = cmap_levels([5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 101],
                   ["#e3f2fd", "#bbdefb", "#90caf9", "#64b5f6", "#42a5f5", "#1e88e5", "#1565c0", "#0d47a1", "#283593", "#1a237e"], "prob")
TEMP = LinearSegmentedColormap.from_list("t", theme.scale("temperature", ["#4a148c", "#1565c0", "#4fc3f7", "#e0f7fa", "#fff59d", "#ff9800", "#b71c1c"]))

RADAR = {  # display class -> colors light..dark by dBZ
    "rain": ["#a5d6a7", "#66bb6a", "#2e7d32", "#fdd835", "#fb8c00", "#d32f2f"],
    "mix": ["#e1bee7", "#ba68c8", "#8e24aa", "#6a1b9a", "#4a148c", "#4a148c"],
    "snow": ["#bbdefb", "#64b5f6", "#1e88e5", "#1565c0", "#0d47a1", "#0d47a1"],
    "sleet": ["#ffe0b2", "#ffb74d", "#fb8c00", "#e65100", "#bf360c", "#bf360c"],
    "fzra": ["#f8bbd0", "#f06292", "#e91e63", "#c2185b", "#880e4f", "#880e4f"]}
RADAR = {k: theme.scale("radar_" + k, v) for k, v in RADAR.items()}
DBZ = [15, 20, 30, 40, 50, 60, 80]


def radar_class(P):
    ps, pl, pf = P[..., 1], P[..., 2], P[..., 3]
    cls = np.full(ps.shape, "rain", dtype=object)
    cls[ps >= 0.3] = "mix"
    cls[ps >= 0.7] = "snow"
    cls[pl >= 0.3] = "sleet"
    cls[pf >= 0.3] = "fzra"
    return cls


def draw_radar(ax, lat, lon, refc, P):
    cls = radar_class(P)
    for c, cols in RADAR.items():
        cm, nm = cmap_levels(DBZ, cols, "r" + c)
        z = np.where((cls == c) & (refc >= 15), refc, np.nan)
        if np.isfinite(z).any():
            ax.pcolormesh(lon, lat, z, cmap=cm, norm=nm, shading="auto", zorder=2)


def radar_legend(fig, shift=0):
    ax = fig.add_axes([0.13, 0.04, 0.77, 0.03]); ax.axis("off")
    x = 0
    for c, lab in [("rain", "rain"), ("mix", "rain/snow mix"), ("snow", "snow"), ("sleet", "sleet"), ("fzra", "freezing rain")]:
        for k, col in enumerate((RADAR[c] + RADAR[c][-1:])[shift:shift + 5]):
            ax.add_patch(plt.Rectangle((x + k * 0.03, 0), 0.03, 1, color=col, transform=ax.transAxes))
        ax.text(x + 0.075, -0.6, lab, ha="center", va="top", fontsize=7.5, transform=ax.transAxes)
        x += 0.2


# ------------------------------------------------------------------ all maps
def draw_all(odir, lat, lon, prod, frames, timeline, mrms, asos, points, home, info):
    files = {}
    run = info["run"]
    lab = cyc_label(info, product="LocalRAB-PT")
    sub = (f"{lab} · " if lab else "LocalRAB-PT · ") + \
          f"HRRR/RAP time-lagged ensemble ({len(info['members'])} members) · " + \
          (f"{info['cycle']:%Y-%m-%d} · " if lab else f"run {run:%Y-%m-%d} {cst(run)} · ") + \
          f"{cst(info['valid'][0])} – {cst(info['valid'][1])}"

    def simple(key, title, data, cm_norm=None, cmap=None, vmin=None, vmax=None, unit="", contour=None, fname=None):
        fig, ax = fig_map(title, sub)
        if cm_norm:
            m = ax.pcolormesh(lon, lat, np.where(data >= cm_norm[1].boundaries[0], data, np.nan),
                              cmap=cm_norm[0], norm=cm_norm[1], shading="auto", zorder=1)
        else:
            m = ax.pcolormesh(lon, lat, data, cmap=cmap, vmin=vmin, vmax=vmax, shading="auto", zorder=1)
        if contour is not None:
            cs = ax.contour(lon, lat, data, levels=[contour], colors="k", linewidths=1.2, zorder=5)
            ax.clabel(cs, fmt=f"{contour:g}{unit}", fontsize=7)
        basemap(ax, lat, lon, points, home)
        cb = fig.colorbar(m, ax=ax, fraction=0.035, pad=0.02); cb.set_label(unit, fontsize=8); cb.ax.tick_params(labelsize=7)
        files[key] = save(fig, odir, fname or f"{key}.png")

    simple("qpf", "Total precipitation (ensemble mean)", prod["qpf"], QPF, unit="in")
    simple("p_snow", "Chance of snow or a rain/snow mix at any time", prod["p_snow"], PROB, unit="%")
    simple("snow_acc", "Accumulating snow (ensemble mean)", prod["snow_acc"], SNOW, unit="in")
    simple("snow_kuch", "Falling snow, Kuchera ratio (no melting on the ground)", prod["snow_kuch"], SNOW, unit="in")
    simple("p_snow01", "Chance of ≥ 0.1 in of accumulating snow", prod["p_snow01"], PROB, unit="%")
    simple("p_fzra", "Chance of freezing rain/drizzle at any time", prod["p_fzra"], PROB, unit="%")
    simple("ice", "Ice accretion (simplified FRAM, ensemble mean)", prod["ice"], ICE, unit="in")
    simple("tmin", "Lowest temperature", prod["tmin"], cmap=TEMP, vmin=10, vmax=50, unit="°F", contour=32)
    simple("wcmin", "Lowest wind chill (coldest member)", prod["wcmin"], cmap=TEMP, vmin=0, vmax=45, unit="°F")

    # observed now: MRMS precip flag + ASOS present weather
    fig, ax = fig_map("Observed now: MRMS precipitation type + ASOS reports",
                      f"MRMS PrecipFlag {mrms_when(mrms['when']) if mrms else 'unavailable'} · ASOS from the Iowa Environmental Mesonet")
    if mrms:
        f = mrms["flag"]
        cl = np.full(f.shape, np.nan)
        cl[np.isin(f, [1, 10, 91])] = 1          # stratiform rain
        cl[np.isin(f, [6, 96])] = 2             # convective rain
        cl[f == 7] = 3                          # rain + hail
        cl[f == 3] = 4                          # snow
        cm = ListedColormap(["#66bb6a", "#2e7d32", "#fdd835", "#1e88e5"])
        ax.pcolormesh(lon, lat, cl, cmap=cm, vmin=0.5, vmax=4.5, shading="auto", zorder=1)
        for i, (lab, col) in enumerate([("stratiform rain", "#66bb6a"), ("convective rain", "#2e7d32"),
                                        ("rain + hail", "#fdd835"), ("snow", "#1e88e5")]):
            ax.add_patch(plt.Rectangle((0, 0), 0, 0, color=col, label=lab))
    sym = {"SN": ("*", "#0d47a1"), "PL": ("^", "#e65100"), "FZ": ("s", "#c2185b"), "RA": ("o", "#2e7d32"),
           "DZ": ("o", "#81c784"), "BR": (".", "#999")}
    for r in asos:
        wx = " ".join(r["wx"]) if isinstance(r["wx"], list) else str(r["wx"])
        k = "FZ" if "FZ" in wx else "PL" if "PL" in wx else "SN" if "SN" in wx else "RA" if "RA" in wx else "DZ" if "DZ" in wx else None
        if k:
            m, c = sym[k]
            ax.plot(r["lon"], r["lat"], m, color=c, ms=7, mec="k", mew=0.5, zorder=7)
        if r.get("tmpf") is not None:
            ax.text(r["lon"], r["lat"] - 0.07, f"{r['tmpf']:.0f}", fontsize=5.5, ha="center", color="#b71c1c", zorder=7)
    for k, (m, c) in sym.items():
        if k != "BR":
            ax.plot([], [], m, color=c, mec="k", mew=0.5, label={"SN": "ASOS snow", "PL": "ASOS sleet", "FZ": "ASOS freezing",
                                                             "RA": "ASOS rain", "DZ": "ASOS drizzle"}[k])
    ax.legend(fontsize=6.5, loc="lower left", ncol=2, framealpha=0.85)
    basemap(ax, lat, lon, points, home)
    files["observed"] = save(fig, odir, "observed.png")

    # simulated radar frames + GIF
    frames_out = []
    for fr in frames:
        lab = cyc_label(info, fr["vt"], "LocalRAB-PT")
        fig, ax = fig_map(f"Simulated radar + LocalRAB-PT type · {cst(fr['vt'])}",
                          (f"{lab} · " if lab else "") +
                          f"{fr['member']} composite reflectivity colored by our precip-type model · 32 °F line dashed")
        draw_radar(ax, lat, lon, fr["refc"], fr["P"])
        cs = ax.contour(lon, lat, fr["t2"], levels=[0], colors="#c2185b", linewidths=1.0, linestyles="--", zorder=5)
        basemap(ax, lat, lon, points, home)
        radar_legend(fig)
        name = f"radar_{fr['vt']:%Y%m%d%H}.png"
        frames_out.append(dict(file=save(fig, odir, name), label=cst(fr["vt"]) + (f" · {lab}" if lab else "")))
    files["radar_frames"] = frames_out
    if frames_out:
        from PIL import Image
        ims = [Image.open(os.path.join(odir, f["file"])).convert("P", palette=Image.ADAPTIVE) for f in frames_out]
        ims[0].save(os.path.join(odir, "radar.gif"), save_all=True, append_images=ims[1:], duration=600, loop=0)
        files["radar_gif"] = "radar.gif"

    # home timeline
    if timeline:
        tt = [dt.datetime.strptime(r["t"], "%Y-%m-%dT%H:00Z") for r in timeline]    # UTC; ticks show Central + UTC
        fig, (a1, a2) = plt.subplots(2, 1, figsize=(8.2, 4.6), sharex=True, gridspec_kw=dict(height_ratios=[1.4, 1]))
        bottom = np.zeros(len(tt))
        for c, col, lab in [("rain", "#43a047", "rain"), ("snow", "#1e88e5", "snow / mix"), ("sleet", "#fb8c00", "sleet"),
                            ("fzra", "#d81b60", "freezing rain")]:
            v = np.array([(r[c] or 0) * r["p_precip"] / 100 for r in timeline])
            a1.bar(tt, v, bottom=bottom, width=1 / 24 * 0.9, color=col, label=lab, align="center")
            bottom += v
        a1.set_ylim(0, 100); a1.set_ylabel("% chance", fontsize=8); a1.legend(fontsize=7, ncol=4, loc="upper right")
        a1.set_title(f"{home}: chance of each precipitation type, hour by hour", fontsize=10, loc="left")
        a2.bar(tt, [r["qpf_in"] for r in timeline], width=1 / 24 * 0.9, color="#607d8b")
        a2.set_ylabel("in/hr (mean)", fontsize=8)
        import matplotlib.dates as mdates
        time_axis(a2)
        for a in (a1, a2):
            a.grid(alpha=0.3); a.tick_params(labelsize=7)
        fig.tight_layout()
        files["home"] = save(fig, odir, "home_timeline.png")
    return files


HEADING = "LocalRAB · " + C.NAME_HTML
PAGE_CSS = """body{font:14px -apple-system,system-ui,sans-serif;margin:0;background:#f4f6f9;color:#1d2430}
header{background:#1d3b6e;color:#fff;padding:14px 22px}h1{font-size:20px;margin:0}header p{margin:4px 0 0;opacity:.85}
main{padding:18px 22px;max-width:1500px;margin:auto}section{background:#fff;border-radius:10px;padding:16px;margin-bottom:18px;box-shadow:0 1px 3px #0001}
h2{font-size:16px;margin:0 0 10px;color:#1d3b6e}table{border-collapse:collapse;font-size:13px}td,th{padding:4px 10px;border-bottom:1px solid #e3e7ee;text-align:right}
td:first-child,th:first-child{text-align:left}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(460px,1fr));gap:16px}
figure{margin:0}figure img{width:100%;border:1px solid #e3e7ee;border-radius:6px}figcaption{font-size:12px;color:#555}
#radar img{max-width:900px;width:100%}input[type=range]{width:100%;max-width:900px}.note{font-size:12px;color:#666}"""


def write_index(odir, s):
    f = s["files"]
    pts = s["points"]
    rows = "".join(
        f"<tr><td>{n}</td><td>{p['qpf']:.2f}</td><td>{p['p_snow']:.0f}%</td><td>{p['snow_acc']:.1f}</td>"
        f"<td>{p['snow_kuch']:.1f}</td><td>{p['p_fzra']:.0f}%</td><td>{p['ice']:.2f}</td><td>{p['tmin']:.0f}</td>"
        f"<td>{p['wcmin']:.0f}</td></tr>" for n, p in pts.items())
    frames = json.dumps(f.get("radar_frames", []))
    maps = [("p_snow", "Chance of snow/mix"), ("snow_acc", "Accumulating snow"), ("snow_kuch", "Falling snow (Kuchera)"),
            ("p_snow01", "Chance ≥ 0.1 in"), ("p_fzra", "Chance of freezing rain"), ("ice", "Ice accretion"),
            ("qpf", "Total precipitation"), ("tmin", "Lowest temperature"), ("wcmin", "Lowest wind chill"),
            ("observed", "Observed now")]
    gallery = "".join(f'<figure><img src="{f[k]}" loading="lazy"><figcaption>{t}</figcaption></figure>' for k, t in maps if k in f)
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{theme.title('LocalRAB')} {s['run']}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>{PAGE_CSS}</style>{theme.css()}</head><body>
<header>{theme.header(HEADING)}
<p>{cycle_head(s)}Run {iso_both(s['run'])} · generated {iso_both(s['generated'])} · members: {', '.join(s['members'])}</p></header><main>
{guidance_section(s)}
<section id="radar"><h2>Simulated radar colored by precipitation type</h2>
<input type="range" id="sl" min="0" max="0" value="0"><div id="lab"></div><img id="frame" src="">
<p class="note">Latest HRRR composite reflectivity; color = LocalRAB-PT type (mix = 30–70 % snow). Dashed line = 32 °F. <a href="{f.get('radar_gif','')}">Animated GIF</a></p></section>
<section><h2>{s['home']} hour by hour</h2><img src="{f.get('home','')}" style="max-width:900px;width:100%"></section>
<section><h2>Towns (whole period)</h2><table><tr><th>Town</th><th>Precip (in)</th><th>Snow/mix chance</th><th>Accum. snow (in)</th>
<th>Kuchera (in)</th><th>Freezing rain chance</th><th>Ice (in)</th><th>Low (°F)</th><th>Wind chill (°F)</th></tr>{rows}</table></section>
{cloud_section(s)}<section><h2>Maps</h2><div class="grid">{gallery}</div></section>
<section class="note">LocalRAB-PT (precipitation type) is a gradient-boosted classifier trained on HRRR forecasts at ~290 TX/OK/AR/LA ASOS stations (2014-2026), four
upper-air sites and storm reports (IEM archives), run on each member of a time-lagged HRRR + RRFS + RAP ensemble. Accumulating snow = falling snow × Kuchera ratio × a surface-warmth
melting factor. Ice = simplified FRAM. Experimental: not an official forecast.</section>
<section class="note">Made with <a href="https://github.com/Casondoesstuuffz/localrab">LocalRAB</a> by CasonCWX.</section>
</main><script>const F={frames};const sl=document.getElementById('sl'),im=document.getElementById('frame'),lab=document.getElementById('lab');
sl.max=Math.max(F.length-1,0);function show(i){{if(!F.length)return;im.src=F[i].file;lab.textContent=F[i].label}}sl.oninput=e=>show(+e.target.value);show(0);</script>
</body></html>"""
    open(os.path.join(odir, "index.html"), "w").write(html)


# ------------------------------------------------------------------ guidance (guidance.py)
def cycle_head(s):
    c = s.get("cycle")
    if not c:
        return ""
    para = "<b>PARALLEL RUN (not production)</b> · " if s.get("para") else ""
    return f"{para}<b>{c['label']}</b> · "


def guidance_section(s):
    """Products/versions, LocalRAB-T and spread per town at a few lead times, links to bulletins and docs."""
    g, pv = s.get("guidance"), s.get("products")
    if not g or not pv:
        return ""
    prow = "".join(f"<tr><td>{k}</td><td>v{d.get('version')}</td><td>{d.get('status')}</td><td style='text-align:left'>{d.get('what')}</td></tr>"
                   for k, d in pv.items())
    from guidance import STATIONS
    tw = g.get("towns") or {}
    leads = []
    for rows in tw.values():
        leads = [i for i, r in enumerate(rows) if r["fhr"] % 6 == 0][:6]
        break
    head = "".join(f"<th>f{list(tw.values())[0][i]['fhr']:02d}</th>" for i in leads) if tw else ""
    def cell(r):
        if r.get("t_f") is None:
            return "<td>–</td>"
        t = f"{r['t_f']:.0f}° <span class=note>({r['t_p10']:.0f}–{r['t_p90']:.0f})</span>"
        sky = f" · {r['sky']}%☁" if r.get("sky") is not None else ""
        pop = f" · {r['pop']}% P" if r.get("pop") else ""
        return f"<td>{t}{sky}{pop}</td>"
    trows = "".join(f"<tr><td><a href='bulletins/{STATIONS.get(pn, pn)}.txt'>{STATIONS.get(pn, '')}</a> {pn}</td>"
                    + "".join(cell(rows[i]) for i in leads) + "</tr>" for pn, rows in tw.items())
    files = g.get("files", {})
    return f"""<section id="guidance"><h2>Guidance products</h2>
<table><tr><th>Product</th><th>Version</th><th>Status</th><th style="text-align:left">What it is</th></tr>{prow}</table>
<h2 style="margin-top:14px">LocalRAB-T and spread at the towns</h2>
<table><tr><th>Town (ASOS)</th>{head}</tr>{trows}</table>
<p class="note">LocalRAB-T MOS-corrected 2 m temperature, ensemble mean (10th–90th percentile of members) · LocalRAB-SKY cloud · chance of ≥ 0.1 mm in the hour.
Text bulletins: <a href="{files.get('bulletins', '')}">all towns</a> (click a town for one) · NetCDF: <code>{files.get('netcdf', 'not written')}</code> ·
<a href="docs.html">product documentation</a> · <a href="../verify/index.html">verification</a></p></section>"""


# ------------------------------------------------------------------ cloud cover (targets/cloud.py)
CLOUD = LinearSegmentedColormap.from_list("cloud", theme.scale("cloud", ["#2f7fc1", "#7fb3e0", "#c9d6e2", "#a3a8ae", "#6b7075", "#43474b"]))


def draw_cloud(odir, lat, lon, hourly, prod, tl, points, home, info, sun):
    """Hourly ensemble-mean total cloud frames (one figure, only the data redrawn) + GIF,
    period-mean map, and the town hour-by-hour chart. Returns {key: file}."""
    files = {}
    if not hourly:
        return files
    lab = cyc_label(info, product="LocalRAB-SKY")
    sub = (f"{lab} · ensemble-mean total cloud from HRRR/RRFS/RAP · {info['cycle']:%Y-%m-%d}" if lab else
           f"LocalRAB-SKY · ensemble-mean total cloud from HRRR/RRFS/RAP · run {info['run']:%Y-%m-%d} {cst(info['run'])}")
    fig, ax = fig_map("", sub)
    first = next(iter(hourly.values()))[0]
    mesh = ax.pcolormesh(lon, lat, first, cmap=CLOUD, vmin=0, vmax=100, shading="auto", zorder=1)
    basemap(ax, lat, lon, points, home)
    cb = fig.colorbar(mesh, ax=ax, fraction=0.035, pad=0.02, ticks=[0, 30, 50, 70, 100])
    cb.set_label("% of sky", fontsize=8); cb.ax.tick_params(labelsize=7)
    title = ax.set_title("", fontsize=11, loc="left", weight="bold", pad=title_pad(ax))
    frames, night = [], []
    for vt, (g, n) in hourly.items():
        mesh.set_array(g)
        cl = cyc_label(info, vt, "LocalRAB-SKY")
        title.set_text(f"Cloud cover · {cst(vt)}  ({n} members)" + (f"\n{cl}" if cl else ""))
        for c in night:
            c.remove()
        el = sun(vt)
        night = [ax.contourf(lon, lat, el, levels=[-90, 0], colors="#000", alpha=0.12, zorder=2)] \
            if (el < 0).any() else []
        name = f"cloud_{vt:%Y%m%d%H}.png"
        fig.savefig(os.path.join(odir, name), dpi=90, bbox_inches="tight")
        frames.append(dict(file=name, label=cst(vt) + (f" · {cl}" if cl else "")))
    plt.close(fig)
    files["cloud_frames"] = frames
    from PIL import Image
    ims = [Image.open(os.path.join(odir, f["file"])).convert("P", palette=Image.ADAPTIVE) for f in frames]
    ims[0].save(os.path.join(odir, "cloud.gif"), save_all=True, append_images=ims[1:], duration=600, loop=0)
    files["cloud_gif"] = "cloud.gif"

    if "cloud_mean" in prod:
        fig, ax = fig_map("Average cloud cover over the forecast", sub + f" · {cst(info['valid'][0])} – {cst(info['valid'][1])}")
        m = ax.pcolormesh(lon, lat, prod["cloud_mean"], cmap=CLOUD, vmin=0, vmax=100, shading="auto", zorder=1)
        basemap(ax, lat, lon, points, home)
        cb = fig.colorbar(m, ax=ax, fraction=0.035, pad=0.02); cb.set_label("%", fontsize=8); cb.ax.tick_params(labelsize=7)
        files["cloud_mean"] = save(fig, odir, "cloud_mean.png")

    # towns x hours, home town layers underneath
    import matplotlib.dates as mdates
    tt = [dt.datetime.strptime(t, "%Y-%m-%dT%H:00Z") for t in tl["t"]]          # UTC; ticks show Central + UTC
    towns = list(tl["towns"])
    Z = np.array([[np.nan if v is None else v for v in tl["towns"][pn]["tcc"]] for pn in towns], float)
    x = mdates.date2num(tt)
    xe = np.concatenate([x - 1 / 48, [x[-1] + 1 / 48]])
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(8.6, 6.2), sharex=True, gridspec_kw=dict(height_ratios=[1.6, 1]))
    a1.pcolormesh(xe, np.arange(len(towns) + 1), Z, cmap=CLOUD, vmin=0, vmax=100)
    a1.set_yticks(np.arange(len(towns)) + 0.5); a1.set_yticklabels(towns, fontsize=7); a1.invert_yaxis()
    a1.set_title("Cloud cover by town, hour by hour (ensemble mean; blue = clear, gray = overcast)", fontsize=10, loc="left")
    H = tl["towns"][home]
    val = lambda k: np.array([np.nan if v is None else v for v in H[k]], float)
    for i, d in enumerate(H["day"]):
        if not d:
            a2.axvspan(xe[i], xe[i + 1], color="#000", alpha=0.06, lw=0)
    a2.fill_between(x, val("tcc_lo"), val("tcc_hi"), color="#90a4ae", alpha=0.35, lw=0, label="member range")
    a2.plot(x, val("tcc"), color="#263238", lw=2, label="total")
    for k, col, lab in [("low", "#6d4c41", "low"), ("mid", "#1e88e5", "middle"), ("high", "#9c27b0", "high")]:
        a2.plot(x, val(k), color=col, lw=1, ls="--", label=lab)
    a2.set_ylim(0, 100); a2.set_ylabel("%", fontsize=8)
    a2.set_title(f"{home}: total and low/middle/high cloud (shaded = night)", fontsize=9, loc="left")
    a2.legend(fontsize=6.5, ncol=5, loc="upper left", framealpha=0.85)
    time_axis(a2)
    for a in (a1, a2):
        a.tick_params(labelsize=7)
    a2.grid(alpha=0.3)
    fig.tight_layout()
    files["cloud_timeline"] = save(fig, odir, "cloud_timeline.png")
    return files


def cloud_section(s):
    """index.html section for summary['cloud'] ('' when the cloud target did not run)."""
    c = s.get("cloud")
    if not c or not c.get("files"):
        return ""
    f = c["files"]
    rows = "".join(
        f"<tr><td>{n}</td><td>{p['cloud_mean']:.0f}%</td><td>{p['cloud_max']:.0f}%</td><td>{p['sunny_hours']:.0f}</td>"
        f"<td>{p['cloudy_hours']:.0f}</td></tr>" for n, p in s["points"].items() if "cloud_mean" in p)
    frames = json.dumps(f.get("cloud_frames", []))
    return f"""<section id="cloud"><h2>Cloud cover</h2>
<input type="range" id="csl" min="0" max="0" value="0"><div id="clab"></div><img id="cframe" src="" style="max-width:900px;width:100%">
<p class="note">Ensemble mean of the models' total cloud ({c['members']} members). Shaded = night. <a href="{f.get('cloud_gif', '')}">Animated GIF</a></p>
<img src="{f.get('cloud_timeline', '')}" style="max-width:900px;width:100%">
<table><tr><th>Town</th><th>Average cloud</th><th>Cloudiest hour</th><th>Sunny daylight hours (≤ {c['sunny_max']:.0f}%)</th>
<th>Cloudy daylight hours (≥ {c['cloudy_min']:.0f}%)</th></tr>{rows}</table>
<figure><img src="{f.get('cloud_mean', '')}" loading="lazy" style="max-width:900px;width:100%"><figcaption>Average cloud cover over the whole forecast</figcaption></figure>
<script>(()=>{{const F={frames};const sl=document.getElementById('csl'),im=document.getElementById('cframe'),lab=document.getElementById('clab');
sl.max=Math.max(F.length-1,0);function show(i){{if(!F.length)return;im.src=F[i].file;lab.textContent=F[i].label}}sl.oninput=e=>show(+e.target.value);show(0)}})();</script></section>
"""
