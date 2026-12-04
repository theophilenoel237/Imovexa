# Database Backup and Recovery

Imovexa stores database records in SQLite or MariaDB/MySQL and uploaded files in
`media/` and `private_media/`. A recovery point is valid only when it contains
the database and both upload directories captured while application writes are
paused. Copying these independently while the application is changing data does
not guarantee that database file references and uploaded files agree.

Backups contain customer contact information and private ownership documents.
Use an encrypted destination (such as a BitLocker-protected backup volume or an
encrypted archive), restrict access to the backup operators, and keep backups
outside the repository and production web root.

## Backup schedule and coordination

- Back up at least daily and before deployments or migrations.
- Keep backups off the production host. A recommended starting retention policy
  is 30 daily copies and 12 month-end copies; confirm retention and recovery
  objectives with the data owner.
- Record the timestamp, database type, application release, migration state,
  database integrity result, and restore-test result.
- Test restoration monthly in an isolated environment.
- Before a backup, enable maintenance mode and stop web workers, background
  workers, scheduled commands, and any other process that can change listings,
  inquiries, appointments, or upload files. Keep writes paused until the
  database and both upload directories have been captured and verified.
- If all writers cannot be stopped, use a coordinated storage snapshot that
  covers the database and both file directories. Independent snapshots at
  different times are not a consistent recovery point.

## PowerShell backup procedure

Run these steps in one restricted PowerShell session from the project
directory, with the backup destination on an encrypted volume outside the
application host. Do not enable maintenance exit until the final `.complete`
marker has been created. A failed operation leaves only a staging directory and
must not be treated as a successful backup.

Initialize a unique staging directory:

```powershell
$ErrorActionPreference = 'Stop'
$backupRoot = 'E:\ImovexaBackups'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$staging = Join-Path $backupRoot ".$stamp.staging"
$final = Join-Path $backupRoot "imovexa-$stamp"
New-Item -ItemType Directory -Force $backupRoot | Out-Null
if ((Test-Path $staging) -or (Test-Path $final)) {
  throw 'This backup timestamp already exists; choose a new timestamp.'
}
New-Item -ItemType Directory $staging | Out-Null
```

Choose the database section matching the configured backend. Do not place a
database password in a command-line argument.

### SQLite

The SQLite online backup API makes a consistent database copy. Keep all
application writers paused during this command and while copying uploads:

```powershell
$sourceDb = (Resolve-Path .\db.sqlite3).Path
$databaseBackup = Join-Path $staging 'db.sqlite3'
python -c "import sqlite3,sys; source=sqlite3.connect(sys.argv[1]); target=sqlite3.connect(sys.argv[2]); source.backup(target); target.close(); source.close()" $sourceDb $databaseBackup
if ($LASTEXITCODE -ne 0) { throw 'SQLite backup command failed.' }

$integrity = python -c "import sqlite3,sys; db=sqlite3.connect(sys.argv[1]); print(db.execute('PRAGMA integrity_check').fetchone()[0]); db.close()" $databaseBackup
if ($LASTEXITCODE -ne 0 -or $integrity.Trim() -ne 'ok') {
  throw 'SQLite backup integrity check failed.'
}
```

### MariaDB / MySQL

Use a protected client option file outside the repository (for example
`%USERPROFILE%\.my.cnf`) with the host and backup account credentials. Restrict
its filesystem permissions. Set `DB_NAME` to the configured database name in
this PowerShell session:

```powershell
$env:DB_NAME = 'imovexa_db'
$optionFile = Join-Path $env:USERPROFILE '.my.cnf'
$databaseBackup = Join-Path $staging 'database.sql'
mysqldump --defaults-extra-file="$optionFile" --single-transaction --routines --triggers --result-file="$databaseBackup" $env:DB_NAME
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $databaseBackup) -or (Get-Item $databaseBackup).Length -eq 0) {
  throw 'MariaDB/MySQL dump failed or produced an empty file.'
}
```

`--single-transaction` gives a consistent snapshot for transactional tables,
but it does not coordinate uploads with database writes. Keep application
writes and uploads paused for the entire backup. Coordinate separately if any
tables use a non-transactional engine.

### Copy and verify uploaded files

Both directories are required inputs, including when one is expected to be
empty. A missing source directory aborts the backup; investigate rather than
silently recording a successful but incomplete snapshot.

```powershell
foreach ($name in @('media', 'private_media')) {
  $source = Join-Path (Get-Location) $name
  $destination = Join-Path $staging $name
  if (-not (Test-Path $source -PathType Container)) {
    throw "Required upload directory is missing: $source"
  }
  robocopy $source $destination /E /COPY:DAT /R:2 /W:2
  if ($LASTEXITCODE -ge 8) { throw "Copy failed for $source (robocopy $LASTEXITCODE)." }
}

$manifest = foreach ($file in Get-ChildItem $staging -File -Recurse -Force) {
  $relativePath = $file.FullName.Substring($staging.Length).TrimStart('\')
  [pscustomobject]@{
    path = $relativePath
    sha256 = (Get-FileHash $file.FullName -Algorithm SHA256).Hash
  }
}
$manifestPath = Join-Path $staging 'SHA256.json'
$manifest | ConvertTo-Json -Depth 3 | Set-Content $manifestPath -Encoding UTF8

$manifestEntries = @(Get-Content $manifestPath -Raw | ConvertFrom-Json)
foreach ($entry in $manifestEntries) {
  $filePath = Join-Path $staging $entry.path
  if (-not (Test-Path $filePath -PathType Leaf)) {
    throw "Backup verification failed; missing file: $($entry.path)"
  }
  if ((Get-FileHash $filePath -Algorithm SHA256).Hash -ne $entry.sha256) {
    throw "Backup verification failed; checksum mismatch: $($entry.path)"
  }
}

$manifestHash = (Get-FileHash $manifestPath -Algorithm SHA256).Hash
Set-Content (Join-Path $staging '.complete') "Complete $stamp; SHA256.json SHA256=$manifestHash"
Move-Item $staging $final
Write-Output "Verified backup: $final"
```

Resume application writes only after the final directory exists and contains
`.complete`. For MariaDB/MySQL, checksum verification proves the dump file was
preserved; it does not prove that the SQL dump can be restored. The isolated
restore test below is required.

## Restore procedure

1. Select a backup with `.complete`, validate every file against `SHA256.json`,
   and confirm the database and both uploads came from the same paused-write
   backup run. Use the compatible application release and migration state.
    Verify the marker's manifest checksum and then each listed file before
    restoring:

    ```powershell
    $backup = (Resolve-Path '.\imovexa-backup').Path
    $marker = Get-Content (Join-Path $backup '.complete') -Raw
    $match = [regex]::Match($marker, 'SHA256\.json SHA256=([A-Fa-f0-9]{64})')
    if (-not $match.Success) { throw 'Backup has no valid completion checksum.' }
    $manifestPath = Join-Path $backup 'SHA256.json'
    if ((Get-FileHash $manifestPath -Algorithm SHA256).Hash -ne $match.Groups[1].Value) {
      throw 'Backup manifest checksum mismatch.'
    }
    foreach ($entry in @(Get-Content $manifestPath -Raw | ConvertFrom-Json)) {
      $filePath = Join-Path $backup $entry.path
      if (-not (Test-Path $filePath -PathType Leaf) -or
          (Get-FileHash $filePath -Algorithm SHA256).Hash -ne $entry.sha256) {
        throw "Backup file verification failed: $($entry.path)"
      }
    }
    ```
2. Declare maintenance and stop all web/background writers. Preserve the
   current database and both upload directories as a separate pre-restore copy.
3. Restore first in an isolated environment with separate database credentials,
   storage paths, and no public access. Never test a restore against the only
   production database or expose `private_media/`.
4. SQLite: with the application stopped, copy the backed-up `db.sqlite3` into
   the isolated project database path. Run:

   ```powershell
   python -c "import sqlite3,sys; db=sqlite3.connect(sys.argv[1]); print(db.execute('PRAGMA integrity_check').fetchone()[0]); db.close()" .\db.sqlite3
   ```

   Continue only if this prints `ok`.
5. MariaDB/MySQL: create an empty isolated database and set `DB_NAME` to that
   database. Use the protected client option file. In PowerShell, restore the
   SQL file without putting credentials in the command:

   ```powershell
   $optionFile = Join-Path $env:USERPROFILE '.my.cnf'
   $dump = (Resolve-Path '.\imovexa-backup\database.sql').Path
   $command = 'mysql --defaults-extra-file="{0}" --database="{1}" < "{2}"' -f $optionFile, $env:DB_NAME, $dump
   cmd.exe /c $command
   if ($LASTEXITCODE -ne 0) { throw 'MariaDB/MySQL restore failed.' }
   ```
6. Restore both `media/` and `private_media/` from that same backup into the
   isolated storage roots. Preserve access controls; private documents must
   remain outside public web serving.
7. Verify key records and every database-referenced upload. In the isolated
   environment, run `python manage.py check`, confirm representative listing,
   inquiry, and appointment records, and use Django storage to check file
   references:

   ```powershell
   python manage.py shell -c "from apps.catalog.models import ListingImage, ListingDocument; missing_images=[x.pk for x in ListingImage.objects.exclude(image='') if not x.image.storage.exists(x.image.name)]; missing_docs=[x.pk for x in ListingDocument.objects.exclude(file='') if not x.file.storage.exists(x.file.name)]; print('images:', ListingImage.objects.count(), 'documents:', ListingDocument.objects.count(), 'missing images:', len(missing_images), 'missing documents:', len(missing_docs)); raise SystemExit(bool(missing_images or missing_docs))"
   ```

   Also verify that anonymous users cannot fetch protected documents and that
   authorized staff can access them through the application.
8. Exercise listing creation/editing, inquiry and appointment history, and
   document access in the isolated restore. Record database integrity, record
   counts, missing-file counts, migration state, and results.
9. Only after the restore test succeeds should production recovery proceed.
   Keep the pre-restore copy, verify application workflows after restoration,
   and record the recovery timestamp and any data loss or follow-up actions.
