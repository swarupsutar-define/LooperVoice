# Looper Voice-new

A Pipecat AI voice agent built with a cascade pipeline (STT → LLM → TTS).

## Configuration

- **Bot Type**: Telephony
- **Transport(s)**: Telnyx, Daily (WebRTC)
- **Pipeline**: Cascade
  - **STT**: Deepgram
  - **LLM**: OpenAI
  - **TTS**: Cartesia
- **Features**:
  - Audio Recording
  - Transcription
  - Observability (Whisker + Tail)

## Setup

### Setting Up Telnyx

#### 2. Purchase a Phone Number

If you haven't already, purchase a number from Telnyx:

- Log in to the [Telnyx Portal](https://portal.telnyx.com/)
- [Buy a number](https://portal.telnyx.com/#/numbers/buy-numbers)

#### 3. Create a TeXML Bin

A TeXML Bin contains the XML that tells Telnyx how to handle incoming calls.

1. Go to your [TeXML Bin configuration page](https://portal.telnyx.com/#/call-control/texml-bin)
2. Click **Create new TeXML Bin**
3. In the "Name" field, provide a name
4. Leave the "URL" field blank
5. In the "Content" field, add the TeXML:

    **For Local Development:**

    ```xml
    <?xml version="1.0" encoding="UTF-8"?>
    <Response>
      <Connect>
        <Stream url="wss://your-url.ngrok.io/ws" bidirectionalMode="rtp"></Stream>
      </Connect>
      <Pause length="40"/>
    </Response>
    ```

    Replace `your-url.ngrok.io` with your ngrok URL.

    **For Pipecat Cloud:**

    ```xml
    <?xml version="1.0" encoding="UTF-8"?>
    <Response>
      <Connect>
        <Stream url="wss://api.pipecat.daily.co/ws/telnyx?serviceHost=AGENT_NAME.ORGANIZATION_NAME" bidirectionalMode="rtp"></Stream>
      </Connect>
      <Pause length="40"/>
    </Response>
    ```

    Replace:
    - `AGENT_NAME` with the name of the agent you deployed to Pipecat Cloud
    - `ORGANIZATION_NAME` with the name of your Pipecat Cloud organization

6. Click **Save**

#### 3. Create a TeXML Application

1. Go to your [TeXML configuration page](https://portal.telnyx.com/#/call-control/texml)
2. Create a new TeXML app (if one doesn't exist already):
   - Add an application name
   - Under Webhooks, select **POST** as the "Voice Method"
   - Select **TeXML Bin URL** under Webhook URL Method
   - Select the TeXML Bin you created in the previous step
   - Click **Create** to save

   > Note: You'll see subsequent pages to set up SIP and Outbound - both are not required, so just skip them.

#### 4. Assign TeXML Application to Your Number

1. Navigate to [Manage Numbers](https://portal.telnyx.com/#/numbers/my-numbers)
2. Click the pencil icon next to your phone number
3. Select the TeXML application you just created
4. Click **Save**

### Server

1. **Navigate to server directory**:

   ```bash
   cd server
   ```

2. **Install dependencies**:

   ```bash
   uv sync
   ```

3. **Configure environment variables**:

   ```bash
   cp .env.example .env
   # Edit .env and add your API keys
   ```

4. **Run the bot**:

   **For local development:**
   - Daily: `uv run bot.py --transport daily`

   **For telephony deployment:**
   - Run ngrok: `ngrok http 7860`
   - Run bot:
     - Telnyx: `uv run bot.py --transport telnyx --proxy your_url.ngrok.io`

## Project Structure

```
Looper Voice-new/
├── server/              # Python bot server
│   ├── bot.py           # Main bot implementation
│   ├── pyproject.toml   # Python dependencies
│   ├── .env.example     # Environment variables template
│   ├── .env             # Your API keys (git-ignored)
│   └── ...
├── .gitignore           # Git ignore patterns
└── README.md            # This file
```
## Observability

This project includes observability tools to help you debug and monitor your bot:

### Whisker - Live Pipeline Debugger

**Whisker** is a live graphical debugger that lets you visualize pipelines and debug frames in real time.

With Whisker you can:

- 🗺️ View a live graph of your pipeline
- ⚡ Watch frame processors flash in real time as frames pass through them
- 📌 Select a processor to inspect the frames it has handled
- 🔍 Filter frames by name to quickly find the ones you care about
- 🧵 Select a frame to trace its full path through the pipeline
- 💾 Save and load previous sessions for review and troubleshooting

**To use Whisker:**

1. Run an ngrok tunnel to expose your bot:

   ```bash
   ngrok http 9090
   ```

   > Tip: Use `--subdomain` for a repeatable ngrok URL

2. Navigate to [https://whisker.pipecat.ai/](https://whisker.pipecat.ai/) and enter your ngrok URL (e.g., `your-subdomain.ngrok.io`)

3. Once your bot is running, press connect

### Tail - Terminal Dashboard

**Tail** is a terminal dashboard that lets you monitor your Pipecat sessions in real time.

With Tail you can:

- 📜 Follow system logs in real time
- 💬 Track conversations as they happen
- 🔊 Monitor user and agent audio levels
- 📈 Keep an eye on service metrics and usage

**To use Tail:**

1. Run your bot (in one terminal)

2. Launch Tail in another terminal:
   ```bash
   pipecat tail
   ```
## Learn More

- [Pipecat Documentation](https://docs.pipecat.ai/)
- [Pipecat GitHub](https://github.com/pipecat-ai/pipecat)
- [Pipecat Examples](https://github.com/pipecat-ai/pipecat-examples)
- [Discord Community](https://discord.gg/pipecat)