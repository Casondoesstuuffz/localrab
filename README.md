# LocalRAB

> [!IMPORTANT]
> **Built with AI.** Anthropic's Claude wrote much of LocalRAB's code and documentation. Expect bugs, and check
> anything that matters to you.

> [!WARNING]
> **Extremely experimental. Not an official forecast.** LocalRAB is a hobby project. Its statistical models were trained
> on Texas / Oklahoma / Arkansas / Louisiana data and have never been checked anywhere else. The *input* data are real
> NOAA model output and real observations, but everything LocalRAB computes from them is unofficial.
> Never use it for decisions about safety, property or travel: use the
> [National Weather Service](https://www.weather.gov/) and your local officials. See [DISCLAIMER.md](DISCLAIMER.md).

**A do-it-yourself, extremely experimental ensemble weather guidance system for one box of the US.**

Website: [casondoesstuuffz.github.io/localrab](https://casondoesstuuffz.github.io/localrab/), a quick tour with pictures.

LocalRAB (Local Rapid Analysis & Blend) runs for any box you pick in the lower 48 states. It grew out of NTRAB
(North Texas Rapid Analysis & Blend), a private setup for one area, made configurable so you can run it for yours.
Four times a day it takes a small time-lagged ensemble of NOAA's high-resolution models ([HRRR](https://www.nco.ncep.noaa.gov/pmb/products/hrrr/),
[RAP](https://www.nco.ncep.noaa.gov/pmb/products/rap/) and [RRFS](https://www.nco.ncep.noaa.gov/pmb/products/rrfs/), usually
five members) on the HRRR's 3 km grid, cut to your box, and makes:

- maps and a web page: simulated radar colored by precipitation type, chance of snow / sleet / freezing rain,
  snow and ice totals, temperature, wind chill, cloud cover, current MRMS precip type and ASOS reports;
- up to 25 animated loops (rain and snow totals, ice, gusts, wind chill, heat index, fog, hail, rotating storms,
  lightning, severe and fire-weather levels, road ice, flooding rain, flight categories, smoke, storm paths,
  a power-outage risk index, the jet stream, ...);
- [MOS](https://vlab.noaa.gov/web/mdl/mos)-style text bulletins for your towns, one NetCDF file per cycle, and a running verification page that scores
  past forecasts against airport (ASOS) observations.

| Wind gusts, starter North Texas area | Jet stream with your area boxed |
|---|---|
| ![Animated map of forecast wind gusts over North Texas](docs/img/sample_gust.gif) | ![Animated map of the jet stream over the US](docs/img/sample_jet.gif) |

*Two loops from a 12-hour test run, December 25, 2026, 12Z.*

**New here?** [`docs/HOW-IT-WORKS.md`](docs/HOW-IT-WORKS.md) explains step by step what LocalRAB does with NOAA's forecasts, and what it is bad at.

## Requirements

| | |
|---|---|
| Computer | Linux or macOS. On Windows, use [WSL](https://learn.microsoft.com/en-us/windows/wsl/install). It has been tested with 2 CPU cores and 3 GB of memory on 3-hour runs. |
| Python | [3.9 to 3.13](https://www.python.org/downloads/) |
| Python packages | listed in [`requirements.txt`](requirements.txt); [`./setup.sh`](setup.sh) installs them for you, in this folder only |
| Disk | about 1.5 GB (the packages are up to ~700 MB) |
| Internet | about 220 MB for setup, then up to several hundred MB per 36-hour run |
| Optional | [`requirements-grid.txt`](requirements-grid.txt), for power lines on the outage loop |

No account, API key or graphics card is needed.

## Quick start (5 steps)

> [!TIP]
> **Ask your AI agent of choice (such as Claude Code or Codex) to install it with your setup in mind.** Run the agent on
> the computer that will make the forecasts, change the parts in [brackets], and paste:
>
> ```text
> Install LocalRAB from https://github.com/Casondoesstuuffz/localrab on this computer.
>
> My setup:
> - Area: [about 100 miles around Tulsa, Oklahoma]
> - Main town: [Tulsa]. Other towns: [Broken Arrow, Muskogee, Bartlesville]
> - Computer: [an always-on Ubuntu mini PC with 8 GB of RAM]
> - Run it: [automatically, 4 times a day]
> - View it: [from other devices on my home network only]
>
> Read README.md and DISCLAIMER.md first. Check that this computer has a supported Python version and enough disk space.
> Then show me your plan and the localrab.toml settings you would use, and wait for my OK before you install anything.
> After that, run setup.sh and one short forecast (./localrab.sh --hours 3), check the logs for errors, and show me where
> to open the maps. Set up the schedule only once that works. Ask me before using sudo or changing my firewall, and
> don't make anything reachable from the internet.
> ```
>
> Agents make mistakes too: read the plan and the commands before you approve them.

First check the [requirements](#requirements).

1. **Download** it and go into the folder:
   ```bash
   git clone https://github.com/Casondoesstuuffz/localrab.git
   ```
   ```bash
   cd localrab
   ```
   No git? Use **Code → Download ZIP** on the GitHub page, unzip it and open that folder in a terminal.
2. **Pick your area:** open [`localrab.toml`](localrab.toml) and set `[area]` (`top`, `bottom`, `left`, `right`, `timezone`,
   `primary_town`) and your `[[towns]]` (name, lat, lon, optional `asos`). The starter file is the original
   North Texas box. See [Changing the area](#changing-the-area).
3. **Set up:** [`./setup.sh`](setup.sh) makes `.venv/`, installs pinned packages, cuts the county/state outlines for your box,
   finds ASOS and balloon stations, and makes a 3-hour test run on a tiny box around your primary town
   (a few minutes; output in `output-test/`).
4. **Run once:** [`./localrab.sh`](localrab.sh). A full 36-hour run takes ~5-20 minutes depending on the box and the machine.
   Open `output/latest/index.html` in a browser.
5. **Schedule it:** [`.venv/bin/python tools/schedule.py --write`](tools/schedule.py) prints a cron line and writes systemd units that run
   once per cycle (02:05, 08:05, 14:05, 20:05 UTC by default). See [Running it on a schedule](#running-it-on-a-schedule).

Optional: [`./setup.sh --no-test --grid`](setup.sh) adds power lines and utility areas to the outage loop (needs ~100 MB once),
and `[public_page] enabled = true` plus [`.venv/bin/python public_page.py`](public_page.py) serves the newest run on a small,
read-only web page.

## Changing the area

Everything area-specific is in [`localrab.toml`](localrab.toml). After editing `[area]` or `[[towns]]`:

```bash
.venv/bin/python localrab_config.py
```
```bash
./localrab.sh --prepare
```

The first checks the file: the box must be inside the HRRR CONUS grid (the lower 48 states, a little of
Canada and Mexico; not Alaska, Hawaii or Puerto Rico), towns must be inside the box, loop names must exist.
The second re-cuts the map outlines (`geo/counties.json`, `geo/states.json`, from the national Census files in
[`geo/national/`](geo/national)) and finds stations (`geo/stations.json`). [`localrab.sh`](localrab.sh) also re-cuts the maps by itself when it sees
the box changed.

Tips:
- **Size:** the original box is 3.2° x 4.5° (~170,000 km², ~350 x 500 km). Up to ~400,000 km² works;
  the checker refuses boxes over ~1,500,000 km². HRRR and RAP are cut on NOAA's server, so their downloads grow
  with the box; the RRFS member is read as full-CONUS records (~100-200 MB per run whatever the box).
- **Terrain:** the precip-type model uses temperatures at 925, 850 and 700 mb and assumes those levels are above
  the ground. That holds in the plains and the east, not in the high West (e.g. Denver, Salt Lake City), where
  the precip-type product will be wrong.
- **Towns:** a handful (5-15) works best; each gets a bulletin, a timeline and a map label. `asos` is the
  ICAO id of the nearest airport station (`KDAL`); leave it out and [`tools/find_stations.py`](tools/find_stations.py) picks the nearest
  one within 25 km.
- **Time zone:** `[area] timezone` is an [IANA name](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones) (`America/New_York`, `America/Denver`, ...). Times are shown
  in it next to UTC. LocalRAB cycles keep their UTC names (00/06/12/18Z).
- **Loops:** `[loops] enabled = ["all"]` or a list; `disabled = [...]` removes some. Switched-off loops are skipped
  before any frame is drawn; `jet` off also saves its ~4 MB GFS download.
- **Storm paths:** `[storm_path]` picks the towns with arrival times on the storm-path loop and the towns that
  mark it "worth a look".
- **Output:** `[output] dir` (relative or absolute), `hours` (default 36) and `keep_days`.

## Make it your own

Each tip has what to know first and a ready-to-paste prompt for an AI agent, in [`docs/CUSTOMIZE.md`](docs/CUSTOMIZE.md):

| Tip | In short |
|---|---|
| [Discord alerts](docs/CUSTOMIZE.md#discord-alerts) | post the loops worth a look to a channel after each run |
| [OpenClaw support](docs/CUSTOMIZE.md#openclaw-support) | ask your own assistant "is anything worth a look?" |
| [Your own website and theme](docs/CUSTOMIZE.md#your-own-website-and-theme) | your name, logo, colors or a dark style, all in [`theme.py`](theme.py) |
| [Phone and smart-home alerts](docs/CUSTOMIZE.md#phone-and-smart-home-alerts) | notifications with ntfy, loops on a Home Assistant dashboard |
| [Change what counts as "worth a look"](docs/CUSTOMIZE.md#change-what-counts-as-worth-a-look) | the levels were chosen for North Texas; set your own |
| [Add a new loop or map](docs/CUSTOMIZE.md#add-a-new-loop-or-map) | draw something LocalRAB doesn't show yet |
| [Retraining the model](docs/CUSTOMIZE.md#retraining-the-model) | fit the precipitation-type or temperature model to your region |
| [Fix a problem](docs/CUSTOMIZE.md#fix-a-problem) | have an agent read the logs and find the cause |
| [Update to a newer LocalRAB](docs/CUSTOMIZE.md#update-to-a-newer-localrab) | get new versions without losing your settings |

None of these add-ons ship with LocalRAB; the prompts are starting points.

## Using the outputs on your website

You can put LocalRAB's outputs (maps, loops, bulletins and data files) on your own website, with your own branding, colors
and theme. The site name, logo, colors and a dark style are settings in one file, [`theme.py`](theme.py): see
[Your own website and theme](docs/CUSTOMIZE.md#your-own-website-and-theme).

**You must credit CasonCWX, with a link to this repository, somewhere on the page that shows them.** For example:

```html
<p>Forecast graphics made with <a href="https://github.com/Casondoesstuuffz/localrab">LocalRAB</a> by CasonCWX</p>
```

- You can style the credit to match your site, as long as people can see it and the link works.
- The page LocalRAB makes (`output/latest/index.html`) already has this credit at the bottom. If you restyle or replace that
  page, keep the credit.
- Some data sources ask for their own credit too, such as the Iowa Environmental Mesonet for observations and SeerAI for the
  optional power lines. The wording is in [`THIRD_PARTY.md`](THIRD_PARTY.md).
- Please also say on the page that it is experimental and not an official forecast.

[`docs/CUSTOMIZE.md`](docs/CUSTOMIZE.md) also has a prompt for building your own page from the outputs.

## Running it on a schedule

[`tools/schedule.py --write`](tools/schedule.py) writes `systemd/localrab.service` and `systemd/localrab.timer` (and
`localrab-public.service` if the public page is on). As a user service, no root needed:

```bash
mkdir -p ~/.config/systemd/user && cp systemd/localrab* ~/.config/systemd/user/
```
```bash
systemctl --user daemon-reload && systemctl --user enable --now localrab.timer
```
```bash
loginctl enable-linger "$USER"
```

The last line keeps user timers running when you are logged out. Or use cron (times are UTC; `CRON_TZ=UTC`
works with cronie, otherwise convert to local time):

```
CRON_TZ=UTC
5 2,8,14,20 * * * /path/to/localrab/localrab.sh >/dev/null 2>&1
```

A cycle's model data is usually complete ~2 hours after the cycle; `[schedule] start_after_minutes` moves the
start. Logs: `output/run.log`, `verify.log`, `housekeep.log`.

## What is in the folder

| Path | What |
|---|---|
| [`localrab.toml`](localrab.toml) | all settings except the look |
| [`theme.py`](theme.py) | the look of the page, maps and loops: name, logo, colors, fonts |
| [`theme_apply.py`](theme_apply.py) | applies [`theme.py`](theme.py); run it to check your theme and see a preview |
| [`localrab_config.py`](localrab_config.py) | reads [`localrab.toml`](localrab.toml) for every module; [`python localrab_config.py`](localrab_config.py) checks it |
| [`localrab.sh`](localrab.sh) | one full run: [`run.py`](run.py), [`combo.py`](combo.py), [`loops.py`](loops.py), [`verify.py`](verify.py), [`housekeep.py`](housekeep.py) |
| [`run.py`](run.py), [`sources.py`](sources.py) | finds the newest model runs, downloads the box, builds the ensemble, makes the maps and page |
| [`targets/`](targets) | products: precip type (LocalRAB-PT), clouds (LocalRAB-SKY), MOS-corrected temperature (LocalRAB-T), instability, hazards |
| [`guidance.py`](guidance.py) | cycles and lead times, bulletins, the NetCDF file, product versions |
| [`loops.py`](loops.py), [`combo.py`](combo.py), [`jet.py`](jet.py), [`spc.py`](spc.py), [`maps.py`](maps.py) | loops and maps; SPC outlooks for the severe and outage indexes |
| [`verify.py`](verify.py), [`fcstlog.py`](fcstlog.py) | forecast logs and verification against ASOS |
| [`housekeep.py`](housekeep.py) | compacts old output (never deletes anything without an identical copy) |
| [`model/`](model) | trained models (scikit-learn 1.6.1 pickles; only load pickles you trust) |
| [`geo/`](geo) | map outlines ([`national/`](geo/national) = whole US), stations, optional grid layers |
| [`tools/`](tools) | [`make_geo.py`](tools/make_geo.py), [`find_stations.py`](tools/find_stations.py), [`fetch_grid.py`](tools/fetch_grid.py), [`schedule.py`](tools/schedule.py) |
| [`requirements.txt`](requirements.txt), [`requirements-grid.txt`](requirements-grid.txt) | the Python packages, with what each group is for |
| [`public_page.py`](public_page.py) | optional read-only web page |
| [`docs/HOW-IT-WORKS.md`](docs/HOW-IT-WORKS.md) | step-by-step explanation of the whole system |
| [`docs/CUSTOMIZE.md`](docs/CUSTOMIZE.md) | tips and AI prompts for changing LocalRAB |
| [`docs/index.html`](docs/index.html) | method description of the original North Texas setup (copied into each run as `docs.html`) |

Not included from the original: training code and data, the outage calibration data, replays, a private
report app and anything tied to one household (home feeds, phone alerts, chat notifications). [Make it your own](#make-it-your-own) has tips for building your own.

## Data sources and their terms

Full list with every source's terms, the credit it needs, and the Python package licenses: [THIRD_PARTY.md](THIRD_PARTY.md).

| Data | From | Terms |
|---|---|---|
| HRRR, RAP, RRFS, GFS model output | NOAA/NCEP via [NOMADS](https://nomads.ncep.noaa.gov/) | US government work, public domain. NOMADS limits heavy use: don't run more often than the cycles, keep the default delays. |
| MRMS precipitation type | NOAA/NCEP [MRMS](https://mrms.ncep.noaa.gov/) | public domain |
| SPC convective outlooks | NOAA [Storm Prediction Center](https://www.spc.noaa.gov/) | public domain |
| ASOS observations, upper-air soundings, station lists | [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/) (Iowa State University), from NOAA/FAA/NWS data | free to use; IEM asks for attribution and reasonable request rates |
| County and state outlines | US Census Bureau [cartographic boundary files](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html), 2024, 1:20M | public domain |
| Transmission lines, utility service territories (optional) | HIFLD Open archive, mirrored by SeerAI on [Source Cooperative](https://source.coop/seerai/hifld) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); cite "SeerAI, Inc. (2025). HIFLD Archive." [`tools/fetch_grid.py`](tools/fetch_grid.py) cuts and thins it. Data mostly 2020-2024. |
| Power-outage history (not included) | ORNL [EAGLE-I](https://doi.org/10.6084/m9.figshare.24237376.v4), published on figshare | used only to roughly tune the outage index in the original; see that dataset's own license |

The trained models ([`model/`](model)) were fitted to IEM ASOS/RAOB archives and NOAA HRRR forecasts for TX/OK/AR/LA.

## Troubleshooting

- `ERROR: area ... outside the HRRR CONUS grid`: move or shrink the box.
- No members found: NOMADS was slow or a run was late. The next scheduled run catches up; `output/run.log` says
  which member was missing. If HRRR goes missing for two runs in a row, LocalRAB switches to RRFS members.
- [`eccodes`](https://github.com/ecmwf/eccodes-python) import errors: re-run [`./setup.sh`](setup.sh); the `eccodeslib` wheel carries the library on Linux x86-64 / arm64
  and macOS.
- A loop is missing: it was switched off, nothing passed its floor (some loops are only made when relevant), or
  its input is not in the models; `output/run.log` lists every loop with its peak.

## License

Code and trained models: MIT (see [`LICENSE`](LICENSE)). Outputs shown on a website: credit CasonCWX with a link to this repository, see
[Using the outputs on your website](#using-the-outputs-on-your-website). Data and Python packages keep their own terms: see [THIRD_PARTY.md](THIRD_PARTY.md).
