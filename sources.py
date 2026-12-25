"""LocalRAB data sources: one adapter per model, all producing the same cache files.

hrrr, rap  NOMADS filter CGI (filter_hrrr_2d.pl / filter_rap.pl): variables, levels and the
           forecast box are cut on the server; the cache file is a small GRIB2.
rrfs       No filter CGI exists for RRFS (filter_rrfs_* is 404), so the runner reads the
           .idx of two CONUS 3 km files, picks the records it needs, and downloads them
           with one HTTP/1.1 multi-range request per file (NOMADS over HTTP/2 breaks with
           curl exit 92; urllib only speaks HTTP/1.1). The records are full CONUS grids
           (~0.8-2 MB each), so they are cropped to the box and stored as .npz.
             rrfs.tHHz.2dfld.3km.fFFF.conus.grib2   REFC, PRES sfc, TMP/DPT 2 m, U/V 10 m,
                                                    APCP (1-h), CSNOW/CICEP/CFRZR/CRAIN
             rrfs.tHHz.prslev.3km.fFFF.conus.grib2  TMP/RH at 925/850/700 mb
           CONUS output every 3 h; 00/06/12/18Z run to f084, 03/09/15/21Z to f018.

Every adapter: url_idx(run, fh) -> URL whose existence means the hour is out;
fetch(run, fh, path_stem) -> path of a cache file that run.decode() reads, or None.
"""
import datetime as dt
import os
import re
import time
import urllib.error
import urllib.request

import numpy as np
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import localrab_config as C  # LocalRAB: settings from localrab.toml

UA = C.UA
NOMADS = "https://nomads.ncep.noaa.gov"
VARS = ["TMP", "DPT", "RH", "PRES", "APCP", "CSNOW", "CICEP", "CFRZR", "CRAIN", "REFC", "UGRD", "VGRD"]
LEVELS = ["2_m_above_ground", "10_m_above_ground", "surface", "entire_atmosphere", "925_mb", "850_mb", "700_mb"]
RRFS_BASE = f"{NOMADS}/pub/data/nccf/com/rrfs/prod"
HRRR_VARS, HRRR_LEVELS = [], []              # HRRR-only extras (add_fields, 2026-12-22): added to HRRR filter URLs only
RRFS_EXTRA = {"2dfld": [], "prslev": []}   # extra .idx regexes from targets (add_fields); "{fh}" = forecast hour


def add_fields(fields, rrfs=None):
    """Extra (VAR, level) filter-CGI records wanted by targets (targets.extra_fields()).
    rrfs: {"2dfld"|"prslev": [idx regex]} for RRFS (targets.extra_rrfs()); the target's grib()
    picks the new records into F. Cache files are keyed by model/run/hour, so a newly added field
    only shows up in hours fetched after the change. ptype adds nothing (byte-identical URLs)."""
    for kind, pats in (rrfs or {}).items():
        for p in pats:
            if p not in RRFS_EXTRA[kind]:
                RRFS_EXTRA[kind].append(p)
    for f in fields:
        v, lev = f[0], f[1]
        V, L = (HRRR_VARS, HRRR_LEVELS) if len(f) > 2 and f[2] == "hrrr" else (VARS, LEVELS)
        if v not in VARS + V:                   # a third item "hrrr" = HRRR only: the RAP filter CGI rejects the
            V.append(v)                         # whole request for a variable or level it lacks (HAIL, MXUPHL)
        if lev not in LEVELS + L:
            L.append(lev)


CROP_PAD = 0.0         # degrees kept around the box when cropping full-CONUS grids (0 = same map frame as HRRR)


def _get(url, headers=None, timeout=120, tries=3):
    """GET -> (status, headers, body); (404, None, None) for a missing file."""
    h = {"User-Agent": UA}
    h.update(headers or {})
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if "Range" in h and r.status != 206:
                    # the server ignored Range and is sending the whole (~0.5 GB) file
                    return r.status, r.headers, None
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, None, None
            time.sleep(3 * (i + 1))
        except Exception:
            time.sleep(3 * (i + 1))
    return None, None, None


def head_ok(url):
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status == 200
    except Exception:
        return False


# ------------------------------------------------------------------ HRRR / RAP (filter CGI)
class FilterCGI:
    ext = ".grib2"

    def __init__(self, name, box):
        self.name, self.box = name, box

    def url_idx(self, run, fh):
        d, h = run.strftime("%Y%m%d"), run.strftime("%H")
        if self.name == "hrrr":
            return f"{NOMADS}/pub/data/nccf/com/hrrr/prod/hrrr.{d}/conus/hrrr.t{h}z.wrfsfcf{fh:02d}.grib2.idx"
        return f"{NOMADS}/pub/data/nccf/com/rap/prod/rap.{d}/rap.t{h}z.awp130pgrbf{fh:02d}.grib2.idx"

    def url(self, run, fh):
        d, h = run.strftime("%Y%m%d"), run.strftime("%H")
        b = self.box
        hv, hl = (HRRR_VARS, HRRR_LEVELS) if self.name == "hrrr" else ([], [])
        q = "&".join([f"var_{v}=on" for v in VARS + hv] + [f"lev_{l}=on" for l in LEVELS + hl])
        box = f"subregion=&toplat={b['top']}&bottomlat={b['bottom']}&leftlon={b['left']}&rightlon={b['right']}"
        if self.name == "hrrr":
            return f"{NOMADS}/cgi-bin/filter_hrrr_2d.pl?dir=%2Fhrrr.{d}%2Fconus&file=hrrr.t{h}z.wrfsfcf{fh:02d}.grib2&{q}&{box}"
        return f"{NOMADS}/cgi-bin/filter_rap.pl?dir=%2Frap.{d}&file=rap.t{h}z.awp130pgrbf{fh:02d}.grib2&{q}&{box}"

    def fetch(self, run, fh, stem):
        p = stem + self.ext
        if os.path.exists(p):
            return p
        st, _, b = _get(self.url(run, fh), timeout=90)
        time.sleep(0.4)                         # be polite to NOMADS
        if not b or not b.startswith(b"GRIB"):
            return None
        open(p, "wb").write(b)
        return p


# ------------------------------------------------------------------ RRFS (.idx + byte ranges)
def parse_idx(text):
    """wgrib2 inventory -> list of (start, end_inclusive_or_None, var, level, timestr)."""
    rows = []
    for ln in text.splitlines():
        f = ln.split(":")
        if len(f) < 6:
            continue
        rows.append([int(f[1]), None, f[3], f[4], f[5]])
    for a, b in zip(rows, rows[1:]):
        a[1] = b[0] - 1
    return rows


def merge_ranges(rs):
    rs = sorted(rs)
    out = []
    for a, b in rs:
        if out and out[-1][1] is not None and a <= out[-1][1] + 1:
            out[-1][1] = b if b is None else max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def parse_multipart(headers, body):
    """Body of a 206 response -> list of byte strings, one per range."""
    ct = headers.get("Content-Type", "")
    if not ct.startswith("multipart/byteranges"):
        return [body]
    bnd = ("--" + ct.split("boundary=")[1].strip().strip('"')).encode()
    parts = []
    for chunk in body.split(bnd)[1:]:
        if chunk.startswith(b"--"):
            break
        head, _, data = chunk.partition(b"\r\n\r\n")
        parts.append(data[:-2] if data.endswith(b"\r\n") else data)
    return parts


class RRFS:
    ext = ".npz"

    def __init__(self, box):
        self.box = box

    def file_url(self, kind, run, fh):
        d, h = run.strftime("%Y%m%d"), run.strftime("%H")
        return f"{RRFS_BASE}/rrfs.{d}/{h}/rrfs.t{h}z.{kind}.3km.f{fh:03d}.conus.grib2"

    def url_idx(self, run, fh):
        return self.file_url("prslev", run, fh) + ".idx"

    @staticmethod
    def wanted(kind, fh):
        """Regexes (var:level:time) of the records needed from each file."""
        extra = [p.replace("{fh}", str(fh)) for p in RRFS_EXTRA[kind]]
        if kind == "prslev":
            return [rf"^(TMP|RH):{L} mb:" for L in (925, 850, 700)] + extra
        acc = f"{fh - 1}-{fh} hour acc"
        return extra + [r"^REFC:entire atmosphere", r"^PRES:surface:", r"^(TMP|DPT):2 m above ground:",
                r"^(UGRD|VGRD):10 m above ground:", rf"^APCP:surface:{acc}",
                r"^(CSNOW|CICEP|CFRZR|CRAIN):surface:"]

    def _records(self, kind, run, fh):
        url = self.file_url(kind, run, fh)
        st, _, idx = _get(url + ".idx", timeout=60)
        if not idx:
            return None
        pats = [re.compile(p) for p in self.wanted(kind, fh)]
        sel = [(r[0], r[1]) for r in parse_idx(idx.decode())
               if any(p.search(f"{r[2]}:{r[3]}:{r[4]}") for p in pats)]
        if not sel:
            return None
        rng = merge_ranges(sel)
        spec = ",".join(f"{a}-{'' if b is None else b}" for a, b in rng)
        st, hdr, body = _get(url, headers={"Range": "bytes=" + spec}, timeout=300)
        time.sleep(0.4)
        if not body:
            return None
        parts = parse_multipart(hdr, body)
        return b"".join(parts)

    def fetch(self, run, fh, stem):
        p = stem + self.ext
        if os.path.exists(p):
            return p
        blobs = []
        for kind in ("2dfld", "prslev"):
            b = self._records(kind, run, fh)
            if not b or not b.startswith(b"GRIB"):
                return None
            blobs.append(b)
        try:
            d, lat, lon = decode_crop(b"".join(blobs), self.box)
        except Exception:
            return None
        arrs = {"lat": lat, "lon": lon}
        for i, (k, v) in enumerate(d.items()):
            arrs[f"f{i}"] = v
        np.savez_compressed(p + ".part.npz", keys=np.array(["|".join(map(str, k)) for k in d]), **arrs)
        os.replace(p + ".part.npz", p)
        return p


def decode_crop(raw, box):
    """GRIB2 bytes (full-domain messages) -> ({(shortName, typeOfLevel, level, stepRange): 2-D}, lat, lon)
    cropped to the rows/columns that cover the box."""
    import eccodes as ec
    out, lat, lon, sl = {}, None, None, None
    pos = 0
    while True:
        k = raw.find(b"GRIB", pos)
        if k < 0:
            break
        n = int.from_bytes(raw[k + 8:k + 16], "big")          # GRIB2 total length
        g = ec.codes_new_from_message(raw[k:k + n])
        pos = k + n
        ni, nj = ec.codes_get(g, "Ni"), ec.codes_get(g, "Nj")
        if sl is None:
            la = ec.codes_get_array(g, "latitudes").reshape(nj, ni)
            lo = ec.codes_get_array(g, "longitudes").reshape(nj, ni)
            lo = np.where(lo > 180, lo - 360, lo)
            m = ((la >= box["bottom"] - CROP_PAD) & (la <= box["top"] + CROP_PAD) &
                 (lo >= box["left"] - CROP_PAD) & (lo <= box["right"] + CROP_PAD))
            jj, ii = np.where(m)
            sl = (slice(jj.min(), jj.max() + 1), slice(ii.min(), ii.max() + 1))
            lat, lon = la[sl], lo[sl]
        v = ec.codes_get_values(g).reshape(nj, ni)[sl]
        v = np.where(v > 9e20, np.nan, v)
        sn = ec.codes_get(g, "shortName")
        if sn == "unknown" and (ec.codes_get(g, "discipline"), ec.codes_get(g, "parameterCategory"),
                                ec.codes_get(g, "parameterNumber")) in ((0, 16, 5), (0, 16, 196)):
            sn = "refc"        # RRFS writes composite reflectivity as WMO 0/16/5, HRRR as local 0/16/196
        key = (sn, ec.codes_get(g, "typeOfLevel"), ec.codes_get(g, "level"), ec.codes_get(g, "stepRange"))
        out[key] = v.astype(np.float32)
        ec.codes_release(g)
    return out, lat, lon


def load_npz(path):
    z = np.load(path)
    d = {}
    for i, k in enumerate(z["keys"]):
        sn, lt, lv, st = str(k).split("|")
        d[(sn, lt, int(lv), st)] = z[f"f{i}"].astype(float)
    return d, z["lat"], z["lon"]


def adapters(box):
    return {"hrrr": FilterCGI("hrrr", box), "rap": FilterCGI("rap", box), "rrfs": RRFS(box)}
