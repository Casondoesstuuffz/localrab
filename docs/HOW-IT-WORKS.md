# How LocalRAB works

This page follows one forecast from NOAA's computers to the maps on your screen: what each step does, why, which file does
it, and where it is weak. For setup, see [`README.md`](../README.md). For changing things, see [`docs/CUSTOMIZE.md`](CUSTOMIZE.md). Every table, threshold
and score from the original North Texas setup is in [`docs/index.html`](index.html).

LocalRAB does **not** run a weather model. NOAA does that. LocalRAB downloads several of NOAA's forecasts for your area,
corrects some of them, compares them, and draws the result.

- [The short version](#the-short-version)
- [Step 1: read your settings](#step-1-read-your-settings)
- [Step 2: pick the forecasts to combine](#step-2-pick-the-forecasts-to-combine)
- [Step 3: download only what is needed](#step-3-download-only-what-is-needed)
- [Step 4: put everything on one grid](#step-4-put-everything-on-one-grid)
- [Step 5: work out the weather in each forecast](#step-5-work-out-the-weather-in-each-forecast)
- [Step 6: combine them into chances](#step-6-combine-them-into-chances)
- [Step 7: draw maps, loops and bulletins](#step-7-draw-maps-loops-and-bulletins)
- [Step 8: check past forecasts](#step-8-check-past-forecasts)
- [Step 9: tidy up](#step-9-tidy-up)
- [When something goes wrong](#when-something-goes-wrong)
- [What it is bad at](#what-it-is-bad-at)
- [Words used here](#words-used-here)

## The short version

```mermaid
flowchart TD
    A["Your settings<br/>localrab.toml"] --> B["Pick the newest NOAA runs<br/>HRRR, RRFS, RAP"]
    B --> C["Download your box only<br/>sources.py"]
    C --> D["Put all on one 3 km grid<br/>run.py"]
    D --> E["For each forecast and hour:<br/>type, temperature, hazards<br/>targets/"]
    E --> F["Combine into averages and chances<br/>targets/, guidance.py"]
    F --> G["Maps, web page, bulletins, data file<br/>maps.py, guidance.py"]
    F --> H["Animated loops<br/>combo.py, loops.py, jet.py"]
    E --> I["Forecast log<br/>fcstlog.py"]
    I --> J["Scores against airport reports<br/>verify.py"]
```

[`localrab.sh`](../localrab.sh) runs the scripts in this order: [`run.py`](../run.py), [`combo.py`](../combo.py), [`loops.py`](../loops.py), [`verify.py`](../verify.py), [`housekeep.py`](../housekeep.py). By default that
is four times a day, 2 hours 5 minutes after each **cycle** (00, 06, 12 and 18 UTC), because NOAA needs about that long to
publish a cycle's data.

## Step 1: read your settings

[`localrab_config.py`](../localrab_config.py) reads [`localrab.toml`](../localrab.toml) once and gives every other file the same box, towns, time zone and options. It
also checks them: the box must fit inside the area the HRRR model covers, and towns must be inside the box.

During setup, [`tools/make_geo.py`](../tools/make_geo.py) cuts county and state outlines for your box, and [`tools/find_stations.py`](../tools/find_stations.py) finds the
airport and weather-balloon stations nearby.

## Step 2: pick the forecasts to combine

One forecast can be wrong without any warning. Several that agree are more believable, and when they disagree, that is
useful too. A group like this is called an **ensemble**, and each forecast in it is a **member**.

LocalRAB uses a *time-lagged* ensemble: instead of paying for many model runs, it reuses runs that NOAA already made at
different times. A run that starts on schedule normally finds five:

| Member | Why it is there | Reaches |
|---|---|---|
| Newest HRRR, usually from 1 hour after the cycle | the freshest look at the weather | 18 hours |
| The cycle's own long HRRR (00/06/12/18 UTC) | covers the later hours | 48 hours |
| The long HRRR before that | an older opinion | 48 hours |
| Newest long RRFS | a different model, so different mistakes | 48 hours are used |
| Newest RAP | a coarser model that covers a wider area | usually 21 hours |

A run started an hour or so later finds a sixth, because there is another new hourly HRRR by then.

The short ones end early. In an on-time run most hours up to 19 have five members, hours 20 to 22 have four, and hours 23 to
36 have only three. **Later hours rest on fewer opinions.** `output/run.log` lists the members of every run.

If the HRRR is missing two runs in a row, [`run.py`](../run.py) switches to a set made mostly of RRFS runs, and says so in the log.

## Step 3: download only what is needed

A full model file is hundreds of megabytes. [`sources.py`](../sources.py) avoids that in two ways:

- **HRRR and RAP:** NOAA's [NOMADS](https://nomads.ncep.noaa.gov/) server cuts out the box and the fields before sending them.
- **RRFS:** the server can't cut it, so LocalRAB reads the file's index, downloads only the records it needs for the whole
  country, and crops them on your computer. That is why this member costs about the same whatever the size of your box.

The main fields are temperature, humidity and wind near the ground, pressure, hourly precipitation, simulated radar,
clouds, gusts, visibility, storm energy (CAPE), and temperature and humidity at three heights: 925, 850 and 700 mb, very
roughly 2,500, 5,000 and 10,000 feet above sea level. Downloads are kept in `output/cache/` for a while, so running again
doesn't fetch them twice.

## Step 4: put everything on one grid

The forecasts have to line up before they can be compared. LocalRAB uses the HRRR's grid, with a point about every 3 km
(2 miles). For a member on another grid, [`run.py`](../run.py) takes the nearest point. That makes nothing sharper: a 13 km RAP value is
still a 13 km value, just copied onto more points.

A town's forecast is the grid point nearest the latitude and longitude you gave, which may be a few miles from its airport.

## Step 5: work out the weather in each forecast

Each member is handled separately, hour by hour. The products live in [`targets/`](../targets).

### Precipitation type: rain, snow, sleet or freezing rain

Files: [`targets/ptype.py`](../targets/ptype.py), [`localrab_core.py`](../localrab_core.py), [`model/localrab_ptype.pkl`](../model/localrab_ptype.pkl)

What falls depends on the whole column of air, not just the temperature at the ground:

- cold all the way down: **snow**
- a warm layer aloft, then deep cold air: flakes melt and refreeze into **sleet**
- a warm layer aloft, then shallow cold air: rain that freezes on contact, **freezing rain**
- warm near the ground: **rain**

For every point with precipitation (at least 0.1 mm in the hour, or simulated radar of 15 dBZ), LocalRAB makes 12 numbers
from the member's own column:

| Inputs | What they describe |
|---|---|
| temperature, dewpoint and wet-bulb at the ground | how cold and dry the surface is; wet-bulb is the temperature after evaporation cools the air |
| temperature and wet-bulb at 925, 850 and 700 mb | the air above |
| the warmest of the four temperatures | is there a melting layer? |
| melting energy and refreezing energy | how strong the warm and cold layers are (the Bourgouin method) |

A trained model turns these into four chances that add up to 100 %. It is a set of small decision trees, each fixing some of
the last one's mistakes (*gradient boosting*). It learned from about 170,000 HRRR one-hour forecasts at 290 airports over 12
winters, matched with what each airport reported, plus weather-balloon soundings and storm reports.

### Snow and ice amounts

Simple formulas in [`targets/ptype.py`](../targets/ptype.py), using the chances above:

- **Falling snow** = precipitation × chance of snow × a snow ratio. The Kuchera ratio depends on the warmest
  layer: about 8 inches of snow per inch of water at 32 °F, 12 at 28 °F, 22 at 10 °F, and never more than 25.
- **Snow that sticks** = falling snow × a melting factor: all of it at 30 °F or colder, none at 35 °F or warmer.
- **Ice on branches and wires** = precipitation × chance of freezing rain × 0.6, only at 32 °F or colder.

### Temperature

Files: [`targets/tmos.py`](../targets/tmos.py), [`model/localrab_tmos_v1.pkl`](../model/localrab_tmos_v1.pkl)

Weather models have habits, such as being too warm on some kinds of mornings. Two more tree models predict the *error* in
temperature and dewpoint from the member's column, the place, the time of day and the season. That error is then taken out.
Forecasters call this idea MOS (model output statistics).

In tests on winters it had not seen, the average temperature error went from 1.46 to 1.36 °F: a small gain, not magic.

### Everything else

These are the NOAA models' own values, with no trained correction:

- [`targets/cloud.py`](../targets/cloud.py): low, middle, high and total cloud
- [`targets/instab.py`](../targets/instab.py): storm energy (CAPE) and the "cap" that can hold storms back (CIN)
- [`targets/hazards.py`](../targets/hazards.py): gusts, hail, rotating storms, lightning, visibility, cloud ceiling, road temperature and smoke

Not every model has every field: RAP has no hail, for example. Such a member simply isn't counted for that product.

## Step 6: combine them into chances

- **Averages:** temperature, wind and amounts are the average of the members that cover the hour. For run totals, hours that
  a short member doesn't cover are filled with the average of the others, so totals don't come out too low.
- **Chance of precipitation:** the share of members with at least 0.1 mm (0.004 in) in the hour.
- **Type:** averaged over only the members that have precipitation. "Snow 70 %" in a bulletin means *if something falls*,
  it is 70 % likely to be snow.
- **Agreement:** how many of those members pick the same type.
- **Range:** the 10th and 90th percentile temperatures. With so few members, these are close to the coldest and warmest.

**An example.** For one town and hour, 3 of 5 members have precipitation, and their chances of snow are 90, 80 and 40 %:

| | |
|---|---|
| Chance of precipitation | 3 of 5 = **60 %** |
| Snow, if anything falls | (90 + 80 + 40) ÷ 3 = **70 %** |
| Snow in that hour, overall | 60 % × 70 % = **42 %** |

With five members the chance of precipitation moves in steps of 20 %, and with three in steps of 33 %. Read it as "a bit more
than half", not as an exact number.

## Step 7: draw maps, loops and bulletins

- [`maps.py`](../maps.py) draws the maps and the web page. Names, colors and fonts come from [`theme.py`](../theme.py).
- [`guidance.py`](../guidance.py) writes a text bulletin for each town, plus one data file per cycle
  ([NetCDF](https://www.unidata.ucar.edu/software/netcdf/)) with the hourly grids for your own programs.
- [`combo.py`](../combo.py) makes the clouds and precipitation-type loop.
- [`loops.py`](../loops.py) makes up to 24 more, and [`jet.py`](../jet.py) draws the jet stream from NOAA's global GFS model.

**"Worth a look."** Each loop has a level it must reach in your box, such as gusts of 45 mph. If it does, `loops.json` marks
it `"relevant": true`. That is a filter to save you time, not a warning.

**Loops with their own rules.** These join several fields with hand-picked rules, so trust them least:

| Loop | How it decides |
|---|---|
| Severe (1 to 3) | the highest of damaging gusts with storms, hail, and rotating storms |
| Storm paths | follows areas where at least 30 % of members have strong echoes from hour to hour; the cone shows how far apart the members are |
| Power-outage risk (1 to 5) | the highest of four risks: ice with wind, gusts, storms (including the [Storm Prediction Center](https://www.spc.noaa.gov/) wind outlook, read by [`spc.py`](../spc.py)) and heavy wet snow |
| Road ice | ground or air at 32 °F or colder, with frost, precipitation or freezing rain |
| Fire weather | low humidity with gusts; it does not know how dry the grass is |

The outage levels were compared with 42 past weather days in North Texas. Close to half of the places flagged had less than 1 %
of customers lose power. A loop whose rules haven't been checked against real weather says "(experimental)" in its title.

## Step 8: check past forecasts

A forecast nobody checks can't be trusted, so every run saves what each member said ([`fcstlog.py`](../fcstlog.py)). Later runs of [`verify.py`](../verify.py)
compare it with airport reports from the [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/) and update
`output/verify/index.html`:

| Score | Meaning | Better |
|---|---|---|
| MAE | average size of the temperature error | lower |
| Bias | does it lean too warm (+) or too cold (−)? | near 0 |
| Brier score | how far the chances were from what happened | lower |
| POD | share of real events that were forecast | higher |
| FAR | share of forecast events that didn't happen | lower |

Automatic stations make mistakes too, so a doubtful report, such as snow in warm air with nothing nearby, is checked against
neighbors and weather balloons before it counts. The first scores come from a few hours at a few towns: **wait for several
weeks, and some real weather, before you believe them.**

## Step 9: tidy up

[`run.py`](../run.py) deletes run folders older than `keep_days` (3 by default). [`housekeep.py`](../housekeep.py) shrinks old images and logs. The forecast
logs are kept for good, because they are what you would need to measure or retrain LocalRAB later.

## When something goes wrong

- **A model run is late or missing:** the forecast is made with the members it has.
- **One product fails:** it is dropped from that run and written to `output/run.log`. The others carry on.
- **A loop or the scoring fails:** the maps and page are already finished, so they stay.
- **No HRRR or RRFS data at all:** there is no grid to work on, so no forecast is made and the last one stays up. Check its time.

## What it is bad at

- **Sleet.** Three heights are too few to see the thin layers that make it. It is almost never picked as the most likely type.
- **Freezing rain under a deep warm layer,** as in the February 2021 Texas storm. When NOAA's models miss the warm layer,
  LocalRAB does too.
- **Anywhere far from Texas, Oklahoma, Arkansas and Louisiana.** The trained parts have not been tested there.
- **High ground.** Where 925 or 850 mb is below the surface, the type model's inputs make no sense.
- **Exact storm positions.** The models can suggest storms in the area, not which street gets one.
- **Later hours.** The trained models learned from one-hour forecasts. Using them out to 36 hours, and on RAP and RRFS, is an
  assumption, not something that was proven.
- **Shared mistakes.** Three of the five members are the same model. If the HRRR is wrong, they can all agree and still be wrong.

This is why [`DISCLAIMER.md`](../DISCLAIMER.md) says not to use LocalRAB for safety decisions. Use the
[National Weather Service](https://www.weather.gov/).

## Words used here

| Word | Meaning |
|---|---|
| HRRR | NOAA's 3 km model, updated every hour |
| RAP | NOAA's 13 km model for North America, updated every hour |
| RRFS | NOAA's newer 3 km model |
| Cycle | the UTC time a forecast is named after: 00, 06, 12 or 18 |
| f06 | 6 hours after the cycle |
| UTC or Z | world time, used by weather services: 18Z is 18:00 UTC |
| mb | millibars, air pressure used as a height: lower means higher up |
| dBZ | strength of a radar echo: about 20 is light rain, 40 or more is heavy rain or a storm |
| CAPE | fuel for thunderstorms, in J/kg |
| ASOS | the automatic weather stations at airports |
