# Make LocalRAB your own

Ideas for changing LocalRAB, each with what to know first and a prompt for an AI agent such as
[Claude Code](https://code.claude.com/docs/en/overview) or [Codex](https://github.com/openai/codex). Run the agent inside
your `localrab` folder and change the parts in [brackets]. You can do all of this by hand too; every file is linked.

New to LocalRAB? Read [`docs/HOW-IT-WORKS.md`](HOW-IT-WORKS.md) first.

- [Before you start](#before-you-start)
- [Discord alerts](#discord-alerts)
- [OpenClaw support](#openclaw-support)
- [Your own website and theme](#your-own-website-and-theme)
- [Phone and smart-home alerts](#phone-and-smart-home-alerts)
- [Change what counts as "worth a look"](#change-what-counts-as-worth-a-look)
- [Add a new loop or map](#add-a-new-loop-or-map)
- [Retraining the model](#retraining-the-model)
- [Fix a problem](#fix-a-problem)
- [Update to a newer LocalRAB](#update-to-a-newer-localrab)

None of these add-ons ship with LocalRAB. The prompts are starting points and have not been tried with every agent.

## Before you start

- **Save your work.** Commit your changes (`git add -A && git commit -m "my setup"`) before an agent edits anything, so you
  can undo it.
- **Keep passwords out of the folder's history.** Webhook addresses, bot tokens and API keys go in environment variables
  or a file that [`.gitignore`](../.gitignore) lists, never in the code, [`localrab.toml`](../localrab.toml) or a public copy.
- **Agents make mistakes.** Read the plan and the commands before you approve them.
- **It is still experimental.** An alert from LocalRAB is not an official warning. Keep
  [NOAA Weather Radio or Wireless Emergency Alerts](https://www.weather.gov/wrn/) as your real alerts. See [`DISCLAIMER.md`](../DISCLAIMER.md).

**Where the results are.** After each run, everything is in `output/latest/`:

| File | What an add-on can use it for |
|---|---|
| `loops.json` | One entry per loop under `loops`: `file` (the GIF), `peak` and `unit`, `line` (a ready-made one-line caption) and `relevant` (`true` = worth a look). `order` lists the loops, most important first. Written by [`loops.py`](../loops.py). |
| `summary.json` | The cycle, the models used, hourly town forecasts and product versions. Written by [`run.py`](../run.py). |
| `bulletins/*.txt` | One text forecast per town. Written by [`guidance.py`](../guidance.py). |
| `*.gif`, `*.png` | The loops and maps |

[`localrab.sh`](../localrab.sh) is the place to start an add-on: put it last, after the other steps, so a failure can't stop a forecast.

## Discord alerts

Post the loops worth a look to a Discord channel after each run. The simplest way is a
[webhook](https://docs.discord.com/developers/resources/webhook): it only posts, and needs no bot.

```text
Add Discord alerts to this LocalRAB folder. Read README.md and docs/CUSTOMIZE.md first.

- Write notify_discord.py. After each run it reads output/latest/loops.json and posts the loops marked "relevant" to a
  Discord webhook, in the file's order: the "line" text plus the GIF, at most [4] loops per message.
- Take the webhook address from the environment variable LOCALRAB_DISCORD_WEBHOOK. Never print it, log it or save it in a
  file that git tracks. Tell me how to set it for both manual and scheduled runs.
- Don't post the same run twice, and post nothing when no loop is relevant. Respect Discord's file-size and rate limits.
- Turn off @everyone and other mentions. Start each message with "Experimental, not an official forecast".
- Run it at the end of localrab.sh so that a failure never fails the forecast.
- Add a --dry-run option that prints the message without sending it, and show me its output before you send a real one.
```

## OpenClaw support

[OpenClaw](https://github.com/openclaw/openclaw) is a separate, self-hosted AI assistant you can talk to from chat apps.
A [skill](https://docs.openclaw.ai/tools/skills) can teach it to read your forecasts, and its own
[Discord channel](https://docs.openclaw.ai/channels/discord) and [scheduled jobs](https://docs.openclaw.ai/automation/cron-jobs)
can send them. It can run commands on your computer, so read its
[security guide](https://docs.openclaw.ai/gateway/security) first.

```text
Make an OpenClaw skill for this LocalRAB folder. Read README.md and docs/CUSTOMIZE.md here, and
https://docs.openclaw.ai/tools/skills for the current skill format.

- The skill only reads: output/latest/loops.json, summary.json, bulletins/ and the GIFs. It must not change settings,
  delete files or start a forecast run.
- It should answer: "what's the forecast for [Tulsa]?", "is anything worth a look?" and "send me the [wind gust] loop".
- Every answer gives the cycle and time of the run, says if the newest run is more than [8] hours old, and says that it is
  experimental and not an official forecast.
- It never makes up a value: if a file or a town is missing, it says so.
- Show me the SKILL.md before you install it, then test it with those three questions.
- Optional: a scheduled job that sends me a summary at [7 AM], only when a loop is worth a look.
```

## Your own website and theme

You can show the maps, loops and bulletins on your own site with your own name, logo and colors. **You must credit @CasonWX
with a link to the LocalRAB repository somewhere on the page**; see
[Using the outputs on your website](../README.md#using-the-outputs-on-your-website).

### The quick way: theme.py

[`theme.py`](../theme.py) sets the look of LocalRAB's own page, maps and loops, so you don't have to touch any other code:

```python
STYLE = "dark"                             # or "light"
SITE_NAME = "Tulsa Storm Watch"
LOGO = "logo.png"                          # a picture in the localrab folder
ACCENT = "#7a1f3d"                         # the bar at the top of the page
MAP_BRAND = "tulsastormwatch.example"      # in the corner of every map and loop
```

Then check it and see a preview:

```bash
.venv/bin/python theme_apply.py
```

It lists any mistakes, warns about colors that are hard to read, and prints where the preview page is. The preview uses
made-up data and shows the name and colors of every color scale you can change. Your next forecast uses the theme; maps
already made keep their old look.

- [`theme.py`](../theme.py) also has settings for page colors, fonts, map borders and extra CSS, each with a comment.
- `MAP_LINE` draws a thin line around every map and loop, which helps black or dark maps stand out on a dark page.
- A mistake in [`theme.py`](../theme.py) never stops a forecast. The bad setting is ignored.
- With color scales, keep low and high values easy to tell apart, also for people who are color-blind.
- The method page ([`docs/index.html`](index.html)) keeps its own look.
- The credit at the bottom of the page stays, whatever the theme. Please leave it there.

### Your own page

For a completely different layout, build a page from the files in `output/latest/`: `loops.json` lists the loops and which are
worth a look, and `summary.json` has the numbers for each town. Don't edit `output/latest/index.html`, because every run
replaces it. Use [`theme.py`](../theme.py) to make the maps match your site.

```text
Build a web page that shows my newest LocalRAB forecast.

- Site name and logo: [Tulsa Storm Watch, logo.png]
- Colors and style: [dark blue, dark mode, large text, works on phones]
- Show: [loops worth a look first, then the town forecasts]
- It will be hosted: [on my existing website, uploaded after each run]

Read README.md, THIRD_PARTY.md, theme.py and loops.json first. Set the colors of the maps in theme.py. Keep the page separate from LocalRAB's own files and don't edit
anything inside output/. Show the time of the forecast, and say so clearly if it is more than 8 hours old.
The page must show a visible credit to @CasonWX with a working link to https://github.com/Casondoesstuuffz/localrab,
the data credits from THIRD_PARTY.md, and a note that this is experimental and not an official forecast.
Show me your plan first, and don't upload or publish anything until I say OK.
```

## Phone and smart-home alerts

[ntfy](https://ntfy.sh/) sends notifications to a phone, and
Home Assistant's [Generic Camera](https://www.home-assistant.io/integrations/generic/) can show the loops on a dashboard.
On ntfy's public server, anyone who knows your topic's name can read it, so pick one that is hard to guess.

```text
Add phone alerts to this LocalRAB folder with [ntfy]. Read README.md and docs/CUSTOMIZE.md first.

- After each run, read output/latest/loops.json and send one notification that lists the loops marked "relevant".
- Only tell me about: [severe, hail, ice_acc, snow_acc, outage].
- Notify me once per event, and again only if it gets worse. Stay quiet from [10 PM to 7 AM], except for [severe].
- Keep the topic name or token out of git, and say "experimental" in every message.
- Run it at the end of localrab.sh so that a failure never fails the forecast. Show me a dry run first.
```

## Change what counts as "worth a look"

The levels that mark a loop as worth a look are in [`loops.py`](../loops.py) (`REL` near the top, and the names ending in `_REL`), for
example 45 mph for wind gusts. They were
chosen for North Texas. Snow or cold that is unusual there may be normal where you live. The towns that matter for storm
paths are in [`localrab.toml`](../localrab.toml) under `[storm_path]`, and you can switch loops off under `[loops]`.

```text
Tune LocalRAB's "worth a look" levels for [Buffalo, New York]. Read README.md, docs/CUSTOMIZE.md and loops.py first.

- List every level that decides whether a loop is relevant, with its value now and what it means.
- Suggest values for my area, with a reason or a National Weather Service link for each. Don't change anything yet.
- After my OK, change only those values. Run ./localrab.sh --hours 3 and show me which loops are marked before and after.
```

## Add a new loop or map

[`loops.py`](../loops.py) draws the loops with shared helpers, [`maps.py`](../maps.py) draws the maps, and [`targets/__init__.py`](../targets/__init__.py) explains how to add a
whole new product. Extra model fields come through [`sources.py`](../sources.py). A product that fails is skipped, so it can't stop the
others.

```text
Add a LocalRAB loop that shows [hourly relative humidity]. Read README.md, loops.py, targets/__init__.py and sources.py.

- First tell me whether the data is already in the run's files or needs an extra download, and how big that would be.
- Use the existing loop helpers, colors, titles and time labels. Title it "(experimental)".
- Add it to the list of loops in localrab_config.py and localrab.toml so it can be switched off.
- Keep one download per cycle: don't add load on NOAA's servers without asking me.
- Run ./localrab.sh --hours 3, check the logs and show me a frame.
```

## Retraining the model

LocalRAB ships two trained models, both made from Texas, Oklahoma, Arkansas and Louisiana data. Retraining on your own
region is the biggest improvement you could make far from there, and also the hardest: expect days of downloading and
testing. **The original training code and data are not included**, so you or your agent will write that part.

| Model | What it does | Code that uses it |
|---|---|---|
| [`model/localrab_ptype.pkl`](../model/localrab_ptype.pkl) | rain, snow, sleet or freezing rain (LocalRAB-PT) | [`localrab_core.py`](../localrab_core.py), [`targets/ptype.py`](../targets/ptype.py) |
| [`model/localrab_tmos_v1.pkl`](../model/localrab_tmos_v1.pkl) | corrects temperature and dewpoint (LocalRAB-T) | [`targets/tmos.py`](../targets/tmos.py) |

**How the precipitation-type model was made:** about 170,000 HRRR one-hour forecasts at 290 airport stations over 12
winters, labeled with what each station reported, plus weather-balloon soundings and storm reports. It was tested by
leaving out one winter at a time.

**What to know first**
- **Data:** past HRRR forecasts are in [NOAA's archive on AWS](https://registry.opendata.aws/noaa-hrrr-pds/), and
  [Herbie](https://herbie.readthedocs.io/en/stable/) can download only the fields you need. Station reports are at the
  [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/request/download.phtml). Go easy on its servers.
- **Same inputs:** build the training inputs with `features_vec()` in [`localrab_core.py`](../localrab_core.py), so training and live forecasts match.
- **File format:** the precipitation-type file is a dictionary with `model` (a scikit-learn classifier whose classes 0 to 3
  are rain, snow, sleet and freezing rain) and `feats` (the 12 input names, in order). The temperature file has `t`, `td` and `feats`.
- **Version:** save it with the scikit-learn version in [`requirements.txt`](../requirements.txt). Other versions
  [may not load it](https://scikit-learn.org/stable/model_persistence.html). Only load model files you trust: they can run code.
- **Fair tests:** leave out whole winters, never random hours. Hours from one storm look alike and make a model seem better
  than it is.
- **Rare types:** sleet and freezing rain are uncommon. The original almost never picks sleet as the most likely type.
- **Mountains:** the inputs use 925, 850 and 700 mb. Where the ground is above those levels, retraining alone won't fix it.
- **Time of day:** the temperature model uses a fixed UTC-6 hour in [`targets/tmos.py`](../targets/tmos.py). Train with the same rule, or change both.

**Try it beside the current model.** This makes a separate run in `output/para/` and leaves your normal forecast alone:

```bash
./localrab.sh --para --ptype-model my_model.pkl
```

```text
Help me retrain LocalRAB's precipitation-type model for [the upper Midwest]. Read README.md, docs/CUSTOMIZE.md,
localrab_core.py, targets/ptype.py and verify.py first.

- Start with a written plan: area, stations, winters, download size, disk space, run time, and how we will judge the
  result. Wait for my OK before you download anything.
- Put everything in a new training/ folder with its own Python environment, and keep the data out of git.
- Match past HRRR one-hour forecasts to what airport stations reported. Drop doubtful reports and tell me how many.
- Build the inputs with features_vec() from localrab_core.py. Save the model in the same format and with the same
  scikit-learn version as the current one.
- Test by leaving out one whole winter at a time. Compare with the current model on the same hours: Brier score, how well
  the percentages hold up, and hits and false alarms for each type. Show the number of cases, and say so if there are too
  few to tell.
- Don't replace the current model. Run the new one with --para for [30 days], then show me both side by side.
- If I approve it: back up the old file, install the new one, and add its SHA-1 and version to PT_VERSIONS in guidance.py.
```

## Fix a problem

```text
LocalRAB isn't working: [the last run made no maps]. Read README.md, especially Troubleshooting.

- Look at output/run.log, verify.log and housekeep.log, and check my settings with .venv/bin/python localrab_config.py.
- Tell me the cause and the evidence before you change anything. Say if it's NOAA's servers and I should just wait.
- Make the smallest fix that works, then prove it with ./localrab.sh --hours 3.
- Don't delete my output, settings or models.
```

## Update to a newer LocalRAB

```text
Update this LocalRAB folder to the newest version from https://github.com/Casondoesstuuffz/localrab.

- Commit or back up my changes first, above all localrab.toml, theme.py and any add-ons.
- Show me what changed and anything that clashes with my changes. Wait for my OK before you merge.
- Keep my settings. Run ./setup.sh again, then ./localrab.sh --hours 3, and check the logs.
- Tell me how to go back if something breaks.
```
