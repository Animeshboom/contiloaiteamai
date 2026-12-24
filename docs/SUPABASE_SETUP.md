# Switching StudioTrack to Supabase

These steps move a **deployed** StudioTrack to a Supabase database and Supabase sign-in.

**Local development does not use Supabase.** `run_local.ps1` uses a SQLite file and local sign-in, and the app
refuses a remote database or Supabase project read from a `.env` file.

## What goes where

| Value | Where | Secret? |
|---|---|---|
| Project URL `https://<ref>.supabase.co` | backend `.env` `SUPABASE_URL`, frontend `.env.local` `VITE_SUPABASE_URL` | no |
| Publishable key `sb_publishable_…` | backend `SUPABASE_PUBLISHABLE_KEY`, frontend `VITE_SUPABASE_PUBLISHABLE_KEY` | no |
| Secret key `sb_secret_…` (or legacy `service_role`) | backend `SUPABASE_SERVICE_ROLE_KEY` **only** | **yes** |
| Database connection string | backend `DATABASE_URL` | **yes** |

Never put the secret key or the database password in the frontend, in chat, or in git.

## 1. Lock down sign-ups

Supabase dashboard → **Authentication → Sign In / Providers → Email**:

- Turn **off** "Allow new users to sign up". Accounts are created by the admin inside StudioTrack.
  (Even if someone signs up anyway, the API refuses any Supabase user that is not linked to a
  StudioTrack account, but there is no reason to allow it.)
- "Confirm email" can stay on. Accounts created by StudioTrack are marked as confirmed.

## 2. Copy the keys

**Project Settings → API Keys**: copy the publishable key and the secret key.

## 3. Database connection string

Click **Connect** (top of the dashboard) → **Session pooler** → copy the URI, put in your database password,
and add `?sslmode=require` at the end:

```
DATABASE_URL=postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require
```

## 4. Backend settings (hosting provider)

Enter these in your host's environment variables (Vercel, Render), not in a file in the project:

```
ENVIRONMENT=production
AUTH_PROVIDER=supabase
SUPABASE_URL=https://<ref>.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
SUPABASE_SERVICE_ROLE_KEY=sb_secret_...
LOGIN_ID_EMAIL_DOMAIN=staff.studiotrack.app
DATABASE_URL=...from step 3...
EMAIL_ENABLED=false
```

Production also needs `JWT_SECRET_KEY`, `EMAIL_APPROVAL_SECRET` and `CORS_ORIGINS`: see the table in
[PRODUCTION_DEPLOYMENT_GUIDE.md](../PRODUCTION_DEPLOYMENT_GUIDE.md#vercel-settings-to-check-before-pushing).
`SUPABASE_JWT_SECRET` stays empty for new projects: the API checks tokens against the project's public
signing keys automatically. Only projects still on the legacy HS256 "JWT secret" need it.

## 5. Create or update the tables (manual, after a backup)

Migrations are never applied by a deploy. If the database already holds data, **back it up first**.
From your PC, in `backend/`, set the values in that shell only:

```bash
# These act on the real project, so say so in the shell (a .env file is not enough).
export ENVIRONMENT=production
export DATABASE_URL='...from step 3...'
python -m alembic current                          # where the database is now
python -m alembic upgrade head                     # creates or updates tables and turns on RLS
```

For a **new** project only, also create the first admin (this creates the admin's Supabase login):

```bash
export AUTH_PROVIDER=supabase SUPABASE_URL='https://<ref>.supabase.co'
export SUPABASE_PUBLISHABLE_KEY='sb_publishable_...' SUPABASE_SERVICE_ROLE_KEY='sb_secret_...'
ADMIN_EMAIL=you@studio.com ADMIN_PASSWORD='a-long-password' ADMIN_NAME="Your Name" \
  python -m scripts.create_admin --bootstrap
```

Close that shell afterwards.

**Row Level Security** is turned on for every table by the migrations. That matters on Supabase: without it,
anyone with the (public) publishable key could read the tables through Supabase's Data API. The
StudioTrack API connects as the table owner, so it is not affected.

## 6. Frontend settings

Set `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` and `VITE_LOGIN_ID_EMAIL_DOMAIN` where the frontend is
built, then redeploy (Vite bakes them in at build time). Leave them commented out in `frontend/.env.local`.

## 7. Check

- Sign in on the deployed site as the admin. Add an artist without an email; note the Employee ID and password shown once.
- Sign in as that artist with the Employee ID. Signing in on a second device signs the first one out.
- In Supabase **Authentication → Users** you see `emp001@staff.studiotrack.app` etc.

## Going back to local sign-in

Set `AUTH_PROVIDER=local` on the host and remove the `VITE_SUPABASE_*` variables, then redeploy. Accounts created
while on Supabase have no local password: reset them from the admin screens.

Email stays off (`EMAIL_ENABLED=false`) until Gmail is set up (`docs/GMAIL_SETUP.md`); notifications are in-app
only. WhatsApp can be added later as a channel (`backend/app/services/channels.py`).
