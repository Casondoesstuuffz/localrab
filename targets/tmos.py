"""LocalRAB-T (added 2026-12-14): MOS-corrected 2 m temperature, dewpoint and wet-bulb.

Model: model/localrab_tmos_v1.pkl = "M1 portable" of training/data/localrab_tmos_v4.pkl (v4_tmos.py), extracted
without pandas so the numpy-only runtime can load it. Two HistGradientBoostingRegressors predict the
correction (obs - model) in deg C for 2 m T and Td from the member's own column:
  t2, td2, dep2, ps, t925, td925, t850, td850, t700, td700, lapse (t925 - t2), prate (mm/h), refc (dBZ),
  csnow/cicep/cfrzr/crain, lat, lon, lhour (CST hour), doy_s/doy_c   (units as v4_tmos.hrrr_table)
Td at the levels comes from the member's T and RH (Magnus); training used HRRR's own DPT, so expect a small
difference below freezing. prate is the member's 1-h precipitation (mm), used for PRATE (mm/h).
Tw = localrab_core.wetbulb of the corrected T/Td.

Caveat (training/RESULTS.md, stage 1): trained on HRRR f01 only; applied here to every lead time and to
RAP/RRFS members, which is assumed, not tested. Verification (verify.py) scores it against METARs.

Products (2-D, deg F): tmax_mos / tmin_mos (ensemble mean of each member's highest / lowest corrected T).
Hourly per-member grids stay in the accumulator for the bulletins, NetCDF and percentiles (guidance.py).
"""
import os
import pickle

import numpy as np

from localrab_core import wetbulb, rh_from_td, LEVS
from .base import Target

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = os.path.join(HERE, "model", "localrab_tmos_v1.pkl")
FLAGS = ("csnow", "cicep", "cfrzr", "crain")


def td_from_rh(t, rh):
    rh = np.clip(np.asarray(rh, float), 1.0, 100.0)
    g = np.log(rh / 100.0) + 17.67 * t / (t + 243.5)
    return 243.5 * g / (17.67 - g)


class TMos(Target):
    name = "tmos"
    kind = "quantile"
    fields = ()               # everything is in the base set

    def __init__(self, model_path=MODEL):
        M = pickle.load(open(model_path, "rb"))
        self.mt, self.md, self.feats = M["t"], M["td"], M["feats"]
        self.lat = self.lon = None

    def set_grid(self, lat, lon):
        self.lat, self.lon = lat, lon

    # ---- shared feature builder (grid or sites)
    def columns(self, F, vt, idx=None, lat=None, lon=None):
        sel = (lambda a: np.asarray(a, float).ravel()) if idx is None else (lambda a: np.asarray(a, float).ravel()[idx])
        t2, td2 = sel(F["t2"]), sel(F["td2"])
        td2 = np.minimum(td2, t2)
        n = t2.size
        nan = np.full(n, np.nan)
        c = dict(t2=t2, td2=td2, dep2=t2 - td2, ps=sel(F["ps"]))
        for L in LEVS:
            T = sel(F[f"t{L}"])
            c[f"t{L}"] = T
            c[f"td{L}"] = np.minimum(td_from_rh(T, sel(F[f"rh{L}"])), T)
        c["lapse"] = c["t925"] - t2
        c["prate"] = sel(np.nan_to_num(F["pr"])) if F.get("pr") is not None else nan
        c["refc"] = sel(F["refc"]) if F.get("refc") is not None else nan
        for k in FLAGS:
            c[k] = sel(F[k]) if F.get(k) is not None else nan
        c["lat"] = sel(self.lat) if lat is None else lat
        c["lon"] = sel(self.lon) if lon is None else lon
        lt = vt.hour - 6
        c["lhour"] = np.full(n, float(lt % 24))
        d = vt.timetuple().tm_yday
        c["doy_s"] = np.full(n, np.sin(2 * np.pi * d / 365.25))
        c["doy_c"] = np.full(n, np.cos(2 * np.pi * d / 365.25))
        return c

    def correct(self, c):
        X = np.column_stack([c[k] for k in self.feats])
        t = c["t2"] + self.mt.predict(X)
        td = np.minimum(c["td2"] + self.md.predict(X), t)
        return t, td

    # ---- runtime side
    def new_acc(self, shp):
        return dict(hours={}, shp=shp)

    def step(self, A, F, vt):
        if self.lat is None:
            return {}
        t, td = self.correct(self.columns(F, vt))
        self._last = (t, td)          # reused by site_log() for this member-hour (run.py calls it right after)
        shp = F["t2"].shape
        A["hours"][vt] = dict(t=t.reshape(shp).astype(np.float32), td=td.reshape(shp).astype(np.float32),
                              raw=np.asarray(F["t2"], np.float32))
        return {}

    def product(self, acc, names):
        mx, mn = [], []
        for n in names:
            h = acc[n]["hours"]
            if h:
                T = np.array([v["t"] for v in h.values()])
                mx.append(T.max(axis=0)); mn.append(T.min(axis=0))
        if not mx:
            return {}
        f = lambda c: c * 9 / 5 + 32
        return dict(tmax_mos=f(np.mean(mx, axis=0)), tmin_mos=f(np.mean(mn, axis=0)))

    def site_log(self, F, sites):
        """Corrected T/Td (deg C) at the forecast-log sites, for verification."""
        last = getattr(self, "_last", None)
        if last is None or last[0].size != np.asarray(F["t2"]).size:
            return {}
        t, td = last
        self._last = None
        return dict(t2_mos=t[sites], td2_mos=td[sites])

    @staticmethod
    def tw(t, td):
        return wetbulb(t, rh_from_td(t, np.minimum(td, t)))
