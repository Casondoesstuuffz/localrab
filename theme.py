"""LocalRAB theme: the look of the web page, maps and loops. This is the only file you need to edit.

1. Change the settings below. "" or None means "use the style's normal value".
2. Check them and see a preview:   .venv/bin/python theme_apply.py
3. The next forecast run uses them.

Colors are "#rrggbb" or a color name such as "navy". A mistake here never stops a forecast: a bad setting is
ignored and the normal one is used. Showing the outputs on a website? Keep the credit (see README.md).
"""

# ---- start here ---------------------------------------------------------------------------------
STYLE = "light"          # "light" or "dark"
SITE_NAME = ""           # page heading, e.g. "Tulsa Storm Watch" ("" = LocalRAB and your area's name)
TAGLINE = ""             # small line under the heading
LOGO = ""                # picture beside the heading, e.g. "logo.png" in this folder (png, jpg, gif, svg or webp)
ACCENT = None            # your main color: the bar at the top of the page
MAP_BRAND = ""           # short text in the top right corner of every map and loop, e.g. "tulsastormwatch.example"

# ---- web page -----------------------------------------------------------------------------------
#                          light        dark
HEADER_TEXT = None       # "#ffffff"    "#ffffff"    text in the top bar
BACKGROUND = None        # "#f4f6f9"    "#0f141b"    behind everything
CARD = None              # "#ffffff"    "#1a212b"    the boxes
TEXT = None              # "#1d2430"    "#e6ebf2"
MUTED = None             # "#666666"    "#a3afbf"    notes and captions
HEADING = None           # "#1d3b6e"    "#9cc3ff"    section titles
LINK = None              # browser      "#8ab8ff"
BORDER = None            # "#e3e7ee"    "#303a47"    table lines
FONT = ""                # a CSS font list, e.g. "Georgia, serif"
CORNERS = None           # roundness of the boxes in pixels; 0 = square (normal: 10)
EXTRA_CSS = ""           # any other CSS for the page

# ---- maps and loops -----------------------------------------------------------------------------
MAP_FRAME = None         # "#ffffff"    "#1a212b"    the border around a map
MAP_LINE = None          # none         none         a thin line around the outer edge of every map and loop, e.g. "#8a8f98"
MAP_FRAME_TEXT = None    # "#000000"    "#e6ebf2"    titles and scale labels, on the border
MAP_AREA = None          # "#ffffff"    "#eef2f6"    the map itself where nothing is drawn; keep it light
MAP_COUNTIES = None      # "#9aa3ad"    "#9aa3ad"    county lines
MAP_STATES = None        # "#30343a"    "#30343a"    state lines
MAP_FONT = ""            # a font installed on this computer, e.g. "Arial"

# Color scales, from low to high. Any number of colors: they are spread over the scale.
# The preview shows every scale's name and colors. Example:
# SCALES = {
#     "gust": ["#e0f2f1", "#26a69a", "#fdd835", "#e53935", "#8e24aa"],
#     "radar_snow": ["#cfe8ff", "#0b3d91"],
# }
SCALES = {}
