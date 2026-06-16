from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

doc = Document()

# ── Styles ──────────────────────────────────────────────────────────────────

def heading(text, level=1):
    p = doc.add_heading(text, level=level)
    run = p.runs[0] if p.runs else p.add_run(text)
    run.font.color.rgb = RGBColor(0x1a, 0x56, 0x76)
    return p

def body(text):
    p = doc.add_paragraph(text)
    p.runs[0].font.size = Pt(11)
    return p

def bullet(text, level=0):
    p = doc.add_paragraph(text, style='List Bullet')
    p.runs[0].font.size = Pt(11)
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

def label(text):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = True
    run.font.size = Pt(11)
    return p

def spacer():
    doc.add_paragraph("")

# ── Title ────────────────────────────────────────────────────────────────────

title = doc.add_heading("LooperVoice × Golfler POS — IVR Integration", 0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

sub = doc.add_paragraph("Technical Build Documentation — May 2026")
sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
sub.runs[0].font.color.rgb = RGBColor(0x55, 0x55, 0x55)

doc.add_page_break()

# ── 1. Project Overview ──────────────────────────────────────────────────────

heading("1. Project Overview")
body(
    "LooperVoice is a voice-based AI IVR (Interactive Voice Response) system built for Define Golf Course. "
    "It allows golfers to call in and interact with a voice AI bot to book tee times, cancel bookings, "
    "check availability, and look up their account — all through natural spoken conversation, "
    "without pressing any buttons or navigating menus."
)
spacer()
body(
    "The system integrates two live backend services:"
)
bullet("PosAPI (http://localhost:49521) — the Golfler Point of Sale backend. Handles customer records, bookings, tee type configs.")
bullet("GolferWebAPI (http://localhost:58947) — the golfer-facing API. Provides live tee time slot availability with pricing.")
spacer()
body(
    "The AI voice pipeline is built on Pipecat v0.0.105, an open-source real-time voice AI framework by Daily. "
    "The pipeline chains together: microphone input → speech-to-text → GPT-4o LLM → text-to-speech → speaker output."
)

# ── 2. Architecture ──────────────────────────────────────────────────────────

heading("2. System Architecture")

heading("2.1 Voice Pipeline (Pipecat)", level=2)
body("Every spoken word by the caller travels through this chain in real time:")
spacer()
code_block(
    "Browser mic\n"
    "  → WebRTC transport (SmallWebRTC)\n"
    "  → Deepgram STT  (speech-to-text, streaming)\n"
    "  → Silero VAD    (voice activity detection — detects end of speech)\n"
    "  → User Turn Aggregator  (buffers transcript until full sentence)\n"
    "  → OpenAI GPT-4o LLM    (decides what to do / say)\n"
    "  → Cartesia TTS  (text-to-speech, streams audio back)\n"
    "  → WebRTC transport → Browser speaker\n"
    "  → Audio Buffer Processor  (records the full call to WAV)"
)
spacer()
body(
    "This pipeline runs concurrently and streams in real time — Cartesia starts speaking before GPT-4o "
    "finishes generating, giving the conversation a natural, low-latency feel."
)

heading("2.2 How the Bot Knows What to Say Next", level=2)
body(
    "The bot does not follow a script or decision tree. Instead, GPT-4o reads the entire conversation "
    "history on every turn and decides the next response. The system prompt sets the rules:"
)
spacer()
code_block(
    'SYSTEM_PROMPT = """\n'
    'You are a friendly golf course assistant for Define Golf Course.\n'
    'You help callers book tee times, cancel bookings, and answer questions.\n'
    '\n'
    'Guidelines:\n'
    '- Always greet the caller warmly and ask how you can help.\n'
    '- Ask for name, phone number, or customer ID early to look up their account.\n'
    '- Before booking, confirm date, time, players, and holes (9 or 18).\n'
    '- Before cancelling, confirm which booking the caller wants to cancel.\n'
    '- Keep responses short and conversational — this is a voice call.\n'
    '- If a booking fails, apologize and suggest an alternative time.\n'
    '- Today\'s date is {today}.\n'
    '"""'
)
spacer()
body(
    "On every user turn, GPT-4o receives: the system prompt + full conversation history + "
    "a list of available tools. It then chooses to either reply directly OR call a tool to get data first. "
    "This is called function calling (tool use)."
)

heading("2.3 Tool Use — How the Bot Talks to the POS", level=2)
body(
    "When GPT-4o needs real data (customer info, slot availability, booking confirmation), "
    "it emits a structured tool call instead of a text response. "
    "Pipecat intercepts this, runs the Python handler, and feeds the result back to GPT-4o "
    "so it can formulate a natural-language reply."
)
spacer()
body("Example flow when caller says 'I want to book a tee time tomorrow at 9am for 2 players':")
bullet("GPT-4o calls lookup_customer('Kavita Nair') to identify the caller")
bullet("Handler queries GET /Customers?courseId=103274&searchText=Kavita+Nair on PosAPI")
bullet("Returns: 'Found customer: Kavita Nair (ID: 202788)'")
bullet("GPT-4o calls get_available_slots(date='2026-05-13', players=2, holes=18)")
bullet("Handler queries GET /api/TeeTimesV2 on GolferWebAPI (port 58947)")
bullet("Returns: 22 available slots starting 07:00, from $7.00")
bullet("GPT-4o speaks: 'I found some slots for tomorrow. The earliest is 7am, then 7:30am... which do you prefer?'")
bullet("Caller says '9am'. GPT-4o calls book_tee_time(customer_id=202788, date='2026-05-13', start_time='09:00', ...)")
bullet("Handler POST /TeeBooking/Add on PosAPI → returns booking ID")
bullet("GPT-4o speaks: 'Great! Your tee time is confirmed for tomorrow at 9am for 2 players. Confirmation number: 12345.'")

# ── 3. Files Created ─────────────────────────────────────────────────────────

heading("3. Files Created / Modified")

heading("3.1 server/golfler_client.py  (NEW)", level=2)
body(
    "A Python async HTTP client that wraps all Golfler API calls. "
    "It handles authentication automatically — if a request returns 401, "
    "it re-logs in and retries the original request."
)
spacer()
label("Key methods:")
bullet("login() — POST /CourseUsers/Login with ApiKey header, stores APIUserToken")
bullet("search_customer(search_text) — GET /Customers with courseId + searchText. Accepts name, phone, email, or customer ID number.")
bullet("get_available_slots(date, ...) — GET /api/TeeTimesV2 on GolferWebAPI. Returns live slot list with start/end times and pricing.")
bullet("create_booking(...) — POST /TeeBooking/Add. Creates the actual tee time reservation in PosAPI.")
bullet("cancel_booking(booking_id) — DELETE /TeeBooking/Delete?id=X. Cancels an existing booking.")
bullet("get_tee_time_interval() — GET /TeeTimeInterval. Returns slot interval in minutes and operating hours.")
bullet("get_tee_types() — GET /TeeBookingSlots. Returns tee type categories (e.g. Men Morning).")
spacer()
label("Authentication flow:")
code_block(
    "POST http://localhost:49521/CourseUsers/Login\n"
    "Headers: { ApiKey: OCuED5fcxFU7cgjusr6vlEi3KwGvSNyA }\n"
    "Body:    { UserName: gophie421, Password: 12345678! }\n"
    "\n"
    "Response: { Record: { User: { APIUserToken: 'xxxx', Id: 123 } } }\n"
    "\n"
    "All subsequent calls include:\n"
    "  ApiKey: OCuED5fcxFU7cgjusr6vlEi3KwGvSNyA\n"
    "  APIUserToken: xxxx"
)

heading("3.2 server/tools.py  (NEW)", level=2)
body(
    "Defines the 5 tools the LLM can call, and their Python handler functions. "
    "Each tool has a FunctionSchema (pipecat's format) and a handler that "
    "calls the Golfler API and returns a plain-English string back to GPT-4o."
)
spacer()
label("Tools defined:")
bullet("lookup_customer — search by ID, name, phone, or email")
bullet("get_available_slots — live slots from GolferWebAPI or fallback schedule info")
bullet("book_tee_time — create booking (only after caller confirms)")
bullet("cancel_booking — cancel by booking ID (only after caller confirms)")
bullet("get_tee_schedule_info — general hours/interval/max players info")
spacer()
label("How tool registration works in Pipecat:")
code_block(
    "# In tools.py\n"
    "async def _tool_lookup_customer(params: FunctionCallParams) -> None:\n"
    "    result = await handle_lookup_customer(**params.arguments)\n"
    "    await params.result_callback(result)   # feeds result back to GPT-4o\n"
    "\n"
    "# In bot.py\n"
    "llm.register_function('lookup_customer', _tool_lookup_customer)\n"
    "context.set_tools(TOOLS_SCHEMA)"
)
spacer()
body(
    "When GPT-4o decides to call a tool, Pipecat intercepts the LLM output, "
    "runs the matching Python function, and injects the string result into the "
    "conversation as a tool message. GPT-4o then reads that result and produces "
    "the next spoken response."
)

heading("3.3 server/bot.py  (MODIFIED)", level=2)
body("Key changes made to the generated bot template:")
bullet("Added mimetypes fix at top — Windows maps .js to text/plain which breaks the browser UI")
bullet("Added SYSTEM_PROMPT constant with golf course context and today's date injection")
bullet("Called register_tools(llm) to attach all 5 tool handlers to the LLM service")
bullet("Called context.set_tools(TOOLS_SCHEMA) to tell GPT-4o which tools are available")
bullet("Added golfler.login() call at bot startup — ensures the admin token is ready before any calls come in")
bullet("Added on_user_turn_stopped / on_assistant_turn_stopped event handlers for transcript logging")
bullet("Added on_audio_data handler — saves every call to recordings/merged_TIMESTAMP.wav")

heading("3.4 server/.env  (MODIFIED)", level=2)
label("Environment variables configured:")
code_block(
    "DEEPGRAM_API_KEY=...        # Speech-to-text\n"
    "CARTESIA_API_KEY=...        # Text-to-speech\n"
    "CARTESIA_VOICE_ID=...       # Voice character ID\n"
    "OPENAI_API_KEY=...          # GPT-4o\n"
    "OPENAI_MODEL=gpt-4o\n"
    "\n"
    "GOLFLER_BASE_URL=http://localhost:49521     # PosAPI\n"
    "GOLFLER_API_KEY=OCuED5fcxFU7cgjusr6vlEi3KwGvSNyA\n"
    "GOLFLER_ADMIN_USERNAME=gophie421\n"
    "GOLFLER_ADMIN_PASSWORD=12345678!\n"
    "GOLFLER_CLUB_ID=103273\n"
    "GOLFLER_COURSE_ID=103274\n"
    "GOLFER_WEB_API_BASE=http://localhost:58947  # GolferWebAPI (live slots)"
)

# ── 4. API Endpoints Used ────────────────────────────────────────────────────

heading("4. API Endpoints Used")

heading("4.1 PosAPI (http://localhost:49521)", level=2)

rows = [
    ("POST", "/CourseUsers/Login", "Admin login — gets APIUserToken"),
    ("GET",  "/Customers", "Search customer by name / phone / email / ID"),
    ("GET",  "/TeeTimeInterval", "Get slot interval minutes and operating hours"),
    ("GET",  "/TeeBookingSlots", "Get tee type categories"),
    ("GET",  "/TeeTime/GetTeeSheetSettings", "Get max players per slot"),
    ("POST", "/TeeBooking/Add", "Create a tee time booking"),
    ("DELETE", "/TeeBooking/Delete?id=X", "Cancel a booking"),
]

table = doc.add_table(rows=1, cols=3)
table.style = 'Table Grid'
hdr = table.rows[0].cells
hdr[0].text = "Method"
hdr[1].text = "Endpoint"
hdr[2].text = "Purpose"
for method, path, purpose in rows:
    row = table.add_row().cells
    row[0].text = method
    row[1].text = path
    row[2].text = purpose

spacer()
heading("4.2 GolferWebAPI (http://localhost:58947)", level=2)

rows2 = [
    ("GET",  "/api/TeeTimesV2", "Live tee time slots with pricing and player availability"),
    ("POST", "/api/Golfer/LoginService", "Customer/golfer login (for future customer auth)"),
]

table2 = doc.add_table(rows=1, cols=3)
table2.style = 'Table Grid'
hdr2 = table2.rows[0].cells
hdr2[0].text = "Method"
hdr2[1].text = "Endpoint"
hdr2[2].text = "Purpose"
for method, path, purpose in rows2:
    row = table2.add_row().cells
    row[0].text = method
    row[1].text = path
    row[2].text = purpose

# ── 5. Full Call Flow ────────────────────────────────────────────────────────

heading("5. Full Call Flow — Booking a Tee Time")
body("Step-by-step of what happens when a caller books a tee time:")
spacer()

steps = [
    ("1. Bot starts up",
     "bot.py calls golfler.login() → PosAPI returns APIUserToken. "
     "Bot registers all tools with GPT-4o. WebRTC server starts on port 7860."),
    ("2. Caller connects",
     "Browser opens http://localhost:7860/client, clicks Connect. "
     "WebRTC audio stream established. Bot queues an LLMRunFrame which triggers GPT-4o "
     "to speak the opening greeting: 'Hi, welcome to Define Golf Course...'"),
    ("3. Caller speaks",
     "Deepgram STT streams partial transcripts in real time. "
     "Silero VAD detects when the caller stops speaking. "
     "The full sentence is assembled and sent to GPT-4o."),
    ("4. GPT-4o identifies the need",
     "Based on conversation history + system prompt, GPT-4o decides to call lookup_customer. "
     "It emits a tool call JSON instead of a text response."),
    ("5. Pipecat runs the tool",
     "The _tool_lookup_customer handler is invoked with params.arguments = {'search_text': 'Kavita Nair'}. "
     "It calls GET /Customers?courseId=103274&searchText=Kavita+Nair. "
     "Result string is passed back via params.result_callback()."),
    ("6. GPT-4o speaks the result",
     "GPT-4o receives 'Found customer: Kavita Nair (ID: 202788)' as tool output. "
     "It generates: 'I found your account, Kavita. How can I help you today?' "
     "Cartesia TTS streams the audio back to the caller."),
    ("7. Caller asks for slots",
     "Caller says 'I want to book tomorrow at 9am for 2 players'. "
     "GPT-4o calls get_available_slots(date='2026-05-13', players=2, holes=18). "
     "Handler queries GET /api/TeeTimesV2 on GolferWebAPI (port 58947). "
     "Returns 22 available slots with times and pricing."),
    ("8. Bot presents options",
     "GPT-4o receives the slot list and responds conversationally: "
     "'I have slots available tomorrow. The 9am slot is open — shall I book that for you?'"),
    ("9. Caller confirms",
     "Caller says 'Yes please'. GPT-4o calls book_tee_time with all parameters. "
     "Handler calls POST /TeeBooking/Add on PosAPI. "
     "Returns booking ID and confirmation."),
    ("10. Booking confirmed",
     "GPT-4o speaks: 'Your tee time is confirmed! Tomorrow at 9am for 2 players, 18 holes. "
     "Your confirmation number is 12345. See you on the course!'"),
]

for title_text, detail in steps:
    label(title_text)
    body(detail)
    spacer()

# ── 6. Customer Identification ───────────────────────────────────────────────

heading("6. Customer Identification")
body(
    "The bot uses the lookup_customer tool to identify callers. "
    "The /Customers endpoint on PosAPI accepts a searchText parameter that can be:"
)
bullet("Customer ID number (e.g. '202788')")
bullet("Full name (e.g. 'Kavita Nair')")
bullet("Phone number (e.g. '2109876543')")
bullet("Email address (e.g. 'kavita.nair@email.com')")
spacer()
body(
    "The bot asks early in the conversation for this information. "
    "Once identified, the customer_id is stored in the conversation context "
    "and passed automatically to subsequent booking/cancellation calls."
)
spacer()
body("Known test customer in the system:")
bullet("Name: Kavita Nair")
bullet("Customer ID: 202788")
bullet("Email: kavita.nair@email.com")
bullet("Phone: 2109876543")
bullet("Membership: M866644682")

# ── 7. Live Slot Availability ────────────────────────────────────────────────

heading("7. Live Slot Availability")
body(
    "Live tee time availability comes from the GolferWebAPI on port 58947. "
    "This was discovered during the build when the golfer login endpoint "
    "(POST /api/Golfer/LoginService) was tested on that port."
)
spacer()
label("Request:")
code_block(
    "GET http://localhost:58947/api/TeeTimesV2\n"
    "Headers: { ApiKey: OCuED5fcxFU7cgjusr6vlEi3KwGvSNyA }\n"
    "Params:\n"
    "  courseId  = 103274\n"
    "  date      = 2026-05-13\n"
    "  startTime = 07:00\n"
    "  endTime   = 18:00\n"
    "  Players   = 2\n"
    "  holes     = 18"
)
spacer()
label("Response structure:")
code_block(
    "{\n"
    '  "record": {\n'
    '    "SlotsSchedule": [\n'
    "      {\n"
    '        "StartTime": "07:00:00",\n'
    '        "EndTime": "07:30:00",\n'
    '        "PlayersAvailable": 4,\n'
    '        "HoleGroup": "front",\n'
    '        "LowestPrice": 7.00,\n'
    '        "HighestPrice": 7.00\n'
    "      },\n"
    "      ...\n"
    "    ]\n"
    "  }\n"
    "}"
)
spacer()
body(
    "The system returns 22 slots on a typical day (30-min intervals, 7am–5:30pm). "
    "Each slot shows PlayersAvailable so the bot only offers genuinely open slots."
)

# ── 8. What Works Today ──────────────────────────────────────────────────────

heading("8. Current Status — What Works Today")

label("Working:")
bullet("Voice conversation via browser WebRTC (no phone required)")
bullet("Customer lookup by name, phone, email, or customer ID")
bullet("Live tee time slot availability with pricing from GolferWebAPI")
bullet("Tee time booking — creates real booking in PosAPI")
bullet("Booking cancellation by booking ID")
bullet("General schedule info (hours, interval, max players)")
bullet("Full call audio recorded to recordings/merged_TIMESTAMP.wav")
bullet("Transcript logging (each user/assistant turn timestamped)")

spacer()
label("Requires PosAPI running on port 49521:")
bullet("Customer lookup")
bullet("Booking creation and cancellation")
bullet("Admin login / token refresh")

spacer()
label("Requires GolferWebAPI running on port 58947:")
bullet("Live slot availability (TeeTimesV2)")
bullet("Without it, bot falls back to schedule config (interval + hours) and books any stated time")

# ── 9. How to Run ────────────────────────────────────────────────────────────

heading("9. How to Run")
body("Prerequisites: PosAPI on 49521 and GolferWebAPI on 58947 must be running.")
spacer()
code_block(
    "cd d:\\project\\LooperVoice\\server\n"
    ".venv\\Scripts\\python.exe bot.py --transport webrtc"
)
spacer()
body("Then open: http://localhost:7860/client in Chrome")
spacer()
label("Test phrases:")
bullet('"Hi, my customer ID is 202788, I want to book a tee time"')
bullet('"What times are available tomorrow for 2 players?"')
bullet('"Book me at 9am tomorrow, 18 holes"')
bullet('"Cancel my booking, the ID is 12345"')

# ── Save ─────────────────────────────────────────────────────────────────────

output_path = r"d:\project\LooperVoice\server\LooperVoice_IVR_Integration_Docs.docx"
doc.save(output_path)
print(f"Saved: {output_path}")
