#!/bin/bash
# LocalRAB setup: makes .venv, installs the pinned packages, cuts the map files for the area in
# localrab.toml, finds weather stations, then makes a short test run on a tiny box around your primary town.
#
#   ./setup.sh               everything (the test run downloads ~20-60 MB and takes a few minutes)
#   ./setup.sh --no-test     skip the test run
#   ./setup.sh --grid        also install pyarrow and fetch the power-grid layers (~100 MB download, once)
#   PYTHON=/path/to/python3 ./setup.sh     use a specific Python (3.9 to 3.13)
set -eu
D="$(cd "$(dirname "$0")" && pwd)"
cd "$D"
TEST=1; GRID=0
for a in "$@"; do
  case "$a" in --no-test) TEST=0 ;; --grid) GRID=1 ;; *) echo "unknown option $a"; exit 2 ;; esac
done

pick_python() {
  if [ -n "${PYTHON:-}" ]; then echo "$PYTHON"; return; fi
  for p in python3.12 python3.11 python3.10 python3.13 python3.9 python3; do
    if command -v "$p" >/dev/null 2>&1; then
      if "$p" -c 'import sys; sys.exit(0 if (3, 9) <= sys.version_info[:2] <= (3, 13) else 1)' 2>/dev/null; then
        command -v "$p"; return
      fi
    fi
  done
}
PY0="$(pick_python)"
[ -n "$PY0" ] || { echo "setup: need Python 3.9 to 3.13 (python3 --version)"; exit 1; }
echo "setup: using $PY0 ($("$PY0" -V 2>&1))"

if [ ! -x .venv/bin/python ]; then
  "$PY0" -m venv .venv
fi
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -r requirements.txt
echo "setup: packages installed"
.venv/bin/python -c "import eccodes, numpy, scipy, sklearn, matplotlib; print('setup: eccodes', eccodes.codes_get_api_version())"

.venv/bin/python localrab_config.py || { echo "setup: fix localrab.toml (problems above), then run ./setup.sh again"; exit 1; }
.venv/bin/python tools/make_geo.py
.venv/bin/python tools/find_stations.py || echo "setup: station search failed (no internet?); bulletins still work"

if [ "$GRID" = 1 ]; then
  .venv/bin/python -m pip install -q -r requirements-grid.txt
  .venv/bin/python tools/fetch_grid.py
fi

if [ "$TEST" = 1 ]; then
  echo "setup: test run on a ~1 degree box around the primary town, 3 forecast hours (output-test/)"
  .venv/bin/python - <<'EOF'
import localrab_config as C
la, lo = C.POINTS[C.HOME]
toml = f'''[area]
name = "{C.NAME} (setup test)"
top = {la + 0.5:.3f}
bottom = {la - 0.5:.3f}
left = {lo - 0.6:.3f}
right = {lo + 0.6:.3f}
timezone = "{C.TZ_NAME}"
primary_town = "{C.HOME}"

[[towns]]
name = "{C.HOME}"
lat = {la}
lon = {lo}
{f'asos = "{C.STATIONS[C.HOME]}"' if C.HOME in C.STATIONS else ""}

[loops]
enabled = ["rain_acc", "gust"]

[output]
dir = "output-test"
hours = 3
keep_days = 1
'''
open(".setup-test.toml", "w").write(toml)
EOF
  export LOCALRAB_CONFIG="$D/.setup-test.toml"
  mkdir -p output-test
  if .venv/bin/python run.py --hours 3 > output-test/run.log 2>&1; then
    .venv/bin/python loops.py >> output-test/run.log 2>&1 || true
    echo "setup: test run OK. Open output-test/latest/index.html to see it (log: output-test/run.log)"
  else
    echo "setup: TEST RUN FAILED; last lines of output-test/run.log:"; tail -25 output-test/run.log; exit 1
  fi
  unset LOCALRAB_CONFIG
fi

echo
echo "setup: done. Next:"
echo "  ./localrab.sh                      one full run (output in $(.venv/bin/python localrab_config.py --get output.dir))"
echo "  .venv/bin/python tools/schedule.py --write   cron line / systemd timer for one run per cycle"
