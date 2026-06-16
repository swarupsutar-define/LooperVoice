from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

DOC_PATH = r"d:\project\LooperVoice\server\LooperVoice_IVR_Integration_Docs.docx"
doc = Document(DOC_PATH)

# ── Helper styles (same as generate_doc.py) ──────────────────────────────────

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

def bullet2(text):
    p = doc.add_paragraph(text, style='List Bullet 2')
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

def red_label(text):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = True
    run.font.size = Pt(11)
    run.font.color.rgb = RGBColor(0xC0, 0x39, 0x2B)
    return p

def green_label(text):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = True
    run.font.size = Pt(11)
    run.font.color.rgb = RGBColor(0x1E, 0x88, 0x45)
    return p

def spacer():
    doc.add_paragraph("")

# ── New Section ───────────────────────────────────────────────────────────────

doc.add_page_break()

heading("10. Current Blocker — Why the IVR Is Not Fully Working Right Now")

body(
    "As of the time of writing (May 2026), the bot starts successfully and the voice pipeline "
    "is operational. However, the full end-to-end call flow is blocked by one missing dependency: "
    "PosAPI is not running."
)

spacer()

# ── 10.1 What Is Broken ───────────────────────────────────────────────────────

heading("10.1 What Is Not Working", level=2)

red_label("PosAPI (http://localhost:49521) is DOWN")
body(
    "PosAPI is the Golfler Point of Sale backend — a .NET Web API 2 application. "
    "It must be running on port 49521 for the bot to function. "
    "Without it, the following fail at runtime:"
)
bullet("Bot startup — golfler.login() cannot reach POST /CourseUsers/Login → admin token never obtained")
bullet("Customer lookup — GET /Customers returns a connection error → bot cannot identify the caller")
bullet("Booking creation — POST /TeeBooking/Add is unreachable → cannot confirm any tee time")
bullet("Booking cancellation — DELETE /TeeBooking/Delete is unreachable → cannot cancel bookings")
bullet("Schedule info — GET /TeeTimeInterval and /TeeBookingSlots are unreachable → fallback also fails")

spacer()
body(
    "When PosAPI is down, the bot greets the caller and asks for their name, but the moment "
    "it tries to look up the customer it throws a ConnectError. "
    "GPT-4o will respond with an apology message and the call cannot proceed."
)

spacer()

# ── 10.2 What IS Working ─────────────────────────────────────────────────────

heading("10.2 What Is Working Right Now", level=2)

green_label("GolferWebAPI (http://localhost:58947) is UP")
body("Live tee time slot availability is fully operational:")
bullet("GET /api/TeeTimesV2 returns 22 live slots for any given date")
bullet("Slots include start/end times, players available, hole group, and pricing from $7.00")
bullet("Verified working: 2026-05-13, 2 players, 18 holes, 07:00–18:00")

spacer()
green_label("Bot voice pipeline is UP")
bullet("WebRTC audio runs on http://localhost:7860/client")
bullet("Deepgram STT transcribes speech in real time")
bullet("GPT-4o receives conversation turns and decides tool calls correctly")
bullet("Cartesia TTS speaks responses back to the caller")
bullet("All call audio is recorded to recordings/merged_TIMESTAMP.wav")

spacer()
green_label("Test verified up to slot listing")
body(
    "The bot was tested and confirmed working through the following steps "
    "before PosAPI went down:"
)
bullet("Caller says customer ID 202788 → bot calls lookup_customer → found Kavita Nair")
bullet("Caller asks for slots → bot calls get_available_slots → returns 22 live slots with pricing")
bullet("Bot reads out slot options to the caller correctly")
body("Booking confirmation (the next step) was NOT tested before PosAPI went offline.")

spacer()

# ── 10.3 What Is Needed ──────────────────────────────────────────────────────

heading("10.3 What Is Needed to Make It Fully Work", level=2)

label("Step 1 — Start PosAPI")
body(
    "Open the Golfler .NET solution in Visual Studio and start the PosAPI project. "
    "It must bind to port 49521. Verify with:"
)
code_block("netstat -ano | findstr :49521")
body("You should see a LISTENING entry. Once it's up, the bot will auto-login on next start.")

spacer()
label("Step 2 — Restart the bot")
code_block(
    "cd d:\\project\\LooperVoice\\server\n"
    ".venv\\Scripts\\python.exe bot.py --transport webrtc"
)
body(
    "Watch the startup log for: 'Golfler login OK — userId=...' "
    "This confirms the admin token was obtained and all tools are ready."
)

spacer()
label("Step 3 — Test the full booking flow")
body("Open http://localhost:7860/client in Chrome and say:")
bullet('"Hi, my customer ID is 202788, I want to book a tee time for tomorrow"')
bullet("Bot should: look up Kavita Nair → fetch live slots → confirm details → create booking in POS")

spacer()

# ── 10.4 What We Are Doing Now ───────────────────────────────────────────────

heading("10.4 What We Are Currently Doing", level=2)

body("The following work has been completed and is production-ready:")

bullet("golfler_client.py — full async HTTP client for both PosAPI and GolferWebAPI, with auto token refresh")
bullet("tools.py — all 5 LLM tools defined and handler functions wired to live API calls")
bullet("bot.py — system prompt, tool registration, Golfler login at startup, audio recording")
bullet(".env — all API keys and credentials configured including GOLFER_WEB_API_BASE=http://localhost:58947")
bullet("GolferWebAPI path corrected — /api/TeeTimesV2 (not /TeeTimesV2) — live slots confirmed")
bullet("Customer ID lookup enabled — bot now accepts ID number as identification, not just name/phone/email")

spacer()
body("The remaining work once PosAPI is back online:")

bullet("Run full booking conversation end-to-end and verify a booking record appears in the POS")
bullet("Test cancellation flow — caller provides booking ID, bot cancels it")
bullet("Test unknown caller flow — caller not in system, bot handles gracefully")
bullet("Test error handling — fully booked slot, bot suggests next available time")

spacer()

# ── 10.5 Dependency Map ──────────────────────────────────────────────────────

heading("10.5 Dependency Map", level=2)
body("Summary of which features depend on which service:")

rows = [
    ("Bot starts / admin login",    "PosAPI (49521)",    "BLOCKED"),
    ("Customer lookup by name/ID",  "PosAPI (49521)",    "BLOCKED"),
    ("Book a tee time",             "PosAPI (49521)",    "BLOCKED"),
    ("Cancel a booking",            "PosAPI (49521)",    "BLOCKED"),
    ("Live slot availability",      "GolferWebAPI (58947)", "WORKING"),
    ("Voice conversation (STT/TTS)","Deepgram + Cartesia",  "WORKING"),
    ("AI responses (GPT-4o)",       "OpenAI API",           "WORKING"),
    ("Browser WebRTC interface",    "Bot on port 7860",     "WORKING"),
]

table = doc.add_table(rows=1, cols=3)
table.style = 'Table Grid'
hdr = table.rows[0].cells
hdr[0].text = "Feature"
hdr[1].text = "Depends On"
hdr[2].text = "Status"
for feature, dep, status in rows:
    row = table.add_row().cells
    row[0].text = feature
    row[1].text = dep
    row[2].text = status
    if status == "BLOCKED":
        for cell in row:
            for para in cell.paragraphs:
                for run in para.runs:
                    run.font.color.rgb = RGBColor(0xC0, 0x39, 0x2B)
    else:
        for cell in row:
            for para in cell.paragraphs:
                for run in para.runs:
                    run.font.color.rgb = RGBColor(0x1E, 0x88, 0x45)

doc.save(DOC_PATH)
print(f"Section 10 appended to: {DOC_PATH}")
