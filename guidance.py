"""LocalRAB guidance layer (added 2026-12-14): cycles and lead times, product names and versions,
MOS-style town bulletins, the per-cycle NetCDF file and ensemble spread.

Everything here reads what the targets already computed (run.py's tacc); nothing changes the
LocalRAB-PT probabilities themselves. run.py calls write_products() inside a try, so a failure here
never breaks the precip-type run. See docs/index.html for the user-facing description.

Cycles (docs/index.html "Cycles"):
  A LocalRAB cycle is a synoptic hour, 00/06/12/18Z. A run belongs to the cycle of its newest HRRR
  run, floored to the synoptic hour (RRFS in failover; any member if neither). The default
  schedule (localrab.toml [schedule]) fires at 0205Z, 0805Z, 1405Z and 2005Z, so its runs are the 00/06/12/18Z cycles. A run by
  hand at another time is labeled with the cycle its newest HRRR belongs to.
  Forecast hour fHH = valid time - cycle. Products are hourly; the standard set is f01-f36
  (run.py --cycle-aligned, on in localrab.sh since 2026-12-14); without that switch the window starts one hour after the newest input
  (usually f01-f02 .. f36-f37), as before 2026-12-14.
"""
import datetime as dt
import hashlib
import json
import os
from zoneinfo import ZoneInfo

import numpy as np

import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import localrab_config as C  # LocalRAB: settings from localrab.toml
CYCLES = (0, 6, 12, 18)
NC_KEEP_CYCLES = 8          # NetCDF retention: newest 8 cycles (2 days); newest plain ~11 MB, older gzipped ~3 MB

# ---- product suite and versions ---------------------------------------------------------------
PRODUCTS = {
    "LocalRAB-PT": dict(target="ptype", version="2.0", status="operational",
                     model="model/localrab_ptype.pkl",
                     what="precipitation type: P(rain/snow/sleet/freezing rain | precip), 12 features, gradient-boosted trees"),
    "LocalRAB-SKY": dict(target="cloud", version="1.0", status="operational", model=None,
                      what="cloud cover: ensemble mean of the members' own total/low/mid/high cloud (no trained model)"),
    "LocalRAB-T": dict(target="tmos", version="1.0", status="experimental",
                    model="model/localrab_tmos_v1.pkl",
                    what="MOS-corrected 2 m T, Td and wet-bulb (v4 T/Td MOS, model M1, trained on HRRR f01)"),
}
# known LocalRAB-PT model files by SHA-1 -> version (fcstlog meta stores the live model's SHA-1)
PT_VERSIONS = {
    "78ac0321e77660dd84210f29ed67035f14538350": "1.0",   # model/localrab_ptype_v1.pkl (NTRAB-PT v1, balanced weights)
    "66968deb5bc45919078b5f0d581981a0728b4607": "2.0",   # model/localrab_ptype.pkl (live since 2026-12-14)
    "8b9925897210979d2e9f0037fcf28c7fcd61753d": "3.0",   # training/data/localrab_ptype_v3.pkl (never installed)
    "1b84347edc7592bfd4344961f2c7857f0149decb": "4.0",   # training/data/localrab_ptype_v4.pkl (candidate)
}
# the candidate for the parallel run (run.py --para); see CHANGELOG.md "Para mode"
PARA = dict(product="LocalRAB-PT", version="4.0", model="training/data/localrab_ptype_v4.pkl",
            needs="REFC + T/Td MOS (model/localrab_tmos_v1.pkl) + HRRR profile features at 15 levels "
                  "(pa_f, na_f, tnose, p_nose, warm_depth, cold_below, twmin_below, n_cross: training/v3_features.py), "
                  "the 4 type flags and PRATE; see training/RESULTS.md 'What the runner would need for v4'")

# summary.json towns -> nearest ASOS (bulletin header and verification)
STATIONS = dict(C.STATIONS)
TYPES = ("rain", "snow", "sleet", "fzra")
TYPE_CODE = {None: "--", "rain": "RA", "snow": "SN", "sleet": "PL", "fzra": "ZR"}


def sha1(path):
    try:
        return hashlib.sha1(open(path, "rb").read()).hexdigest()
    except OSError:
        return None


def pt_version(sha):
    return PT_VERSIONS.get(sha, "unknown")


def product_versions(pt_model_path=None, para=False):
    """{product: {version, status, model, sha1, what}} for summary.json and the page."""
    out = {}
    for k, p in PRODUCTS.items():
        d = dict(p)
        path = os.path.join(HERE, p["model"]) if p["model"] else None
        if k == "LocalRAB-PT" and pt_model_path:
            path = pt_model_path
            d["model"] = os.path.relpath(pt_model_path, HERE)
        if path:
            d["sha1"] = sha1(path)
            if k == "LocalRAB-PT":
                d["version"] = pt_version(d["sha1"])
        if para and k == "LocalRAB-PT":
            d["status"] = "parallel (para)"
        out[k] = d
    return out


# ---- cycles ----------------------------------------------------------------------------------
def cycle_of(mem):
    """mem: run.members() list of (name, model, run, max_fh). Newest HRRR run floored to 00/06/12/18Z."""
    for want in ("hrrr", "rrfs", None):
        runs = [m[2] for m in mem if want is None or m[1] == want]
        if runs:
            r = max(runs)
            return r.replace(hour=r.hour - r.hour % 6, minute=0, second=0, microsecond=0)
    return None


def fhr(cycle, vt):
    return int(round((vt - cycle).total_seconds() / 3600))


# ---- times for people: 12-hour US Central next to 24-hour UTC ("Tue 3 PM CST / 2100Z") --------------
CENTRAL = C.TZ                                # [area] timezone in localrab.toml (DST handled by zoneinfo)


def central(t):
    """Naive-UTC datetime -> aware America/Chicago datetime."""
    return t.replace(tzinfo=dt.timezone.utc).astimezone(CENTRAL)


def ct(t, day=True):
    """'Tue 3 PM CST' (with minutes when not on the hour: 'Tue 3:05 PM CST')."""
    c = central(t)
    hm = c.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    return (c.strftime("%a ") if day else "") + f"{hm} {c.tzname()}"


def both(t, day=True):
    """'Tue 3 PM CST / 2100Z': the one format for every time a person reads."""
    return f"{ct(t, day)} / {t:%H%M}Z"


def cycle_name(cycle):
    """'18Z (12 PM CST)': a cycle keeps its UTC name, with the Central time beside it."""
    return f"{cycle:%HZ} ({ct(cycle, day=False)})"


def label(cycle, vt=None, product="LocalRAB"):
    """'LocalRAB 18Z (12 PM CST) f06, valid Mon 6 PM CST / 0000Z' (no valid part when vt is None)."""
    s = f"{product} {cycle_name(cycle)}"
    if vt is not None:
        s += f" f{fhr(cycle, vt):02d}, valid {both(vt)}"
    return s


def cycle_block(cycle, valid, mem, newest_input, aligned):
    f = [fhr(cycle, v) for v in valid]
    return dict(cycle=cycle.isoformat() + "Z", cycle_hour=f"{cycle:%HZ}", name=f"LocalRAB {cycle:%Y%m%d} {cycle:%HZ}",
                newest_input=newest_input.isoformat() + "Z", fhr=[f[0], f[-1]], cycle_aligned=bool(aligned),
                label=label(cycle) + f" f{f[0]:02d}-f{f[-1]:02d}",
                member_fhr={m[0]: [fhr(m[2], valid[0]), fhr(m[2], valid[-1])] for m in mem})


# ---- per-town hourly guidance (bulletins, page, summary) ---------------------------------------
def _pct(x, q):
    return float(np.percentile(x, q)) if len(x) else None


def town_table(tacc, names, valid, towns, cycle):
    """{town: [row per valid hour]}; row: fhr, t (ISO), members, pop, qpf_in, p_<type> (conditional on
    precip, %), p_ice (unconditional sleet+fzra, %), type (most likely, when pop >= 10), agree (% of wet
    members whose own most likely type matches), t/td/tw (deg F, LocalRAB-T ensemble mean), t_p10/t_p50/t_p90,
    t_raw (uncorrected ensemble mean), sky (% mean), sky_p10/sky_p90. None where a product is missing."""
    pa, ca, ta = tacc.get("ptype", {}), tacc.get("cloud", {}), tacc.get("tmos", {})
    F = lambda c: None if c is None else c * 9 / 5 + 32
    out = {}
    for pn, ij in towns.items():
        rows = []
        for v in valid:
            r = dict(fhr=fhr(cycle, v), t=v.strftime("%Y-%m-%dT%H:00Z"))
            ph = [pa[n]["hours"][v] for n in names if n in pa and v in pa[n]["hours"]]
            r["members"] = len(ph)
            if ph:
                wet = [p for p in ph if p["pr"][ij] >= 0.1]
                r["pop"] = round(100 * len(wet) / len(ph))
                r["qpf_in"] = round(float(np.mean([p["pr"][ij] for p in ph])) / 25.4, 3)
                if wet:
                    P = np.array([p["P"][ij] for p in wet])
                    m = P.mean(axis=0)
                    for i, c in enumerate(TYPES):
                        r[f"p_{c}"] = round(100 * float(m[i]), 1)
                    best = int(np.argmax(m))
                    r["type"] = TYPES[best] if r["pop"] >= 10 else None
                    r["agree"] = round(100 * float(np.mean(P.argmax(axis=1) == best)))
                    r["p_ice"] = round(r["pop"] * (m[2] + m[3]), 1)
                else:
                    r.update({f"p_{c}": None for c in TYPES}, type=None, agree=None, p_ice=0.0)
            th = [ta[n]["hours"][v] for n in names if n in ta and v in ta[n]["hours"]]
            if th:
                T = np.array([h["t"][ij] for h in th], float); TD = np.array([h["td"][ij] for h in th], float)
                from targets.tmos import TMos
                TW = TMos.tw(T, TD)
                r.update(t_f=round(F(float(T.mean())), 1), td_f=round(F(float(TD.mean())), 1), tw_f=round(F(float(TW.mean())), 1),
                         t_p10=round(F(_pct(T, 10)), 1), t_p50=round(F(_pct(T, 50)), 1), t_p90=round(F(_pct(T, 90)), 1),
                         t_raw=round(F(float(np.mean([h["raw"][ij] for h in th]))), 1))
            ch = [ca[n]["hours"][v]["tcc"][ij] for n in names if n in ca and v in ca[n]["hours"]
                  and ca[n]["hours"][v].get("tcc") is not None]
            if ch:
                r.update(sky=round(float(np.mean(ch))), sky_p10=round(_pct(ch, 10)), sky_p90=round(_pct(ch, 90)))
            rows.append(r)
        out[pn] = rows
    return out


def sky_word(p):
    if p is None:
        return "--"
    okta = p / 12.5
    return "CL" if okta < 0.5 else "FW" if okta < 2.5 else "SC" if okta < 4.5 else "BK" if okta < 7.5 else "OV"


def bulletin(town, rows, cycle, versions, n_members, block=12):
    """MOS-style text bulletin for one town (hourly, 12 hours per block, 4-character columns)."""
    stn = STATIONS.get(town, "----")
    v = lambda k: versions.get(k, {}).get("version", "?")
    head = [f"{stn}   LocalRAB GUIDANCE   {cycle:%m/%d/%Y  %H%M} UTC = {central(cycle):%m/%d %-I:%M %p %Z}   ({town})",
            f"LocalRAB-PT v{v('LocalRAB-PT')}  LocalRAB-SKY v{v('LocalRAB-SKY')}  LocalRAB-T v{v('LocalRAB-T')}  members {n_members}"]
    fmt = lambda x: "    " if x is None else f"{x:>4}"
    num = lambda k: (lambda r: None if r.get(k) is None else int(round(r[k])))
    lines = [
        ("UTC", lambda r: r["t"][11:13] + "Z"),
        ("LT", lambda r: central(dt.datetime.strptime(r["t"], "%Y-%m-%dT%H:00Z")).strftime("%-I%p")[:-1]),
        ("FHR", lambda r: f"{r['fhr']:02d}"),
        ("TMP", num("t_f")), ("T10", num("t_p10")), ("T90", num("t_p90")), ("DPT", num("td_f")), ("TWB", num("tw_f")),
        ("SKY", num("sky")), ("CLD", lambda r: sky_word(r.get("sky"))),
        ("P01", num("pop")), ("QPF", lambda r: None if r.get("qpf_in") is None else ("0" if r["qpf_in"] < 0.005 else
                                                                   f"{r['qpf_in']:.2f}"[1:] if r["qpf_in"] < 0.995 else f"{r['qpf_in']:.1f}")),
        ("PRA", num("p_rain")), ("PSN", num("p_snow")), ("PPL", num("p_sleet")), ("PZR", num("p_fzra")),
        ("PIC", num("p_ice")), ("TYP", lambda r: TYPE_CODE[r.get("type")]), ("AGR", num("agree")),
    ]
    body = []
    for b in range(0, len(rows), block):
        chunk = rows[b:b + block]
        for name, f in lines:
            body.append(f"{name:<4}" + "".join(fmt(f(r)) for r in chunk))
        body.append("")
    key = ("TMP/DPT/TWB LocalRAB-T ensemble mean (F); T10/T90 10th/90th percentile of members; SKY mean total cloud (%);\n"
           "P01 chance of >= 0.004 in (0.1 mm) in the hour (% of members); QPF mean (in); PRA/PSN/PPL/PZR type chance if it\n"
           "precipitates (%); PIC chance of sleet or freezing rain in the hour (%); TYP most likely type when P01 >= 10;\n"
           "AGR % of wet members agreeing on that type. UTC = hour in UTC (Z, 24-hour); LT = the same hour in your local\n"
           "time, 12-hour (A = AM, P = PM; local time zone as in the header); FHR = hours after the cycle. Experimental.")
    return "\n".join(head + [""] + body) + key + "\n"


# ---- NetCDF -----------------------------------------------------------------------------------
def write_netcdf(path, lat, lon, valid, cycle, tacc, names, versions, para=False):
    """One CF-style NetCDF-3 file per cycle (scipy.io.netcdf_file: no netCDF4 needed). Probabilities and
    cloud as int8 %, temperatures int16 x 0.01 degC. Returns the size in bytes."""
    from scipy.io import netcdf_file
    ny, nx = lat.shape
    nt = len(valid)
    pa, ca, ta = tacc.get("ptype", {}), tacc.get("cloud", {}), tacc.get("tmos", {})
    B = lambda: np.full((nt, ny, nx), -1, np.int8)
    S = lambda: np.full((nt, ny, nx), -32768, np.int16)
    pop, ml, agree, cc = B(), B(), B(), B()
    pt = {c: B() for c in TYPES}
    qpf, snow = S(), S()
    ice, sleet = S(), S()                      # added 2026-12-22 for the ice / sleet loops (loops.py)
    gust, gust90 = S(), S()                    # added 2026-12-22: hazards target's surface gust (m/s)
    ha = tacc.get("hazards", {})
    T, TD, T10, T90 = S(), S(), S(), S()
    for k, v in enumerate(valid):
        ph = [pa[n]["hours"][v] for n in names if n in pa and v in pa[n]["hours"]]
        if ph:
            PR = np.array([p["pr"] for p in ph])
            W = PR >= 0.1
            nw = W.sum(axis=0)
            pop[k] = np.round(100 * nw / len(ph)).astype(np.int8)
            qpf[k] = np.round(np.clip(PR.mean(axis=0), 0, 300) * 100).astype(np.int16)
            if all("sn" in p for p in ph):
                snow[k] = np.round(np.clip(np.mean([p["sn"] for p in ph], axis=0), 0, 30) * 1000).astype(np.int16)
            if all("ice" in p for p in ph):                             # simplified-FRAM radial ice this hour (in)
                ice[k] = np.round(np.clip(np.mean([p["ice"] for p in ph], axis=0), 0, 30) * 1000).astype(np.int16)
            # sleet liquid this hour (in): precipitation x LocalRAB-PT sleet probability, same as the ptype step's pl_
            sleet[k] = np.round(np.clip(np.mean([p["pr"] * p["P"][..., 2] for p in ph], axis=0) / 25.4, 0, 30)
                                * 1000).astype(np.int16)
            Pall = np.array([p["P"] for p in ph])                       # (m, y, x, 4)
            Pm = np.where(nw[..., None] > 0, (Pall * W[..., None]).sum(axis=0) / np.maximum(nw, 1)[..., None], np.nan)
            for i, c in enumerate(TYPES):
                pt[c][k] = np.where(np.isnan(Pm[..., i]), -1, np.round(100 * np.nan_to_num(Pm[..., i]))).astype(np.int8)
            best = np.argmax(np.nan_to_num(Pm), axis=-1)
            ml[k] = np.where(nw > 0, best + 1, 0).astype(np.int8)
            mine = Pall.argmax(axis=-1)
            ag = np.where(nw > 0, 100 * ((mine == best[None]) & W).sum(axis=0) / np.maximum(nw, 1), -1)
            agree[k] = np.round(ag).astype(np.int8)
        gh = [ha[n]["hours"][v]["gust"] for n in names if n in ha and v in ha[n]["hours"] and ha[n]["hours"][v].get("gust") is not None]
        if gh:
            gust[k] = np.round(np.clip(np.mean(gh, axis=0), 0, 300) * 100).astype(np.int16)
            gust90[k] = np.round(np.clip(np.percentile(gh, 90, axis=0), 0, 300) * 100).astype(np.int16)
        ch = [ca[n]["hours"][v]["tcc"] for n in names if n in ca and v in ca[n]["hours"] and ca[n]["hours"][v].get("tcc") is not None]
        if ch:
            cc[k] = np.round(np.mean(ch, axis=0)).astype(np.int8)
        th = [ta[n]["hours"][v] for n in names if n in ta and v in ta[n]["hours"]]
        if th:
            A = np.array([h["t"] for h in th], float); D = np.array([h["td"] for h in th], float)
            q = lambda x: np.round(x * 100).astype(np.int16)
            T[k], TD[k] = q(A.mean(axis=0)), q(D.mean(axis=0))
            T10[k], T90[k] = q(np.percentile(A, 10, axis=0)), q(np.percentile(A, 90, axis=0))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    f = netcdf_file(tmp, "w", version=2)
    f.Conventions = "CF-1.6"
    f.title = f"LocalRAB ({C.NAME}) gridded guidance" + (" - PARALLEL RUN" if para else "")
    f.institution = "experimental, not an official forecast"
    f.source = "time-lagged HRRR/RAP/RRFS ensemble: " + ", ".join(names)
    f.forecast_reference_time = cycle.isoformat() + "Z"
    f.product_versions = json.dumps({k: d.get("version") for k, d in versions.items()})
    f.history = "written by guidance.py " + dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"
    f.createDimension("time", nt); f.createDimension("y", ny); f.createDimension("x", nx)
    tv = f.createVariable("time", "f8", ("time",))
    tv[:] = [(v - cycle).total_seconds() / 3600 for v in valid]
    tv.units = f"hours since {cycle:%Y-%m-%d %H:%M:%S}"; tv.standard_name = "time"; tv.long_name = "valid time"
    fp = f.createVariable("forecast_period", "i2", ("time",))
    fp[:] = [fhr(cycle, v) for v in valid]; fp.units = "hours"; fp.long_name = "forecast hour (fHH) after the cycle"
    for nm, a, sn in (("lat", lat, "latitude"), ("lon", lon, "longitude")):
        x = f.createVariable(nm, "f4", ("y", "x")); x[:] = a.astype(np.float32)
        x.units = "degrees_north" if nm == "lat" else "degrees_east"; x.standard_name = sn

    def put(name, arr, long, units, fill, scale=None, extra=None):
        x = f.createVariable(name, arr.dtype.char, ("time", "y", "x"))
        x[:] = arr
        x.long_name, x.units, x._FillValue = long, units, fill
        x.coordinates = "lat lon"
        if scale:
            x.scale_factor = scale
        for k, val in (extra or {}).items():
            setattr(x, k, val)

    b, s = np.int8(-1), np.int16(-32768)
    put("pop1h", pop, "chance of >= 0.1 mm in the hour (% of members)", "percent", b)
    for c in TYPES:
        put(f"ptype_prob_{c}", pt[c], f"LocalRAB-PT probability of {c} if precipitation falls (mean over wet members)", "percent", b)
    put("ptype_most_likely", ml, "LocalRAB-PT most likely type where any member is wet", "1", b,
        extra=dict(flag_values=np.array([0, 1, 2, 3, 4], np.int8), flag_meanings="none rain snow sleet freezing_rain"))
    put("ptype_member_agreement", agree, "% of wet members whose own most likely type matches the ensemble's", "percent", b)
    put("qpf1h", qpf, "ensemble-mean 1-h precipitation", "mm", s, 0.01)
    put("snow1h", snow, "LocalRAB-PT ensemble-mean accumulating snow in the hour (Kuchera ratio, less melting on warm ground; "
        "sums to the snow_acc map)", "in", s, 0.001)
    put("ice1h", ice, "LocalRAB-PT ensemble-mean radial ice accretion in the hour (simplified FRAM: 0.6 x freezing-rain "
        "liquid where T2m <= 0 C; sums to the ice map)", "in", s, 0.001)
    put("sleet1h", sleet, "LocalRAB-PT ensemble-mean sleet (ice pellets) in the hour, liquid equivalent "
        "(precipitation x sleet probability)", "in", s, 0.001)
    put("gust", gust, "ensemble-mean surface wind gust (members' own GUST field)", "m s-1", s, 0.01)
    put("gust_p90", gust90, "90th percentile of the members' surface wind gust", "m s-1", s, 0.01)
    put("cloud_cover", cc, "LocalRAB-SKY ensemble-mean total cloud cover", "percent", b)
    put("t2m_corrected", T, "LocalRAB-T MOS-corrected 2 m temperature, ensemble mean", "degC", s, 0.01)
    put("d2m_corrected", TD, "LocalRAB-T MOS-corrected 2 m dewpoint, ensemble mean", "degC", s, 0.01)
    put("t2m_corrected_p10", T10, "LocalRAB-T 10th percentile of members", "degC", s, 0.01)
    put("t2m_corrected_p90", T90, "LocalRAB-T 90th percentile of members", "degC", s, 0.01)
    f.close()
    os.replace(tmp, path)
    return os.path.getsize(path)


def nc_retention(folder, keep=NC_KEEP_CYCLES):
    """Newest file stays plain .nc (~11 MB); older cycles are gzipped (~3 MB, gunzip to read);
    only the newest `keep` cycles are kept (~35 MB in all)."""
    import gzip
    import shutil
    if not os.path.isdir(folder):
        return
    plain = sorted(p for p in os.listdir(folder) if p.startswith("localrab.") and p.endswith(".nc"))
    for p in plain[:-1]:
        src = os.path.join(folder, p)
        with open(src, "rb") as a, gzip.open(src + ".gz.tmp", "wb") as b:
            shutil.copyfileobj(a, b)
        os.replace(src + ".gz.tmp", src + ".gz")
        os.remove(src)
    allf = sorted((p for p in os.listdir(folder) if p.startswith("localrab.") and (p.endswith(".nc") or p.endswith(".nc.gz"))),
                  key=lambda p: p.split(".nc")[0])
    for p in allf[:-keep] if keep > 0 else []:
        os.remove(os.path.join(folder, p))


# ---- everything for one run --------------------------------------------------------------------
def write_products(odir, out_root, summary, tacc, names, valid, towns, lat, lon, cycle, versions, para=False, log=print):
    """Bulletins (odir/bulletins/<ICAO>.txt + all.txt), the town table (summary['guidance']) and the
    NetCDF (out_root/netcdf/localrab.YYYYMMDD.tHHz.nc). Each part is isolated."""
    g = dict(files={})
    try:                               # product documentation travels with every run (latest/docs.html)
        import shutil
        shutil.copyfile(os.path.join(HERE, "docs", "index.html"), os.path.join(odir, "docs.html"))
        g["files"]["docs"] = "docs.html"
    except Exception as e:
        log("guidance: docs copy failed:", repr(e))
    try:
        tab = town_table(tacc, names, valid, towns, cycle)
        g["towns"] = tab
        bd = os.path.join(odir, "bulletins")
        os.makedirs(bd, exist_ok=True)
        allb = []
        for pn, rows in tab.items():
            txt = bulletin(pn, rows, cycle, versions, len(names))
            fn = f"{STATIONS.get(pn, pn.replace(' ', '_'))}.txt"
            open(os.path.join(bd, fn), "w").write(txt)
            allb.append(txt)
        open(os.path.join(bd, "all.txt"), "w").write("\n\n".join(allb))
        g["files"]["bulletins"] = "bulletins/all.txt"
    except Exception as e:
        log("guidance: bulletins failed:", repr(e))
    try:
        nd = os.path.join(out_root, "netcdf")
        p = os.path.join(nd, f"localrab.{cycle:%Y%m%d}.t{cycle:%H}z.nc")
        size = write_netcdf(p, lat, lon, valid, cycle, tacc, names, versions, para)
        nc_retention(nd)
        g["files"]["netcdf"] = os.path.relpath(p, out_root)
        log(f"guidance: NetCDF -> {p} ({size / 1e6:.1f} MB)")
    except Exception as e:
        log("guidance: NetCDF failed:", repr(e))
    return g
