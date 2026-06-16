from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

DOC_PATH = r"d:\project\LooperVoice\server\LooperVoice_IVR_Integration_Docs.docx"
doc = Document(DOC_PATH)

def heading(text, level=1):
    p = doc.add_heading(text, level=level)
    run = p.runs[0] if p.runs else p.add_run(text)
    run.font.color.rgb = RGBColor(0x1a, 0x56, 0x76)
    return p

def body(text):
    p = doc.add_paragraph(text)
    p.runs[0].font.size = Pt(11)
    return p

def bullet(text):
    p = doc.add_paragraph(text, style='List Bullet')
    p.runs[0].font.size = Pt(11)
    return p

def label(text):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = True
    run.font.size = Pt(11)
    return p

def code_block(text):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.font.name = 'Courier New'
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x23, 0x63, 0x2e)
    p.paragraph_format.left_indent = Inches(0.4)
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), 'F4F4F4')
    p._element.get_or_add_pPr().append(shd)
    return p

def spacer():
    doc.add_paragraph("")

# ── Section 11 ────────────────────────────────────────────────────────────────

doc.add_page_break()

heading("11. To Enable IVR Over a Real Phone Call — Telnyx Setup")

body(
    "Currently the bot runs in browser mode (WebRTC) — meaning someone must open "
    "http://localhost:7860/client in Chrome to talk to it. "
    "If you want real callers to dial a phone number and reach the bot, "
    "you need to connect Telnyx as the telephony provider."
)

spacer()
body(
    "The good news: all the Telnyx code is already written in bot.py. "
    "You only need to add the credentials and configure one webhook URL in the Telnyx portal."
)

spacer()

heading("11.1 What You Need", level=2)

label("1. Telnyx Account + API Key")
bullet("Sign up at telnyx.com")
bullet("Go to API Keys → create a key")
bullet("Add it to server/.env:")
code_block("TELNYX_API_KEY=KEY01xxxxxxxxxxxxxxxxxxxxxxxx")

spacer()
label("2. A Telnyx Phone Number")
bullet("In Telnyx portal → Numbers → Buy a number (local or toll-free)")
bullet("This is the number callers will dial to reach the golf course IVR")

spacer()
label("3. A Public URL for the Bot")
bullet("Telnyx needs to reach your bot over the internet — localhost does not work")
bullet("Use ngrok to expose the bot publicly while testing:")
code_block("ngrok http 7860")
bullet("This gives you a URL like https://abc123.ngrok.io — use this in the next step")
bullet("For production, deploy the bot to a cloud server with a fixed domain")

spacer()
label("4. Configure a TeXML App in Telnyx Portal")
bullet("Telnyx portal → Voice → TeXML Apps → Create new app")
bullet("Set Webhook URL to: https://your-ngrok-url/ws/telnyx")
bullet("Assign your purchased phone number to this app")
bullet("That's it — Telnyx will now route incoming calls to your bot")

spacer()

heading("11.2 Run the Bot in Phone Mode", level=2)
body("Instead of --transport webrtc, use --transport websocket:")
code_block(".venv\\Scripts\\python.exe bot.py --transport websocket")
body(
    "The bot will listen for incoming Telnyx WebSocket streams. "
    "Audio runs at 8000 Hz (standard phone quality) — this is already handled automatically."
)

spacer()

heading("11.3 How It Works", level=2)
body("Once Telnyx is configured, the call flow is:")
bullet("Caller dials the Telnyx phone number")
bullet("Telnyx routes the call audio to your bot via WebSocket")
bullet("The same STT → GPT-4o → TTS pipeline runs exactly as in browser mode")
bullet("Bot speaks back through Telnyx to the caller's phone")
bullet("No browser, no WebRTC — purely over the phone network")

spacer()
body(
    "Summary: adding Telnyx requires only two things — "
    "a TELNYX_API_KEY in .env and a webhook URL set in the Telnyx portal. "
    "All the code is already in place."
)

doc.save(DOC_PATH)
print(f"Section 11 appended: {DOC_PATH}")
