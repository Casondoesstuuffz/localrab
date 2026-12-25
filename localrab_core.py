"""LocalRAB core: vectorized features and the trained classifier.

The features match ptype_train.features() exactly (checked in selftest()):
surface T/Td/Tw, T and Tw at 925/850/700 mb, the warmest of those, and the
Bourgouin melting (PA) / refreezing (NA) energies of the 4-point wet-bulb column.
"""
import math
import os
import pickle

import numpy as np

CP = 1004.0
HERE = os.path.dirname(os.path.abspath(__file__))
CLASSES = ["rain", "snow", "sleet", "fzra"]
LEVS = (925, 850, 700)


def rh_from_td(t, td):
    es = lambda x: 6.112 * np.exp(17.67 * x / (x + 243.5))
    return np.minimum(100.0, 100 * es(td) / es(t))


def wetbulb(t, rh):
    rh = np.clip(rh, 1.0, 100.0)
    return (t * np.arctan(0.151977 * (rh + 8.313659) ** 0.5) + np.arctan(t + rh)
            - np.arctan(rh - 1.676331) + 0.00391838 * rh ** 1.5 * np.arctan(0.023101 * rh) - 4.686035)


def bourgouin_vec(P, TW):
    """P, TW: (n, k) arrays, column 0 = surface, pressures decreasing. Returns pa, na
    with the same conventions as wxmodel.bourgouin()."""
    n, k = P.shape
    pieces_a, pieces_t = [], []
    for j in range(k - 1):
        p1, p2, t1, t2 = P[:, j], P[:, j + 1], TW[:, j], TW[:, j + 1]
        cross = t1 * t2 < 0
        f = np.where(cross, t1 / np.where(cross, t1 - t2, 1), 1.0)
        pm = np.exp(np.log(p1) + f * (np.log(p2) - np.log(p1)))
        tz = np.where(cross, 0.0, t2)
        # piece 1: p1 -> pm (pm == p2 when no crossing)
        tm1 = (t1 + tz) / 2
        pieces_a.append(CP * tm1 * np.log(p1 / pm)); pieces_t.append(tm1)
        # piece 2: pm -> p2 (zero length when no crossing)
        tm2 = np.where(cross, (0.0 + t2) / 2, t2)
        pieces_a.append(CP * tm2 * np.log(pm / p2)); pieces_t.append(tm2)
    A, T = np.array(pieces_a).T, np.array(pieces_t).T
    sfc = TW[:, 0]
    warm_sfc = sfc > 0
    first = np.zeros(n); second = np.zeros(n)
    state = np.zeros(n, int)          # 0 first run, 1 gap, 2 second run, 3 done
    for j in range(A.shape[1]):
        pos = T[:, j] > 0
        same_first = np.where(warm_sfc, pos, ~pos)
        s0 = state == 0
        first += np.where(s0 & same_first, A[:, j], 0.0)
        state = np.where(s0 & ~same_first, 1, state)
        s1 = state == 1
        # gap: warm-surface case skips non-positive pieces; cold case has no gap
        enter2 = s1 & pos
        state = np.where(enter2, 2, state)
        s2 = state == 2
        second += np.where(s2 & pos, A[:, j], 0.0)
        state = np.where(s2 & ~pos, 3, state)
    pa = np.where(warm_sfc, first + second, second)
    na = np.where(warm_sfc, 0.0, -first)
    return pa, na


def features_vec(ps, t2, td2, lev):
    """lev: {925: (T, RH), ...} arrays (deg C, %). All levels must be above ground
    (true in low terrain; high terrain is not supported, see README.md)."""
    td2 = np.minimum(td2, t2)
    tw = wetbulb(t2, rh_from_td(t2, td2))
    F = dict(t_sfc=t2, td_sfc=td2, tw_sfc=tw)
    P, TW = [ps], [tw]
    for L in LEVS:
        T, RH = lev[L]
        RH = np.where(np.isnan(RH), 90.0, RH)
        F[f"t{L}"] = T
        F[f"tw{L}"] = wetbulb(T, RH)
        P.append(np.full_like(T, float(L))); TW.append(F[f"tw{L}"])
    F["tmax_aloft"] = np.maximum(np.maximum(F["t925"], F["t850"]), F["t700"])
    F["pa"], F["na"] = bourgouin_vec(np.array(P).T, np.array(TW).T)
    return F


class PtypeModel:
    def __init__(self, path=os.path.join(HERE, "model", "localrab_ptype.pkl")):
        M = pickle.load(open(path, "rb"))
        self.clf, self.feats = M["model"], M["feats"]

    def predict(self, F):
        X = np.column_stack([F[k] for k in self.feats])
        out = np.zeros((len(X), 4))
        if len(X):
            out[:, self.clf.classes_] = self.clf.predict_proba(X)
        return out


def selftest():
    """Compare against the scalar training code in training/ptype_train.py.
    Run on the Mac with the training venv (it needs pandas and matplotlib):
    (needs the training data, which LocalRAB does not include)."""
    import sys
    sys.path.insert(0, os.path.join(HERE, "training"))
    from ptype_train import features
    rng = np.random.default_rng(0)
    n = 2000
    ps = rng.uniform(960, 1010, n); t2 = rng.uniform(-6, 8, n); td2 = t2 - rng.uniform(0, 6, n)
    lev = {L: (rng.uniform(-12, 10, n) - (0 if L == 925 else 3 if L == 850 else 8), rng.uniform(40, 100, n)) for L in LEVS}
    F = features_vec(ps, t2, td2, lev)
    worst = 0
    for i in range(n):
        f = features(ps[i], t2[i], td2[i], {L: (lev[L][0][i], lev[L][1][i]) for L in LEVS})
        for k in f:
            worst = max(worst, abs(f[k] - F[k][i]))
    print("max abs difference vs scalar:", worst)


if __name__ == "__main__":
    selftest()
