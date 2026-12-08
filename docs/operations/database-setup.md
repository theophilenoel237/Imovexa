# Database Setup

Imovexa supports SQLite for local development and tests, PostgreSQL through
`DATABASE_URL`, and MySQL or MariaDB through individual environment variables.
SQLite remains the default. MySQL and MariaDB use Django's
`django.db.backends.mysql` backend and the `mysqlclient` driver supplied by the
project's requirements file.

## Install the application dependencies

From the project directory in Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

The requirements install `mysqlclient` as well as the Django, image, and PDF
dependencies. Use a Python/platform combination for which the pinned
`mysqlclient` release has a wheel, or install its documented native build
prerequisites before installing requirements.

## SQLite (default)

No database environment variables are required. If a local `.env` is needed,
copy the example only when one does not already exist:

```powershell
if (-not (Test-Path .\.env)) { Copy-Item .\.env.example .\.env }
```

SQLite is selected unless `DB_ENGINE` is set. Apply the schema and check the
configuration:

```powershell
python manage.py migrate
python manage.py check
```

## MySQL or MariaDB

Create an application database using `utf8mb4` and a dedicated database user
with only the privileges needed by the application. Do not use the database
administrator account. Keep `.env` out of source control and set the following
values for the selected server:

```dotenv
DB_ENGINE=mysql
# Or use DB_ENGINE=mariadb; both select Django's MySQL backend.
DB_NAME=imovexa_db
DB_USER=imovexa_user
DB_PASSWORD=replace-with-a-database-password
DB_HOST=127.0.0.1
DB_PORT=3306
```

Use the real credentials and host for the deployment; do not copy the example
password. After installing requirements and configuring the database, run:

```powershell
python manage.py check
python manage.py migrate
```

The settings configure `utf8mb4` and strict transactional SQL mode. The server
must be reachable with the configured account before migrations can run.
Production must separately set `DJANGO_DEBUG=False`, a unique
`DJANGO_SECRET_KEY`, explicit `DJANGO_ALLOWED_HOSTS`, and the required HTTPS
settings.

## PostgreSQL

Set `DATABASE_URL` to the PostgreSQL connection URL supplied by the hosting
provider. When it is present, it takes precedence over `DB_ENGINE` and the
individual MySQL variables. For example, a local development URL can be:

```dotenv
DATABASE_URL=postgresql://localhost:5432/imovexa
```

For hosted deployments, keep the full URL (including its credentials) in the
provider's environment-variable/secret settings, not in source control. The
Render deployment build runs `python manage.py migrate` after installing
dependencies and collecting static files.

## Location coordinate validation boundary

`Location.save()` runs model validation. Ordinary instance saves, including
`Location.objects.create()` and the listing location form workflow, require
latitude and longitude to be both present or both blank and enforce their
geographic ranges.

This is application-level validation, not a database constraint. Django's
`QuerySet.update()`, `bulk_create()`, `bulk_update()`, and raw SQL do not call
model `save()` or `full_clean()` and can bypass it. Code using those operations
must validate each location before writing. There are currently no coordinate
check constraints: adding them would require a data audit and migration, and
enforcement depends on the deployed SQLite, MySQL, or MariaDB version (older
MySQL releases parse but do not enforce `CHECK` constraints). Prefer validated
instance saves unless a separately reviewed, versioned database constraint is
introduced.
