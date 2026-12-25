"""Cloud cover (added 2026-12-14): total, low, middle and high cloud from every member.

No model is trained: the product is the ensemble mean of the models' own cloud fields
(HRRR/RAP TCDC "entire atmosphere", RRFS TCDC "entire atmosphere (considered as a single layer)"
instantaneous, LCDC/MCDC/HCDC low/middle/high cloud layer; all in %).

Products (2-D grids, so they land in summary.json points and the forecast log like ptype's):
  cloud_mean    mean total cloud over the forecast hours (ensemble mean, %)
  cloud_max     highest hourly ensemble-mean total cloud (%)
  sunny_hours   daylight hours (sun above the horizon) with ensemble-mean cloud <= SUNNY (%)
  cloudy_hours  daylight hours with ensemble-mean cloud >= CLOUDY (%)
SUNNY/CLOUDY follow the NWS sky words: sunny + mostly sunny <= 2/8 (~30 %), mostly cloudy +
cloudy >= 6/8 (~70 %).
Members without cloud records (cache files fetched before this target existed, or a model
that lacks the field) are left out of the cloud products; precip type is unaffected.
"""
import datetime as dt

import numpy as np

from .base import Target

SUNNY, CLOUDY = 30.0, 70.0
LAYERS = ("tcc", "lcc", "mcc", "hcc")


def sun_elevation(lat, lon, t):
    """Solar elevation (degrees) at lat/lon arrays for a UTC datetime (NOAA low-precision formulas)."""
    doy = t.timetuple().tm_yday
    hr = t.hour + t.minute / 60
    g = 2 * np.pi / 365 * (doy - 1 + (hr - 12) / 24)
    decl = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g)
            + 0.000907 * np.sin(2 * g) - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    eot = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g)
                    - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))
    ha = np.radians((hr * 60 + eot + 4 * lon) / 4 - 180)
    la = np.radians(lat)
    return np.degrees(np.arcsin(np.sin(la) * np.sin(decl) + np.cos(la) * np.cos(decl) * np.cos(ha)))


class Cloud(Target):
    name = "cloud"
    kind = "quantile"        # no trained model yet; the models' own cloud fields are used directly
    fields = (("TCDC", "entire_atmosphere"), ("LCDC", "low_cloud_layer"),
              ("MCDC", "middle_cloud_layer"), ("HCDC", "high_cloud_layer"))
    rrfs = {"2dfld": [r"^TCDC:entire atmosphere[^:]*:{fh} hour fcst$",
                      r"^(LCDC|MCDC|HCDC):(low|middle|high) cloud layer:{fh} hour fcst$"]}

    def __init__(self):
        self.lat = self.lon = None

    def features(self, cols):
        return {k: cols[k] for k in LAYERS}

    def label(self, obs):
        """obs: METAR sky cover codes (skyc1-4) -> cloud fraction % from the highest cover (training only)."""
        okta = {"CLR": 0, "SKC": 0, "NSC": 0, "FEW": 25, "SCT": 50, "BKN": 75, "OVC": 100, "VV": 100}
        v = [okta[c] for c in obs if c in okta]
        return max(v) if v else None

    # ---- runtime side
    @staticmethod
    def grib(d, pick):
        """Cloud records from a decoded file (run.decode) -> fields for F (None when absent)."""
        out = {}
        for k in LAYERS:
            v = pick(d, k)
            out[k] = None if v is None else np.clip(v, 0, 100)
        return out

    def new_acc(self, shp):
        return dict(hours={})

    def step(self, A, F, vt):
        if F.get("tcc") is None:
            return {}
        A["hours"][vt] = {k: (None if F.get(k) is None else F[k].astype(np.float32)) for k in LAYERS}
        return {}

    def hourly(self, acc, names, layer="tcc"):
        """{vt: (ensemble-mean grid, members)} for the hours any member has."""
        vts = sorted({v for n in names for v in acc[n]["hours"]})
        out = {}
        for v in vts:
            g = [acc[n]["hours"][v][layer] for n in names if v in acc[n]["hours"] and acc[n]["hours"][v][layer] is not None]
            if g:
                out[v] = (np.mean(g, axis=0), len(g))
        return out

    def product(self, acc, names):
        h = self.hourly(acc, names)
        if not h or self.lat is None:
            return {}
        G = np.array([g for g, _ in h.values()])
        day = np.array([sun_elevation(self.lat, self.lon, v) > 0 for v in h])
        return dict(cloud_mean=G.mean(axis=0), cloud_max=G.max(axis=0),
                    sunny_hours=np.sum(day & (G <= SUNNY), axis=0).astype(float),
                    cloudy_hours=np.sum(day & (G >= CLOUDY), axis=0).astype(float))

    def timeline(self, acc, names, valid, towns):
        """Per town and hour: ensemble-mean total/low/mid/high cloud and the member range (ints, %)."""
        tl = dict(t=[v.strftime("%Y-%m-%dT%H:00Z") for v in valid], towns={})
        hrs = [[acc[n]["hours"].get(v) for n in names] for v in valid]
        for pn, ij in towns.items():
            row = {k: [] for k in ("tcc", "tcc_lo", "tcc_hi", "low", "mid", "high", "day")}
            for v, hs in zip(valid, hrs):
                vals = {k: [h[k][ij] for h in hs if h is not None and h[k] is not None] for k in LAYERS}
                m = lambda x: None if not x else int(round(float(np.mean(x))))
                row["tcc"].append(m(vals["tcc"]))
                row["tcc_lo"].append(int(round(float(min(vals["tcc"])))) if vals["tcc"] else None)
                row["tcc_hi"].append(int(round(float(max(vals["tcc"])))) if vals["tcc"] else None)
                row["low"].append(m(vals["lcc"])); row["mid"].append(m(vals["mcc"])); row["high"].append(m(vals["hcc"]))
                row["day"].append(int(sun_elevation(self.lat[ij], self.lon[ij], v) > 0))
            tl["towns"][pn] = row
        return tl

    def report(self, odir, lat, lon, acc, names, valid, points, home, towns, info):
        """Maps + summary.json block (summary['cloud'])."""
        import maps
        n_mem = sum(1 for n in names if acc[n]["hours"])
        tl = self.timeline(acc, names, valid, towns)
        prod = self.product(acc, names)
        files = maps.draw_cloud(odir, lat, lon, self.hourly(acc, names), prod, tl, points, home, info, self.lat_lon_sun())
        return dict(members=n_mem, sunny_max=SUNNY, cloudy_min=CLOUDY, timeline=tl, files=files)

    def lat_lon_sun(self):
        return lambda v: sun_elevation(self.lat, self.lon, v)

    def site_log(self, F, sites):
        S = len(sites)
        return {k: (np.full(S, np.nan) if F.get(k) is None else np.asarray(F[k], float).ravel()[sites]) for k in LAYERS}
