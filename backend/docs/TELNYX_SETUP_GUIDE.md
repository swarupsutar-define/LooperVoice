# Telephony Setup Guide — LooperVoice IVR

Complete guide for connecting LooperVoice to a telephony provider (Telnyx, Twilio, Plivo, Exotel) for real phone calls.
Written from actual setup experience including all complications encountered.

**Status: Fully tested and working as of 2026-05-14.**
Tested with Telnyx (via Zoiper) and Twilio (via Jio mobile). Both working end-to-end.

---

## How to Run the Project

### Prerequisites
- ngrok installed and running (for phone call testing)
- `.env` filled with API keys
- Python venv activated or use `.venv\Scripts\python`

### Start ngrok (keep running in a separate terminal)
```powershell
ngrok http 7860
```
Note the hostname from the output, e.g. `rectify-flatware-oval.ngrok-free.dev`

### Start commands by mode

| Mode | Command | Use case |
|---|---|---|
| **WebRTC (browser)** | `python bot.py -t webrtc` | Local testing, no phone needed |
| **Twilio** | `python bot.py -t twilio -x your-ngrok-hostname` | Real phone calls via Twilio |
| **Telnyx** | `python bot.py -t telnyx -x your-ngrok-hostname` | Real phone calls via Telnyx |
| **Plivo** | `python bot.py -t plivo -x your-ngrok-hostname` | Real phone calls via Plivo |
| **Exotel** | `python bot.py -t exotel` | No `-x` flag needed for Exotel |

The `-x` flag tells the bot what public hostname to embed in the webhook response so Telnyx/Twilio knows where to connect the WebSocket audio stream. Without it, calls will connect but audio won't work.

### Test via browser (no phone needed)
```powershell
python bot.py -t webrtc
```
Open `http://localhost:7860/client` → click connect → talk to the bot directly.
Tests everything (STT, GPT-4o, TTS, booking tools) without needing any telephony account.

### Switch between providers
Set `TELEPHONY_PROVIDER` in `server/.env` to match the `-t` flag:
```env
TELEPHONY_PROVIDER=twilio   # or telnyx, plivo, exotel
```

---

## All Providers Work the Same Way

The setup pattern is **identical** across all providers:

1. **Get credentials** — API key or Account SID + Auth Token from their portal
2. **Buy a number** — search and purchase from their portal
3. **Point the number at your webhook** — set `https://your-ngrok-hostname` on the number
4. **Start the bot with the right `-t` flag** — `-t twilio`, `-t telnyx`, `-t plivo` etc.

What differs between providers:
- What the credentials are called (API key vs Account SID + Auth Token)
- Where in their portal you configure the webhook
- Minor `call_data` field differences (e.g. Twilio doesn't send a `from` key like Telnyx does)

Pipecat abstracts all audio encoding differences via its serializers — the bot pipeline itself does not change between providers.

---

## Overview

Telnyx/Twilio gives LooperVoice a real phone number.
When someone calls that number, the provider hits your bot's webhook, your bot responds with XML,
and the provider opens a WebSocket audio stream to your bot — the voice pipeline then handles the call.

```
Caller dials Telnyx number
        ↓
Telnyx POST → https://your-public-url/ (webhook)
        ↓
Bot replies with TeXML (contains WebSocket URL)
        ↓
Telnyx opens WebSocket → wss://your-public-url/ws
        ↓
Audio streams bidirectionally — bot handles the call
```

---

## Step 1 — Create a Telnyx Account

1. Go to [telnyx.com](https://telnyx.com) and sign up
2. Telnyx offers a freemium plan with free trial credit — no card required to start
3. Verify your email and complete onboarding

**Freemium limitation to know upfront:**
- Inbound calls (someone calling your Telnyx number) work fine on freemium
- Outbound calls from Telnyx SIP connections are blocked unless you add billing credit or verify destination numbers
- For testing: call your Telnyx number from a mobile with international calling enabled — this is inbound and works on freemium

---

## Step 2 — Get Your API Key

1. Log in to Telnyx portal
2. Left sidebar → **API Keys**
3. Copy the **v2 API key** (starts with `KEY0...`)
4. Paste it into `server/.env`:

```env
TELNYX_API_KEY=KEY019E21BC77FFA0BF1EF844F468F1907A_xxxxxxxxxxxx
```

**Note:** There are v1 and v2 keys. Always use **v2** — the bot's `TelnyxFrameSerializer` requires it.

---

## Step 3 — Buy a Phone Number

1. Left sidebar → **Numbers → Search & Buy**
2. Select features:
   - **Voice** — required (this is what your bot uses)
   - SMS — not needed, skip
3. Number type:
   - **Local** — cheapest, works for testing
   - Toll-free — better for production (callers don't pay), costs more
4. Search by area code matching the golf course's region (e.g. `404` for Georgia)
5. Add to cart → checkout
   - On freemium the cost is deducted from free trial credit, no card charged

---

## Step 4 — Expose Your Local Bot (ngrok)

Telnyx needs a **public HTTPS URL** to reach your bot running on localhost.
Use ngrok to create a tunnel:

```powershell
ngrok http 7860
```

Output will show:
```
Forwarding  https://rectify-flatware-oval.ngrok-free.dev -> http://localhost:7860
```

**Note your public hostname** — e.g. `rectify-flatware-oval.ngrok-free.dev`

The free ngrok URL changes every time you restart ngrok. If you restart ngrok you must:
- Update the Telnyx TeXML Application webhook URL
- Restart the bot with the new `-x` hostname

---

## Step 5 — Create a TeXML Application

This is the critical wiring step. The TeXML Application tells Telnyx what to do when your number receives a call.

### How it works
When a call comes in, Telnyx sends an HTTP POST to your webhook URL.
Your bot responds with this XML:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Connect>
    <Stream url="wss://your-public-url/ws" bidirectionalMode="rtp"></Stream>
  </Connect>
  <Pause length="40"/>
</Response>
```

This XML tells Telnyx to open a WebSocket to `/ws` on your bot for the audio stream.
The bot generates this XML automatically when started with `-t telnyx -x your-hostname`.

### Finding TeXML Applications in the portal

In the Telnyx portal the menu path is:
**Voice → Programmable Voice → TeXML Applications**

"TeXML Applications" does NOT appear directly under Voice — you must click **Programmable Voice** first to expand it.

### Steps in Telnyx portal

1. Left sidebar → **Voice → Programmable Voice → TeXML Applications**
2. Click **Create New Application**
3. Fill in:

| Field | Value |
|---|---|
| Application name | `LooperVoice` (or anything) |
| Webhooks → Custom URL (first field) | `https://your-ngrok-hostname/` |
| Voice Method | **POST** |
| Failover URL | leave empty |
| Advanced settings | leave all default |

4. Click **Save / Create**

**Important details:**
- Webhook URL is **HTTP/HTTPS** (`https://...`), NOT `wss://` — Telnyx does the HTTP POST first, then opens the WebSocket separately based on what the bot returns
- The path is `/` (root) — the bot handles it at the root route
- Include the trailing slash
- There IS a **Voice Method** dropdown (GET or POST) — select **POST**
- There is no separate "Webhook API Version" field in the TeXML app form — ignore it
- The form has two URL fields under Webhooks — only fill the first one (Custom URL)

---

## Step 6 — Assign Phone Number to TeXML App

The number and the TeXML App are separate things. You must link them:

1. Left sidebar → **Numbers → My Numbers**
2. Click your phone number
3. Go to the **Voice** tab or **Voice & Messaging** section
4. Find **Connection** or **Assign Connection** dropdown
5. Select the TeXML App you created (`LooperVoice`)
6. Hit **Save**

After this, any call to that number triggers the TeXML App webhook.

**Complication encountered:** The number may default to a previously created "Voice API" or SIP connection (e.g. "demo voice") instead of the TeXML app. Always verify the Connection field shows your TeXML app name after saving. If a previous connection is shown and the TeXML app doesn't appear in the dropdown, make sure the TeXML app was created under **Programmable Voice** (not under Call Control or SIP Trunking).

---

## Step 7 — Create a SIP Connection (for testing via softphone)

This step is only needed if you want to make test calls from a softphone like Zoiper.
For testing via a real mobile with international calling, you can skip this.

1. Left sidebar → **Voice → SIP Trunking → Credential Trunking** (or IP Trunking)
2. Click **Create Connection**
3. Fill in:
   - **Name:** `sip demo` (anything)
   - Latency settings: leave default
   - Webhook URLs: leave empty for testing
   - API Version: **v2**
4. Save

### Add SIP Credentials

Inside your SIP Connection → **Credentials** tab → **Add Credential**:
- **Username:** `loopertest` (you choose)
- **Password:** `Test1234!` (must have uppercase + number)

### In Zoiper (softphone):

Add Account → SIP:
- Username: `loopertest`
- Password: `Test1234!`
- Domain / Hostname: `sip.telnyx.com`

### Complication: Outbound Voice Profile required

When trying to dial from Zoiper you will get:
> "Outbound calling not enabled — no Outbound Voice Profile assigned"

Fix:
1. **Voice → Outbound Voice Profiles → Create Profile** (leave all defaults, just give it a name)
2. Go back to your SIP Connection → assign the profile

### Complication: Freemium blocks unverified destinations

Even after assigning the Outbound Voice Profile, freemium accounts block calls to unverified numbers:
> "Cannot make calls — non verified number at this account level D60"

Options:
- Add billing credit to Telnyx (removes restriction immediately, $5 minimum)
- Verify the destination number in **Account → Verified Numbers**
- **Simplest workaround:** skip Zoiper, call from a real mobile with international calling enabled instead — inbound calls are not restricted on freemium

---

## Step 8 — Start the Bot

### Start ngrok (keep running in a separate terminal)
```powershell
ngrok http 7860
```

### Start the bot in Telnyx mode
```powershell
cd d:\project\LooperVoice\server
.venv\Scripts\python bot.py -t telnyx -x rectify-flatware-oval.ngrok-free.dev
```

Replace `rectify-flatware-oval.ngrok-free.dev` with your actual ngrok hostname.

The `-t telnyx` flag:
- Starts the FastAPI server on port 7860
- Registers a POST `/` route that returns the TeXML with WebSocket URL
- Registers a WebSocket `/ws` route that handles the audio stream

The `-x` flag:
- Embeds your public hostname into the TeXML response
- Without this the XML would have a wrong/empty URL and calls would fail

Expected output when bot starts:
```
INFO - Pipecat 0.0.105 ...
INFO - Started server process [xxxxx]
INFO - Application startup complete.
INFO - Uvicorn running on http://localhost:7860
```

When a call connects you will see:
```
INFO - Incoming call from: +91xxxxxxxxxx
INFO - Client connected
```

---

## Step 9 — Make a Test Call

### Option A — From mobile with international calling (recommended for freemium)
Simply dial your Telnyx number from your mobile: `+1xxxxxxxxxx`
This is an inbound call to Telnyx — no freemium restrictions apply.

**Complication encountered (Jio SIM, India):** Jio and some Indian carriers block calls to US VoIP/virtual numbers even with an ISD pack. The call drops after 2-3 seconds and Telnyx reports 0 calls received — meaning the carrier drops it before Telnyx ever sees it. If this happens, use Option B (Zoiper with Telnyx credit) or Option C (WebRTC browser).

### Option B — From Zoiper softphone
Requires Outbound Voice Profile + either billing credit or verified number (see Step 7 complications).

### Option C — WebRTC browser test (no phone needed)
```powershell
.venv\Scripts\python bot.py -t webrtc
```
Open `http://localhost:7860/client` in browser — click connect — talk to the bot.
Tests all bot logic (STT, GPT-4o, TTS, booking tools) without needing Telnyx at all.

---

## Environment Variables Summary

All Telnyx-related variables in `server/.env`:

```env
TELNYX_API_KEY=KEY019E21BC77FFA0BF1EF844F468F1907A_xxxxxxxxxxxx
```

That is the only Telnyx variable needed. Everything else (ngrok hostname, port) is passed as CLI flags at runtime.

---

## Quick Reference — What Lives Where

| Thing | Location |
|---|---|
| API Key | Telnyx portal → API Keys |
| Phone Number | Telnyx portal → Numbers → My Numbers |
| TeXML App (webhook) | Telnyx portal → Voice → TeXML Applications |
| Number ↔ App link | Numbers → My Numbers → click number → Voice tab |
| SIP credentials | Voice → SIP Trunking → your connection → Credentials tab |
| API key in code | `server/.env` → `TELNYX_API_KEY` |
| Bot startup command | `python bot.py -t telnyx -x your-ngrok-hostname` |
| Webhook path | `https://your-ngrok-hostname/` (POST, root) |
| WebSocket path | `wss://your-ngrok-hostname/ws` |

---

## Audio Fix — OpenAI TTS Distortion on Phone Calls

**Problem:** When using `TTS_PROVIDER=openai`, the bot's voice is completely distorted and unintelligible on phone calls.

**Root cause:** OpenAI TTS only supports 24kHz audio output. The bot was passing `sample_rate=8000` (Telnyx phone rate) to OpenAI TTS, but OpenAI ignores this and always outputs 24kHz. Pipecat then sent 24kHz audio labelled as 8kHz to Telnyx, causing severe distortion.

**Fix applied in `server/bot.py`:**

```python
# Before (broken):
sample_rate=audio_sample_rate,  # was 8000 for Telnyx — OpenAI ignores this

# After (fixed):
sample_rate=24000,  # OpenAI TTS only supports 24kHz; TelnyxFrameSerializer resamples to 8kHz
```

`TelnyxFrameSerializer` handles downsampling from 24kHz to 8kHz PCMU automatically.

**Alternative:** Use `TTS_PROVIDER=cartesia` — Cartesia natively supports 8kHz and has no sample rate issues on phone calls. Requires Cartesia API credits.

---

---

## Twilio Setup (Alternative to Telnyx)

**Status: Fully tested and working as of 2026-05-14.**

Pipecat natively supports Twilio via `-t twilio`. The setup is simpler than Telnyx.

### Step 1 — Get credentials
Twilio Console dashboard → copy **Account SID** and **Auth Token**

### Step 2 — Add to `.env`
```env
TELEPHONY_PROVIDER=twilio
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=xxxxxxxxxxxx
```

### Step 3 — Configure webhook on your number
Twilio Console → **Phone Numbers → Manage → Active Numbers** → click your number → **Voice Configuration**:
- **A call comes in** → Webhook → `https://your-ngrok-hostname`
- Method → **POST**
- Save

### Step 4 — Verify your caller ID (free trial only)
Twilio free trial only accepts calls from verified numbers:
- Twilio Console → **Phone Numbers → Verified Caller IDs** → Add your mobile number
- Twilio calls/SMS you with a code → verify it

### Step 5 — Start bot
```powershell
python bot.py -t twilio -x your-ngrok-hostname
```

### Twilio free trial behaviour
When calling your Twilio number on a trial account, you hear:
> "This call is from a Twilio trial account. Press any key to execute your code."

Press any key → bot starts. This message is removed when you upgrade.

### Twilio-specific code fix
Twilio's `call_data` does not include a `"from"` key (unlike Telnyx which does).
Fixed in `bot.py` — changed `call_data["from"]` → `call_data.get("from", "unknown")` to prevent `KeyError` crash.

---

## Switching Between Providers

Set `TELEPHONY_PROVIDER` in `.env` and use matching `-t` flag:

| Provider | `.env` | Start command |
|---|---|---|
| Telnyx | `TELEPHONY_PROVIDER=telnyx` | `python bot.py -t telnyx -x hostname` |
| Twilio | `TELEPHONY_PROVIDER=twilio` | `python bot.py -t twilio -x hostname` |

---

## Common Errors and Fixes

| Error | Cause | Fix |
|---|---|---|
| `Cannot make calls — non verified D60` | Telnyx freemium blocks outbound to unverified numbers | Add billing credit or use inbound call from mobile |
| `Outbound calling not enabled` | No Outbound Voice Profile on SIP connection | Create a profile in Voice → Outbound Voice Profiles and assign it |
| Bot doesn't pick up the call | Webhook URL wrong or bot not running | Check ngrok is running, bot is started with correct `-x` hostname |
| Bot picks up but no audio | `-x` hostname mismatch | Ensure the hostname in `-x` exactly matches ngrok output (no `https://`) |
| Call goes to voicemail / disconnects immediately | Number not assigned to TeXML App | Numbers → My Numbers → assign TeXML App |
| Voice completely distorted on phone call | OpenAI TTS 24kHz/8kHz mismatch | Set `sample_rate=24000` in OpenAITTSService — see Audio Fix section above |
| Telnyx reports 0 calls, call drops after 2-3 seconds | Indian carrier (Jio) blocking US VoIP numbers | Use Zoiper with Telnyx credit or WebRTC browser test instead |
| `KeyError: 'from'` on Twilio call | Twilio call_data has no `from` key | Use `call_data.get("from", "unknown")` — already fixed in bot.py |
| Twilio `21264 From number not verified` | Free trial blocks unverified caller IDs | Add your mobile number to Verified Caller IDs in Twilio Console |
| `603 Decline` in Twilio call logs | Webhook URL wrong or not set on the number | Verify webhook URL in Phone Numbers → Active Numbers → Voice Configuration |
