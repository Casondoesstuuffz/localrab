"""Per-run forecast log (EXPANSION.md step 0.1): <out>/fcstlog/<run>.npz, one small file per run.

Feeds verification, RRFS calibration and the learning loop (training/PLAN.md section 3).
Written after the maps and summary.json, and never allowed to break a run.

Sites: the summary.json towns first, then a coarse grid (every STEP-th grid point each way).
Arrays in the .npz (read with np.load(path, allow_pickle=False)):
  meta        JSON string: run, generated, members, member_runs, valid, vars, point_vars,
              site_names (towns, then "g<j>_<i>"), n_towns, step, model_sha1, targets;
              from 2026-12-14 also cycle, cycle_aligned, products ({name: version}), para
  site_lat, site_lon, site_ij        (S,), (S,), (S, 2) grid row/col
  hourly      float32 (V, M, H, S)   variable, member, valid hour, site (NaN = no data)
              V = raw model fields (t2, td2 C; ps hPa; pr mm/h; refc dBZ; u, v m/s; c* flags;
              t/rh at 925/850/700) + each target's site_log() (ptype: f_<12 features>,
              p_rain/p_snow/p_sleet/p_fzra unconditional model probabilities; cloud: tcc/lcc/mcc/hcc %,
              NaN for members whose cache files predate the cloud target; tmos: t2_mos/td2_mos LocalRAB-T
              corrected 2 m T/Td in C, from 2026-12-14)
              Rounded to DECIMALS (0.01 C/hPa/mm/%, 1e-4 probability, 0.1 J/kg and dBZ) and stored
              variable-major: ~1.1 MB/run instead of 1.8 MB.
  points      float32 (M, T, K)      per member, town: the summary.json point fields
              (qpf, p_snow, ... wcmin, cloud_mean ... cloudy_hours) computed from that member alone
"""
import datetime as dt
import hashlib
import json
import os

import numpy as np

STEP = 10
DECIMALS = lambda v: 4 if v.startswith("p_") else (1 if v in ("f_pa", "f_na", "refc") else 2)
RAW = ["t2", "td2", "ps", "pr", "refc", "u", "v", "csnow", "cicep", "cfrzr", "crain",
       "t925", "rh925", "t850", "rh850", "t700", "rh700"]


class FcstLog:
    def __init__(self, lat, lon, towns, step=STEP):
        self.lat, self.lon = lat, lon
        ij, names = [], []
        for pn, (la, lo) in towns.items():
            j = np.argmin((lat - la) ** 2 + ((lon - lo) * np.cos(np.radians(la))) ** 2)
            ij.append(np.unravel_index(j, lat.shape)); names.append(pn)
        self.n_towns = len(names)
        for j in range(step // 2, lat.shape[0], step):
            for i in range(step // 2, lat.shape[1], step):
                ij.append((j, i)); names.append(f"g{j}_{i}")
        self.ij = np.array(ij, dtype=np.int32)
        self.names = names
        self.sites = np.ravel_multi_index((self.ij[:, 0], self.ij[:, 1]), lat.shape)
        self.step = step
        self.rec = {}            # (member, vt) -> {var: (S,) array}

    def add(self, member, vt, F, targets):
        S = len(self.sites)
        row = {}
        for k in RAW:
            v = F.get(k)
            row[k] = np.full(S, np.nan) if v is None else np.asarray(v, dtype=float).ravel()[self.sites]
        for t in targets:
            row.update(t.site_log(F, self.sites))
        self.rec[(member, vt)] = row

    def save(self, path, run, generated, mem, valid, points_by_member, targets, model_path=None, extra=None):
        members = [m[0] for m in mem]
        vars_ = list(RAW)
        for r in self.rec.values():
            vars_ += [k for k in r if k not in vars_]
        H = np.full((len(vars_), len(members), len(valid), len(self.sites)), np.nan, np.float32)
        for (m, vt), r in self.rec.items():
            if m in members and vt in valid:
                a, b = members.index(m), valid.index(vt)
                for k, v in r.items():
                    H[vars_.index(k), a, b, :] = np.round(v, DECIMALS(k))
        pv = []
        for d in points_by_member.values():
            for row in d.values():
                pv += [k for k in row if k not in pv]
        Pm = np.full((len(members), self.n_towns, len(pv)), np.nan, np.float32)
        for m, d in points_by_member.items():
            for ti, (pn, row) in enumerate(d.items()):
                for k, v in row.items():
                    Pm[members.index(m), ti, pv.index(k)] = v
        sha = None
        if model_path and os.path.exists(model_path):
            sha = hashlib.sha1(open(model_path, "rb").read()).hexdigest()
        meta = dict(run=run.isoformat() + "Z", generated=generated.isoformat(timespec="seconds") + "Z",
                    members=members, member_runs=[m[2].isoformat() + "Z" for m in mem], member_models=[m[1] for m in mem],
                    valid=[v.isoformat() + "Z" for v in valid], vars=vars_, point_vars=pv,
                    site_names=self.names, n_towns=self.n_towns, step=self.step, model_sha1=sha,
                    targets=[t.name for t in targets], format=1, layout="hourly[var, member, hour, site]")
        meta.update(extra or {})      # guidance: cycle, cycle_aligned, product versions, para (2026-12-14)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            np.savez_compressed(f, meta=np.array(json.dumps(meta)), site_lat=self.lat.ravel()[self.sites].astype(np.float32),
                                site_lon=self.lon.ravel()[self.sites].astype(np.float32), site_ij=self.ij,
                                hourly=H, points=Pm)
        os.replace(tmp, path)
        return os.path.getsize(path)


def load(path):
    """Convenience reader: (meta dict, dict of arrays)."""
    if path.endswith(".xz"):                     # old logs repacked by housekeep.py (2026-12-22)
        import io, lzma
        z = np.load(io.BytesIO(lzma.decompress(open(path, "rb").read())), allow_pickle=False)
    else:
        z = np.load(path, allow_pickle=False)
    return json.loads(str(z["meta"])), {k: z[k] for k in z.files if k != "meta"}
