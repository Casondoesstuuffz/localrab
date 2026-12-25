#!/usr/bin/env python3
"""LocalRAB gridded run for the box in localrab.toml (from NTRAB, North Texas Rapid Analysis & Blend).

1. Finds the newest HRRR, RAP and RRFS runs on NOAA NOMADS and builds a time-lagged
   ensemble: latest HRRR, previous hourly HRRR, latest and previous 48-h HRRR
   (00/06/12/18Z), the newest 48-h RRFS (RRFS_MEMBER) and latest RAP. Only a North
   area box (localrab.toml) is kept (sources.py has the per-model download adapters).
   Failover: if HRRR is missing FAILOVER_AFTER runs in a row (retired, or a long
   outage), the ensemble is built from lagged RRFS runs instead; a missing RAP is
   replaced by another RRFS run. Counters live in <out>/source_state.json.
2. Runs the LocalRAB-PT precipitation-type model (v2, 2026-12-14: trained on HRRR f01
   forecasts at TX/OK/AR/LA ASOS stations + four soundings sites + storm reports;
   see training/RESULTS.md) at every wet grid point, hour and member.
3. Builds products and maps:
     simulated radar colored by LocalRAB-PT type (latest HRRR, animated)
     ensemble chance of snow/mix, sleet and freezing rain
     accumulating snow, Kuchera "falling snow", ice accretion, total precip
     lowest temperature and wind chill
     MRMS observed precip type right now + ASOS reports
     primary-town hourly type probabilities
Outputs: <out>/<run>/ and <out>/latest/ (index.html, PNGs, GIF, summary.json).
Products come from the targets/ registry (targets/ptype.py = precip type; EXPANSION.md 0.2;
targets/cloud.py = cloud cover: hourly ensemble-mean map + GIF, town timeline, summary["cloud"]).
Forecast log: <out>/fcstlog/<run>.npz, per-member town values + hourly fields and features
at the towns and a coarse grid (fcstlog.py; EXPANSION.md 0.1). Kept forever (~1 MB/run).

Guidance layer (guidance.py, 2026-12-14): every run is labeled by LocalRAB cycle (00/06/12/18Z) and
forecast hour ("LocalRAB 18Z (12 PM CST) f06, valid Mon 6 PM CST / 0000Z"); products LocalRAB-PT (type), LocalRAB-SKY (cloud) and LocalRAB-T
(targets/tmos.py, MOS-corrected 2 m T/Td/Tw); MOS-style town bulletins in <run>/bulletins/; one NetCDF per
cycle in <out>/netcdf/. --cycle-aligned makes the window f01-f36 of the cycle (proposed default).
--para runs a candidate LocalRAB-PT model into <out>/para/ beside production (CHANGELOG.md "Para mode").

Usage: run.py [--out DIR] [--hours 36] [--keep-days 3] [--source auto|hrrr|rrfs] [--no-rrfs-member]
              [--cycle-aligned] [--para [--ptype-model PATH]]
"""
import argparse, datetime as dt, gzip, io, json, os, shutil, sys, time, urllib.request, urllib.error
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import localrab_config as C  # LocalRAB: settings from localrab.toml
sys.path.insert(0, HERE)
from localrab_core import LEVS  # noqa: E402
import sources  # noqa: E402
import targets  # noqa: E402
import guidance  # noqa: E402
from targets.ptype import kuchera_ratio, wind_chill_f  # noqa: E402,F401  (moved to targets/ptype.py)
from fcstlog import FcstLog  # noqa: E402

BOX = dict(C.BOX)
POINTS = dict(C.POINTS)
HOME = C.HOME
UA = C.UA

# ---- data-source settings (HRRR/RAP retirement readiness) --------------------------------
RRFS_MEMBER = True      # add the newest 48-h RRFS run as an extra ensemble member
FAILOVER_AFTER = 2      # consecutive runs with HRRR (or RAP) missing before RRFS replaces it
STATE_FILE = "source_state.json"   # in the output folder: missing-run counters

ADAPTERS = sources.adapters(BOX)
RRFS_MAXFH = lambda run: 84 if run.hour % 6 == 0 else 18


def log(*a):
    print(dt.datetime.utcnow().strftime("%H:%M:%S"), *a, flush=True)


def loud(*a):
    log("!" * 72)
    log("!!!", *a)
    log("!" * 72)


def http(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(3 * (i + 1))
        except Exception:
            time.sleep(3 * (i + 1))
    return None


# ------------------------------------------------------------------ download
def idx_exists(model, run, fh):
    return sources.head_ok(ADAPTERS[model].url_idx(run, fh))


def latest_run(model, now, step=1, need_fh=1, back=10):
    t = now.replace(minute=0, second=0, microsecond=0)
    for k in range(back):
        run = t - dt.timedelta(hours=k)
        if run.hour % step:
            continue
        if idx_exists(model, run, need_fh):
            return run
    return None


def load_state(out_root):
    try:
        return json.load(open(os.path.join(out_root, STATE_FILE)))
    except Exception:
        return dict(hrrr_missing=0, rap_missing=0, failover=False)


def save_state(out_root, st):
    p = os.path.join(out_root, STATE_FILE)
    json.dump(st, open(p + ".tmp", "w"), indent=1)
    os.replace(p + ".tmp", p)


def rrfs_member(r, tag=""):
    return ("RRFS " + r.strftime("%HZ") + tag, "rrfs", r, RRFS_MAXFH(r))


def rrfs_ensemble(now):
    """RRFS-only time-lagged ensemble, the same shape as the HRRR one: newest 3-hourly
    CONUS run, the one before it, and the newest two 84-h runs (00/06/12/18Z)."""
    out = []
    r0 = latest_run("rrfs", now, step=3, back=16)
    if r0:
        out.append(rrfs_member(r0))
        out.append(rrfs_member(r0 - dt.timedelta(hours=3)))
    s0 = latest_run("rrfs", now, step=6, back=18)
    for s in [s0, s0 - dt.timedelta(hours=6) if s0 else None]:
        if s and all(s != m[2] for m in out):
            out.append(rrfs_member(s, " (84 h)"))
    return out


def members(now, source="auto", rrfs_extra=RRFS_MEMBER, state=None):
    """Time-lagged ensemble: list of (name, model, run, max_fh), and whether RRFS failover is on.

    source: auto  HRRR+RAP (+ RRFS member); RRFS takes over after FAILOVER_AFTER missing runs
            hrrr  HRRR+RAP only, never RRFS (the pre-2026-12 behavior)
            rrfs  RRFS-only ensemble (testing, or forcing the failover by hand)
    state:  counters from load_state(); updated in place (auto mode only)."""
    if source == "rrfs":
        return rrfs_ensemble(now), True
    out = []
    h0 = latest_run("hrrr", now)
    r0 = latest_run("rap", now)
    if state is not None and source == "auto":
        state["hrrr_missing"] = 0 if h0 else state.get("hrrr_missing", 0) + 1
        state["rap_missing"] = 0 if r0 else state.get("rap_missing", 0) + 1
        if state["hrrr_missing"] >= FAILOVER_AFTER:
            loud(f"HRRR MISSING FOR {state['hrrr_missing']} CONSECUTIVE RUNS: FAILOVER TO RRFS ENSEMBLE "
                 "(HRRR retired or NOMADS outage? check https://www.nco.ncep.noaa.gov/pmb/nwprod/prodstat/)")
            if not state.get("failover"):
                state["failover_since"] = now.isoformat(timespec="minutes") + "Z"
            state["failover"] = True
            ens = rrfs_ensemble(now)
            if r0:
                ens.append(("RAP " + r0.strftime("%HZ"), "rap", r0, 51 if r0.hour in (3, 9, 15, 21) else 21))
            return ens, True
        if state.get("failover"):
            loud("HRRR is back: failover to RRFS ended (on since %s)" % state.get("failover_since"))
        state["failover"] = False
        if not h0:
            loud(f"HRRR missing this run ({state['hrrr_missing']}/{FAILOVER_AFTER} before failover); "
                 "adding RRFS so the maps still have a grid")
            rrfs_extra = True
    if source == "hrrr":
        rrfs_extra = False
    if h0:
        out.append(("HRRR " + h0.strftime("%HZ"), "hrrr", h0, 48 if h0.hour % 6 == 0 else 18))
        h1 = h0 - dt.timedelta(hours=1)
        out.append(("HRRR " + h1.strftime("%HZ"), "hrrr", h1, 48 if h1.hour % 6 == 0 else 18))
    s0 = latest_run("hrrr", now, step=6, need_fh=1, back=14)
    for s in [s0, s0 - dt.timedelta(hours=6) if s0 else None]:
        if s and all(s != m[2] for m in out):
            out.append(("HRRR " + s.strftime("%HZ") + " (48 h)", "hrrr", s, 48))
    if rrfs_extra:
        s = latest_run("rrfs", now, step=6, back=18)
        if s:
            out.append(rrfs_member(s, " (48 h)")[:3] + (48,))
        else:
            log("RRFS member: no RRFS run found")
    if r0:
        out.append(("RAP " + r0.strftime("%HZ"), "rap", r0, 51 if r0.hour in (3, 9, 15, 21) else 21))
    elif state is not None and source == "auto" and state["rap_missing"] >= FAILOVER_AFTER:
        loud(f"RAP MISSING FOR {state['rap_missing']} CONSECUTIVE RUNS: RRFS run replaces the RAP member")
        r = latest_run("rrfs", now, step=3, back=16)
        if r and all(r != m[2] or m[1] != "rrfs" for m in out):
            out.append(rrfs_member(r, " (for RAP)"))
    return out, False


def fetch_member(cache, model, run, fhs):
    os.makedirs(cache, exist_ok=True)
    ad = ADAPTERS[model]
    got = {}
    for fh in fhs:
        p = ad.fetch(run, fh, os.path.join(cache, f"{model}_{run:%Y%m%d%H}_f{fh:02d}"))
        if p:
            got[fh] = p
    return got


# ------------------------------------------------------------------ decode
def decode(path):
    if path.endswith(".npz"):          # RRFS: already decoded and cropped by sources.RRFS
        return sources.load_npz(path)
    import eccodes as ec
    out, lat, lon = {}, None, None
    with open(path, "rb") as f:
        while True:
            g = ec.codes_grib_new_from_file(f)
            if g is None:
                break
            sn, lt, lv = ec.codes_get(g, "shortName"), ec.codes_get(g, "typeOfLevel"), ec.codes_get(g, "level")
            st = ec.codes_get(g, "stepRange")
            ni, nj = ec.codes_get(g, "Ni"), ec.codes_get(g, "Nj")
            v = ec.codes_get_values(g).reshape(nj, ni)
            v = np.where(v > 9e20, np.nan, v)
            if lat is None:
                lat = ec.codes_get_array(g, "latitudes").reshape(nj, ni)
                lon = ec.codes_get_array(g, "longitudes").reshape(nj, ni)
                lon = np.where(lon > 180, lon - 360, lon)
            out[(sn, lt, lv, st)] = v
            ec.codes_release(g)
    return out, lat, lon


def pick(d, sn, lt=None, lv=None, one_hour=False):
    best = None
    for (s, t, l, st), v in d.items():
        if s != sn or (lt and t != lt) or (lv is not None and l != lv):
            continue
        if one_hour:
            if "-" not in str(st):
                continue
            a, b = [int(x) for x in str(st).split("-")]
            if b - a != 1:
                continue
        best = v
    return best


def fields(d, fh):
    t2 = pick(d, "2t") - 273.15
    td2 = pick(d, "2d") - 273.15
    F = dict(t2=t2, td2=td2, ps=pick(d, "sp", "surface") / 100.0,
             pr=pick(d, "tp", one_hour=True),
             refc=pick(d, "refc"), u=pick(d, "10u"), v=pick(d, "10v"))
    if F["pr"] is None:
        F["pr"] = np.zeros_like(t2)
    for n in ("csnow", "cicep", "cfrzr", "crain"):
        F[n] = pick(d, n, "surface")
    for L in LEVS:
        T = pick(d, "t", "isobaricInhPa", L) - 273.15
        rh = pick(d, "r", "isobaricInhPa", L)
        if rh is None:
            dp = pick(d, "dpt", "isobaricInhPa", L)
            es = lambda x: 6.112 * np.exp(17.67 * x / (x + 243.5))
            rh = np.full_like(T, np.nan) if dp is None else np.minimum(100, 100 * es(dp - 273.15) / es(T))
        F[f"t{L}"], F[f"rh{L}"] = T, rh
    return F


def regrid_index(src_lat, src_lon, dst_lat, dst_lon):
    from scipy.spatial import cKDTree
    tree = cKDTree(np.column_stack([src_lat.ravel(), src_lon.ravel()]))
    _, i = tree.query(np.column_stack([dst_lat.ravel(), dst_lon.ravel()]))
    return i


# ------------------------------------------------------------------ run
def run(out_root, hours, keep_days, source="auto", rrfs_extra=RRFS_MEMBER, cycle_aligned=False,
        para=False, ptype_model=None):
    now = dt.datetime.utcnow()
    kw = {}
    if para:
        ptype_model = ptype_model or os.path.join(HERE, guidance.PARA["model"])
        kw["ptype"] = dict(model_path=ptype_model)
    tg = targets.enabled(**kw)         # targets/ registry; ptype first (radar frames, timeline)
    pt = tg[0]
    if para:
        missing = [f for f in pt.feats if f not in guidance_features()]
        if missing:
            loud(f"PARA: candidate {os.path.relpath(ptype_model, HERE)} needs features the runner does not make yet: "
                 f"{missing}. Needs: {guidance.PARA['needs']}")
            return 2
    sources.add_fields(targets.extra_fields(tg), targets.extra_rrfs(tg))
    state = load_state(out_root)
    mem, failover = members(now, source, rrfs_extra, state)
    if source == "auto":
        save_state(out_root, state)
    if not mem:
        log("no runs found"); return 1
    t0 = max(m[2] for m in mem)
    cyc = guidance.cycle_of(mem)
    if cycle_aligned:                  # standard lead times: f01..f<hours> of the cycle
        valid = [cyc + dt.timedelta(hours=h) for h in range(1, hours + 1)]
    else:                              # pre-2026-12-14 window: from one hour after the newest input
        valid = [t0 + dt.timedelta(hours=h) for h in range(1, hours + 1)]
    log(guidance.label(cyc) + f" f{guidance.fhr(cyc, valid[0]):02d}-f{guidance.fhr(cyc, valid[-1]):02d}"
        + (" (cycle-aligned)" if cycle_aligned else "") + (" PARA" if para else ""), "| newest input", t0)
    log("source:", source, "| failover:" if failover else "|", "RRFS" if failover else "HRRR",
        "| members:", [m[0] for m in mem], "valid", valid[0], "->", valid[-1])
    # para shares production's download cache (<out>/cache), so it costs no extra download
    cache = os.path.join(os.path.dirname(out_root) if para else out_root, "cache")
    tag = t0.strftime("%Y%m%d%H")
    odir = os.path.join(out_root, tag)
    os.makedirs(odir, exist_ok=True)

    grid = None
    acc = {}          # per member accumulators
    radar_frames = []
    home_rows = []
    radar_member = None
    rg_cache = {}     # regrid indices per source grid
    flog = None       # forecast log (fcstlog.py); False after a failure
    for name, mdl, r, maxfh in mem:
        fhs = [int((v - r).total_seconds() // 3600) for v in valid]
        fhs = [f for f in fhs if 1 <= f <= maxfh]
        files = fetch_member(os.path.join(cache, f"{mdl}_{r:%Y%m%d%H}"), mdl, r, fhs)
        log(name, f"{len(files)}/{len(fhs)} hours")
        if not files:
            continue
        A = None
        for fh, p in sorted(files.items()):
            d, lat, lon = decode(p)
            if grid is None and mdl in ("hrrr", "rrfs"):     # 3-km grid from the first HRRR/RRFS member
                grid = dict(lat=lat, lon=lon, src=mdl)
                for t in tg:
                    t.set_grid(lat, lon)
            if grid is None:
                continue
            F = fields(d, fh)
            for t in tg[1:]:
                guard(tg, t, "grib", lambda: F.update(t.grib(d, pick)))
            if lat.shape != grid["lat"].shape or not np.allclose(lat, grid["lat"]):
                gk = (mdl, lat.shape, float(lat[0, 0]), float(lon[0, 0]))
                if gk not in rg_cache:
                    rg_cache[gk] = regrid_index(lat, lon, grid["lat"], grid["lon"])
                ii = rg_cache[gk]
                F = {k: (None if v is None else v.ravel()[ii].reshape(grid["lat"].shape)) for k, v in F.items()}
            shp = F["t2"].shape
            if A is None:
                A = {t.name: t.new_acc(shp) for t in tg}
            vt = r + dt.timedelta(hours=fh)
            outs = {pt.name: pt.step(A[pt.name], F, vt)}
            for t in tg[1:]:
                guard(tg, t, "step", lambda: outs.__setitem__(t.name, t.step(A[t.name], F, vt)))
            if radar_member is None:
                radar_member = name
            if name == radar_member:
                o = outs[pt.name]
                radar_frames.append(dict(member=name, vt=vt, refc=o["refc"], P=o["P"], t2=F["t2"]))
            try:
                if flog is None:
                    flog = FcstLog(grid["lat"], grid["lon"], POINTS)
                flog.add(name, vt, F, tg)
            except Exception as e:
                log("forecast log (collect) failed:", repr(e)); flog = False
        if A:
            acc[name] = A
    if grid is None:
        log("no HRRR/RRFS grid"); return 1

    lat, lon = grid["lat"], grid["lon"]
    names = list(acc)
    tacc = {t.name: {n: acc[n][t.name] for n in names} for t in tg}
    prod = pt.product(tacc[pt.name], names)
    for t in tg[1:]:
        guard(tg, t, "product", lambda: prod.update(t.product(tacc[t.name], names)))

    # point output for every town
    def nearest(la, lo):
        j = np.argmin((lat - la) ** 2 + ((lon - lo) * np.cos(np.radians(la))) ** 2)
        return np.unravel_index(j, lat.shape)
    points = {}
    for pn, (la, lo) in POINTS.items():
        ij = nearest(la, lo)
        points[pn] = {k: round(float(v[ij]), 2) for k, v in prod.items()}
    hj = nearest(*POINTS[HOME])
    timeline = pt.timeline(tacc[pt.name], names, valid, hj)

    mrms = mrms_now(lat, lon)
    asos = asos_now()
    import maps
    versions = guidance.product_versions(ptype_model if para else None, para)
    info = dict(run=t0, members=names, valid=(valid[0], valid[-1]), cycle=cyc, versions=versions, para=para)
    files = maps.draw_all(odir, lat, lon, prod, radar_frames, timeline, mrms, asos, POINTS, HOME, info)
    summary = dict(run=t0.isoformat() + "Z", generated=now.isoformat(timespec="seconds") + "Z", members=names,
                   source=dict(mode=source, failover=failover, grid=grid["src"],
                               hrrr_missing=state.get("hrrr_missing", 0), rap_missing=state.get("rap_missing", 0)),
                   valid=[valid[0].isoformat() + "Z", valid[-1].isoformat() + "Z"], points=points,
                   home=HOME, timeline=timeline, files=files,
                   cycle=guidance.cycle_block(cyc, valid, mem, t0, cycle_aligned), products=versions, para=para)
    towns = {pn: nearest(la, lo) for pn, (la, lo) in POINTS.items()}
    for t in tg[1:]:
        if t.report:
            t0r = time.time()
            guard(tg, t, "report", lambda: summary.__setitem__(t.name, t.report(
                odir, lat, lon, tacc[t.name], names, valid, POINTS, HOME, towns, info)))
            log(f"{t.name} maps {time.time() - t0r:.1f} s")
    try:
        t0g = time.time()
        summary["guidance"] = guidance.write_products(odir, out_root, summary, tacc, names, valid, towns, lat, lon,
                                                      cyc, versions, para, log)
        log(f"guidance products {time.time() - t0g:.1f} s")
    except Exception as e:
        log("guidance products failed:", repr(e))
    json.dump(summary, open(os.path.join(odir, "summary.json"), "w"), indent=1)
    maps.write_index(odir, summary)
    latest = os.path.join(out_root, "latest")
    if os.path.islink(latest) or os.path.exists(latest):
        if os.path.islink(latest):
            os.unlink(latest)
        else:
            shutil.rmtree(latest)
    shutil.copytree(odir, latest)
    if flog:
        write_fcstlog(flog, out_root, tag, t0, now, mem, valid, tg, tacc, names, nearest,
                      ptype_model, dict(cycle=cyc.isoformat() + "Z", cycle_aligned=bool(cycle_aligned), para=bool(para),
                                        products={k: d.get("version") for k, d in versions.items()}))
    cleanup(out_root, keep_days)
    log("done ->", odir)
    log(HOME, json.dumps(points[HOME]))
    return 0


def guard(tg, t, where, fn):
    """Run fn() for a target after the first; on an exception log it and drop the target, so a new
    product never breaks the precip-type run."""
    try:
        fn()
        return True
    except Exception as e:
        log(f"target {t.name} failed in {where}: {e!r}; dropped from this run")
        if t in tg:
            tg.remove(t)
        return False


def guidance_features():
    """Feature names the runner can make today (ptype features_vec); a para candidate must use only these."""
    from localrab_core import features_vec
    z = np.zeros(1)
    return set(features_vec(z + 1000, z, z, {L: (z, z + 90) for L in LEVS}))


def write_fcstlog(flog, out_root, tag, t0, now, mem, valid, tg, tacc, names, nearest, model_path=None, extra=None):
    """<out>/fcstlog/<run>.npz: per-member town values + hourly fields/features at towns and a
    coarse grid. Failures are logged, never fatal."""
    try:
        pbm = {}
        for n in names:
            pm = {}
            for t in tg:
                pm.update(t.product({n: tacc[t.name][n]}, [n]))
            pbm[n] = {pn: {k: float(v[nearest(la, lo)]) for k, v in pm.items()} for pn, (la, lo) in POINTS.items()}
        path = os.path.join(out_root, "fcstlog", tag + ".npz")
        size = flog.save(path, t0, now, mem, valid, pbm, tg, model_path or os.path.join(HERE, "model", "localrab_ptype.pkl"),
                         extra)
        log(f"forecast log -> {path} ({size / 1e6:.2f} MB)")
    except Exception as e:
        log("forecast log failed:", repr(e))


def mrms_now(lat, lon):
    """MRMS surface precipitation type (PrecipFlag) right now, regridded to our grid."""
    b = http("https://mrms.ncep.noaa.gov/2D/PrecipFlag/MRMS_PrecipFlag.latest.grib2.gz")
    if not b:
        return None
    import eccodes as ec
    try:
        raw = gzip.decompress(b)
        g = ec.codes_new_from_message(raw)
        ni, nj = ec.codes_get(g, "Ni"), ec.codes_get(g, "Nj")
        la1, lo1 = ec.codes_get(g, "latitudeOfFirstGridPointInDegrees"), ec.codes_get(g, "longitudeOfFirstGridPointInDegrees")
        dla, dlo = ec.codes_get(g, "jDirectionIncrementInDegrees"), ec.codes_get(g, "iDirectionIncrementInDegrees")
        when = "%s %04dZ" % (ec.codes_get(g, "dataDate"), ec.codes_get(g, "dataTime"))
        v = ec.codes_get_values(g).reshape(nj, ni)
        ec.codes_release(g)
        lo1 = lo1 - 360 if lo1 > 180 else lo1
        jj = np.clip(np.round((la1 - lat) / dla).astype(int), 0, nj - 1)
        ii = np.clip(np.round((lon - lo1) / dlo).astype(int), 0, ni - 1)
        return dict(flag=v[jj, ii], when=when)
    except Exception as e:
        log("mrms failed", e)
        return None


def asos_now():
    """Current ASOS present weather in the box from the IEM (networks: localrab_config.ASOS_NETWORKS)."""
    rows = []
    for net in C.ASOS_NETWORKS:
        b = http(f"https://mesonet.agron.iastate.edu/api/1/currents.json?network={net}")
        if not b:
            continue
        for r in json.loads(b).get("data", []):
            la, lo = r.get("lat"), r.get("lon")
            if la is None or not (BOX["bottom"] <= la <= BOX["top"] and BOX["left"] <= lo <= BOX["right"]):
                continue
            rows.append(dict(id=r.get("station"), lat=la, lon=lo, tmpf=r.get("tmpf"),
                             wx=(r.get("wxcodes") or []) if isinstance(r.get("wxcodes"), list) else str(r.get("wxcodes") or "").split(),
                             valid=r.get("utc_valid") or r.get("local_valid")))
    return rows


def cleanup(out_root, keep_days):
    cut = dt.datetime.utcnow() - dt.timedelta(days=keep_days)
    for d in os.listdir(out_root):
        p = os.path.join(out_root, d)
        if len(d) == 10 and d.isdigit():
            if dt.datetime.strptime(d, "%Y%m%d%H") < cut:
                shutil.rmtree(p, ignore_errors=True)
    cache = os.path.join(out_root, "cache")
    if os.path.isdir(cache):
        for d in os.listdir(cache):
            try:
                t = dt.datetime.strptime(d.split("_")[1], "%Y%m%d%H")
                if t < dt.datetime.utcnow() - dt.timedelta(days=1):
                    shutil.rmtree(os.path.join(cache, d), ignore_errors=True)
            except Exception:
                pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(C.OUT))
    ap.add_argument("--hours", type=int, default=C.HOURS)
    ap.add_argument("--keep-days", type=int, default=C.KEEP_DAYS)
    ap.add_argument("--source", choices=("auto", "hrrr", "rrfs"), default="auto",
                    help="auto: HRRR+RAP(+RRFS member), RRFS failover; hrrr: no RRFS; rrfs: RRFS-only ensemble")
    ap.add_argument("--rrfs-member", dest="rrfs_member", action=argparse.BooleanOptionalAction,
                    default=RRFS_MEMBER, help="add the newest 48-h RRFS run as a member (default %(default)s)")
    ap.add_argument("--cycle-aligned", action="store_true",
                    help="valid hours = f01..f<hours> of the LocalRAB cycle (default: from one hour after the newest input)")
    ap.add_argument("--para", action="store_true",
                    help="parallel run of the candidate LocalRAB-PT (guidance.PARA) into <out>/para; production untouched")
    ap.add_argument("--ptype-model", help="model file for --para (default guidance.PARA['model'])")
    a = ap.parse_args()
    out = os.path.join(a.out, "para") if a.para else a.out
    os.makedirs(out, exist_ok=True)
    sys.exit(run(out, a.hours, a.keep_days, a.source, a.rrfs_member, a.cycle_aligned, a.para,
                 os.path.abspath(a.ptype_model) if a.ptype_model else None))
