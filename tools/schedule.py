#!/usr/bin/env python3
"""Print a cron line and write systemd units from [schedule] and [public_page] in localrab.toml.

    python tools/schedule.py            print both (writes nothing)
    python tools/schedule.py --write    also write systemd/localrab.service, localrab.timer (+ localrab-public.service)

Install the systemd units as a user service (no root needed):
    mkdir -p ~/.config/systemd/user && cp systemd/localrab* ~/.config/systemd/user/
    systemctl --user daemon-reload && systemctl --user enable --now localrab.timer
    loginctl enable-linger "$USER"        # keep user timers running after you log out
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import localrab_config as C  # noqa: E402

cycles = C.SCHEDULE.get("cycles", [0, 6, 12, 18])
after = int(C.SCHEDULE.get("start_after_minutes", 125))
times = sorted(((c * 60 + after) % 1440) for c in cycles)
hm = [(t // 60, t % 60) for t in times]

cron = (f"# LocalRAB: cycles {cycles} UTC, {after} min after each. Times are UTC: set CRON_TZ=UTC (cronie) or\n"
        f"# convert to your machine's local time if your cron has no CRON_TZ.\nCRON_TZ=UTC\n" +
        "\n".join(f"{m} {h} * * * {HERE}/localrab.sh >/dev/null 2>&1" for h, m in hm))
service = f"""[Unit]
Description=LocalRAB forecast run
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
WorkingDirectory={HERE}
ExecStart={HERE}/localrab.sh
Nice=10
TimeoutStartSec=2h
"""
timer = "[Unit]\nDescription=LocalRAB runs once per cycle\n\n[Timer]\n" + \
    "".join(f"OnCalendar=*-*-* {h:02d}:{m:02d}:00 UTC\n" for h, m in hm) + \
    "Persistent=true\nRandomizedDelaySec=60\n\n[Install]\nWantedBy=timers.target\n"
public = f"""[Unit]
Description=LocalRAB public page (read-only, port {C.PUBLIC.get('port', 8800)})
After=network-online.target

[Service]
WorkingDirectory={HERE}
ExecStart={HERE}/.venv/bin/python {HERE}/public_page.py
Restart=on-failure

[Install]
WantedBy=default.target
"""

if __name__ == "__main__":
    print("---- crontab -e ----\n" + cron + "\n")
    print("---- systemd/localrab.timer ----\n" + timer)
    if "--write" in sys.argv:
        d = os.path.join(HERE, "systemd")
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "localrab.service"), "w").write(service)
        open(os.path.join(d, "localrab.timer"), "w").write(timer)
        if C.PUBLIC.get("enabled"):
            open(os.path.join(d, "localrab-public.service"), "w").write(public)
        print("wrote", ", ".join(sorted(os.listdir(d))), "in", d)
        print(__doc__.split("Install", 1)[1])
