# Regenerate weekly reports and migrate them to live-dev

After rebuilding the dev weekly report source API, worker and bulk API, run this
from this folder (`/tmp/regenerate-weekly-live-dev/` on this host):

```bash
./run.sh
```

The launcher regenerates reports for **November 16–22, 2026 (Asia/Seoul)** for
all eligible wards, saves them in the local archive, then verifies and copies
them to live-dev. It uses sudo for Docker access and prompts if needed.

Progress streams to the terminal by default. The worker polls job counts about
every five seconds. Migration prints staged counts every 300 rows, a heartbeat
every 15 seconds while running, and the final commit counts. To also save both
output streams in Bash, use `set -o pipefail` and append
`2>&1 | tee -a weekly-live-dev.log` to the command.

The script follows continuation jobs, checks their ZIP
checksums and persistent-job manifests, and verifies the exported v6 sleep
JSON against the corresponding local archive rows in a consistent snapshot.

The dev transaction updates or inserts only matching generated ward/week keys
in `LIVE_DEV_DB_SCHEMA.resources_ward_weekly_report` (default schema
`ansimk`). It skips wards absent from the dev roster and reports their count.
It verifies every eligible row before commit and reports the changed and
unchanged counts. An interrupted or failed dev migration leaves completed
local reports available. Retry the same command and run key to reuse retained
jobs. If a job is terminally failed or its export has expired, use a fresh
`--run-key` (for example `sleep-v6-retry1`) to regenerate the same week.

For direct Python use and the fixture test, run from the project's `agents/` directory. The dev Compose project is `nexgent`. The
script uses the worker's normal persistent bulk generation and its model and
fallback policy. The host needs the project virtual environment, Docker access,
`ssh`, `sshpass`, access to the worker's local storage DB and the existing
`LIVE_DEV_*` configuration in `agents/.env`.

To preview the launcher's pinned week:

```bash
.venv/bin/python playground/tmp/regenerate-weekly-live-dev/run.py --week-start 2026-11-16
```

The PostgreSQL fixture test uses two connections and session-private temporary
tables in the local database:

```bash
TEST_WEEKLY_DEV_COPY=1 .venv/bin/pytest playground/tmp/regenerate-weekly-live-dev/test_copy.py
```
