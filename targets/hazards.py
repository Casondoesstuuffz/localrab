"""Hazards (added 2026-12-22): wind gusts, sustained wind and strong-storm reflectivity from every member,
for the gust, wind-chill and power-outage-risk loops (loops.py).

No model is trained: like instab, the product is the ensemble of the models' own fields.
  gust    surface wind gust (HRRR, RAP and RRFS all write GUST:surface; m/s). The only new GRIB record:
          ~20 kB per HRRR/RAP hour through the filter CGI, one ~1-2 MB CONUS record per RRFS hour.
  wind    10 m sustained wind from the U/V the run already fetches (m/s)
  refc    composite reflectivity (already fetched): the share of members with >= 40 and >= 50 dBZ, and each
          member's >= 40 dBZ area (paintball loop)
  vis     surface visibility (added 2026-12-22 for the fog loop; HRRR/RAP/RRFS VIS:surface, m), ~20 kB a filter hour
Members whose cache files predate this target have no gust; their hours still count for wind and refc.
Added 2026-12-22 (severe / fire / flood / flight / smoke loops). Members without a record just don't count for it:
  hail    HRRR HAIL:surface (hourly max hail size, m; RRFS HAIL:surface too; RAP has none), HRRR-only in the
          filter URL because the RAP filter CGI rejects a request that names HAIL or MXUPHL (sources.add_fields)
  uh      2-5 km updraft helicity, hourly max (HRRR/RRFS MXUPHL:5000-2000 m above ground, m²/s²)
  ltng    lightning threat (HRRR LTNG:entire atmosphere, RAP LTNG:surface, RRFS LTNG; flashes/km²/5 min)
  ceil    cloud ceiling (HRRR/RAP HGT:cloud ceiling, height above sea level, minus HGT:surface = above ground)
  skin    skin (ground/road) temperature, TMP:surface (already in the base set)
  smoke   near-surface smoke, MASSDEN at 8 m (HRRR/RAP, kg/m³; RRFS splits it by aerosol and is left out)
  pr      each member's hourly precipitation (already fetched), for the 1 in/hr chance

report() writes hazards.npz (hourly grids) in the run folder:
  gust_mean, gust_p90 (90th percentile of members), wind_mean (all mph), p_refc40, p_refc50 (% of members),
  vis_med (median member visibility, miles), p_vis1, p_vis025 (% of members under 1 and 1/4 mile),
  paint (hour x member x grid, member's composite reflectivity >= 40 dBZ) with paint_members (member names).
  New (2026-12-22): p_hail1, p_hail2 (% of members with hail >= 1 / 2 in), hail_max (largest member hail, in),
  p_uh75 (% of members with 2-5 km UH >= 75 m²/s² within ~25 km), uh_max (m²/s²), ltng_mean (flashes/km²/5 min),
  p_ltng (% of members with any lightning), ceil_med (median ceiling, ft above ground; inf = none below 12 000 ft),
  skin_mean (°F), smoke_mean (µg/m³), p_qpf1 (% of members with >= 1 in in the hour), qpf1h_max (in), and
  per-member masks hail_paint (hail >= 1 in) and uh_paint (UH >= 75), with members_hail/uh/ltng/ceil/skin/smoke.
Products (2-D, into summary points): gust_max (highest hourly ensemble-mean gust, mph).
"""
import os

import numpy as np

from .base import Target

MPH = 2.23694


class Hazards(Target):
    name = "hazards"
    kind = "quantile"
    fields = (("GUST", "surface"), ("VIS", "surface"), ("HAIL", "surface", "hrrr"),
              ("MXUPHL", "5000-2000_m_above_ground", "hrrr"), ("LTNG", "entire_atmosphere"), ("HGT", "cloud_ceiling"),
              ("MASSDEN", "8_m_above_ground"))
    rrfs = {"2dfld": [r"^GUST:surface:{fh} hour fcst$", r"^VIS:surface:{fh} hour fcst$",
                      r"^HAIL:surface:\d+-{fh} hour max fcst$", r"^MXUPHL:5000-2000 m above ground:\d+-{fh} hour max fcst$",
                      r"^LTNG:entire atmosphere:"]}      # ~0.1 MB more an RRFS hour; its ceiling/skin T (~2.5 MB) are skipped

    def __init__(self):
        self.lat = self.lon = None

    def features(self, cols):
        return {k: cols[k] for k in ("gust", "wind")}

    def label(self, obs):
        return None                      # not trained

    @staticmethod
    def grib(d, pick):
        g = pick(d, "gust", "surface")
        if g is None:
            g = pick(d, "i10fg")
        vis = pick(d, "vis", "surface")
        hail = pick(d, "hail", "surface")
        if hail is None:
            hail = pick(d, "hail", "atmosphere")
        uh = pick(d, "unknown", "heightAboveGroundLayer", 5000)
        if uh is None:
            uh = pick(d, "mxuphl", "heightAboveGroundLayer", 5000)
        ltng = pick(d, "ltng")
        ceil, orog = pick(d, "gh", "cloudCeiling"), pick(d, "orog", "surface")
        if ceil is not None and orog is not None:
            ceil = np.clip(ceil - orog, 0, None)
        else:
            ceil = None
        smoke = pick(d, "unknown", "heightAboveGround", 8)
        skin = pick(d, "t", "surface")
        c = lambda x, k=1.0: None if x is None else np.clip(np.nan_to_num(x) * k, 0, None).astype(np.float32)
        return dict(gust=None if g is None else np.clip(g, 0, None), vis=None if vis is None else np.clip(vis, 0, None),
                    hail=c(hail, 39.3701), uh=c(uh), ltng=c(ltng), ceil=ceil, smoke=c(smoke, 1e9),
                    skin=None if skin is None else skin.astype(np.float32))

    def new_acc(self, shp):
        return dict(hours={})

    def step(self, A, F, vt):
        wind = None if F.get("u") is None else np.hypot(F["u"], F["v"]).astype(np.float32)
        refc = None if F.get("refc") is None else np.nan_to_num(F["refc"], nan=-30).astype(np.float32)
        gust = None if F.get("gust") is None else F["gust"].astype(np.float32)
        vis = None if F.get("vis") is None else F["vis"].astype(np.float32)
        if wind is None and refc is None and gust is None and vis is None:
            return {}
        x = {k: (None if F.get(k) is None else np.asarray(F[k], np.float32)) for k in ("hail", "uh", "ltng", "ceil", "smoke", "skin", "pr")}
        A["hours"][vt] = dict(gust=gust, wind=wind, refc=refc, vis=vis, **x)
        return {}

    def hourly(self, acc, names):
        vts = sorted({v for n in names for v in acc[n]["hours"]})
        out = {}
        for v in vts:
            h = [acc[n]["hours"][v] for n in names if v in acc[n]["hours"]]
            G = [x["gust"] for x in h if x["gust"] is not None]
            W = [x["wind"] for x in h if x["wind"] is not None]
            R = [x["refc"] for x in h if x["refc"] is not None]
            Vs = [x["vis"] for x in h if x.get("vis") is not None]
            MI = 1609.34
            out[v] = dict(gust_mean=np.mean(G, axis=0) * MPH if G else None,
                          gust_p90=np.percentile(G, 90, axis=0) * MPH if G else None,
                          wind_mean=np.mean(W, axis=0) * MPH if W else None,
                          p_refc40=100 * np.mean([r >= 40 for r in R], axis=0) if R else None,
                          p_refc50=100 * np.mean([r >= 50 for r in R], axis=0) if R else None,
                          vis_med=np.median(Vs, axis=0) / MI if Vs else None,
                          p_vis1=100 * np.mean([x < MI for x in Vs], axis=0) if Vs else None,
                          p_vis025=100 * np.mean([x < MI / 4 for x in Vs], axis=0) if Vs else None,
                          n=len(h), n_gust=len(G), n_vis=len(Vs))
            out[v].update(self.severe(h))
        return out

    @staticmethod
    def severe(h):
        """Hail / UH / lightning / ceiling / skin T / smoke / heavy-rain summaries for one hour (2026-12-22)."""
        from scipy.ndimage import maximum_filter
        g = lambda k: [x[k] for x in h if x.get(k) is not None]
        H, U, L, C, K, S, P = (g(k) for k in ("hail", "uh", "ltng", "ceil", "skin", "smoke", "pr"))
        pct = lambda arr, f: 100 * np.mean([f(a) for a in arr], axis=0) if arr else None
        yy, xx = np.mgrid[-4:5, -4:5]
        disk = xx ** 2 + yy ** 2 <= 16.5                   # round ~25 km-wide neighborhood (3 km cells): UH swaths are narrow
        nb = lambda a: maximum_filter(a, footprint=disk)
        F = lambda t: (t - 273.15) * 9 / 5 + 32
        return dict(p_hail1=pct(H, lambda a: a >= 1), p_hail2=pct(H, lambda a: a >= 2),
                    hail_max=np.max(H, axis=0) if H else None,
                    p_uh75=pct(U, lambda a: nb(a) >= 75), uh_max=np.max(U, axis=0) if U else None,
                    ltng_mean=np.mean(L, axis=0) if L else None, p_ltng=pct(L, lambda a: a >= 0.01),
                    ceil_med=np.median([np.where(c < 3658, c, np.inf) for c in C], axis=0) * 3.28084 if C else None,
                    skin_mean=F(np.mean(K, axis=0)) if K else None, smoke_mean=np.mean(S, axis=0) if S else None,
                    p_qpf1=pct(P, lambda a: a >= 25.4), qpf1h_max=np.max(P, axis=0) / 25.4 if P else None,
                    n_hail=len(H), n_uh=len(U), n_ltng=len(L), n_ceil=len(C), n_skin=len(K), n_smoke=len(S))

    def product(self, acc, names):
        h = self.hourly(acc, names)
        g = [x["gust_mean"] for x in h.values() if x["gust_mean"] is not None]
        return dict(gust_max=np.max(g, axis=0)) if g else {}

    def report(self, odir, lat, lon, acc, names, valid, points, home, towns, info):
        h = self.hourly(acc, names)
        if not h:
            return dict(members=0)
        vts = sorted(h)
        keys = ("gust_mean", "gust_p90", "wind_mean", "p_refc40", "p_refc50", "vis_med", "p_vis1", "p_vis025",
                "p_hail1", "p_hail2", "hail_max", "p_uh75", "uh_max", "ltng_mean", "p_ltng", "ceil_med", "skin_mean",
                "smoke_mean", "p_qpf1", "qpf1h_max")
        z = lambda k: np.array([h[v][k] if h[v][k] is not None else np.full(lat.shape, np.nan) for v in vts], np.float32)
        Z = {k: z(k) for k in keys}
        np.savez_compressed(os.path.join(odir, "hazards.npz"), valid=np.array([v.strftime("%Y-%m-%dT%H:00") for v in vts]),
                            lat=lat.astype(np.float32), lon=lon.astype(np.float32),
                            members=np.array([h[v]["n"] for v in vts]), members_gust=np.array([h[v]["n_gust"] for v in vts]),
                            members_vis=np.array([h[v]["n_vis"] for v in vts]),
                            **{f"members_{k}": np.array([h[v][f"n_{k}"] for v in vts]) for k in ("hail", "uh", "ltng", "ceil", "skin", "smoke")},
                            hail_paint=self.paint(acc, names, vts, lat.shape, "hail", 1.0),
                            uh_paint=self.paint(acc, names, vts, lat.shape, "uh", 75.0),
                            paint=self.paint(acc, names, vts, lat.shape), paint_members=np.array(list(names)), **Z)
        gm = Z["gust_mean"]
        return dict(members=sum(1 for n in names if acc[n]["hours"]),
                    gust_max=None if np.all(np.isnan(gm)) else round(float(np.nanmax(gm))), files=["hazards.npz"])

    @staticmethod
    def paint(acc, names, vts, shp, key="refc", thr=40.0):
        """Each member's key >= thr area per hour (bool; False where the member has no such hour or field).
        Default: >= 40 dBZ composite reflectivity; also hail >= 1 in and 2-5 km UH >= 75 (2026-12-22)."""
        P = np.zeros((len(vts), len(names)) + shp, bool)
        for j, n in enumerate(names):
            for i, v in enumerate(vts):
                x = acc[n]["hours"].get(v)
                if x is not None and x.get(key) is not None:
                    P[i, j] = x[key] >= thr
        return P

    def site_log(self, F, sites):
        S = len(sites)
        g = F.get("gust")
        return dict(gust=np.full(S, np.nan) if g is None else np.asarray(g, float).ravel()[sites])
