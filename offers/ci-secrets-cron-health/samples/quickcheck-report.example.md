# Health quickcheck report (CI secrets + scheduled jobs)

- Generated: 2026-11-30 21:02:20 +0800
- Scope: `repo`
- CronPulse: `python3 -m cronpulse`
- Overall exit code: `4` (0 clean / 4 drift or secrets / 2 error)

## Summary

| Check | Status | Exit | Missing | Unexpected | Changed | Duplicates | Never fires |
| --- | --- | --- | --- | --- | --- | --- | --- |
| crontab drift | drift | 4 | 1 | 1 | 1 | 0 | 0 |
| systemd timer drift | drift | 4 | 1 | 1 | 1 | 0 | 0 |

| Check | Status | Exit | Files | Findings | High | Medium | Low |
| --- | --- | --- | --- | --- | --- | --- | --- |
| secrets scan | findings | 1 | 2 | 1 | 1 | 0 | 0 |

## crontab drift

### Missing (1)

- missing: `/usr/local/bin/db-snapshot.sh` (expect-cron.json[3])

### Unexpected (1)

- unexpected: `/usr/local/bin/db-snapshot.sh --token=***` (crontab.txt:4)

### Changed (1)

- changed: `/usr/local/bin/backup.sh --full` expected `0 0 * * *` -> actual `0 9 * * 1-5` (crontab.txt:1)

Evidence:

```bash
python3 -m cronpulse drift crontab.txt --expect expect-cron.json --json
# exit 4
```

## systemd timer drift

### Missing (1)

- missing: `Fri 18:00` service `report.service` (expect-timers.json[1])

### Unexpected (1)

- unexpected: `daily` service `rogue.service` (units/rogue.timer:2)

### Changed (1)

- changed: `report.timer` calendar expected `Mon..Fri 09:00` -> actual `weekly` (units/report.timer:2)

Evidence:

```bash
python3 -m cronpulse timer-drift units --expect expect-timers.json --json
# exit 4
```

## secrets scan

### Findings (1)

- high: `github-token` at `app/settings.py:1` (masked `ghp_****************6d29`)

Evidence:

```bash
python3 -m leakpulse scan repo --format json --history 0
# exit 1
```

## Notes

- Read-only: no files were modified, no services restarted, no credentials read.
- Values in this report are redacted before rendering; review before sharing.
