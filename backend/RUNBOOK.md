# LooperVoice — Local Development Runbook

## Prerequisites

| Tool | Version | How to install |
|---|---|---|
| Python | 3.13 | Already installed |
| PostgreSQL | 17 | `winget install --id PostgreSQL.PostgreSQL.17` |
| ngrok | any | `winget install --id Ngrok.Ngrok` (only needed for Twilio webhook testing) |

---

## 1. PostgreSQL

### Start / Stop (requires Admin terminal)
```cmd
net start postgresql-x64-17
net stop postgresql-x64-17
```

### Check service status
```cmd
sc query postgresql-x64-17
```

### Connect to the database
```cmd
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -h 127.0.0.1 -d loopervoice
```
Password: `postgres`

### Create the database (first time only)
```cmd
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -h 127.0.0.1 -c "CREATE DATABASE loopervoice;"
```

### Drop and recreate (nuclear reset)
```cmd
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -h 127.0.0.1 -c "DROP DATABASE IF EXISTS loopervoice;"
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -h 127.0.0.1 -c "CREATE DATABASE loopervoice;"
```

---

## 2. Environment Variables

All config lives in `server/.env`. Required variables:

```env
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost/loopervoice
JWT_SECRET=loopervoice-dev-secret-change-in-prod

# Stripe — leave blank to skip billing during dev
STRIPE_SECRET_KEY=
LOOPERVOICE_PRICE_ID=

# Set to your ngrok URL when testing Twilio webhooks
BOT_WEBHOOK_BASE_URL=http://localhost:8000
```

---

## 3. Database Migrations

All commands run from the `server/` directory with the venv activated.

### Activate the virtual environment
```powershell
# Windows PowerShell
cd server
.\.venv\Scripts\Activate.ps1
```

### Apply all pending migrations (run this after every pull)
```powershell
alembic upgrade head
```

### Roll back one migration
```powershell
alembic downgrade -1
```

### Roll back all migrations (wipes all tables)
```powershell
alembic downgrade base
```

### Check current migration state
```powershell
alembic current
```

### View migration history
```powershell
alembic history
```

### Generate a new migration after changing a model
```powershell
alembic revision --autogenerate -m "describe your change"
```

---

## 4. Run the API Server

```powershell
cd server
.\.venv\Scripts\Activate.ps1
uvicorn main:app --reload --port 8000
```

- API root: http://localhost:8000
- Interactive docs (Swagger UI): http://localhost:8000/docs
- OpenAPI schema: http://localhost:8000/openapi.json
- Health check: http://localhost:8000/health

The `--reload` flag watches for file changes and restarts automatically.

---

## 5. Twilio Webhook Testing (ngrok)

Twilio needs a public HTTPS URL to call your IVR webhook. Use ngrok for local dev:

```powershell
# Install ngrok
winget install --id Ngrok.Ngrok

# Start tunnel (in a separate terminal)
ngrok http 8000
```

Copy the `https://xxxx.ngrok.io` URL and set it in `server/.env`:
```env
BOT_WEBHOOK_BASE_URL=https://xxxx.ngrok.io
```

Then restart the server. Twilio will send webhooks to:
```
https://xxxx.ngrok.io/ivr/call/{course_id}
```

---

## 6. Stripe Setup (optional for dev)

1. Create a free account at https://dashboard.stripe.com
2. Go to **Developers → API keys** → copy the **Secret key** (starts with `sk_test_`)
3. Go to **Products** → create a product called "LooperVoice IVR" → add a **$29/month recurring price**
4. Copy the **Price ID** (starts with `price_`)
5. Add to `server/.env`:
   ```env
   STRIPE_SECRET_KEY=sk_test_xxxx
   LOOPERVOICE_PRICE_ID=price_xxxx
   ```

---

## 7. Full Reset (start from scratch)

```powershell
# 1. Drop and recreate the database (run in Admin cmd)
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -h 127.0.0.1 -c "DROP DATABASE IF EXISTS loopervoice;"
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -h 127.0.0.1 -c "CREATE DATABASE loopervoice;"

# 2. Re-run migrations
cd server
.\.venv\Scripts\Activate.ps1
alembic upgrade head

# 3. Start the server
uvicorn main:app --reload --port 8000
```

---

## 8. Quick Reference

| Task | Command |
|---|---|
| Start server | `uvicorn main:app --reload --port 8000` |
| Run migrations | `alembic upgrade head` |
| Open Swagger UI | http://localhost:8000/docs |
| Check DB connection | `curl http://localhost:8000/health` |
| Start PostgreSQL (admin) | `net start postgresql-x64-17` |
| Stop PostgreSQL (admin) | `net stop postgresql-x64-17` |
| psql prompt | `"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -h 127.0.0.1 -d loopervoice` |
