# TEZCODEMARS CRM — Barber / Salon

Premium SaaS CRM for a barbershop/salon: client booking, master schedule, admin control center, messaging, requests, bonuses, promos, mini-games, analytics, inventory, logs and offline state.

## Stack

HTML + CSS + Vanilla JS → FastAPI → SQLite

No React/Vue/Angular.

## Local

1. Install Python 3.11+.
2. Run `START_WINDOWS.bat`.
3. Open `http://127.0.0.1:8000`.

Demo accounts:

- Admin / `Admin00000000`
- Botir / `Botir00000000`
- Akmal / `Client00000000`

## Google sign-in

The app uses the current Google Identity Services web library. The backend verifies the Google ID token before creating/logging in the local CRM account.

Set:

`GOOGLE_CLIENT_ID=<your Web OAuth 2.0 client ID>`

In Google Cloud, add the deployed Railway domain to the OAuth client's authorized JavaScript origins. Google recommends Google Identity Services for Sign in with Google; authentication-only `openid`, `email`, and `profile` scopes are appropriate here.

## Railway

Railway can deploy this repository directly from GitHub and can auto-deploy on pushes. The included `railway.toml` uses FastAPI/Uvicorn, `$PORT`, and `/api/health` as the health check.

Required environment variable:

`GOOGLE_CLIENT_ID`

For production SQLite persistence, attach a Railway Volume and mount it so `/data` persists between deployments. For larger production workloads, migrate the database layer to PostgreSQL.

## Architecture

Browser → `index.html` → `style.css` + `app.js` → FastAPI REST API → SQLite.

Role permissions are enforced by the backend.
