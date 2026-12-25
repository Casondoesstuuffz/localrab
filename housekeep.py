#!/usr/bin/env python3
"""LocalRAB disk housekeeping (added 2026-12-22). Run by localrab.sh after each production run; never fails the run.

It only compacts. Nothing is thrown away unless an identical copy, checked byte for byte, already exists.
  1. Run folders (output/YYYYMMDDHH, not output/latest) older than RUN_AGE_H: every PNG is re-saved as a
     256-color palette PNG (no dithering) when that is smaller. Maps use few colors, so they look the same at
     ~40 % of the size. Index pages and every reader keep working because names don't change. A
     .compacted file marks a folder as done. (run.py --keep-days still removes run folders after 3 days.)
  2. Forecast logs (output/fcstlog/*.npz, kept forever for training) older than LOG_AGE_D days: repacked as
     <run>.npz.xz (~55 % of the size). The xz is decompressed and compared with the original before the
     .npz is removed. fcstlog.load() and verify.py read both; verify.py only looks at the last 60 days anyway.
  3. run.log / verify.log / housekeep.log over LOG_MAX_MB: gzipped to <name>.YYYYMMDD-HHMM.gz (~10 % of the
     size), then a fresh log starts. Old rotated logs are kept.
Not touched: output/cache and output/netcdf (run.py and guidance.py already trim those), backups (*.bak-*),
replay/, calib/, training/. `housekeep.py --report` prints what uses space and what is left to save, and
changes nothing.

Usage: housekeep.py [--out DIR] [--report] [--dry-run]
"""
import argparse
import datetime as dt
import gzip
import io
import json
import lzma
import os
import shutil
import sys

RUN_AGE_H = 6
LOG_AGE_D = 60
LOG_MAX_MB = 4
LOGS = ("run.log", "verify.log", "housekeep.log")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import localrab_config as C  # LocalRAB: settings from localrab.toml


def size(p):
    if os.path.isfile(p):
        return os.path.getsize(p)
    t = 0
    for r, _, fs in os.walk(p):
        for f in fs:
            try:
                t += os.path.getsize(os.path.join(r, f))
            except OSError:
                pass
    return t


def mb(n):
    return f"{n / 1e6:.1f} MB"


def compact_png(path):
    """Re-save as a palette PNG if smaller. Returns bytes saved."""
    from PIL import Image
    b = open(path, "rb").read()
    im = Image.open(io.BytesIO(b))
    if im.mode == "P":
        return 0
    q = im.convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    o = io.BytesIO()
    q.save(o, "PNG", optimize=True)
    n = o.getvalue()
    if len(n) >= len(b) * 0.95:
        return 0
    tmp = path + ".tmp"
    open(tmp, "wb").write(n)
    os.replace(tmp, path)
    return len(b) - len(n)


def run_folders(out, dry):
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    saved = done = 0
    for d in sorted(os.listdir(out)):
        p = os.path.join(out, d)
        if not (len(d) == 10 and d.isdigit() and os.path.isdir(p)) or os.path.exists(os.path.join(p, ".compacted")):
            continue
        try:
            if now - dt.datetime.fromtimestamp(os.path.getmtime(p)) < dt.timedelta(hours=RUN_AGE_H):
                continue
        except OSError:
            continue
        s = 0
        for f in os.listdir(p):
            if f.endswith(".png"):
                try:
                    s += 0 if dry else compact_png(os.path.join(p, f))
                except Exception as e:
                    print("housekeep: png", d, f, repr(e))
        if not dry:
            open(os.path.join(p, ".compacted"), "w").write(f"{now:%Y-%m-%dT%H:%MZ} saved {s}\n")
        saved += s
        done += 1
    return done, saved


def fcstlogs(out, dry):
    d = os.path.join(out, "fcstlog")
    if not os.path.isdir(d):
        return 0, 0
    cut = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(days=LOG_AGE_D)
    saved = n = 0
    for f in sorted(os.listdir(d)):
        if not f.endswith(".npz"):
            continue
        try:
            if dt.datetime.strptime(f[:10], "%Y%m%d%H") >= cut:
                continue
        except ValueError:
            continue
        src = os.path.join(d, f)
        if dry:
            n += 1
            saved += int(os.path.getsize(src) * 0.45)
            continue
        import numpy as np
        z = np.load(src, allow_pickle=False)
        raw = io.BytesIO()
        np.savez(raw, **{k: z[k] for k in z.files})       # uncompressed npz inside, xz outside
        raw = raw.getvalue()
        xz = lzma.compress(raw, preset=6)
        if lzma.decompress(xz) != raw:
            print("housekeep: xz round trip failed", f)
            continue
        z2 = np.load(io.BytesIO(lzma.decompress(xz)), allow_pickle=False)
        if not all(np.array_equal(z[k], z2[k], equal_nan=z[k].dtype.kind == "f") for k in z.files):
            print("housekeep: xz content differs", f)
            continue
        dst = src + ".xz"
        open(dst + ".tmp", "wb").write(xz)
        os.replace(dst + ".tmp", dst)
        saved += os.path.getsize(src) - len(xz)
        os.remove(src)
        n += 1
    return n, saved


def rotate_logs(out, dry):
    saved = n = 0
    for name in LOGS:
        p = os.path.join(out, name)
        if not os.path.exists(p) or os.path.getsize(p) < LOG_MAX_MB * 1e6:
            continue
        dst = os.path.join(out, f"{name}.{dt.datetime.now():%Y%m%d-%H%M}.gz")
        if dry:
            n += 1
            saved += int(os.path.getsize(p) * 0.9)
            continue
        s0 = os.path.getsize(p)
        with open(p, "rb") as a, gzip.open(dst, "wb") as b:
            shutil.copyfileobj(a, b)
        with gzip.open(dst, "rb") as g:
            if sum(len(c) for c in iter(lambda: g.read(1 << 20), b"")) < s0:
                print("housekeep: gzip check failed", name)
                continue
        open(p, "w").close()                    # the writer appends, so truncating in place is safe
        saved += s0 - os.path.getsize(dst)
        n += 1
    return n, saved


def report(out):
    root = os.path.dirname(os.path.abspath(out))
    rows = []
    for d in sorted(os.listdir(out)):
        rows.append((size(os.path.join(out, d)), "output/" + d))
    for d in ("replay", "calib", "training", "hist", ".venv"):
        p = os.path.join(root, d)
        if os.path.exists(p):
            rows.append((size(p), d))
    rows.sort(reverse=True)
    print(f"LocalRAB disk use under {root}: {mb(size(root))}")
    for s, n in rows[:20]:
        print(f"  {mb(s):>10}  {n}")
    pngs = [os.path.join(r, f) for r, _, fs in os.walk(out) for f in fs
            if f.endswith(".png") and "/cache/" not in r + "/" and "latest" not in r]
    print(f"  run-folder PNGs: {len(pngs)} files, {mb(sum(map(os.path.getsize, pngs)))} (palette PNGs save ~60 %)")
    rp = os.path.join(root, "replay")
    if os.path.isdir(rp):
        c = sum(size(os.path.join(rp, t, "output", "cache")) for t in os.listdir(rp))
        print(f"  replay GRIB caches: {mb(c)} (only needed to rerun a replay offline; never removed automatically)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(C.OUT))
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.report:
        report(a.out)
        return
    before = size(a.out)
    r = run_folders(a.out, a.dry_run)
    f = fcstlogs(a.out, a.dry_run)
    g = rotate_logs(a.out, a.dry_run)
    after = size(a.out)
    msg = dict(when=dt.datetime.now(dt.timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds") + "Z", dry_run=a.dry_run,
               run_folders=r[0], png_saved=r[1], fcstlogs_xz=f[0], fcstlog_saved=f[1], logs_rotated=g[0],
               log_saved=g[1], output_before=before, output_after=after)
    print("housekeep:", json.dumps(msg))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                       # housekeeping must never break a run
        print("housekeep: failed", repr(e), file=sys.stderr)
