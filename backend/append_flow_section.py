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

def mono(text):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.font.name = 'Courier New'
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x44, 0x44, 0x44)
    p.paragraph_format.left_indent = Inches(0.4)
    return p

def step_label(num, text):
    p = doc.add_paragraph()
    r1 = p.add_run(f"Step {num}:  ")
    r1.bold = True
    r1.font.color.rgb = RGBColor(0x1a, 0x56, 0x76)
    r1.font.size = Pt(11)
    r2 = p.add_run(text)
    r2.bold = True
    r2.font.size = Pt(11)
    return p

def caller(text):
    p = doc.add_paragraph()
    r1 = p.add_run("CALLER:  ")
    r1.bold = True
    r1.font.color.rgb = RGBColor(0x1e, 0x60, 0x91)
    r1.font.size = Pt(11)
    r2 = p.add_run(f'"{text}"')
    r2.font.size = Pt(11)
    r2.italic = True
    p.paragraph_format.left_indent = Inches(0.2)
    return p

def bot_says(text):
    p = doc.add_paragraph()
    r1 = p.add_run("BOT:        ")
    r1.bold = True
    r1.font.color.rgb = RGBColor(0x1e, 0x88, 0x45)
    r1.font.size = Pt(11)
    r2 = p.add_run(f'"{text}"')
    r2.font.size = Pt(11)
    r2.italic = True
    p.paragraph_format.left_indent = Inches(0.2)
    return p

def tool_call(name, args, api, result):
    p = doc.add_paragraph()
    r = p.add_run("TOOL CALL:  ")
    r.bold = True
    r.font.color.rgb = RGBColor(0x8e, 0x44, 0xad)
    r.font.size = Pt(11)
    p.paragraph_format.left_indent = Inches(0.2)
    code_block(f"GPT-4o calls: {name}({args})\n"
               f"Handler runs: {api}\n"
               f"Returns:      {result}")

def arrow():
    p = doc.add_paragraph()
    run = p.add_run("        |")
    run.font.name = 'Courier New'
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)
    p.paragraph_format.left_indent = Inches(0.2)

def spacer():
    doc.add_paragraph("")

# ═══════════════════════════════════════════════════════════════════════════════
doc.add_page_break()

heading("12. Complete Conversation Flow — Greeting to Booking / Cancellation")

body(
    "This section walks through the entire conversation from the moment a caller connects "
    "to the moment a booking is confirmed or cancelled. It also explains exactly how tool "
    "calls happen internally — how GPT-4o decides which tool to run, how the code executes "
    "it, and how the result gets spoken back to the caller."
)

spacer()

# ── 12.1 How Tool Calls Work ─────────────────────────────────────────────────

heading("12.1 How Tool Calls Work Internally", level=2)

body(
    "The bot does NOT use keyword matching or if/else logic to decide what to do. "
    "Instead, on every conversation turn, GPT-4o receives three things:"
)
bullet("The system prompt — rules, today's date, guidelines")
bullet("The full conversation history — every message said so far")
bullet("The tool list — names, descriptions, and parameter definitions of all 5 tools")

spacer()
body(
    "GPT-4o reads all of this and makes one of two decisions:"
)
bullet("Reply with spoken text — when it just needs to say something")
bullet("Call a tool — when it needs real data (customer info, slot list, booking result)")

spacer()
body("When GPT-4o decides to call a tool, here is what happens step by step:")

spacer()
label("1.  GPT-4o emits a tool call (not text)")
code_block(
    '{\n'
    '  "tool_call": {\n'
    '    "name": "lookup_customer",\n'
    '    "arguments": { "search_text": "202788" }\n'
    '  }\n'
    '}'
)

spacer()
label("2.  Pipecat intercepts it")
body(
    "Pipecat sees the LLM output is a tool call, not a text response. "
    "It looks up the registered handler for that tool name and calls it."
)
code_block(
    "# In tools.py — the handler Pipecat calls:\n"
    "async def _tool_lookup_customer(params: FunctionCallParams) -> None:\n"
    "    result = await handle_lookup_customer(**params.arguments)\n"
    "    await params.result_callback(result)   # feeds result back to GPT-4o"
)

spacer()
label("3.  Handler calls the real API")
code_block(
    "# handle_lookup_customer calls golfler_client:\n"
    "customers = await golfler.search_customer('202788')\n"
    "# which calls:\n"
    "GET http://localhost:49521/Customers\n"
    "    ?courseId=103274&searchText=202788&page=1&pageSize=5\n"
    "Headers: ApiKey + APIUserToken"
)

spacer()
label("4.  Result string is returned to GPT-4o")
code_block(
    '"Found customer: Kavita Nair (ID: 202788, GolferID: 0). '
    'Email: kavita.nair@email.com. Phone: 2109876543."'
)

spacer()
label("5.  GPT-4o reads the result and speaks")
body(
    "GPT-4o now has the customer data in its context. It generates a natural-language "
    "response and Cartesia TTS converts it to audio streamed back to the caller."
)

spacer()
body(
    "This same 5-step cycle repeats for every tool call in the conversation. "
    "The tool descriptions in tools.py tell GPT-4o WHEN to call each tool — "
    "for example, book_tee_time says 'Only call AFTER the caller confirms' so GPT-4o "
    "always asks for confirmation before booking, without any extra code."
)

spacer()

# ── 12.2 Full Booking Flow ────────────────────────────────────────────────────

heading("12.2 Full Call Flow — Booking a Tee Time", level=2)

# Step 1
step_label(1, "Bot Startup")
body(
    "Before any caller connects, bot.py runs golfler.login() which calls "
    "POST /CourseUsers/Login on PosAPI and stores the APIUserToken. "
    "All 5 tools are registered with GPT-4o. WebRTC server starts on port 7860."
)
arrow()

# Step 2
step_label(2, "Caller Connects")
body(
    "on_client_connected fires. Bot injects 'Please introduce yourself' into the "
    "conversation and triggers GPT-4o immediately."
)
bot_says("Hi! Welcome to Define Golf Course. I'm your virtual assistant. How can I help you today?")
arrow()

# Step 3
step_label(3, "Caller States Intent")
caller("Hi, I'd like to book a tee time")
body("Deepgram transcribes speech. Silero VAD detects end of sentence. GPT-4o reads the full turn.")
body("GPT-4o decides: I need to identify the caller before doing anything else.")
bot_says("Sure! Can I get your name, phone number, or customer ID so I can pull up your account?")
arrow()

# Step 4
step_label(4, "Caller Provides ID")
caller("My customer ID is 202788")
tool_call(
    "lookup_customer",
    'search_text="202788"',
    "GET /Customers?courseId=103274&searchText=202788",
    '"Found customer: Kavita Nair (ID: 202788). Email: kavita.nair@email.com. Phone: 2109876543."'
)
bot_says("Got it, Kavita! What date and time were you thinking, and how many players?")
arrow()

# Step 5
step_label(5, "Caller Provides Details")
caller("Tomorrow at 9am, 2 players, 18 holes")
tool_call(
    "get_available_slots",
    'date="2026-05-13", players=2, holes=18',
    "GET http://localhost:58947/api/TeeTimesV2?courseId=103274&date=2026-05-13&Players=2&holes=18",
    '"Available tee times on 2026-05-13 for 2 players: 07:00 ($7.00), 07:30 ($7.00), 09:00 ($7.00) ... 22 slots"'
)
bot_says("I have the 9am slot available tomorrow for 2 players at $7.00 for 18 holes. Shall I book that for you?")
arrow()

# Step 6
step_label(6, "Caller Confirms")
caller("Yes please")
tool_call(
    "book_tee_time",
    'customer_id=202788, date="2026-05-13", start_time="09:00", end_time="09:30", players=2, holes=18',
    "POST /TeeBooking/Add  (PosAPI port 49521)",
    '"Booking confirmed! Tee time on 2026-05-13 at 09:00 for 2 players, 18 holes. Confirmation number: 12345."'
)
bot_says("You're all set, Kavita! Tee time confirmed for tomorrow at 9am, 2 players, 18 holes. Your confirmation number is 12345. See you on the course!")

spacer()

# ── 12.3 Full Cancellation Flow ───────────────────────────────────────────────

heading("12.3 Full Call Flow — Cancelling a Booking", level=2)

step_label(1, "Caller States Intent")
caller("I want to cancel my booking")
body("GPT-4o identifies this as a cancellation request. It needs the booking ID.")
bot_says("Of course! Can you give me your booking confirmation number?")
arrow()

step_label(2, "Caller Provides Booking ID")
caller("It's 12345")
body("GPT-4o has the ID but its rules say: confirm before cancelling.")
bot_says("Just to confirm — you want to cancel booking 12345, is that correct?")
arrow()

step_label(3, "Caller Confirms")
caller("Yes that's right")
tool_call(
    "cancel_booking",
    "booking_id=12345",
    "DELETE /TeeBooking/Delete?id=12345  (PosAPI port 49521)",
    '"Booking 12345 has been successfully cancelled."'
)
bot_says("Done! Booking 12345 has been cancelled. Is there anything else I can help you with?")

spacer()

# ── 12.4 Key Rules GPT-4o Enforces ───────────────────────────────────────────

heading("12.4 Key Rules GPT-4o Enforces Automatically", level=2)

body(
    "These rules come from the tool descriptions and system prompt — "
    "no extra code was written to enforce them. GPT-4o applies them on its own."
)
spacer()

rows = [
    ("Always identifies caller first", "lookup_customer description says 'Call this at the start of every conversation'"),
    ("Never books without confirmation", "book_tee_time description says 'Only call AFTER the caller confirms date, time, and player count'"),
    ("Never cancels without confirmation", "cancel_booking description says 'Only call AFTER the caller confirms cancellation'"),
    ("Suggests alternatives on failure", "System prompt says 'If a booking fails, apologize and suggest an alternative time'"),
    ("Keeps responses short", "System prompt says 'Keep responses short and conversational — this is a voice call'"),
    ("Always knows today's date", "System prompt injects today's date at startup: 'Today's date is {today}'"),
]

table = doc.add_table(rows=1, cols=2)
table.style = 'Table Grid'
hdr = table.rows[0].cells
hdr[0].text = "Rule"
hdr[1].text = "Where it comes from"
for rule, source in rows:
    row = table.add_row().cells
    row[0].text = rule
    row[1].text = source

spacer()

# ── 12.5 Tool Call Summary ────────────────────────────────────────────────────

heading("12.5 All 5 Tools — When GPT-4o Calls Each One", level=2)

rows2 = [
    ("lookup_customer",      "start of every call, when caller gives name / phone / email / ID",       "GET /Customers (PosAPI)"),
    ("get_available_slots",  "caller asks what times are open or wants to book",                        "GET /api/TeeTimesV2 (GolferWebAPI)"),
    ("book_tee_time",        "after caller confirms date, time, players, and holes",                    "POST /TeeBooking/Add (PosAPI)"),
    ("cancel_booking",       "after caller confirms they want to cancel and provides booking ID",        "DELETE /TeeBooking/Delete (PosAPI)"),
    ("get_tee_schedule_info","caller asks about hours or schedule, or when no live slots available",    "GET /TeeTimeInterval + /TeeBookingSlots (PosAPI)"),
]

table2 = doc.add_table(rows=1, cols=3)
table2.style = 'Table Grid'
hdr2 = table2.rows[0].cells
hdr2[0].text = "Tool"
hdr2[1].text = "GPT-4o calls it when..."
hdr2[2].text = "API it hits"
for name, when, api in rows2:
    row = table2.add_row().cells
    row[0].text = name
    row[1].text = when
    row[2].text = api

doc.save(DOC_PATH)
print(f"Section 12 appended: {DOC_PATH}")
