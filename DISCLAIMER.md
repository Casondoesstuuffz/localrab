# Disclaimer

LocalRAB is **extremely experimental** hobby software. It is **not an official forecast** and is not affiliated
with, reviewed by or endorsed by NOAA, the National Weather Service or any other agency.

- It was built with a lot of help from AI (Anthropic's Claude wrote much of the code and documentation). It has
  known and unknown bugs.
- The **raw inputs are real data**: NOAA model output (HRRR, RAP, RRFS, GFS), NOAA MRMS and SPC products, and
  real ASOS and upper-air observations. Everything LocalRAB derives from them (probabilities, indexes, loops,
  bulletins, "worth a look" flags) is its own unofficial, unverified guess.
- Its statistical models were trained on Texas, Oklahoma, Arkansas and Louisiana data. Elsewhere their skill is
  unknown, and in high terrain the precipitation-type model is wrong by design.
- The power-outage index is a rough experiment loosely checked against 42 past North Texas events. It is not a
  utility forecast.
- Model data can be late or missing; then a run is incomplete or does not happen.

**Do not use LocalRAB for any decision about life, safety, property or travel.** For that, use the
[National Weather Service](https://www.weather.gov/), NOAA Weather Radio, and your local emergency officials.

The software is provided "as is", without warranty of any kind (see [`LICENSE`](LICENSE)).
