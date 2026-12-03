# Database Backup and Recovery

Imovexa stores database records in SQLite or MariaDB/MySQL and uploaded files in
`media/` and `private_media/`. A usable recovery point includes the database and
both upload directories from the same backup run. These backups contain customer
contact details and ownership documents; encrypt them and restrict access.

## Backup schedule

- Run a database and upload backup at least daily, and before deployments or
  migrations.
- Keep backups outside the repository and production host. A recommended starting
  retention policy is 30 daily copies and 12 month-end copies; confirm the final
  retention and recovery-point objectives with the data owner.
- Record each backup's timestamp, database type, application release, and
  verification result. Test a restore into an isolated environment monthly.

## SQLite

Run from the project directory. SQLite's online backup API produces a consistent
copy while the application is running:

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
New-Item -ItemType Directory -Force .\backups | Out-Null
$backup = Join-Path (Resolve-Path .\backups) "imovexa-$stamp.sqlite3"
python -c "import sqlite3,sys; source=sqlite3.connect(sys.argv[1]); target=sqlite3.connect(sys.argv[2]); source.backup(target); target.close(); source.close()" (Resolve-Path .\db.sqlite3) $backup
python -c "import sqlite3,sys; db=sqlite3.connect(sys.argv[1]); print(db.execute('PRAGMA integrity_check').fetchone()[0]); db.close()" $backup
```

Continue only when the integrity check prints `ok`. Copy `media/` and
`private_media/` into a versioned backup location or an encrypted archive with
the same timestamp. Pause uploads while copying these directories for a
consistent database-and-files recovery point. If either directory does not
exist, record that fact.

```powershell
$uploads = Join-Path (Resolve-Path .\backups) "uploads-$stamp"
New-Item -ItemType Directory -Force $uploads | Out-Null
foreach ($source in @('media', 'private_media')) {
  if (Test-Path ".\$source") {
    Copy-Item ".\$source" (Join-Path $uploads $source) -Recurse
  }
}
```

## MariaDB / MySQL

Use a protected client option file outside the repository (for example,
`%USERPROFILE%\.my.cnf`) containing the database host, username, and password.
Restrict its filesystem permissions to the backup account. Do not put credentials
in the command line or commit them. Set `$env:DB_NAME` to the configured database
name in the backup shell.

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
New-Item -ItemType Directory -Force .\backups | Out-Null
$backup = Join-Path (Resolve-Path .\backups) "imovexa-$stamp.sql"
mysqldump --defaults-extra-file="$env:USERPROFILE\.my.cnf" --single-transaction --routines --triggers --result-file="$backup" $env:DB_NAME
```

`--single-transaction` provides a consistent snapshot for transactional tables.
Coordinate backups with writes if any tables use a non-transactional engine.
Back up both upload directories to the same encrypted, versioned location.
Use the upload-copy snippet in the SQLite section and pause uploads while it runs.

## Restore procedure

1. Declare maintenance, stop application writes, and select a backup whose
   database and uploads share a timestamp.
2. Restore into an isolated environment first. Run the application checks and
   confirm inquiries, appointments, and uploaded files are readable.
3. Before production recovery, preserve the current database and upload
   directories as a separate pre-restore copy.
4. SQLite: replace `db.sqlite3` with the verified backup while the application
   is stopped, preserve the current file first, then run `PRAGMA integrity_check`
   against the restored file.
5. MariaDB/MySQL: restore the SQL file into the intended database with the
   protected client option file, using the database's native client. In
   PowerShell, for example:

   ```powershell
   cmd.exe /c 'mysql --defaults-extra-file="%USERPROFILE%\.my.cnf" --database="%DB_NAME%" < "backups\imovexa-YYYYMMDD-HHMMSS.sql"'
   ```
6. Restore `media/` and `private_media/`, verify ownership and access
   permissions, run `python manage.py check`, and confirm key workflows before
   ending maintenance.
7. Record the recovery timestamp, source backup, verification results, and any
   data loss or follow-up actions.

Never test a restore against the only production database or overwrite the
pre-restore copy. Keep the application release and migration state compatible
with the selected database backup.
