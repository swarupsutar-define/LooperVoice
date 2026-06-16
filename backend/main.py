from contextlib import asynccontextmanager

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from database import close_db, init_db
from routers.admin_calls import router as admin_router
from routers.admin_dashboard import router as dashboard_router
from routers.admin_environments import router as environments_router
from routers.admin_settings import router as settings_router
from routers.ivr_provision import router as ivr_provision_router
from routers.ivr_webhook import router as ivr_webhook_router
from routers.webrtc_test import router as webrtc_test_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield
    await close_db()


app = FastAPI(
    title="LooperVoice API",
    version="2.0.0",
    description="Stateless IVR voice bot — config lives in Golfler POS SQL Server",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(admin_router, prefix="/admin")
app.include_router(dashboard_router, prefix="/admin")
app.include_router(environments_router, prefix="/admin")
app.include_router(settings_router, prefix="/admin")
app.include_router(ivr_provision_router)
app.include_router(ivr_webhook_router)
app.include_router(webrtc_test_router)

os.makedirs("recordings", exist_ok=True)
app.mount("/recordings", StaticFiles(directory="recordings"), name="recordings")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "loopervoice-api", "version": "2.0.0-stateless"}
