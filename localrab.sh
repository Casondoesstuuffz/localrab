#!/bin/bash
# Run one LocalRAB forecast. Settings: localrab.toml.
#   ./localrab.sh               full run: fetch + products (run.py), merged cloud/type loop (combo.py),
#                            hazard loops (loops.py), verification (verify.py), disk housekeeping (housekeep.py)
#   ./localrab.sh --prepare     only re-cut the map files and find stations for the area (after editing [area]/[[towns]])
#   ./localrab.sh --hours 6     extra arguments go to run.py (see .venv/bin/python run.py --help)
# Logs: <output>/run.log, verify.log, housekeep.log. A failed loop or verification never fails the run.
set -u
D="$(cd "$(dirname "$0")" && pwd)"
PY="$D/.venv/bin/python"
[ -x "$PY" ] || { echo "no .venv: run ./setup.sh first"; exit 2; }
"$PY" "$D/localrab_config.py" >/dev/null || { "$PY" "$D/localrab_config.py"; exit 2; }
OUT="$("$PY" "$D/localrab_config.py" --get output.dir)"
mkdir -p "$OUT"

prepare() {
  "$PY" "$D/tools/make_geo.py" && "$PY" "$D/tools/find_stations.py"
}
if [ "${1:-}" = "--prepare" ]; then prepare; exit $?; fi
# re-cut the maps automatically when the box changed since the last prepare
"$PY" - "$D" <<'EOF' || prepare >> "$OUT/run.log" 2>&1
import json, os, sys
sys.path.insert(0, sys.argv[1]); import localrab_config as C
p = os.path.join(sys.argv[1], "geo", "area_stamp.json")
sys.exit(0 if os.path.exists(p) and json.load(open(p)).get("box") == C.BOX else 1)
EOF

"$PY" "$D/run.py" --cycle-aligned "$@" >> "$OUT/run.log" 2>&1
rc=$?
case " $* " in *" --para "*) ;; *)
  "$PY" "$D/combo.py" >> "$OUT/run.log" 2>&1 || true
  "$PY" "$D/loops.py" >> "$OUT/run.log" 2>&1 || true
  "$PY" "$D/verify.py" >> "$OUT/verify.log" 2>&1 || true
  "$PY" "$D/housekeep.py" >> "$OUT/housekeep.log" 2>&1 || true ;;
esac
exit $rc
