# Show HN Draft — PulseWatch + CronPulse

## Title (<= 80 chars)
`Show HN: Zero-dependency cron/systemd DST checker & Dead Man's Switch in Python`

## URL
`https://hook.kogasa.xyz/cron-dst-checker`

## First Comment (paste immediately after submitting)
Hi HN,

I built **PulseWatch** (and its underlying CLI **CronPulse**) after seeing too many production cron jobs fail silently — either because of DST spring-forward/fall-back transitions, broken `OnCalendar` edits, or backup scripts dying quietly at 3 AM.

Everything runs on **Python standard library + SQLite only** (zero third-party runtime dependencies, MIT licensed):

- **Free zero-login online checker**:
  - Cron DST trap checker: https://hook.kogasa.xyz/cron-dst-checker (try `0 2 * * *` in `America/New_York`, `0 0 30 2 *`, or Quartz `0 0 15W * *`)
  - systemd `OnCalendar` preview: https://hook.kogasa.xyz/systemd-oncalendar-checker
- **Dead Man's Switch heartbeat monitor**: https://hook.kogasa.xyz/dead-mans-switch
  - Free tier gives 3 monitors, `curl -fsS -m 10 --retry 3 https://hook.kogasa.xyz/ping/<token>`, live SVG status badges (`/badge/<token>.svg`), and one-shot down/recovery alerts without alert storms.
- **Offline CLI** (174 tests, stdlib-only): `pip install cronpulse-cli` — also supports `crontab` & `systemd *.timer` manifest drift checks in CI.

Source code (MIT):
- PulseWatch: https://github.com/stackpulse-lab/pulsewatch
- CronPulse: https://github.com/stackpulse-lab/cronpulse

Would love technical feedback on edge cases in DST handling, `OnCalendar` parsing, or self-hosting ergonomics!
