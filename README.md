# apartmancvikov

Website for Apartman Cvikov

## Development

Use Python 3.13 or newer and uv to install the locked dependencies, including
the development tools:

```sh
uv sync --locked
uv run --no-sync python manage.py compilemessages -v 0
uv run --no-sync python manage.py check
uv run --no-sync python manage.py test
uv run --no-sync python manage.py runserver
```

Compiling translations requires GNU gettext.

Run the pre-commit hooks with:

```sh
uv run --locked --only-group pre-commit prek run --all-files
```

Declare runtime dependencies in `project.dependencies` and development tools in
`dependency-groups` in `pyproject.toml`. After changing dependencies, run `uv lock`
and include both `pyproject.toml` and `uv.lock` in the change. To update a locked
package within its declared constraints, use `uv lock --upgrade-package PACKAGE`.
CI checks Python 3.13 and 3.14 and rejects an outdated lock file.

For a deployment without containers, install only runtime dependencies:

```sh
uv sync --locked --no-dev
```

## Containers and deployment

The image includes compiled translations and collected static files. Granian
serves both Django and `/static/`. Docker Compose runs the Django migrations
before starting the web service. By default the service listens on
`http://127.0.0.1:8000` and stores its SQLite database in a named volume.

```sh
export DJANGO_SECRET_KEY="$(openssl rand -hex 32)"
docker compose build migrate
docker compose up --wait --no-build
```

Set `APARTMANCVIKOV_PORT` to change the host port. The app runs as UID 10001.
When using a bind mount for SQLite, give that UID write access to `/data`.

### PostgreSQL and runtime configuration

For PostgreSQL 19 managed by Compose, include `compose.postgresql.yml` after
`compose.yml` and set `APARTMANCVIKOV_DB_PASSWORD`. The overlay provisions
the database and waits for it to be ready before starting migrations. Keep
using both Compose files for deployment and management commands. For an
external database, use `compose.yml` alone and set
`APARTMANCVIKOV_DB_ENGINE=postgresql` along with
`APARTMANCVIKOV_DB_HOST`, `APARTMANCVIKOV_DB_NAME`,
`APARTMANCVIKOV_DB_USER`, and `APARTMANCVIKOV_DB_PASSWORD`.
`APARTMANCVIKOV_DB_PORT` defaults to 5432.

The Compose volume mounts at `/var/lib/postgresql`, where the image stores
each major version in its own directory. If upgrading an existing PostgreSQL 17
deployment, back up the database and upgrade the cluster with `pg_upgrade`, or
restore a logical backup into a fresh PostgreSQL 19 volume before starting the
web service.

Store deployment settings in a protected, untracked `.env` next to the Compose
files or supply them from the deployment environment. Keep the same
`DJANGO_SECRET_KEY` across deployments.

| Settings                                                                  | Configuration                                                                                                                                                                                                                                |
| ------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `DJANGO_ALLOWED_HOSTS`                                                    | Space-separated public hostnames. The internal health check uses `127.0.0.1`, which is already allowed.                                                                                                                                      |
| `APARTMANCVIKOV_HTTPS`                                                    | Set to `1` behind the HTTPS reverse proxy. Forward the original `Host`, overwrite `X-Forwarded-Proto` with the actual client-facing scheme, and handle HTTP-to-HTTPS redirects at the proxy.                                                 |
| `DJANGO_CSRF_TRUSTED_ORIGINS`                                             | Space-separated full origins, including the scheme, for any additional origins trusted to submit forms.                                                                                                                                      |
| `CALDAV_URL`, `CALDAV_USER`, `CALDAV_PASSWORD`                            | Calendar connection used by `calendar_sync`.                                                                                                                                                                                                 |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL` | Setting `SMTP_HOST` enables authenticated SMTP with STARTTLS and requires a password. The default port is 587. The username and sender default to the site's contact address. With no SMTP host the container logs inquiries to its console. |

### Image publishing and production rollout

On successful pushes to `main`, CI publishes the exact `linux/amd64` image
that passed both Compose smoke tests as
`ghcr.io/nijel/apartmancvikov:sha-<full-commit-sha>`. Set up the
`ghcr-publish` GitHub environment with deployments restricted to `main`.
Allow anonymous pulls by making the package public, or authenticate on the
deployment host.

The **Release** workflow runs Sundays at 10:00 UTC. For an on-demand release,
wait for **Test and publish** to pass for the current `main` commit, then select
**Actions → Release → Run workflow** on `main`. Each new run can release the
triggering commit again. GitHub tags use `vYEAR.MONTH.RELEASE` and GHCR tags use
the same version without `v`. The unpadded month is in UTC and the counter
starts at zero each month. The newest stable release updates `latest` after
GitHub publishes it.

If CI has yet to publish the tested SHA image, wait for it to pass and rerun
the failed release workflow. Rerunning the same workflow run keeps its version,
commit, and digest once its release plan has been saved. GitHub retains the plan
for 31 days. If the plan has expired or a tag conflict occurs, inspect the
partial release before starting a new run.

Use the Compose files from the same commit as the image. Set
`APARTMANCVIKOV_IMAGE` to the digest-qualified reference in the GitHub release.
To deploy a specific tested `main` commit, pull its SHA tag and use the digest
from the pull output in `ghcr.io/nijel/apartmancvikov@sha256:<digest>`.
Back up the active database before applying migrations. For Compose-managed
PostgreSQL, run:

```sh
docker compose -f compose.yml -f compose.postgresql.yml pull
docker compose -f compose.yml -f compose.postgresql.yml up --wait --no-build
```

For the first cutover, start the container on a loopback port before routing
public traffic to it. The booking data and weather snapshot can be rebuilt
from their upstream services. Run both sync commands after the migrations:

```sh
docker compose -f compose.yml -f compose.postgresql.yml exec -T web python manage.py calendar_sync
docker compose -f compose.yml -f compose.postgresql.yml exec -T web python manage.py weather_sync
```

Compare future busy periods from the new `/obsazenost.ics` feed with the live
feed before switching traffic. Check which Django admin accounts and groups are
still used and recreate them in the new database as needed. Verify the weather
page and submit a test inquiry through the production proxy to confirm SMTP
delivery. Keep the previous deployment and database available so the proxy can
be switched back during cutover.

Run the same two `exec -T` commands from host cron in the deployment directory.
Keep the existing calendar and weather sync schedules.
Once traffic has switched, move scheduling to the new deployment. Monitor
`/healthz` for HTTP 200 and `ok` followed by a newline. Monitor
`/obsazenost.ics` separately to check database-backed requests.

## Static files

Production uses Django's manifest static-files storage, which gives changed
CSS, JavaScript, images, and fonts content-hashed URLs. For deployments without
containers, run this after every deployment so the templates and the collected
files use the same manifest:

```sh
.venv/bin/python manage.py collectstatic --noinput
```

## E-mail delivery

Development writes e-mail to the console. For production deployments without
containers, configure authenticated SMTP in the untracked
`apartmancvikov/settings_local.py`:

```python
from apartmancvikov.site_config import CONTACT_EMAIL

EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.example.com"
EMAIL_PORT = 587
EMAIL_HOST_USER = CONTACT_EMAIL
EMAIL_HOST_PASSWORD = "replace-with-a-secret"
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = f"Apartmán Cvikov <{CONTACT_EMAIL}>"
```

The public recipient address and other business details are defined in
`apartmancvikov/site_config.py`. Never commit SMTP credentials.

## Availability calendar

The public iCalendar feed for synchronizing aggregated availability with
e-chalupy.cz and other booking services is available at
`https://apartmancvikov.cz/obsazenost.ics`. It contains no guest details.

## Weather forecast

The website reads the ČHMÚ ALADIN forecast from a database snapshot, so page
requests never wait for the upstream service. Apply migrations and refresh the
snapshot with:

```sh
.venv/bin/python manage.py weather_sync
```

Successful synchronization is silent by default. Use `-v 2` to print a success
confirmation.

Production refreshes the snapshot every six hours at 04:05, 10:05, 16:05 and
22:05 UTC. The cron expression is `5 4,10,16,22 * * *` on a scheduler using UTC.
A failed download leaves the last valid snapshot untouched and returns a
non-zero status. The website warns when the last successful download is more
than seven hours old, allowing one hour of grace after a normal refresh window.
