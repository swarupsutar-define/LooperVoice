# LooperVoice — Server Deployment Guide

This document covers every step taken to deploy LooperVoice (FastAPI backend + Next.js frontend + PostgreSQL) to the Azure VM from scratch, including all issues encountered and how they were fixed.

---

## Server Details

| Item | Value |
|---|---|
| Provider | Microsoft Azure |
| VM Name | cc-Looper-Voice |
| Public IP | 20.121.137.25 |
| OS | Ubuntu (Linux) |
| SSH User | azureuser |
| Backend port | 8010 |
| Frontend port | 3010 |
| DB port | 5432 (internal only) |

---

## 1. SSH Into the Server

```bash
ssh azureuser@20.121.137.25
```

Enter the password when prompted. All subsequent server commands are run inside this SSH session.

---

## 2. Check Server State

After logging in, verify disk space and what is already installed:

```bash
df -h
docker --version
docker-compose --version
```

On first login the server had:
- ~27 GB free disk space
- Docker Engine installed
- `docker-compose` **v1.29.2** installed (this caused problems — see Section 5)
- No containers running (`docker ps` returned empty)

---

## 3. Transfer Project Files to Server (SCP)

We do **not** use `git clone` on the server. Files are built and tested locally, then copied to the server with `scp`. Run all `scp` commands from your **local machine** (Windows PowerShell or CMD).

### 3.1 Transfer the entire project on first deploy

The project was packaged as a tarball and uploaded:

```powershell
# On local machine — package first if needed
# Then SCP the tarball
scp loopervoice.tar.gz azureuser@20.121.137.25:~/loopervoice.tar.gz
```

On the server, extract it:

```bash
cd ~
tar -xzf loopervoice.tar.gz
ls ~/loopervoice/
# Should show: server/  frontend/  docker-compose.yml  docker-compose.prod.yml  etc.
```

### 3.2 Transfer individual files (for updates)

After the initial deploy, only changed files need to be copied. Use the path `~/loopervoice/` (all lowercase) on the server:

```powershell
# Single file
scp d:\LooperVoice\server\bot.py azureuser@20.121.137.25:~/loopervoice/server/bot.py

# Multiple files in one command (run separately — SCP doesn't support multiple sources easily on Windows)
scp d:\LooperVoice\server\routers\ivr_webhook.py   azureuser@20.121.137.25:~/loopervoice/server/routers/ivr_webhook.py
scp d:\LooperVoice\server\services\provision_service.py azureuser@20.121.137.25:~/loopervoice/server/services/provision_service.py
scp d:\LooperVoice\server\routers\ivr_admin.py     azureuser@20.121.137.25:~/loopervoice/server/routers/ivr_admin.py
scp d:\LooperVoice\server\routers\ivr_provision.py azureuser@20.121.137.25:~/loopervoice/server/routers/ivr_provision.py
```

> **Important:** The server path is `~/loopervoice/` (lowercase l). Using `/home/azureuser/LooperVoice/` (uppercase) will fail with "No such file or directory".

---

## 4. Create the Environment File on the Server

The `.env` file is **never** copied via SCP (it contains secrets). Create it manually on the server:

```bash
cd ~/loopervoice/server
nano .env
```

Paste in the required variables. Minimum required:

```env
# Database
DATABASE_URL=postgresql+asyncpg://loopervoice:loopervoice@db:5432/loopervoice

# Twilio (master account — used as fallback if not set in DB system_settings)
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

# OpenAI
OPENAI_API_KEY=sk-...

# Deepgram (STT)
DEEPGRAM_API_KEY=...

# Cartesia (TTS)
CARTESIA_API_KEY=...

# Public-facing HTTPS URL for this server (Cloudflare Tunnel or real domain)
# Twilio signs webhooks with this URL — must match exactly
BOT_WEBHOOK_BASE_URL=https://your-cloudflare-url.trycloudflare.com

# Set to true to skip real Twilio calls during local dev
TWILIO_MOCK_MODE=false

# Admin JWT secret
SECRET_KEY=change-this-to-a-random-secret
```

Save and exit (`Ctrl+O`, `Enter`, `Ctrl+X`).

---

## 5. Fix Docker Compose (Upgrade from v1 to v2)

### Problem

`docker-compose` v1.29.2 crashes with a `KeyError: 'ContainerConfig'` error when used with newer Docker Engine versions:

```
KeyError: 'ContainerConfig'
```

This happens because v1.29.2 is incompatible with Docker Engine versions that removed the `ContainerConfig` field from the inspect API.

### Fix — Install Docker Compose v2 Plugin

Run on the server:

```bash
# Add Docker's official apt repo (if not already added)
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg

echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
  https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt-get update
sudo apt-get install -y docker-compose-plugin
```

Verify the new version:

```bash
docker compose version
# Should print: Docker Compose version v2.x.x
```

### Key difference after upgrade

- **Old (v1):** `docker-compose up -d` (hyphen, separate binary)
- **New (v2):** `docker compose up -d` (space, plugin — built into docker CLI)

All subsequent commands use `docker compose` (no hyphen).

---

## 6. Start the Containers

The project uses two compose files: `docker-compose.yml` (base) and `docker-compose.prod.yml` (production overrides). Always pass both:

```bash
cd ~/loopervoice

# First time — build images and start all services
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml up --build -d

# Check all containers are running
sudo docker ps
```

You should see three containers:
- `loopervoice-backend-1` — FastAPI server on port 8010
- `loopervoice-frontend-1` — Next.js on port 3010
- `loopervoice-db-1` — PostgreSQL on port 5432 (internal)

### Verify services are up

```bash
# Backend health check
curl http://localhost:8010/health

# Frontend (redirects are fine — HTTP 307 is OK)
curl -I http://localhost:3010
```

---

## 7. Run Database Migrations

Alembic migrations run automatically on container start via the `entrypoint.sh` script. To run them manually:

```bash
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml exec backend alembic upgrade head
```

---

## 8. Create the First Admin User

After migrations, create the initial admin user directly in the database:

```bash
# Connect to the PostgreSQL container
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml exec db psql -U loopervoice -d loopervoice
```

Inside psql, insert the admin user (password must be bcrypt-hashed):

```sql
-- Generate hash first if needed (run in Python locally):
-- python -c "import bcrypt; print(bcrypt.hashpw(b'yourpassword', bcrypt.gensalt()).decode())"

INSERT INTO admin_users (email, hashed_password, is_active, created_at)
VALUES (
  'admin@yourdomain.com',
  '$2b$12$your_bcrypt_hash_here',
  true,
  NOW()
);
```

Exit psql with `\q`.

---

## 9. Set Up Cloudflare Tunnel (HTTPS/WSS for Twilio)

### Why Cloudflare Tunnel is needed

Twilio requires **HTTPS/WSS** for all webhooks and media streams. The server has no SSL certificate and no domain name yet. Cloudflare Tunnel provides a free, temporary HTTPS URL that proxies through to the local HTTP server — no domain or cert needed.

Without this:
- Twilio rejects webhook calls (no HTTPS)
- WebSocket media streams fail (Twilio requires `wss://`, not `ws://`)
- Signature validation fails (URL mismatch)

### Install cloudflared

```bash
# Download and install
curl -L https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb -o cloudflared.deb
sudo dpkg -i cloudflared.deb
```

### Start the tunnel (in a separate terminal or screen session)

```bash
# Tunnel to the backend port 8010
cloudflared tunnel --url http://localhost:8010
```

Cloudflare will print a public HTTPS URL like:

```
https://wage-loops-tony-ppm.trycloudflare.com
```

> **Note:** This URL changes every time `cloudflared` restarts. For production use you need a real domain + SSL (see Section 13).

### Update .env with the Cloudflare URL

```bash
nano ~/loopervoice/server/.env
```

Set:
```env
BOT_WEBHOOK_BASE_URL=https://wage-loops-tony-ppm.trycloudflare.com
```

### Rebuild the backend to pick up the new .env

`docker compose restart` does **not** reload `.env` — you must recreate the container:

```bash
cd ~/loopervoice
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d backend
```

> **Always use `up -d` (not `restart`) after changing `.env`** — `restart` keeps the old environment variables.

---

## 10. Add Test IVR Numbers Manually (for Testing Without Purchasing)

To test call routing without going through the full provisioning flow, insert rows directly into the database:

```bash
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml exec db psql -U loopervoice -d loopervoice
```

```sql
-- Insert a test number into ivr_phone_registry
INSERT INTO ivr_phone_registry (phone_number, info, registered_at)
VALUES (
  '+1XXXXXXXXXX',
  '{
    "club_id": 1,
    "club_name": "Test Club",
    "env_name": "Local",
    "dc_base_url": "http://localhost:58947",
    "enable_course_ids": [{"course_id": 1, "course_name": "Test Course", "timezone": "America/New_York"}],
    "status": "number_registered",
    "webhook_url": "https://your-cloudflare-url.trycloudflare.com/ivr/club-call",
    "created_at": "2025-01-01T00:00:00Z",
    "updated_at": "2025-01-01T00:00:00Z"
  }',
  NOW()
);
```

---

## 11. Update Deployment Workflow (After Code Changes)

### For backend Python changes

```powershell
# Local machine — SCP changed files
scp d:\LooperVoice\server\bot.py azureuser@20.121.137.25:~/loopervoice/server/bot.py
# ... copy all changed files ...
```

```bash
# On server — rebuild and restart backend
cd ~/loopervoice
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml up --build -d backend
```

### For frontend changes

```powershell
# Local machine — SCP changed files
scp d:\LooperVoice\docker-compose.prod.yml azureuser@20.121.137.25:~/loopervoice/docker-compose.prod.yml
```

```bash
# On server — rebuild and restart frontend
cd ~/loopervoice
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml up --build -d frontend
```

### To rebuild everything

```bash
cd ~/loopervoice
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml up --build -d
```

---

## 12. Tail Logs for Debugging

```bash
# All services
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f

# Backend only
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f backend

# Last 100 lines
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml logs --tail=100 backend
```

---

## 13. Tunnel Local POS (GolferWebAPI) to Server for Testing

When the POS (GolferWebAPI, ASP.NET) runs locally and the bot server on Azure needs to reach it, use **ngrok**:

```powershell
# On local machine — tunnel port 58947 where GolferWebAPI runs
# IMPORTANT: must use --host-header flag — ASP.NET rejects requests with non-localhost Host headers
ngrok http 58947 --host-header="localhost:58947"
```

ngrok will print a URL like `https://rectify-flatware-oval.ngrok-free.dev`. Update the DB or bot config to point to this URL for the POS base URL.

---

## 14. Docker — Useful Troubleshooting Commands

```bash
# List all containers (including stopped)
sudo docker ps -a

# Force remove a stopped container by name or ID
sudo docker rm <container_id>

# Stop all containers
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml down

# Check environment variables inside a running container
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml exec backend env

# Enter a running container shell
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml exec backend bash

# Check what .env the container loaded
sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml exec backend env | grep BOT_WEBHOOK
```

---

## 15. Pending — SSL and Domain Setup

Currently, Cloudflare Tunnel provides HTTPS temporarily. For production:

1. **Option A (free) — Azure DNS label:**  
   Azure Portal → VM → Overview → DNS name → Configure → assign e.g. `loopervoice.eastus.cloudapp.azure.com`

2. **Option B — Custom domain (~$10/yr):**  
   Buy a domain, point an A record to `20.121.137.25`

3. **Once domain is set up:**

```bash
# Install nginx + certbot
sudo apt-get install -y nginx certbot python3-certbot-nginx

# Get SSL cert
sudo certbot --nginx -d yourdomain.com

# nginx config: proxy 443 → backend 8010 and frontend 3010
```

Update `.env`:
```env
BOT_WEBHOOK_BASE_URL=https://yourdomain.com
```

Remove Cloudflare Tunnel once nginx + SSL is confirmed working.

---

## 16. WebRTC Call Page on Server

The test call page uses WebRTC (`getUserMedia`) which **requires HTTPS**. On plain `http://20.121.137.25:3010` the browser blocks microphone access.

**Fix (once SSL is set up):** Access the frontend via the HTTPS domain — WebRTC will work automatically.

**Temporary fix (before SSL):** Run a second Cloudflare Tunnel for the frontend port:

```bash
cloudflared tunnel --url http://localhost:3010
```

Access the frontend via the HTTPS Cloudflare URL. Also ensure `NEXT_PUBLIC_BOT_SERVER_URL` in `docker-compose.prod.yml` points to the backend's HTTPS URL.

---

## Architecture Summary

```
Browser / Twilio
      │
      ▼ HTTPS
Cloudflare Tunnel
      │
      ▼ HTTP :8010
  [Docker: backend]   FastAPI + Pipecat IVR bot
      │
      ├── [Docker: db]        PostgreSQL :5432
      └── HTTP :3010
  [Docker: frontend]  Next.js admin dashboard
```
