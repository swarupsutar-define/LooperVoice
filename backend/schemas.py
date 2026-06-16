import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ── Club ─────────────────────────────────────────────────────────────────────

class CreateClubRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    slug: str = Field(..., min_length=1, max_length=100, pattern=r"^[a-z0-9-]+$")
    billing_email: EmailStr
    country: str = Field(default="US", min_length=2, max_length=2)


class ClubResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    country: str
    billing_email: str | None

    model_config = {"from_attributes": True}


# ── Course ────────────────────────────────────────────────────────────────────

class CreateCourseRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    city: str | None = None
    state: str | None = Field(default=None, max_length=2)
    zip_code: str | None = None
    area_code: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^\d{3}$")
    timezone: str = "America/New_York"
    # POS credentials
    pos_base_url: str | None = None
    pos_api_key: str | None = None
    pos_username: str | None = None
    pos_password: str | None = None
    pos_course_id: int | None = None
    pos_club_id: int | None = None
    pos_web_api_url: str | None = None


class IvrStatusResponse(BaseModel):
    phone_number: str
    friendly_number: str
    status: str
    activated_at: datetime
    calls_last_30_days: int
    monthly_cost: float
    next_billing_date: str | None

    model_config = {"from_attributes": True}


class CourseResponse(BaseModel):
    id: uuid.UUID
    name: str
    city: str | None
    state: str | None
    area_code: str | None
    ivr_enabled: bool
    ivr: IvrStatusResponse | None

    model_config = {"from_attributes": True}


class CoursesListResponse(BaseModel):
    courses: list[CourseResponse]
    billing: dict


# ── IVR Admin ─────────────────────────────────────────────────────────────────

class AvailableNumber(BaseModel):
    phone_number: str
    friendly_number: str
    locality: str
    region: str


class AvailableNumbersResponse(BaseModel):
    area_code: str
    numbers: list[AvailableNumber]


class BillingPreviewRequest(BaseModel):
    phone_number: str


class BillingPreviewResponse(BaseModel):
    phone_number: str
    friendly_number: str
    monthly_cost: float
    prorated_charge: float
    prorated_days_remaining: int
    card_last4: str | None
    card_brand: str | None
    next_billing_date: str


class ActivateIvrRequest(BaseModel):
    phone_number: str
    confirmed_billing: bool


class ActivateIvrResponse(BaseModel):
    status: str
    phone_number: str
    friendly_number: str
    activated_at: datetime
    monthly_cost: float
    prorated_charge: float


class DeactivateIvrResponse(BaseModel):
    status: str
    message: str
    service_end_date: str


# ── Billing Setup ─────────────────────────────────────────────────────────────

class BillingSetupRequest(BaseModel):
    return_url: str = Field(..., description="URL to redirect to after completing billing setup in Stripe portal")


class BillingSetupResponse(BaseModel):
    setup_url: str


# ── Admin Dashboard — Auth ────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ── Admin Dashboard — Call Logs ───────────────────────────────────────────────

class CallLogItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    call_sid: str
    club_id: int
    course_id: int
    caller_number: str
    called_number: str
    call_status: str
    started_at: datetime | None
    ended_at: datetime | None
    duration_secs: int | None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    tts_provider: str
    tts_model: str
    stt_provider: str
    stt_audio_secs: float
    stt_cost_usd: float
    tts_characters: int
    tts_cost_usd: float
    twilio_cost_usd: float
    total_cost_usd: float
    recording_path: str | None


class CallLogListResponse(BaseModel):
    items: list[CallLogItem]
    total: int
    page: int
    page_size: int


class TranscriptTurn(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    turn_index: int
    timestamp: datetime | None


class CallLogDetailResponse(CallLogItem):
    turns: list[TranscriptTurn]


class CallStatsResponse(BaseModel):
    total_calls: int
    total_prompt_tokens: int
    total_completion_tokens: int
    total_tokens: int
    total_estimated_cost_usd: float
    total_stt_cost_usd: float
    total_tts_cost_usd: float
    total_twilio_cost_usd: float
    total_cost_usd: float
    avg_duration_secs: float | None


# ── Cost by Provider ─────────────────────────────────────────────────────────

class LLMCostItem(BaseModel):
    total_prompt_tokens: int
    total_completion_tokens: int
    total_tokens: int
    total_cost_usd: float

class TTSProviderCostItem(BaseModel):
    provider: str
    call_count: int
    total_chars: int
    total_cost_usd: float

class STTProviderCostItem(BaseModel):
    provider: str
    call_count: int
    total_secs: float
    total_cost_usd: float

class TwilioCostItem(BaseModel):
    total_cost_usd: float

class CostByProviderResponse(BaseModel):
    llm: LLMCostItem
    tts: list[TTSProviderCostItem]
    stt: list[STTProviderCostItem]
    twilio: TwilioCostItem
    grand_total_cost_usd: float


# ── Provider Combo Stats ─────────────────────────────────────────────────────

class ComboStatsItem(BaseModel):
    tts_provider: str
    tts_model: str
    stt_provider: str
    call_count: int
    avg_duration_secs: float
    total_tokens: int
    llm_cost_usd: float
    tts_chars: int
    tts_cost_usd: float
    stt_secs: float
    stt_cost_usd: float
    twilio_cost_usd: float
    total_cost_usd: float
    avg_cost_per_call: float


# ── Live Calls ────────────────────────────────────────────────────────────────

class LiveCallItem(BaseModel):
    call_sid: str
    caller_number: str
    called_number: str
    club_id: int
    course_id: int
    club_name: str
    course_name: str
    env_name: str
    started_at: datetime | None
    duration_secs: int
    turn_count: int
    call_stage: str
    last_tool: str
    last_tool_secs_ago: int | None


class LiveCallsResponse(BaseModel):
    calls: list[LiveCallItem]
    count: int


# ── Dashboard Summary ─────────────────────────────────────────────────────────

class DashboardActivity(BaseModel):
    event: str
    call_sid: str
    timestamp: datetime | None
    detail: str


class DashboardSummaryResponse(BaseModel):
    active_calls: int
    calls_today: int
    total_calls: int
    avg_duration_secs: float | None
    total_cost_usd: float
    recent_activity: list[DashboardActivity]


# ── Registry ──────────────────────────────────────────────────────────────────

class RegistryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    phone_number: str
    friendly_number: str | None = None
    twilio_sid: str | None = None
    club_name: str
    env_name: str
    dc_base_url: str
    club_id: int
    course_id: int | None = None
    status: str
    notes: str | None
    registered_at: datetime


class RegistryListResponse(BaseModel):
    items: list[RegistryItem]
    total: int
    page: int
    page_size: int


class CreateRegistryRequest(BaseModel):
    phone_number: str = Field(..., min_length=7, max_length=32)
    club_name: str = Field(..., min_length=1, max_length=255)
    env_name: str = Field(default="", max_length=32)
    dc_base_url: str = Field(default="", max_length=512)
    club_id: int = Field(default=0, ge=0)
    status: str = Field(default="active", pattern="^(active|inactive)$")
    notes: str | None = None


class UpdateRegistryRequest(BaseModel):
    club_name: str | None = Field(default=None, min_length=1, max_length=255)
    env_name: str | None = Field(default=None, max_length=32)
    dc_base_url: str | None = Field(default=None, max_length=512)
    club_id: int | None = Field(default=None, ge=0)
    status: str | None = Field(default=None, pattern="^(active|inactive)$")
    notes: str | None = None


# ── System Settings ────────────────────────────────────────────────────────────

class SettingResponse(BaseModel):
    key: str
    value: str
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UpdateSettingRequest(BaseModel):
    value: str = Field(..., min_length=0, max_length=2000)
