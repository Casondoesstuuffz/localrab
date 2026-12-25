#!/usr/bin/env python3
"""LocalRAB routine verification (added 2026-12-14): scores every saved forecast log against METARs.

Reads <out>/fcstlog/*.npz (production) and <out>/para/fcstlog/*.npz (parallel run), plus any extra
--logs folders (e.g. a copy of another machine's output/fcstlog). For every town site, valid hour
already in the past and run, pairs the ensemble forecast with the METAR at the town's ASOS
(guidance.STATIONS; the report closest to HH:00 within -20/+10 min, as in training/v4_obs.py).

Forecast at a town (fcstlog 'hourly' at the town's grid point, members that have the hour):
  PoP     % of members with >= 0.004 in (0.1 mm) in the hour
  type    LocalRAB-PT P(type | precip): mean over wet members (all members if none is wet)
  T       raw ensemble-mean 2 m T, and LocalRAB-T (t2_mos) where the log has it (from 2026-12-14)
  sky     ensemble mean of max(low, middle cloud): ASOS ceilometers only see below ~12,000 ft, so the
          models' total cloud (cirrus included) is not comparable with a METAR
Observed: T (tmpf); precip type from wxcodes (training/ptype_train.classify rules; highest-priority
type of any report in the window, fzra > sleet > snow > rain, as in a one-off scoring script (not included)); precip = a type is
reported or p01i >= 0.01 in; sky = highest cover of skyc1-4 (CLR 0, FEW 25, SCT 50, BKN 75, OVC 100).

Scores by stream (prod/para), LocalRAB-PT version and lead time (hours after the LocalRAB cycle):
  T MAE / bias (deg F) raw and LocalRAB-T; PoP Brier; type Brier (4-class sum, observed-precip hours) and
  log loss (p clipped at 1e-6; same definitions as score.py scores()),
  accuracy and per-type POD / FAR (most likely type); sky MAE (%).
Outputs <out>/verify/: index.html (running summary), verify.json, pairs.csv, lead_t_mae.png;
METARs cached per UTC day in <out>/verify/obs/ (re-fetched while the day may still change).


Observed precip-type QC (added 2026-12-17): a METAR precip type at a town station is checked three ways:
  1. neighbors: does any other ASOS within 50 miles (80 km) (the towns + NEIGHBORS) report precipitation within +-1 h?
  2. too warm: snow/sleet with a surface wet-bulb above 35.6 F (2 C), freezing rain above 35 F;
  3. sounding: the nearest-in-time 00/12Z RAOB (localrab_config.RAOB, within 6 h; IEM JSON, cached) must have a
     near-saturated layer (T-Td <= 5 F / 3 C) below 400 mb, and for snow no layer warmer than 34 F (+1 C)
     between 1,000 ft (300 m) above the ground and 500 mb (sleet / freezing rain need a warm layer above 32 F / 0 C).
     Thresholds are applied in Celsius on the sounding; pages show Fahrenheit first.
Times on the page: 12-hour US Central (CST/CDT) beside 24-hour UTC, e.g. "Mon 3 PM CST / 2100Z".
The type is rejected (scored as no type; precip only if p01i >= 0.01 in) when it is isolated (1 fails) AND
there is physical evidence against it (too warm, or the sounding cannot support it). Isolated reports with a
suspect sensor (sky missing or clear, no measurable precip) but no physical evidence are kept and only noted
in the qc column. Rejections are listed on the page and kept in pairs.csv (obs_type_raw, qc).

Usage: verify.py [--out output] [--logs DIR ...] [--days 60]
Runtime venv only (numpy + matplotlib; no pandas). Network: one IEM request per UTC day.
"""
import argparse
import csv
import html
import datetime as dt
import io
import json
import os
import re
import sys
import time
import urllib.request

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import localrab_config as C  # LocalRAB: settings from localrab.toml
sys.path.insert(0, HERE)
import fcstlog  # noqa: E402
import guidance  # noqa: E402
import theme_apply as theme  # noqa: E402  (the look: theme.py)

TYPES = guidance.TYPES
LEADS = [(1, 6), (7, 12), (13, 18), (19, 24), (25, 36), (37, 99)]
FZ, PL = re.compile(r"FZ(RA|DZ)"), re.compile(r"(PL|IP|PE)")
SN, RA = re.compile(r"(SN|SG)"), re.compile(r"(RA|DZ|SH)")
OKTA = {"CLR": 0, "SKC": 0, "NSC": 0, "NCD": 0, "FEW": 25, "SCT": 50, "BKN": 75, "OVC": 100, "VV": 100}
UA = C.UA
STN_LL = dict(C.STN_LL)
NEIGHBORS = dict(C.NEIGHBORS)
ALL_LL = {**STN_LL, **NEIGHBORS}
RAOB = dict(C.RAOB)


def classify(code):
    """Same rules as training/ptype_train.classify."""
    if not code or code in ("M", ""):
        return None
    if FZ.search(code):
        return "fzra"
    if PL.search(code):
        return "sleet"
    if SN.search(code) and "BLSN" not in code:
        return "snow"
    if RA.search(code) and "VCSH" not in code:
        return "rain"
    return None


def lead_bin(f):
    for a, b in LEADS:
        if a <= f <= b:
            return f"f{a:02d}-f{b:02d}" if b < 99 else f"f{a:02d}+"
    return "f00"


# ---- observations ----------------------------------------------------------------------------
def fetch_day(day, stations, cache):
    """METARs for one UTC day -> {(icao, 'YYYY-mm-ddTHH:MM'): row}; cached as JSON."""
    p = os.path.join(cache, f"{day:%Y%m%d}.v2.json")       # v2: town stations + NEIGHBORS
    fresh_needed = (dt.datetime.utcnow().date() - day).days <= 1
    if os.path.exists(p) and not (fresh_needed and time.time() - os.path.getmtime(p) > 3600):
        return json.load(open(p))
    d2 = day + dt.timedelta(days=1)
    q = "&".join(f"station={s[1:] if s.startswith('K') else s}" for s in stations)
    url = ("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?" + q +
           "&data=tmpf&data=dwpf&data=wxcodes&data=p01i&data=skyc1&data=skyc2&data=skyc3&data=skyc4"
           f"&year1={day.year}&month1={day.month}&day1={day.day}&year2={d2.year}&month2={d2.month}&day2={d2.day}"
           "&tz=Etc/UTC&format=onlycomma&latlon=no&missing=M&trace=0.0001&direct=no&report_type=3&report_type=4")
    txt = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            txt = urllib.request.urlopen(req, timeout=120).read().decode()
            break
        except Exception as e:
            print("obs fetch failed", day, e)
            time.sleep(10 * (i + 1))
    if txt is None:                      # keep the older cached copy if there is one (v1: town stations only)
        for q in (p, p.replace(".v2.json", ".json")):
            if os.path.exists(q):
                return json.load(open(q))
        return []
    rows = list(csv.DictReader(io.StringIO(txt)))
    os.makedirs(cache, exist_ok=True)
    json.dump(rows, open(p, "w"))
    return rows


PRIORITY = {"fzra": 0, "sleet": 1, "snow": 2, "rain": 3}


def hourly_obs(rows):
    """{(icao, hour datetime): row}: the report closest to HH:00 within [-20, +10] min, with its
    precipitation type replaced by the highest-priority type of any report in that window
    (fzra > sleet > snow > rain), as in training and a one-off scoring script (not included) labels()."""
    best, typ = {}, {}
    for r in rows:
        try:
            t = dt.datetime.strptime(r["valid"], "%Y-%m-%d %H:%M")
        except (KeyError, ValueError):
            continue
        h = (t + dt.timedelta(minutes=20)).replace(minute=0)
        off = (t - h).total_seconds() / 60
        if not -20 <= off <= 10:
            continue
        stn = r["station"] if len(r["station"]) == 4 else "K" + r["station"]
        k = (stn, h)
        if k not in best or abs(off) < best[k][0]:
            best[k] = (abs(off), r)
        c = classify(r.get("wxcodes") or "")
        if c and (k not in typ or PRIORITY[c] < PRIORITY[typ[k]]):
            typ[k] = c
    out = {}
    for k, (_, r) in best.items():
        out[k] = dict(r, obs_type=typ.get(k))
    return out


def num(x):
    try:
        v = float(x)
        return None if np.isnan(v) else v
    except (TypeError, ValueError):
        return None


# ---- observed precip-type QC -----------------------------------------------------------------
def km(a, b):
    la1, lo1 = np.radians(a); la2, lo2 = np.radians(b)
    h = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(h))


def wetbulb_c(tf, tdf):
    """Stull (2011) wet-bulb from T and Td (deg F) -> deg C."""
    t, td = (tf - 32) * 5 / 9, (tdf - 32) * 5 / 9
    rh = 100 * np.exp(17.625 * td / (243.04 + td)) / np.exp(17.625 * t / (243.04 + t))
    return (t * np.arctan(0.151977 * np.sqrt(rh + 8.313659)) + np.arctan(t + rh) - np.arctan(rh - 1.676331)
            + 0.00391838 * rh ** 1.5 * np.arctan(0.023101 * rh) - 4.686035)


def raob(stn, t, cache):
    """IEM RAOB profile [(pres, hght, tmpc, dwpc)] for station stn at datetime t (00/12Z), cached; None if missing."""
    p = os.path.join(cache, f"raob_{stn}_{t:%Y%m%d%H}.json")
    if not os.path.exists(p):
        url = f"https://mesonet.agron.iastate.edu/json/raob.py?ts={t:%Y%m%d%H}00&station={stn}"
        try:
            j = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60).read())
            prof = [(r["pres"], r["hght"], r["tmpc"], r["dwpc"]) for r in j["profiles"][0]["profile"]
                    if None not in (r["pres"], r["hght"], r["tmpc"], r["dwpc"])] if j.get("profiles") else []
        except Exception as e:
            print("raob fetch failed", stn, t, e)
            return None
        os.makedirs(cache, exist_ok=True)
        json.dump(prof, open(p, "w"))
        time.sleep(0.5)
    prof = json.load(open(p))
    return prof or None


def sounding_check(typ, prof):
    """(supports: bool, why: str) for an observed type given a RAOB profile."""
    if not prof:
        return None, "no sounding"
    sfc = prof[0][1]
    moist = any(pr >= 400 and t - td <= 3 for pr, z, t, td in prof)
    aloft = [t for pr, z, t, td in prof if pr >= 500 and z - sfc >= 300]
    warm = max(aloft) if aloft else None
    if not moist:
        dd = min(t - td for pr, z, t, td in prof if pr >= 400)
        return False, f"dry column (smallest T-Td {dd * 9 / 5:.0f} F ({dd:.0f} C) below 400 mb)"
    if typ == "snow" and warm is not None and warm > 1.0:
        return False, f"warm layer {warm * 9 / 5 + 32:.0f} F ({warm:+.1f} C) aloft would melt snow"
    if typ in ("sleet", "fzra") and warm is not None and warm <= 0:
        return False, "no warm layer above 32 F (0 C) for sleet/freezing rain"
    return True, "supports it"


def qc_types(obs, cache):
    """Check every observed precip type at a town station; reject implausible ones in place. Returns rejections."""
    rejected = []
    wet = {k for k, o in obs.items() if o.get("obs_type") or (num(o.get("p01i")) or 0) >= 0.01}
    for (stn, h), o in obs.items():
        typ = o.get("obs_type")
        if not typ or stn not in STN_LL:
            continue
        near = [n for n in ALL_LL if n != stn and km(STN_LL[stn], ALL_LL[n]) <= 80]
        support = sorted({n for n in near for dh in (-1, 0, 1) if (n, h + dt.timedelta(hours=dh)) in wet})
        same = sorted({n for n in support for dh in (-1, 0, 1) if (obs.get((n, h + dt.timedelta(hours=dh))) or {}).get("obs_type") == typ})
        tf, tdf = num(o.get("tmpf")), num(o.get("dwpf"))
        warm = None
        if tf is not None and tdf is not None and typ in ("snow", "sleet"):
            warm = float(wetbulb_c(tf, tdf)) > 2.0
        elif tf is not None and typ == "fzra":
            warm = tf > 35
        sh = (h + dt.timedelta(hours=6)).replace(hour=(h + dt.timedelta(hours=6)).hour // 12 * 12)
        rs = min(RAOB, key=lambda r: km(STN_LL[stn], RAOB[r])) if RAOB else None
        ok, why = sounding_check(typ, raob(rs, sh, cache)) if rs and abs((sh - h).total_seconds()) <= 6 * 3600 else (None, "no sounding")
        covers = [o.get(f"skyc{i}") for i in range(1, 5) if o.get(f"skyc{i}") not in (None, "", "M")]
        p01 = num(o.get("p01i")) or 0
        sensor = (not covers or set(covers) <= {"CLR", "SKC"}) and p01 < 0.01
        reasons = []
        if warm:
            reasons.append("too warm" + (f" (wet-bulb {wetbulb_c(tf, tdf) * 9 / 5 + 32:.0f} F)" if typ != "fzra" else f" ({tf:.0f} F)"))
        if ok is False:
            reasons.append(f"{rs[1:]} {guidance.cycle_name(sh)} sounding: {why}")
        if sensor:
            reasons.append("sky sensor missing/clear and no measurable precip")
        o["qc"] = (f"{len(support)} of {len(near)} neighbors wet ({len(same)} same type)"
                   + (f"; {'; '.join(reasons)}" if reasons else "") + (f"; sounding {rs[1:]} {guidance.cycle_name(sh)}: {why}" if ok else ""))
        o["obs_type_raw"] = typ
        o["qc_flag"] = bool(not support and sensor)
        if not support and (warm or ok is False):       # isolated AND physical evidence against it
            o["obs_type"] = None
            o["qc_rejected"] = True
            rejected.append(dict(station=stn, hour=h.isoformat() + "Z", type=typ, wx=o.get("wxcodes"), t=tf, td=tdf,
                                 why=o["qc"]))
    return rejected


# ---- forecasts -------------------------------------------------------------------------------
def log_info(meta):
    """(stream, version, cycle datetime) of one forecast log."""
    stream = "para" if meta.get("para") else "prod"
    ver = (meta.get("products") or {}).get("LocalRAB-PT") or guidance.pt_version(meta.get("model_sha1"))
    if meta.get("cycle"):
        cyc = dt.datetime.fromisoformat(meta["cycle"].rstrip("Z"))
    else:
        runs = [dt.datetime.fromisoformat(r.rstrip("Z")) for r, m in zip(meta["member_runs"], meta["member_models"])
                if m == "hrrr"] or [dt.datetime.fromisoformat(r.rstrip("Z")) for r in meta["member_runs"]]
        r = max(runs)
        cyc = r.replace(hour=r.hour - r.hour % 6)
    return stream, ver, cyc


def pairs_from_log(path, obs, now):
    meta, A = fcstlog.load(path)
    stream, ver, cyc = log_info(meta)
    V, H = meta["vars"], A["hourly"]
    iv = {k: V.index(k) for k in V}
    out = []
    for s in range(meta["n_towns"]):
        town = meta["site_names"][s]
        stn = guidance.STATIONS.get(town)
        if not stn:
            continue
        for k, vs in enumerate(meta["valid"]):
            vt = dt.datetime.fromisoformat(vs.rstrip("Z"))
            if vt > now - dt.timedelta(hours=1):
                continue
            o = obs.get((stn, vt))
            if o is None:
                continue
            pr = H[iv["pr"], :, k, s]
            have = ~np.isnan(pr)
            if not have.any():
                continue
            pr = pr[have]
            wet = pr >= 0.1
            P = np.array([H[iv[f"p_{c}"], :, k, s][have] for c in TYPES]).T if "p_rain" in iv else None
            ptype = None
            if P is not None:
                use = P[wet] if wet.any() else P
                use = use[~np.isnan(use).any(axis=1)]
                ptype = use.mean(axis=0) if len(use) else None
            t_raw = np.nanmean(H[iv["t2"], :, k, s][have]) * 9 / 5 + 32
            t_mos = None
            if "t2_mos" in iv:
                x = H[iv["t2_mos"], :, k, s][have]
                if (~np.isnan(x)).any():
                    t_mos = float(np.nanmean(x)) * 9 / 5 + 32
            sky = None                 # ASOS ceilometers see only below ~12,000 ft: compare low/mid cloud
            if "lcc" in iv and "mcc" in iv:
                x = np.fmax(H[iv["lcc"], :, k, s][have], H[iv["mcc"], :, k, s][have])
                if (~np.isnan(x)).any():
                    sky = float(np.nanmean(x))
            otype = o.get("obs_type")
            p01 = num(o.get("p01i"))
            covers = [OKTA[o.get(f"skyc{i}")] for i in range(1, 5) if o.get(f"skyc{i}") in OKTA]
            out.append(dict(
                stream=stream, version=ver, run=meta["run"], cycle=cyc.isoformat() + "Z", fhr=int((vt - cyc).total_seconds() // 3600),
                station=stn, town=town, valid=vs, members=int(have.sum()), pop=float(wet.mean()),
                p_rain=None if ptype is None else float(ptype[0]), p_snow=None if ptype is None else float(ptype[1]),
                p_sleet=None if ptype is None else float(ptype[2]), p_fzra=None if ptype is None else float(ptype[3]),
                t_raw=float(t_raw), t_mos=t_mos, sky=sky,
                obs_t=num(o.get("tmpf")), obs_type=otype, obs_precip=bool(otype or (p01 is not None and p01 >= 0.01)),
                obs_sky=max(covers) if covers else None, obs_wx=o.get("wxcodes") or "",
                obs_type_raw=o.get("obs_type_raw"), qc=o.get("qc", "")))
    return out


# ---- scores ----------------------------------------------------------------------------------
def scores(P):
    """Scores for one group of pairs."""
    d = dict(n=len(P))
    t = [(p["t_raw"], p["obs_t"]) for p in P if p["obs_t"] is not None]
    if t:
        e = np.array([a - b for a, b in t])
        d.update(t_n=len(e), t_raw_mae=float(np.abs(e).mean()), t_raw_bias=float(e.mean()))
    tm = [(p["t_mos"], p["obs_t"]) for p in P if p["obs_t"] is not None and p["t_mos"] is not None]
    if tm:
        e = np.array([a - b for a, b in tm])
        d.update(t_mos_n=len(e), t_mos_mae=float(np.abs(e).mean()), t_mos_bias=float(e.mean()))
        e2 = np.array([p["t_raw"] - p["obs_t"] for p in P if p["obs_t"] is not None and p["t_mos"] is not None])
        d["t_raw_mae_same"] = float(np.abs(e2).mean())       # raw on the same hours as LocalRAB-T
    pp = np.array([(p["pop"], p["obs_precip"]) for p in P], float)
    if len(pp):
        d.update(pop_brier=float(np.mean((pp[:, 0] - pp[:, 1]) ** 2)), precip_obs=int(pp[:, 1].sum()),
                 pop_clim_brier=float(pp[:, 1].mean() * (1 - pp[:, 1].mean())))
    ty = [p for p in P if p["obs_type"] and p["p_rain"] is not None]
    d["type_n"] = len(ty)
    if ty:
        F = np.array([[p[f"p_{c}"] for c in TYPES] for p in ty])
        O = np.array([[p["obs_type"] == c for c in TYPES] for p in ty], float)
        d["type_brier"] = float(np.mean(((F - O) ** 2).sum(axis=1)))
        d["type_logloss"] = float(-np.mean(np.log(np.clip((F * O).sum(axis=1), 1e-6, 1))))
        fc, ob = F.argmax(axis=1), O.argmax(axis=1)
        d["type_acc"] = float(np.mean(fc == ob))
        for i, c in enumerate(TYPES):
            hits, obs_n, fc_n = int(((fc == i) & (ob == i)).sum()), int((ob == i).sum()), int((fc == i).sum())
            d[f"{c}_obs"] = obs_n
            d[f"{c}_pod"] = hits / obs_n if obs_n else None
            d[f"{c}_far"] = (fc_n - hits) / fc_n if fc_n else None
    sk = [(p["sky"], p["obs_sky"]) for p in P if p["sky"] is not None and p["obs_sky"] is not None]
    if sk:
        e = np.array([a - b for a, b in sk])
        d.update(sky_n=len(e), sky_mae=float(np.abs(e).mean()), sky_bias=float(e.mean()))
    return d


def group(pairs):
    out = {}
    for p in pairs:
        for key in ((p["stream"], p["version"], "all"), (p["stream"], p["version"], lead_bin(p["fhr"]))):
            out.setdefault(key, []).append(p)
    return {k: scores(v) for k, v in sorted(out.items())}


# ---- page ------------------------------------------------------------------------------------
def fmt(v, f="{:.2f}"):
    return "–" if v is None else f.format(v)


def when(iso):
    """ISO UTC string ('2026-12-14T21:00Z', '...:00:00Z', '+00:00') -> '12/14 Mon 3 PM CST / 2100Z'; as given if not a time."""
    try:
        t = dt.datetime.fromisoformat(str(iso).replace("Z", "").split("+")[0])
    except ValueError:
        return iso
    return f"{t:%m/%d} {guidance.both(t)}"


def page(path, S, pairs, logs, now, chart, extra=""):
    rows = []
    for (st, ver, lb), d in S.items():
        rows.append(
            f"<tr{' class=tot' if lb == 'all' else ''}><td>{st}</td><td>LocalRAB-PT v{ver}</td><td>{lb}</td><td>{d['n']}</td>"
            f"<td>{fmt(d.get('t_raw_mae'))} / {fmt(d.get('t_raw_bias'), '{:+.2f}')}</td>"
            f"<td>{fmt(d.get('t_mos_mae'))} / {fmt(d.get('t_mos_bias'), '{:+.2f}')}"
            f"{' <span class=note>(raw ' + fmt(d.get('t_raw_mae_same')) + ')</span>' if d.get('t_mos_n') else ''}</td>"
            f"<td>{fmt(d.get('pop_brier'), '{:.3f}')} <span class=note>(clim {fmt(d.get('pop_clim_brier'), '{:.3f}')}, {d.get('precip_obs', 0)} wet)</span></td>"
            f"<td>{d.get('type_n', 0)}</td><td>{fmt(d.get('type_brier'), '{:.3f}')} / {fmt(d.get('type_logloss'), '{:.3f}')}</td><td>{fmt(d.get('type_acc'), '{:.2f}')}</td>"
            + "".join(f"<td>{fmt(d.get(c + '_pod'))} / {fmt(d.get(c + '_far'))}</td>" for c in TYPES)
            + f"<td>{fmt(d.get('sky_mae'), '{:.0f}')} / {fmt(d.get('sky_bias'), '{:+.0f}')}</td></tr>")
    first = when(min((p["valid"] for p in pairs), default="–"))
    last = when(max((p["valid"] for p in pairs), default="–"))
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>LocalRAB verification</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{{font:14px -apple-system,system-ui,sans-serif;margin:0;background:#f4f6f9;color:#1d2430}}
header{{background:#1d3b6e;color:#fff;padding:14px 22px}}h1{{font-size:20px;margin:0}}main{{padding:18px 22px;max-width:1500px;margin:auto}}
section{{background:#fff;border-radius:10px;padding:16px;margin-bottom:18px;box-shadow:0 1px 3px #0001;overflow-x:auto}}
table{{border-collapse:collapse;font-size:12.5px}}td,th{{padding:4px 8px;border-bottom:1px solid #e3e7ee;text-align:right;white-space:nowrap}}
td:first-child,th:first-child{{text-align:left}}tr.tot td{{font-weight:600;background:#f0f4fa}}.note{{font-size:11.5px;color:#666;font-weight:normal}}</style>{theme.css()}</head><body>
<header>{theme.header('LocalRAB verification · running summary')}<p>Updated {now:%Y-%m-%d} {guidance.both(now.replace(second=0, microsecond=0))} · {len(pairs)} town-hours from {len(logs)} forecast logs · valid {first} → {last}</p></header><main>
<section><h2>Scores by stream, version and lead time</h2>
<table><tr><th>Stream</th><th>Version</th><th>Lead</th><th>Pairs</th><th>T raw MAE / bias °F</th><th>LocalRAB-T MAE / bias °F</th><th>PoP Brier</th>
<th>Type hours</th><th>Type Brier / log loss</th><th>Type acc.</th><th>Rain POD/FAR</th><th>Snow POD/FAR</th><th>Sleet POD/FAR</th><th>FZRA POD/FAR</th><th>Low/mid sky MAE / bias %</th></tr>
{''.join(rows)}</table>
<p class="note">Lead = hours after the LocalRAB cycle (00/06/12/18Z). Pairs: town-hours with a METAR at the town's ASOS ({', '.join(guidance.STATIONS.values())}),
forecast at the town's grid point. Several runs of one cycle all count. Type scores use only hours whose METAR reports a precipitation type
(4-class Brier, 0 = perfect, 2 = worst); POD/FAR from the most likely type. PoP = chance of ≥ 0.004 in (0.1 mm) in the hour vs. a reported type or ≥ 0.01 in;
"clim" is the Brier of always forecasting the sample frequency. Sky compares the members' low/middle cloud with the METAR's highest cover,
because ASOS ceilometers see only below ~12,000 ft (high cloud reads as clear). LocalRAB-T is scored only on hours whose log has it (from 2026-12-14), with raw HRRR on the
same hours in brackets. Small samples: read nothing into a score from a few dozen hours.</p></section>
{f'<section><h2>2 m temperature error by lead time</h2><img src="{chart}" style="max-width:800px;width:100%"></section>' if chart else ''}
{extra}
<section class="note">Made by <code>verify.py</code> from <code>output/fcstlog/</code> (and <code>output/para/fcstlog/</code>) against IEM METARs. Data: <a href="verify.json">verify.json</a>, <a href="pairs.csv">pairs.csv</a>.
<a href="../latest/index.html">Latest forecast</a> · <a href="../latest/docs.html">product documentation</a></section></main></body></html>"""
    open(path, "w").write(html)


def chart(path, S):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    labs = [f"f{a:02d}-f{b:02d}" if b < 99 else f"f{a:02d}+" for a, b in LEADS]
    theme.apply_maps()
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    drew = False
    for (st, ver), sty in {k[:2]: None for k in S}.items():
        for key, lab, ls in (("t_raw_mae", "raw ensemble", "--"), ("t_mos_mae", "LocalRAB-T", "-")):
            y = [S.get((st, ver, lb), {}).get(key) for lb in labs]
            if any(v is not None for v in y):
                ax.plot(labs, [np.nan if v is None else v for v in y], ls, marker="o", label=f"{st} v{ver} {lab}")
                drew = True
    if not drew:
        plt.close(fig)
        return None
    ax.set_ylabel("MAE °F"); ax.grid(alpha=0.3); ax.legend(fontsize=7); ax.tick_params(labelsize=8)
    fig.tight_layout(); fig.savefig(path, dpi=110); plt.close(fig)
    return os.path.basename(path)


SKY_CATS = [("CLR", 6), ("FEW", 31), ("SCT", 62), ("BKN", 87), ("OVC", 101)]   # forecast % -> category (upper bounds)


def sky_cat(pct):
    return next(i for i, (_, hi) in enumerate(SKY_CATS) if pct < hi)


def _open_nc(path):
    import gzip
    from scipy.io import netcdf_file
    if path.endswith(".gz"):
        return netcdf_file(io.BytesIO(gzip.open(path).read()), mmap=False)
    return netcdf_file(path, mmap=False)


def spotter_sky(out, now):
    return {}, []                                # LocalRAB has no spotter-report app


def sky_section(summ, pairs):
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(C.OUT))
    ap.add_argument("--logs", nargs="*", default=[], help="extra fcstlog folders (e.g. a copy of another machine's fcstlog folder)")
    ap.add_argument("--days", type=int, default=60, help="only logs from the last N days")
    a = ap.parse_args()
    now = dt.datetime.utcnow()
    dirs = [os.path.join(a.out, "fcstlog"), os.path.join(a.out, "para", "fcstlog")] + a.logs
    logs, seen = [], set()
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if not (f.endswith(".npz") or f.endswith(".npz.xz")):     # .xz = repacked by housekeep.py
                continue
            try:
                t = dt.datetime.strptime(f[:10], "%Y%m%d%H")
            except ValueError:
                continue
            key = (os.path.basename(os.path.dirname(os.path.abspath(d))) == "para", f[:14])
            if t < now - dt.timedelta(days=a.days) or key in seen:
                continue
            seen.add(key)
            logs.append(os.path.join(d, f))
    vd = os.path.join(a.out, "verify")
    os.makedirs(vd, exist_ok=True)
    days = set()
    for p in logs:
        meta, _ = fcstlog.load(p)
        for v in meta["valid"]:
            t = dt.datetime.fromisoformat(v.rstrip("Z"))
            if t <= now:
                days.add(t.date())
    obs = {}
    for d in sorted(days):
        obs.update(hourly_obs(fetch_day(d, list(guidance.STATIONS.values()) + list(NEIGHBORS), os.path.join(vd, "obs"))))
    rejected = qc_types(obs, os.path.join(vd, "obs"))
    pairs = []
    for p in logs:
        try:
            pairs += pairs_from_log(p, obs, now)
        except Exception as e:
            print("skip", p, repr(e))
    S = group(pairs)
    json.dump(dict(updated=now.isoformat(timespec="minutes") + "Z", logs=[os.path.basename(p) for p in logs],
                   scores=[dict(stream=k[0], version=k[1], lead=k[2], **v) for k, v in S.items()]),
              open(os.path.join(vd, "verify.json"), "w"), indent=1)
    if pairs:
        with open(os.path.join(vd, "pairs.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(pairs[0]))
            w.writeheader(); w.writerows(pairs)
    c = chart(os.path.join(vd, "lead_t_mae.png"), S)
    try:
        ssum, spairs = spotter_sky(a.out, now)
    except Exception as e:
        print("sky reports: failed", repr(e))
        ssum, spairs = {}, []
    vj = os.path.join(vd, "verify.json")
    j = json.load(open(vj)); j["spotter_sky"] = ssum; json.dump(j, open(vj, "w"), indent=1)
    rej = "".join(f"<tr><td>{when(r['hour'])}</td><td>{r['station']}</td><td>{r['wx']}</td><td>{r['type']}</td>"
                  f"<td>{'' if r['t'] is None else round(r['t'])}/{'' if r['td'] is None else round(r['td'])}</td><td style='text-align:left'>{html.escape(r['why'])}</td></tr>"
                  for r in sorted(rejected, key=lambda r: r["hour"], reverse=True))
    qc_html = (f"""<section><h2>Observed precip types rejected by QC ({len(rejected)})</h2>
<table><tr><th>Hour</th><th>Station</th><th>METAR wx</th><th>Type</th><th>T/Td F</th><th>Why</th></tr>{rej}</table>
<p class="note">A METAR type is dropped when no other ASOS within 50 miles (80 km) reports precipitation within an hour AND it is too warm
or the nearest sounding cannot support it. See the docstring of verify.py.</p></section>"""
               if rejected else '<section class="note">QC: no observed precipitation types rejected.</section>')
    j = json.load(open(vj)); j["qc_rejected"] = rejected; json.dump(j, open(vj, "w"), indent=1)
    page(os.path.join(vd, "index.html"), S, pairs, logs, now, c, qc_html + sky_section(ssum, spairs))
    print(f"qc: {len(rejected)} observed type hour(s) rejected")
    print(f"sky reports: {len(spairs)} pairs", {k: round(v["mae"], 1) for k, v in ssum.items()})
    print(f"verify: {len(logs)} logs, {len(pairs)} pairs -> {vd}/index.html")
    for k, v in S.items():
        if k[2] == "all":
            print(k, {x: (round(y, 3) if isinstance(y, float) else y) for x, y in v.items()
                      if x in ("n", "t_raw_mae", "t_mos_mae", "pop_brier", "type_n", "type_brier", "sky_mae")})


if __name__ == "__main__":
    main()
