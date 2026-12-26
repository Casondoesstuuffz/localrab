#!/usr/bin/env python3
"""Applies theme.py to the page, maps and loops. You don't need to edit this file: edit theme.py.

    .venv/bin/python theme_apply.py      check theme.py, and write a preview to <output>/theme-preview/index.html

With an unchanged theme.py this changes nothing. Bad settings are reported, then ignored: a theme never stops a run.
"""
import base64
import html as _html
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import localrab_config as C  # LocalRAB: settings from localrab.toml
FILE = os.environ.get("LOCALRAB_THEME", os.path.join(HERE, "theme.py"))
OUT = os.path.join(C.OUT)
PROBLEMS = []

LIGHT = dict(ACCENT="#1d3b6e", HEADER_TEXT="#ffffff", BACKGROUND="#f4f6f9", CARD="#ffffff", TEXT="#1d2430", MUTED="#666666",
             HEADING="#1d3b6e", LINK=None, BORDER="#e3e7ee",
             MAP_LINE=None, MAP_FRAME="#ffffff", MAP_FRAME_TEXT="#000000", MAP_AREA="#ffffff", MAP_COUNTIES="#9aa3ad", MAP_STATES="#30343a")
DARK = dict(ACCENT="#16305c", HEADER_TEXT="#ffffff", BACKGROUND="#0f141b", CARD="#1a212b", TEXT="#e6ebf2", MUTED="#a3afbf",
            HEADING="#9cc3ff", LINK="#8ab8ff", BORDER="#303a47",
            MAP_LINE=None, MAP_FRAME="#1a212b", MAP_FRAME_TEXT="#e6ebf2", MAP_AREA="#eef2f6", MAP_COUNTIES="#9aa3ad", MAP_STATES="#30343a")
TEXTS = ("SITE_NAME", "TAGLINE", "LOGO", "MAP_BRAND", "FONT", "MAP_FONT", "EXTRA_CSS")
HOME = C.HOME                            # drawn bold on the preview maps
LOGO_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".svg": "image/svg+xml",
              ".webp": "image/webp"}


def _hex(c):
    from matplotlib.colors import to_hex
    return to_hex(c)                        # ValueError when it is not a color


def _load():
    raw = {}
    try:
        spec = importlib.util.spec_from_file_location("localrab_theme", FILE)
        m = importlib.util.module_from_spec(spec)
        keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            spec.loader.exec_module(m)
        finally:
            sys.dont_write_bytecode = keep
        raw = {k: v for k, v in vars(m).items() if k.isupper()}
    except (Exception, SystemExit) as e:
        PROBLEMS.append(f"could not read {os.path.basename(FILE)}, so the normal look is used: {type(e).__name__}: {e}")
    known = set(LIGHT) | set(TEXTS) | {"STYLE", "CORNERS", "SCALES"}
    for k in sorted(set(raw) - known):
        PROBLEMS.append(f"{k}: not a theme setting (misspelled?)")
    style = raw.get("STYLE") or "light"
    if style not in ("light", "dark"):
        PROBLEMS.append(f'STYLE: use "light" or "dark", not {style!r}')
        style = "light"
    t = dict(DARK if style == "dark" else LIGHT, STYLE=style)
    for k in LIGHT:
        if raw.get(k) not in (None, ""):
            try:
                t[k] = _hex(raw[k])
            except (ValueError, TypeError):
                PROBLEMS.append(f"{k}: {raw[k]!r} is not a color")
    if style == "light" and t["ACCENT"] != LIGHT["ACCENT"] and raw.get("HEADING") in (None, "") and \
            contrast(t["ACCENT"], t["CARD"]) >= 4.5:
        t["HEADING"] = t["ACCENT"]          # section titles follow your main color when it is readable
    for k in TEXTS:
        v = raw.get(k) or ""
        if not isinstance(v, str):
            PROBLEMS.append(f"{k}: must be text in quotes")
            v = ""
        t[k] = v.strip()
    c = raw.get("CORNERS")
    if c is not None and (isinstance(c, bool) or not isinstance(c, (int, float)) or not 0 <= c <= 60):
        PROBLEMS.append("CORNERS: use a number from 0 to 60")
        c = None
    t["CORNERS"] = c
    t["SCALES"] = {}
    sc = raw.get("SCALES") or {}
    if not isinstance(sc, dict):
        PROBLEMS.append('SCALES: must look like {"gust": ["#ffffff", "#ff0000"]}')
        sc = {}
    for k, v in sc.items():
        try:
            if isinstance(v, str) or len(v) < 2:
                raise ValueError
            t["SCALES"][k] = [_hex(x) for x in v]
        except (ValueError, TypeError):
            PROBLEMS.append(f"SCALES {k!r}: needs a list of two or more colors")
    return t


def contrast(a, b):
    """WCAG contrast ratio of two #rrggbb colors (4.5 or more is readable for normal text)."""
    def lum(c):
        v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


T = _load()
MAP_BRAND = T["MAP_BRAND"]
MAP_COUNTIES, MAP_STATES = T["MAP_COUNTIES"], T["MAP_STATES"]
MAP_INK = "#000000"                         # labels on the map itself (they sit on small white boxes)
MAP_FRAME_TEXT = T["MAP_FRAME_TEXT"]
MAP_SUBTITLE = "#555" if MAP_FRAME_TEXT == LIGHT["MAP_FRAME_TEXT"] else MAP_FRAME_TEXT
# colors the GIF palettes must keep; empty with the normal look, so the normal GIFs don't change
GIF_COLORS = [T[k] for k in ("MAP_FRAME", "MAP_FRAME_TEXT", "MAP_AREA", "MAP_COUNTIES", "MAP_STATES", "MAP_LINE") if T[k] != LIGHT[k]]
SCALE_USED = {}                             # scale name -> colors in use (for the preview)


# ---- maps ---------------------------------------------------------------------------------------
def apply_maps():
    """Frame, map background and font for every figure (called by maps.py and verify.py)."""
    import matplotlib as mpl
    rc = {}
    if T["MAP_FRAME"] != LIGHT["MAP_FRAME"]:
        rc["figure.facecolor"] = T["MAP_FRAME"]
    if T["MAP_AREA"] != LIGHT["MAP_AREA"]:
        rc["axes.facecolor"] = T["MAP_AREA"]
    if MAP_FRAME_TEXT != LIGHT["MAP_FRAME_TEXT"]:
        rc.update({k: MAP_FRAME_TEXT for k in ("text.color", "axes.labelcolor", "xtick.color", "ytick.color", "axes.edgecolor")})
        rc["legend.labelcolor"] = MAP_INK    # legends sit on the light map area
    if T["MAP_FONT"]:
        from matplotlib import font_manager
        if T["MAP_FONT"] in {f.name for f in font_manager.fontManager.ttflist}:
            rc["font.family"] = [T["MAP_FONT"], "DejaVu Sans"]      # the second one fills in missing symbols
        elif not any(p.startswith("MAP_FONT") for p in PROBLEMS):
            PROBLEMS.append(f"MAP_FONT: {T['MAP_FONT']!r} is not installed on this computer")
    mpl.rcParams.update(rc)
    if T["MAP_LINE"]:
        edge_line()


def edge_line():
    """MAP_LINE around the outer edge of every PNG that matplotlib saves; the loops are made from those PNGs."""
    import functools
    import io
    from matplotlib.figure import Figure
    if getattr(Figure.savefig, "edge_line", False):
        return                              # already on
    plain = Figure.savefig

    @functools.wraps(plain)
    def savefig(self, fname, *a, **k):
        plain(self, fname, *a, **k)
        try:
            from PIL import Image, ImageDraw
            buf = isinstance(fname, io.BytesIO)
            if not buf and not str(fname).lower().endswith(".png"):
                return
            im = Image.open(io.BytesIO(fname.getvalue()) if buf else fname)
            if im.format != "PNG":
                return
            dpi, im = im.info.get("dpi"), im.convert("RGB")
            w = max(1, round((dpi[0] if dpi else 100) / 30))        # same thickness at every image size
            ImageDraw.Draw(im).rectangle([0, 0, im.width - 1, im.height - 1], outline=T["MAP_LINE"], width=w)
            new = io.BytesIO()
            im.save(new, "PNG", **({"dpi": dpi} if dpi else {}))
            if buf:
                fname.seek(0)
                fname.truncate()
                fname.write(new.getvalue())
            else:
                with open(fname, "wb") as f:
                    f.write(new.getvalue())
        except Exception as e:              # the image is already saved without the line
            msg = f"MAP_LINE: could not draw the line: {type(e).__name__}: {e}"
            if msg not in PROBLEMS:
                PROBLEMS.append(msg)
                print("theme:", msg)
    savefig.edge_line = True
    Figure.savefig = savefig


def brand(ax):
    """MAP_BRAND in the top right corner of a map."""
    if MAP_BRAND:
        ax.text(0.99, 0.985, MAP_BRAND, transform=ax.transAxes, ha="right", va="top", fontsize=8, weight="bold",
                color=MAP_INK, zorder=9, bbox=dict(fc="white", ec="none", alpha=0.75, pad=2))


def scale(name, colors):
    """The theme's colors for a scale, spread to the number the scale needs; the scale's own colors if there are none."""
    if name[:1] in "rq" and name[1:] in ("rain", "mix", "snow", "sleet", "fzra"):
        return colors                       # radar shades: already themed as "radar_rain" and so on
    new = T["SCALES"].get(name)
    if new:
        from matplotlib.colors import LinearSegmentedColormap, to_hex
        n = len(colors)
        if len(new) != n:
            cm = LinearSegmentedColormap.from_list("t", new)
            new = [to_hex(cm(i / max(n - 1, 1))) for i in range(n)]
        colors = list(new)
    SCALE_USED[name] = list(colors)
    return colors


# ---- web page -----------------------------------------------------------------------------------
def title(default):
    return _html.escape(T["SITE_NAME"]) or default


def header(default):
    """Heading of a page: logo, name and tagline (default = the normal heading, already HTML)."""
    out = f"<h1>{title(default)}</h1>"
    if T["TAGLINE"]:
        out += f'<p>{_html.escape(T["TAGLINE"])}</p>'
    p = os.path.join(os.path.dirname(FILE), os.path.expanduser(T["LOGO"])) if T["LOGO"] else ""
    if p:
        kind = LOGO_TYPES.get(os.path.splitext(p)[1].lower())
        if not kind or not os.path.isfile(p):
            msg = f"LOGO: {T['LOGO']!r} " + ("is not a png, jpg, gif, svg or webp file" if not kind else "was not found")
            if msg not in PROBLEMS:
                PROBLEMS.append(msg)
        else:                               # inside the page itself, so the page can be moved without losing it
            data = base64.b64encode(open(p, "rb").read()).decode()
            out = f'<img class="logo" src="data:{kind};base64,{data}" alt="">' + out
    return out


def css():
    """<style> with only what differs from the normal look ("" for an unchanged theme)."""
    r = []
    ch = lambda *k: any(T[x] != LIGHT[x] for x in k)
    if ch("BACKGROUND", "TEXT"):
        r.append(f"body{{background:{T['BACKGROUND']};color:{T['TEXT']}}}")
    if ch("ACCENT", "HEADER_TEXT"):
        r.append(f"header{{background:{T['ACCENT']};color:{T['HEADER_TEXT']}}}")
    if ch("CARD"):
        r.append(f"section{{background:{T['CARD']}}}tr.tot td{{background:{T['BACKGROUND']}}}")
    if ch("HEADING"):
        r.append(f"h2,h3{{color:{T['HEADING']}}}")
    if ch("MUTED"):
        r.append(f"figcaption,.note{{color:{T['MUTED']}}}")
    if ch("BORDER"):
        r.append(f"td,th{{border-bottom-color:{T['BORDER']}}}figure img{{border-color:{T['BORDER']}}}")
    if ch("LINK"):
        r.append(f"a{{color:{T['LINK']}}}")
    if T["STYLE"] == "dark":
        r.append(":root{color-scheme:dark}")
    if T["FONT"]:
        r.append(f"body{{font-family:{T['FONT']}}}")
    if T["CORNERS"] is not None:
        r.append(f"section{{border-radius:{T['CORNERS']:g}px}}figure img{{border-radius:{min(T['CORNERS'], 6):g}px}}")
    if T["LOGO"]:
        r.append("header{overflow:hidden}header .logo{float:left;height:48px;margin-right:14px}")
    if T["EXTRA_CSS"]:
        r.append(T["EXTRA_CSS"].replace("</", "<\\/"))
    return f"<style>{''.join(r)}</style>" if r else ""


WHAT = dict(cape="storm energy (instability loop)", cloud="cloud cover map", fire="grassfire weather level", flight="flight categories",
            floodp="chance of 1 in of rain in an hour", fog="chance of low visibility", frzh="hours at or below freezing",
            gust="wind gusts", hailp="chance of hail", heat="heat index", ice="ice buildup", jet="jet stream wind",
            ltngp="chance of lightning", members="one color per model run (paintball loops)", outage="power-outage risk level",
            prob="chance of snow or freezing rain maps", qpf="rain and total precipitation", radar_fzra="radar: freezing rain",
            radar_mix="radar: rain/snow mix", radar_rain="radar: rain", radar_sleet="radar: sleet", radar_snow="radar: snow",
            road="road ice level", severe="severe storm level", sky="clouds behind precipitation (combined loop)", sleet="sleet total",
            smoke="smoke near the ground", snow="snow total", storm_share="strong storms (storm-path loop)",
            temperature="lowest temperature map", uhp="chance of rotating storms", wchill="wind chill")


# ---- check and preview --------------------------------------------------------------------------
def check_contrast():
    for a, b, what in (("TEXT", "CARD", "text on the boxes"), ("HEADER_TEXT", "ACCENT", "text in the top bar"),
                       ("HEADING", "CARD", "section titles"), ("MUTED", "CARD", "notes"),
                       ("MAP_FRAME_TEXT", "MAP_FRAME", "map titles")):
        c = contrast(T[a], T[b])
        if c < 4.5:
            PROBLEMS.append(f"{a} on {b}: hard to read ({what}; contrast {c:.1f}, aim for 4.5 or more)")
    if contrast(T["MAP_AREA"], "#000000") < 9:
        PROBLEMS.append("MAP_AREA: too dark for the lines and labels drawn on it; use a lighter color")


def preview():
    import numpy as np
    sys.path.insert(0, HERE)
    import maps
    import combo, jet, loops  # noqa: F401,E401   (importing them registers their color scales)
    out = os.path.join(OUT, "theme-preview")
    os.makedirs(out, exist_ok=True)
    bottom, top, left, right = loops.BOX
    lat, lon = np.meshgrid(np.linspace(bottom, top, 120), np.linspace(left, right, 140), indexing="ij")
    y, x = np.meshgrid(np.linspace(0, 1, 120), np.linspace(0, 1, 140), indexing="ij")
    hill = np.exp(-(((x - 0.55) / 0.28) ** 2 + ((y - 0.5) / 0.3) ** 2))
    figs = []
    for key, name, cn, most, unit in (("rain", "Rain total", maps.QPF, 3.2, "inches"), ("gust", "Wind gusts", loops.GUST, 85, "mph"),
                                     ("snow", "Snow total", maps.SNOW, 12, "inches")):
        fig, ax = maps.fig_map(f"SAMPLE: {name} (made-up data)", "Made-up numbers to show your theme. This is not a forecast.")
        z = hill * most
        m = ax.pcolormesh(lon, lat, np.where(z >= cn[1].boundaries[0], z, np.nan), cmap=cn[0], norm=cn[1], shading="auto", zorder=1)
        maps.basemap(ax, lat, lon, combo.POINTS, HOME)
        cb = fig.colorbar(m, ax=ax, fraction=0.035, pad=0.02)
        cb.set_label(unit, fontsize=8)
        cb.ax.tick_params(labelsize=7)
        figs.append(f'<figure><img src="{maps.save(fig, out, key + ".png")}"><figcaption>{name} (made-up data)</figcaption></figure>')
    for k in T["SCALES"]:
        if k not in SCALE_USED:
            PROBLEMS.append(f"SCALES {k!r}: there is no scale with that name (the preview lists them)")
    strips = "".join(f'<tr><td><code>{n}</code>{" (yours)" if n in T["SCALES"] else ""}</td><td style="text-align:left">{WHAT.get(n, "")}</td><td style="white-space:nowrap">' +
                     "".join(f'<span title="{c}" style="display:inline-block;width:26px;height:16px;background:{c}"></span>' for c in cs) +
                     "</td></tr>" for n, cs in sorted(SCALE_USED.items()))
    head = header(maps.HEADING)
    bad = "".join(f"<li>{_html.escape(p)}</li>" for p in PROBLEMS)
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Theme preview</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>{maps.PAGE_CSS}</style>{css()}</head><body>
<header>{head}<p>Theme preview: sample page, not a forecast</p></header><main>
{'<section><h2>Problems in theme.py</h2><ul>' + bad + '</ul></section>' if bad else ''}
<section><h2>Sample section</h2><p>Normal text with <a href="#scales">a link</a>.</p>
<table><tr><th>Town</th><th>Rain (in)</th><th>Low (°F)</th></tr><tr><td>Sampletown</td><td>0.25</td><td>41</td></tr>
<tr><td>Exampleville</td><td>0.10</td><td>38</td></tr></table><p class="note">This is what notes look like.</p></section>
<section><h2>Maps</h2><div class="grid">{''.join(figs)}</div></section>
<section id="scales"><h2>Color scales you can change (SCALES in theme.py)</h2><table>{strips}</table></section>
</main></body></html>"""
    p = os.path.join(out, "index.html")
    open(p, "w", encoding="utf-8").write(page)
    return p


if __name__ == "__main__":
    sys.modules["theme_apply"] = sys.modules["__main__"]        # maps.py and loops.py must share this copy
    check_contrast()
    where = preview()
    for p in PROBLEMS:
        print("theme:", p)
    print("theme:", f"{len(PROBLEMS)} problem(s)" if PROBLEMS else "no problems found")
    print("theme: preview ->", where)
    sys.exit(1 if PROBLEMS else 0)
