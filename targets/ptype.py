"""Precipitation type (rain / snow / sleet / freezing rain): LocalRAB-PT.

The code here was moved out of run.py unchanged (2026-12-14, EXPANSION.md 0.2); output is
byte-for-byte the same as before the move. The 12 features are localrab_core.features_vec and the
model is model/localrab_ptype.pkl (v2); neither changed.
"""
import numpy as np

from localrab_core import PtypeModel, features_vec, CLASSES, LEVS
from .base import Target


def kuchera_ratio(tmax_c):
    tk = tmax_c + 273.15
    r = np.where(tk > 271.16, 12 + 2 * (271.16 - tk), 12 + (271.16 - tk))
    return np.clip(r, 0, 25)


def wind_chill_f(t_c, u, v):
    tf = t_c * 9 / 5 + 32
    mph = np.hypot(u, v) * 2.23694
    wc = 35.74 + 0.6215 * tf - 35.75 * mph ** 0.16 + 0.4275 * tf * mph ** 0.16
    return np.where((tf <= 50) & (mph >= 3), wc, tf)


class PType(Target):
    name = "ptype"
    kind = "classifier"
    classes = CLASSES
    fields = ()          # everything it needs is in the base set (sources.VARS x LEVELS)
    cols = ("ps", "t2", "td2") + tuple(f"{v}{L}" for L in LEVS for v in ("t", "rh"))

    def __init__(self, model_path=None):
        self.model = PtypeModel() if model_path is None else PtypeModel(model_path)
        self.model_path = model_path          # None = the live model/localrab_ptype.pkl
        self.feats = self.model.feats

    # ---- training side
    def features(self, cols):
        """cols: ps (hPa), t2, td2 (C), t925/rh925, t850/rh850, t700/rh700 (C, %) arrays."""
        return features_vec(cols["ps"], cols["t2"], cols["td2"], {L: (cols[f"t{L}"], cols[f"rh{L}"]) for L in LEVS})

    def label(self, obs):
        """obs: METAR weather-code string -> 'rain'/'snow'/'sleet'/'fzra' or None (training only)."""
        import os, sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "training"))
        from ptype_train import classify
        return classify(obs)

    # ---- runtime side
    def new_acc(self, shp):
        return dict(n=0, pr=np.zeros(shp), snow_any=np.zeros(shp), fzra_any=np.zeros(shp), sleet_any=np.zeros(shp),
                    snow_acc=np.zeros(shp), snow_kuch=np.zeros(shp), ice=np.zeros(shp),
                    tmin=np.full(shp, 99.0), wcmin=np.full(shp, 199.0), hours={})

    def step(self, A, F, vt):
        shp = F["t2"].shape
        pr = np.nan_to_num(F["pr"])
        refc = np.nan_to_num(F["refc"], nan=-30) if F["refc"] is not None else np.where(pr > 0.1, 25, -30)
        wet = (pr >= 0.1) | (refc >= 15)
        idx = np.where(wet.ravel())[0]
        P = np.zeros(shp + (4,))
        if len(idx):
            Fv = self.features({k: F[k].ravel()[idx] for k in self.cols})
            p = self.model.predict(Fv)
            P.reshape(-1, 4)[idx] = p
        ps_, pf_, pl_ = P[..., 1], P[..., 3], P[..., 2]
        wetpr = pr >= 0.1
        A["pr"] += pr
        A["snow_any"] = np.maximum(A["snow_any"], np.where(wetpr, ps_, 0))
        A["fzra_any"] = np.maximum(A["fzra_any"], np.where(wetpr, pf_, 0))
        A["sleet_any"] = np.maximum(A["sleet_any"], np.where(wetpr, pl_, 0))
        tmax = np.maximum.reduce([F["t2"], F["t925"], F["t850"], F["t700"]])
        ratio = kuchera_ratio(tmax)
        sk = pr * ps_ * ratio / 25.4
        A["snow_kuch"] += sk
        # accumulating snow: falling snow reduced by surface warmth (melting on contact)
        stick = np.clip((1.5 - F["t2"]) / 2.5, 0, 1)
        sn = pr * ps_ * ratio * stick / 25.4
        A["snow_acc"] += sn
        # ice accretion, simplified FRAM: radial ice ~ 0.6 x freezing-rain liquid when T <= 0 C
        ice = pr * pf_ * np.where(F["t2"] <= 0, 0.6, 0.0) / 25.4
        A["ice"] += ice
        A["tmin"] = np.minimum(A["tmin"], F["t2"])
        if F["u"] is not None:
            A["wcmin"] = np.minimum(A["wcmin"], wind_chill_f(F["t2"], F["u"], F["v"]))
        A["n"] += 1
        A["hours"][vt] = dict(P=P, pr=pr, sn=sn.astype(np.float32),     # sn: this hour's snow_acc (in), for snow1h
                              sk=sk.astype(np.float32), ice=ice.astype(np.float32))
        return dict(P=P, refc=refc)

    @staticmethod
    def filled(acc, names):
        """Per-member totals (pr, snow_acc, snow_kuch, ice) with the hours a member does not cover (the 18-h HRRR
        runs end before the 48-h ones) filled with the mean of the members that do (fixed 2026-12-18). Before, those
        hours counted as zero, so totals after f18 read low. The ensemble mean of these equals the sum of hourly means."""
        keys = dict(pr="pr", snow_acc="sn", snow_kuch="sk", ice="ice")
        vts = sorted({v for n in names for v in acc[n]["hours"]})
        out = {n: {k: np.array(acc[n][k], float) for k in keys} for n in names}
        for v in vts:
            have = [n for n in names if v in acc[n]["hours"]]
            miss = [n for n in names if v not in acc[n]["hours"]]
            if not miss:
                continue
            for k, h in keys.items():
                if not all(h in acc[n]["hours"][v] for n in have):
                    continue                 # (an accumulator from before 2026-12-18: leave as it was)
                m = np.mean([acc[n]["hours"][v][h] for n in have], axis=0)
                for n in miss:
                    out[n][k] = out[n][k] + m
        return out

    def product(self, acc, names):
        tot = self.filled(acc, names)
        get = lambda n, k: tot[n][k] if k in tot[n] else acc[n][k]
        ens = lambda k: np.mean([get(n, k) for n in names], axis=0)
        prob = lambda k, thr: 100 * np.mean([get(n, k) >= thr for n in names], axis=0)
        return dict(
            qpf=ens("pr") / 25.4,
            p_snow=100 * ens("snow_any"), p_fzra=100 * ens("fzra_any"), p_sleet=100 * ens("sleet_any"),
            snow_acc=ens("snow_acc"), snow_kuch=ens("snow_kuch"), p_snow01=prob("snow_acc", 0.1),
            ice=ens("ice"), tmin=ens("tmin") * 9 / 5 + 32, wcmin=np.min([acc[n]["wcmin"] for n in names], axis=0))

    def timeline(self, acc, names, valid, hj):
        """Hourly type probabilities at one grid point (the home town)."""
        timeline = []
        for v in valid:
            ps = [acc[n]["hours"][v] for n in names if v in acc[n]["hours"]]
            if not ps:
                continue
            wetm = [p for p in ps if p["pr"][hj] >= 0.1]
            row = dict(t=v.strftime("%Y-%m-%dT%H:00Z"), members=len(ps), p_precip=round(100 * len(wetm) / len(ps)),
                       qpf_in=round(float(np.mean([p["pr"][hj] for p in ps])) / 25.4, 3))
            for c_i, c in enumerate(CLASSES):
                row[c] = round(100 * float(np.mean([p["P"][hj][c_i] for p in wetm])), 1) if wetm else None
            timeline.append(row)
        return timeline

    def site_log(self, F, sites):
        """The 12 raw features and the unconditional class probabilities at the log sites
        (every site, wet or not; the maps use them only where it is wet)."""
        cols = {k: F[k].ravel()[sites].astype(float) for k in self.cols}
        Fv = self.features(cols)
        P = self.model.predict(Fv)
        out = {f"f_{k}": Fv[k] for k in self.feats}
        out.update({f"p_{c}": P[:, i] for i, c in enumerate(CLASSES)})
        return out
