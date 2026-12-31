# Deployment

## Vercel Hobby deployment

The Flask entry point is `app.py` (`app:app`). `vercel.json` builds it as a
Python Function and explicitly includes the Jinja templates and static assets.
Vercel serves requests through Flask, including `/static/...` paths.

### Persistent database and secrets

Vercel's function filesystem is temporary, so the app must not use its local
SQLite file in production. Use a free PostgreSQL database on Neon (choose the
free plan and the pooled connection string). The existing `db.py` automatically
uses PostgreSQL when `DATABASE_URL` is set and now refuses SQLite on Vercel.
SQLite remains available for local development.

In the Neon console, create a database and copy its pooled connection string.
Keep it private. In Vercel, add these environment variables under **Project
Settings → Environment Variables**:

| Name | Value |
| --- | --- |
| `DATABASE_URL` | Neon pooled PostgreSQL connection string, including `sslmode=require` |
| `SECRET_KEY` | A new, random secret (for example, generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`) |

Set both for **Production**. Add them for Preview or Development only if those
environments should access a database; use a separate preview database rather
than production data when possible. A Preview deployment without these
variables reports an unhealthy status at `/healthz` and returns an explicit
503 for application routes. Do not set `VERCEL`; Vercel provides it
automatically. Never add either secret to Git or `vercel.json`.

The `/healthz` endpoint checks production configuration, initializes the
schema, and verifies a database query. It returns HTTP 200 only when the
database is reachable and the production session secret is configured; on
database failure it returns HTTP 503 and writes the detailed exception to the
function logs without exposing credentials in the response.

If existing user data must be retained, migrate it before public launch. From a
trusted machine with the existing SQLite file, install the project
requirements, provide the Neon URL through a non-echoing shell prompt, and run
`python migrate_sqlite_to_postgres.py --source mindpair.db`. The script checks
the import and password hashes. Do not expose the database URL in terminal
logs, source control, or chat. Back up the SQLite file first.

### Vercel project settings

- **Import repository:** `Syed789200/Mindpair_study_based_partner`
- **Root Directory:** `.` (repository root)
- **Framework Preset:** Other
- **Build and Output Settings:** leave custom Build Command, Output Directory,
  and Install Command unset; Vercel uses `vercel.json` and installs
  `requirements.txt`
- **Python Function entry point:** `app.py`, exporting the Flask object `app`
- **Environment:** add `DATABASE_URL` and `SECRET_KEY` as above

### Deploy and verify

1. Create a free Neon project and database; copy the **pooled** connection
   string. Keep its credentials private.
2. Push this repository to GitHub. In Vercel, select **Add New → Project**,
   import `Syed789200/Mindpair_study_based_partner`, and use the settings above.
3. Add `DATABASE_URL` and a unique `SECRET_KEY` to the Production environment.
   Save the settings and deploy (or redeploy if the Git import deployed before
   the variables were added).
4. Open `/healthz` on the Vercel deployment and confirm it returns HTTP 200
   with `status: "ok"`. Then verify the home page and `/static/css/styles.css`,
   and test registration, login, profile editing,
   study-partner matching, and admin access. Vercel creates a public
   `https://<project-name>.vercel.app` URL; add a custom domain later if desired.
5. After changing environment variables, redeploy so the new values are
   available to the function.

Vercel deployments are not performed by this repository change. A successful
deployment must be confirmed from the Vercel dashboard and by testing the live
URL.

## Render deployment

The Blueprint in `render.yaml` provisions a free Flask/Gunicorn Web Service,
generates `SECRET_KEY`, and prompts you to provide `DATABASE_URL`. The Flask
entry point is `app:app`; the start command runs one Gunicorn worker with four
threads and the health check uses `/healthz`.

The Blueprint intentionally does not create a Render PostgreSQL database:
Render's managed PostgreSQL plans may incur charges. For a no-cost setup,
create a PostgreSQL database with a provider that currently offers a free
tier (for example, Neon), then paste its pooled connection URL into the
Blueprint's `DATABASE_URL` prompt. Include `sslmode=require` when required by
the provider. A free Render Web Service can spin down when idle, and free
database plans may have limits or expiration; review current provider terms
and keep backups. SQLite is retained for local development only and must not
be used by the production service.

The service health check calls `/healthz`, which verifies the configured
production secret, connects to PostgreSQL, applies missing schema migrations,
and runs `SELECT 1`. Database initialization is deferred until the first
request and serialized across service instances with a PostgreSQL advisory
lock. Connection attempts use a finite timeout.

## Deploy and migrate existing data

1. Keep the existing SQLite file and its verified local backup in a secure
   location. Do not edit or delete either until migration verification passes.
2. Create a free PostgreSQL database with a provider that currently offers a
   free tier (Neon is one option). Copy its pooled connection URL and ensure
   SSL is required. Then in Render choose **New → Blueprint**, connect
   `Syed789200/Mindpair_study_based_partner`, and select branch
   `copilot/vercel-deploy` (or `main` after merging this branch). Select the
   free Web Service plan and enter the PostgreSQL URL when Render prompts for
   `DATABASE_URL`. Render generates `SECRET_KEY`. Do not put either value in
   source control.
3. Before directing users to the service, visit `/healthz` and confirm it
   returns HTTP 200 with `status: "ok"`. If migrating existing data, keep the
   service private or prevent registrations until import and administrator
   credential rotation are complete.
4. Choose the database URL for the environment running the importer:
   - For a trusted local machine, use the database provider's external
     connection URL and restrict network access to that machine where
     supported. If using a Render-managed database, its **Internal Database
     URL** is for services within Render's private network; the **External
     Database URL** is for trusted external import clients.
   - Use an internal URL only from an authorized Render environment that can
     also access the SQLite source file. Never copy any database URL into
     source control, chat, or logs.
5. From a trusted local checkout containing the original SQLite file, use a
   non-echoing shell prompt to provide the external URL, then run:

   ```sh
   read -rsp "PostgreSQL Database URL: " DATABASE_URL
   printf '\n'
   export DATABASE_URL PYTHON_DOTENV_DISABLED=1
   python migrate_sqlite_to_postgres.py --source mindpair.db
   unset DATABASE_URL PYTHON_DOTENV_DISABLED
   ```

   The importer refuses to write into non-empty application tables, copies
   users, matches, trainer assignments, quiz questions, answers, and results
   in foreign-key order, preserves IDs, verifies each imported password hash,
   checks destination row counts, resets ID sequences, and rolls back on
   failure. PostgreSQL foreign-key constraints validate relationships as
   records are inserted. The source SQLite file is never modified. The source
   currently contains one match referencing a user record that is already
   missing. To preserve the match and satisfy PostgreSQL's foreign key, the
   importer creates a non-login `archived` placeholder for that missing ID;
   the original user details cannot be recovered from the SQLite file.
6. Confirm the importer's per-table counts match the source inventory and its
   user-hash verification succeeds. Remove any temporary external-IP access
   rule if it is no longer needed. Rotate the existing admin password as
   described below, resume the web service, then verify registration, login,
   admin login, quiz, matching, and static assets at the Render URL. Retain the
   original SQLite file and private backup until all database and application
   checks pass.

On the first request, the app creates missing tables and applies the versioned
profile column migration. The WSGI entry point is `app:app`; Render runs:

```sh
gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120
```

The optional `setup_trainers.py` sample-data utility only adds missing sample
trainers; it never deletes users. It is disabled unless
`ALLOW_TRAINER_SEEDING=1` is set and requires a `TRAINER_SEED_PASSWORD` of at
least 12 characters. Do not run it against production data.

## Environment variables

| Variable | Where / purpose |
| --- | --- |
| `DATABASE_URL` | Required by the app; enter the PostgreSQL URL when applying the Blueprint. For a local import or admin rotation, supply the database URL only in a trusted shell. |
| `SECRET_KEY` | Required by the app; Render generates it through the Blueprint. Rotate it in Render if an earlier value was exposed; existing sessions will be invalidated. |
| `PORT`, `RENDER` | Supplied by Render; do not set manually. |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Temporary inputs to `manage_admin.py`; do not save these as persistent service variables. |
| `MINDPAIR_DB_PATH` | Optional local SQLite path; not needed in production. |
| `ALLOW_TRAINER_SEEDING`, `TRAINER_SEED_PASSWORD` | Optional sample-data utility controls; leave unset in production. |
| `HOST`, `FLASK_DEBUG` | Local development settings; Render uses Gunicorn and its assigned port. |

## Administrator credential rotation

The SQLite import preserves the existing administrator row and password hash.
Because an older admin helper contained a hard-coded password, rotate that
password before opening the service to users. In a trusted Bash shell, provide
the production database URL and new admin credentials through non-echoing
prompts, then run the utility:

```sh
read -rsp "Render PostgreSQL URL: " DATABASE_URL
printf '\n'
read -rp "Existing admin email: " ADMIN_EMAIL
read -rsp "New unique admin password (16+ characters): " ADMIN_PASSWORD
printf '\n'
export DATABASE_URL ADMIN_EMAIL ADMIN_PASSWORD PYTHON_DOTENV_DISABLED=1
python manage_admin.py
unset DATABASE_URL ADMIN_EMAIL ADMIN_PASSWORD PYTHON_DOTENV_DISABLED
```

Use the External Database URL for a local shell or the Internal Database URL
from an authorized Render environment. The script only updates an existing
administrator; it does not create accounts. Test login using the new password
without printing it.

## Secrets and local data

`SECRET_KEY` and `DATABASE_URL` are configured by the Blueprint and must not
be added to source control. The local `.env` and SQLite database are ignored
and untracked on the current branch; local working copies are retained.
Removing them from the current branch does not remove earlier Git history.
Rotate any credentials that were previously committed with the provider that
issued each credential; changing the current Render environment alone does
not revoke old credentials. Consider purging sensitive history only after
keeping an independent data backup and coordinating the history rewrite.

Local development uses `mindpair.db` by default; set `MINDPAIR_DB_PATH` to use
another SQLite file. Set `SECRET_KEY` locally for a stable session key; without
it, the development process generates a temporary random key.
