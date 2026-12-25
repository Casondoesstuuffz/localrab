# Third-party data and software

LocalRAB's own code is MIT-licensed (see [`LICENSE`](LICENSE)). It ships or downloads the third-party material below, each
under its own terms. Please keep these credits when you share maps, loops or other output.
The credit for LocalRAB itself is in [Using the outputs on your website](README.md#using-the-outputs-on-your-website).

## Data the release downloads when it runs

| Source | What LocalRAB uses | Terms | Credit |
|---|---|---|---|
| NOAA / NCEP models: HRRR, RAP, RRFS, GFS | [`run.py`](run.py)/[`sources.py`](sources.py) (HRRR, RAP, RRFS) and [`jet.py`](jet.py) (GFS 250 mb wind), from [NOMADS](https://nomads.ncep.noaa.gov/). The same data are also on the NOAA Open Data Dissemination buckets on AWS, which this release does not use. | US government work, public domain in the US. NOMADS asks users not to overload it: keep to one run per cycle. | "Model data: NOAA/NCEP" |
| NOAA MRMS (Multi-Radar/Multi-Sensor) precipitation flag | [`run.py`](run.py) "observed type now" map, from [mrms.ncep.noaa.gov](https://mrms.ncep.noaa.gov/) | public domain | "MRMS: NOAA/NSSL and NCEP" |
| NOAA Storm Prediction Center convective outlooks | [`spc.py`](spc.py) (feeds the severe and power-outage indexes), from [spc.noaa.gov](https://www.spc.noaa.gov/products/outlook/) | public domain | "Outlooks: NOAA/NWS Storm Prediction Center" |
| ASOS surface observations, upper-air soundings, station lists | [`run.py`](run.py) (current observations), [`verify.py`](verify.py) (METARs, RAOBs) and [`tools/find_stations.py`](tools/find_stations.py), via the [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/) (Iowa State University) | The observations are NOAA/NWS/FAA public data. IEM serves them free of charge and asks for attribution and reasonable request rates. | "Observations via the Iowa Environmental Mesonet, Iowa State University" |
| HIFLD electric power transmission lines (optional) | [`tools/fetch_grid.py`](tools/fetch_grid.py) -> `geo/transmission.json` (lines of 69 kV and up, voltage only), from the `transmission-lines` layer of the [SeerAI HIFLD archive](https://source.coop/seerai/hifld) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) (the archive's stated license). Changes: cut to the forecast box, columns dropped, coordinates rounded. | "SeerAI, Inc. (2025). HIFLD Archive. https://source.coop/seerai/hifld (CC BY 4.0). Original data: Homeland Infrastructure Foundation-Level Data (HIFLD Open)." |
| HIFLD electric retail service territories (optional) | [`tools/fetch_grid.py`](tools/fetch_grid.py) -> `geo/utilities.json` (name and outline only), from the `electric-retail-service-territories` layer of the same archive | CC BY 4.0. Changes: cut to the box, outlines thinned to ~500 m, columns dropped. | same as above |

Nothing from HIFLD is shipped with LocalRAB: [`fetch_grid.py`](tools/fetch_grid.py) downloads it only when you run it ([`setup.sh --grid`](setup.sh)).
HIFLD Open closed in August 2025, so these layers are mostly 2020-2024 and may be out of date.

## Data shipped with LocalRAB

| File | Source | Terms | Credit |
|---|---|---|---|
| [`geo/national/counties_us.json`](geo/national/counties_us.json), [`geo/national/states_us.json`](geo/national/states_us.json), and the `geo/counties.json`, `geo/states.json`, `geo/us_states.json` cut from them | US Census Bureau cartographic boundary files `cb_2024_us_county_20m` and `cb_2024_us_state_20m` (2024, 1:20,000,000), converted to GeoJSON with coordinates rounded to 4 decimals | public domain (US government work) | "Boundaries: US Census Bureau" |
| [`model/localrab_ptype.pkl`](model/localrab_ptype.pkl) (LocalRAB-PT precipitation type), [`model/localrab_tmos_v1.pkl`](model/localrab_tmos_v1.pkl) (LocalRAB-T temperature MOS) | Trained by the LocalRAB authors on public data: NOAA HRRR forecasts, ASOS observations and RAOB soundings (via IEM), and NOAA storm reports, for Texas, Oklahoma, Arkansas and Louisiana | MIT, like the code (they are the authors' own work; the public-domain training data carry no restrictions) | not required |
| [`docs/index.html`](docs/index.html) | written by the LocalRAB authors | MIT | not required |

## Used for the original, not included or downloaded

| Source | How it was used | Terms | Citation |
|---|---|---|---|
| DOE / ORNL EAGLE-I recorded electricity outages, 2014-2025 | The power-outage index's levels were roughly checked against 42 past North Texas events (2022-2024 county outages). No EAGLE-I data are with LocalRAB, and the release never downloads any. | CC BY 4.0, attribution required (as stated for the dataset; the figshare API record returned no license field when checked on 2026-12-23) | Brelsford, C.; Tennille, S.; Myers, A.; Chinthavali, S.; Tansakul, V.; Denman, M.; et al. (2023). *The Environment for Analysis of Geo-Located Energy Information's Recorded Electricity Outages 2014-2025.* figshare. Dataset. https://doi.org/10.6084/m9.figshare.24237376.v4 |

## Python packages (installed by `setup.sh`, not shipped with LocalRAB)

From [`requirements.txt`](requirements.txt) (licenses from each package's metadata at the pinned version):

| Package | Version | License |
|---|---|---|
| scikit-learn | 1.6.1 | BSD-3-Clause |
| numpy | 2.0.2 (2.1.3 on Python 3.13) | BSD-3-Clause |
| scipy | 1.13.1 (1.14.1 on Python 3.13) | BSD-3-Clause |
| matplotlib | 3.9.4 | Matplotlib License (PSF-based, BSD-compatible) |
| pillow | 11.3.0 | MIT-CMU (HPND) |
| eccodes (Python bindings) | 2.50.1 | Apache-2.0 |
| eccodeslib (ecCodes library, ECMWF) | 2.43.0 | Apache-2.0 |
| findlibs | 0.1.2 | Apache-2.0 |
| joblib | 1.5.3 | BSD-3-Clause |
| threadpoolctl | 3.7.0 | BSD-3-Clause |
| tomli (Python < 3.11 only) | 2.2.1 | MIT |
| tzdata | 2026.6 | Apache-2.0 |

Pulled in by those: contourpy (BSD-3-Clause), cycler (BSD-3-Clause), fonttools (MIT), kiwisolver (BSD-3-Clause),
packaging (Apache-2.0 or BSD-2-Clause), pyparsing (MIT), python-dateutil (Apache-2.0 and BSD-3-Clause), six (MIT),
attrs (MIT), cffi (MIT), pycparser (BSD-3-Clause), importlib_resources and zipp (Apache-2.0 / MIT, Python 3.9 only),
eckitlib and fckitlib (ECMWF libraries bundled with eccodeslib, Apache-2.0).

From [`requirements-grid.txt`](requirements-grid.txt) (optional, only for [`tools/fetch_grid.py`](tools/fetch_grid.py)):

| Package | Version | License |
|---|---|---|
| pyarrow | 17.0.0 (18.1.0 on Python 3.13) | Apache-2.0 |

Package versions and licenses can change. `pip show <package>` in `.venv` gives the installed one.
