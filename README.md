# Kláda

Kláda tracks a selected group of orienteers and calculates the annual
competition standings from race results in [ORIS](https://oris.ceskyorientak.cz/).
Only players entered in the application are tracked; the app does not import
every ORIS participant.

For step-by-step instructions for administrators, see the [Czech admin guide](docs/admin-guide-cs.md).

## Technology

| Area | Technology |
| --- | --- |
| Application | Python 3.14, Django `>=5.2,<5.3` |
| Web UI | Django templates, HTML, and CSS |
| Database | PostgreSQL 17, with the psycopg `>=3.2,<4` driver |
| Background jobs | Celery `>=5.7,<6` and Celery Beat |
| Task broker | Redis 7 |
| Local development | Docker Compose |
| Event and result source | ORIS API |

Compose runs five services: `web`, `db`, `redis`, `worker`, and `beat`. The
worker handles ORIS imports in the background. Beat queues the scheduled sync.
PostgreSQL, Redis, and Celery do not need to be installed separately on the
development computer.

## Requirements

- Git, to clone the repository.
- Docker Desktop on Windows or macOS. On Windows, enable the WSL 2 backend and
  integration with the Ubuntu distribution if you use WSL.
- On Linux, Docker Engine and the Docker Compose plugin.
- A web browser.

VS Code is optional. A host installation of Python is not required; Python and
the application dependencies run in Docker.

## Get the source code

```powershell
git clone https://github.com/enpecko/klada.git
cd klada
```

## Run locally

Run the following from the repository root. Copy the example environment file
with the command for your shell:

```powershell
Copy-Item .env.example .env
```

On macOS or Linux, use:

```sh
cp .env.example .env
```

Then build and start the services:

```sh
docker compose up --build -d
```

Apply database migrations and create the first administrator account:

```powershell
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

Open the public standings at <http://localhost:8000/> and the Django
administration at <http://localhost:8000/admin/>. The default local settings in
`.env.example` are suitable for development. Keep `.env` private.

Useful service commands:

```powershell
# Check service status
docker compose ps

# Follow application and background-worker logs
docker compose logs -f web worker beat

# Stop the services (named database and Redis volumes are kept)
docker compose down

# Start them again
docker compose up -d
```

After changing code or dependencies, rebuild the containers and apply any new
migrations:

```powershell
docker compose up --build -d
docker compose exec web python manage.py migrate
```

## Set up players and load ORIS data

1. Sign in to `/admin/` and add the people who should be tracked under
   **Kládiči**. Entering a registration number looks up the person's details in
   ORIS; you can review or edit the returned details before saving.
2. In a player's edit page, add a **Zařazení do soutěže podle roku** row for
   each season in which they compete. A player with no entry for a year is not
   included in that year's calculations. Existing active players are migrated
   into the stored competition years and the current year.
3. Open **Synchronizace ORIS** in the administration and start a sync for the
   required date range. The job imports eligible event details, downloads
   results for tracked players, and recalculates klády. Its page shows progress,
   totals, and errors.
4. Use the public standings page to select a competition year and review the
   results.

The import is limited to individual foot orienteering (OB). Team events,
relays, long-term rankings, stage races, training camps, courses, and similar
non-race disciplines are excluded. Results for future events are not downloaded.

### Automatic sync

Celery Beat queues an ORIS sync every Monday at 02:00 in the
`Europe/Prague` time zone. The default range is 10 days in the past through
7 days in the future; future-event results are skipped. To change the automatic
window, edit these values in `.env` and recreate the services:

```dotenv
ORIS_AUTO_SYNC_PAST_DAYS=10
ORIS_AUTO_SYNC_FUTURE_DAYS=7
```

Manual syncs in the administration can use any date range and are not limited
by the automatic window. Only one ORIS sync job can run at a time.

### Competition years and start year

The public leaderboard shows one year at a time. The year picker includes the
current year and earlier years with eligible results. The current year is
marked as in progress. Rankings, kláda counts, race counts, and their detail
pages all follow the selected year.

The competition start year and minimum race count are managed in
**Nastavení soutěže** in the administration. The start year is initially 2025;
the minimum is initially five starts in eligible categories. Players below the
minimum appear separately without a rank or Index. The minimum affects annual
ranking qualification only: every player entered for that year still counts
toward the three starters needed for a race-day kláda.

Results for players outside a season's competition entry remain stored. Changing
a player's season entry recalculates klády for that year from stored results,
including any changes to category eligibility; no ORIS download is needed for
that recalculation.

## Optional command-line imports

Most users can run syncs from the administration. These management commands are
available for direct operations from the repository root:

```powershell
# Import ORIS event details and categories for a date range
docker compose exec web python manage.py import_oris_events `
  --datefrom 2025-01-01 --dateto 2025-12-31

# Sync results and recalculate klády for already-imported events
docker compose exec web python manage.py sync_oris_results `
  --datefrom 2025-01-01 --dateto 2025-12-31
```

Dates use the `YYYY-MM-DD` format. Import event details before running the
results command if the events are not already in the database. The event-only
command does not download results.

## Data and deployment

PostgreSQL and Redis data are stored in named Docker volumes, so stopping the
services with `docker compose down` keeps the data. Avoid the `-v` option with
`docker compose down` unless you intend to delete those volumes.

The provided Compose setup is for local development. It runs Django's
development server with debug mode enabled and uses development database
credentials. Before making the site available on the internet, deploy with a
production web server and database, set a private production Django secret key,
disable debug mode, configure allowed hosts and HTTPS, and plan for persistent
storage, backups, and the Celery worker and scheduler. Do not expose the current
development Compose configuration as a production service.
