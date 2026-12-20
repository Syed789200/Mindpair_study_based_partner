# Render deployment

The Blueprint in `render.yaml` provisions the Flask/Gunicorn web service and a
PostgreSQL database. The web service receives `DATABASE_URL` from that
database, and Render generates `SECRET_KEY`. The PostgreSQL `basic-256mb` plan
is paid and persistent; the web service is on the free plan and may spin down.
Review Render's current pricing before approving the Blueprint.

## Deploy and migrate existing data

1. Keep the existing SQLite file and its verified local backup in a secure
   location. Do not edit or delete either until migration verification passes.
2. Push the reviewed changes to `main`, then create or sync the Blueprint in
   Render for `Syed789200/Mindpair_study_based_partner`.
3. Wait until Render provisions PostgreSQL and the web service. Do not direct
   real users to the new service yet.
4. Copy the PostgreSQL **Internal Database URL** from Render into a trusted
   local shell as `DATABASE_URL`. Do not commit it or paste it into logs.
5. From a trusted local checkout with the SQLite source file, run:

   ```sh
   export DATABASE_URL='postgresql://...'
   export PYTHON_DOTENV_DISABLED=1
   python migrate_sqlite_to_postgres.py --source mindpair.db
   ```

   The importer refuses to write into non-empty application tables, copies
   users, matches, trainer assignments, quiz questions, answers, and results
   in foreign-key order, preserves IDs, checks destination row counts, resets
   ID sequences, and rolls back on failure. The source SQLite file is never
   modified. The source currently contains one match referencing a user
   record that is already missing. To preserve the match and satisfy
   PostgreSQL's foreign key, the importer creates a non-login `archived`
   placeholder for that missing ID; the original user details cannot be
   recovered from the SQLite file.
6. Confirm the importer's per-table counts match the source inventory, then
   test registration, login, quiz, and matching on the Render URL. Retain the
   original SQLite file and private backup until the PostgreSQL records and
   application behavior have been verified.

On startup, the app creates missing tables and applies the versioned profile
column migration. The WSGI entry point is `app:app`; Render runs:

```sh
gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120
```

The optional `setup_trainers.py` sample-data utility only adds missing sample
trainers; it never deletes users. It is disabled unless
`ALLOW_TRAINER_SEEDING=1` is set and requires a `TRAINER_SEED_PASSWORD` of at
least 12 characters. Do not run it against production data.

## Administrator credential rotation

The SQLite import preserves the existing administrator row and password hash.
Because an older admin helper contained a hard-coded password, rotate that
password before opening the service to users. Set `DATABASE_URL`,
`ADMIN_EMAIL`, and a unique `ADMIN_PASSWORD` (at least 16 characters) through
a trusted secret manager, then run `python manage_admin.py` against the
PostgreSQL database. The script only updates an existing administrator; it
does not create accounts. Remove the temporary `ADMIN_PASSWORD` variable after
the reset and test login using the new secret without printing it.

## Secrets and local data

`SECRET_KEY` and `DATABASE_URL` are configured by the Blueprint and must not
be added to source control. The local `.env` and SQLite database are ignored
and untracked on the current branch; local working copies are retained.
Removing them from the current branch does not remove earlier Git history.
Rotate any credentials that were previously committed, and consider purging
sensitive history after keeping an independent data backup.

Local development uses `mindpair.db` by default; set `MINDPAIR_DB_PATH` to use
another SQLite file. Set `SECRET_KEY` locally for a stable session key; without
it, the development process generates a temporary random key.
