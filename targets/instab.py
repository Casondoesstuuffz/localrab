"""Instability (added 2026-12-17): surface-based CAPE / CIN and most-unstable CAPE from every member.

No model is trained: the product is the ensemble mean of the models' own fields (HRRR, RAP and RRFS
all carry CAPE/CIN "surface" and CAPE "255-0 mb above ground" = most-unstable parcel, J/kg).
  sbcape  surface-based CAPE        sbcin  surface-based CIN (negative; more negative = stronger cap)
  mucape  most-unstable CAPE (lifts the most unstable parcel in the lowest 255 mb: catches elevated
          instability above a cold surface layer, e.g. thundersnow / thundersleet)

Products (2-D, into summary points and the forecast log): sbcape_max, mucape_max (highest hourly
ensemble mean), sbcin_at_max (ensemble-mean CIN at the hour of sbcape_max).
report() writes instab.npz (hourly ensemble-mean grids) in the run folder for loops.py (instab.gif).
Members whose cache files predate this target have no CAPE records and are left out.
"""
import os

import numpy as np

from .base import Target

KEYS = ("sbcape", "sbcin", "mucape")


class Instab(Target):
    name = "instab"
    kind = "quantile"
    fields = (("CAPE", "surface"), ("CIN", "surface"), ("CAPE", "255-0_mb_above_ground"))
    rrfs = {"2dfld": [r"^(CAPE|CIN):surface:{fh} hour fcst$", r"^CAPE:255-0 mb above ground:{fh} hour fcst$"]}

    def __init__(self):
        self.lat = self.lon = None

    def features(self, cols):
        return {k: cols[k] for k in KEYS}

    def label(self, obs):
        return None                      # not trained (no observed CAPE)

    @staticmethod
    def grib(d, pick):
        cape, cin = pick(d, "cape", "surface"), pick(d, "cin", "surface")
        mu = pick(d, "cape", "pressureFromGroundLayer", 25500)
        return dict(sbcape=None if cape is None else np.clip(cape, 0, None),
                    sbcin=None if cin is None else np.clip(cin, None, 0),
                    mucape=None if mu is None else np.clip(mu, 0, None))

    def new_acc(self, shp):
        return dict(hours={})

    def step(self, A, F, vt):
        if F.get("sbcape") is None:
            return {}
        A["hours"][vt] = {k: (None if F.get(k) is None else F[k].astype(np.float32)) for k in KEYS}
        return {}

    def hourly(self, acc, names):
        """{vt: {key: ensemble-mean grid}, 'n': members} for hours any member has."""
        vts = sorted({v for n in names for v in acc[n]["hours"]})
        out = {}
        for v in vts:
            h = [acc[n]["hours"][v] for n in names if v in acc[n]["hours"]]
            g = {k: np.mean([x[k] for x in h if x[k] is not None], axis=0) if any(x[k] is not None for x in h) else None
                 for k in KEYS}
            g["n"] = len(h)
            out[v] = g
        return out

    def product(self, acc, names):
        h = self.hourly(acc, names)
        if not h:
            return {}
        sb = np.array([g["sbcape"] for g in h.values()])
        mu = np.array([g["mucape"] if g["mucape"] is not None else g["sbcape"] for g in h.values()])
        cin = np.array([g["sbcin"] if g["sbcin"] is not None else np.zeros_like(g["sbcape"]) for g in h.values()])
        i = np.argmax(sb, axis=0)
        return dict(sbcape_max=sb.max(axis=0), mucape_max=mu.max(axis=0),
                    sbcin_at_max=np.take_along_axis(cin, i[None], axis=0)[0])

    def report(self, odir, lat, lon, acc, names, valid, points, home, towns, info):
        h = self.hourly(acc, names)
        if not h:
            return dict(members=0)
        vts = sorted(h)
        z = lambda k: np.array([h[v][k] if h[v][k] is not None else np.full(lat.shape, np.nan) for v in vts], np.float32)
        np.savez_compressed(os.path.join(odir, "instab.npz"), valid=np.array([v.strftime("%Y-%m-%dT%H:00") for v in vts]),
                            lat=lat.astype(np.float32), lon=lon.astype(np.float32),
                            sbcape=z("sbcape"), sbcin=z("sbcin"), mucape=z("mucape"),
                            members=np.array([h[v]["n"] for v in vts]))
        sb = np.nanmax(z("sbcape")); mu = np.nanmax(z("mucape"))
        return dict(members=sum(1 for n in names if acc[n]["hours"]), sbcape_max=round(float(sb)),
                    mucape_max=round(float(mu)), files=["instab.npz"])

    def site_log(self, F, sites):
        S = len(sites)
        return {k: (np.full(S, np.nan) if F.get(k) is None else np.asarray(F[k], float).ravel()[sites]) for k in KEYS}
