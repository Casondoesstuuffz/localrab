"""LocalRAB targets registry (EXPANSION.md step 0.2).

A target is one forecast product family (precip type now; later severe, thunder, fog, gusts,
heat/WBGT, freeze...). run.py loops over enabled() and the trainer is meant to loop over the
same list, so the features a model is trained on and the features it sees live come from one
place: the target's features().

Interface (targets/base.py, Target):
  name            short id, also the key of the target's accumulator and products
  kind            "classifier" or "quantile" (model type the trainer should build)
  fields          extra GRIB records beyond the base set in sources.VARS x sources.LEVELS,
                  as (VAR, level) filter-CGI names, e.g. ("GUST", "surface")
  features(cols)  dict of model features from a dict of model columns (grid or training rows)
  label(obs)      training label from an observation (METAR row / weather codes)
  new_acc(shape)  empty per-member accumulator
  step(A, F, vt)  one member-hour: update A from the decoded fields F; returns extras for the
                  caller (e.g. radar frames)
  product(acc, names)  ensemble products (2-D grids) from {member: accumulator}
  site_log(F, sites)   per-site values for the forecast log (output/fcstlog/)
Optional: rrfs (extra RRFS .idx regexes), grib(d, pick) (extra fields for F), set_grid(lat, lon),
  report(...) (maps + a summary.json block under the target's name; see targets/cloud.py).
Targets after the first are isolated in run.py: an exception there is logged and the target
dropped, so a new product can never break the precip-type run.
"""
from .base import Target  # noqa: F401
from .ptype import PType
from .cloud import Cloud
from .tmos import TMos
from .instab import Instab
from .hazards import Hazards

REGISTRY = {"ptype": PType, "cloud": Cloud, "tmos": TMos, "instab": Instab, "hazards": Hazards}
ENABLED = ["ptype", "cloud", "tmos", "instab", "hazards"]
# product names (guidance.PRODUCTS): ptype = LocalRAB-PT, cloud = LocalRAB-SKY, tmos = LocalRAB-T; instab = CAPE/CIN (loops.py);
# hazards = gust / wind / strong-echo share (loops.py: gust, wind chill, power-outage risk; added 2026-12-22)


def enabled(**kw):
    """Fresh instances of the enabled targets, in run order. kw: {target name: constructor kwargs},
    e.g. enabled(ptype=dict(model_path=...)) for the parallel run."""
    return [REGISTRY[n](**kw.get(n, {})) for n in ENABLED]


def extra_fields(targets):
    """Union of the targets' extra GRIB fields, in first-seen order."""
    out = []
    for t in targets:
        for f in t.fields:
            if f not in out:
                out.append(f)
    return out


def extra_rrfs(targets):
    """Union of the targets' extra RRFS .idx regexes: {file kind: [regex]}."""
    out = {}
    for t in targets:
        for k, pats in t.rrfs.items():
            out.setdefault(k, [])
            out[k] += [p for p in pats if p not in out[k]]
    return out
