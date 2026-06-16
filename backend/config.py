from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # POS API — Golfler POS base URL for IVR config reads/writes (replaces PostgreSQL)
    POS_API_BASE_URL: str = "http://localhost:5000"

    # Twilio
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_MOCK_MODE: bool = False  # set true in .env to skip real Twilio calls during dev

    # Bot webhook base URL — Twilio will POST to {BOT_WEBHOOK_BASE_URL}/ivr/call/{course_id}
    BOT_WEBHOOK_BASE_URL: str = "https://bot.loopervoice.com"

    # JWT — shared secret with Angular POS
    JWT_SECRET: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"

    # Stripe
    STRIPE_SECRET_KEY: str = ""
    LOOPERVOICE_PRICE_ID: str = ""  # pre-created $29/mo price in Stripe dashboard

    # Pipecat / AI services (existing)
    DEEPGRAM_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"
    TTS_PROVIDER: str = "openai"
    OPENAI_TTS_VOICE: str = "nova"
    OPENAI_TTS_MODEL: str = "tts-1-hd"
    OPENAI_TTS_SPEED: float = 1.0
    CARTESIA_API_KEY: str = ""
    CARTESIA_VOICE_ID: str = ""

    # Telephony (existing single-course fallback)
    TELEPHONY_PROVIDER: str = "twilio"
    TELNYX_API_KEY: str = ""

    # Golfler POS — single-course .env fallback for local dev
    GOLFLER_BASE_URL: str = "http://localhost:49521"
    GOLFLER_API_KEY: str = ""
    GOLFLER_ADMIN_USERNAME: str = ""
    GOLFLER_ADMIN_PASSWORD: str = ""
    GOLFLER_CLUB_ID: int = 0
    GOLFLER_COURSE_ID: int = 0
    GOLFER_WEB_API_BASE: str = ""

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost/loopervoice"

    # GPT-4o token pricing (USD per 1,000 tokens)
    GPT4O_PROMPT_PRICE_PER_1K: float = 0.0025
    GPT4O_COMPLETION_PRICE_PER_1K: float = 0.01

    # Deepgram STT pricing (USD per second of audio — $0.0059/min PAYG)
    DEEPGRAM_PRICE_PER_SEC: float = 0.0000983

    # OpenAI TTS pricing (USD per 1,000 characters)
    OPENAI_TTS_1_PRICE_PER_1K_CHARS: float = 0.015        # tts-1 / gpt-4o-mini-tts
    OPENAI_TTS_HD_PRICE_PER_1K_CHARS: float = 0.030       # tts-1-hd

    # Cartesia TTS pricing (USD per 1,000 characters)
    CARTESIA_PRICE_PER_1K_CHARS: float = 0.015

    # ElevenLabs TTS pricing (USD per 1,000 characters — pay-as-you-go)
    ELEVENLABS_PRICE_PER_1K_CHARS: float = 0.30

    # OpenAI Whisper STT pricing (USD per second — $0.006/min)
    OPENAI_WHISPER_PRICE_PER_SEC: float = 0.0001

    # Twilio pricing (USD per minute, inbound calls)
    TWILIO_INBOUND_PRICE_PER_MIN: float = 0.0085

    # Admin dashboard — JWT signing secret (admin users are stored in the DB)
    DASHBOARD_JWT_SECRET: str = ""

    # Set True in production .env to enforce SSL on PostgreSQL connections
    DB_SSL_REQUIRED: bool = False


settings = Settings()
