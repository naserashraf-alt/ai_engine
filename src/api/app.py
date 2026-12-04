"""
=============================================================================
src/api/app.py - FastAPI Application Factory, Lifespan & Router Mounting
=============================================================================
"""

import os
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.ai_extractor import AIExtractor
from src.matcher import JobMatcher
from src.agent_advisor import CareerAdvisorAgent
from src.database import JobsDatabase
from src.webhook_client import MasarakWebhookClient
from src.interview_coach import MockInterviewCoach
from src.api.services import state
from src.api.routes import (
    system_router,
    cv_router,
    matching_router,
    career_router,
    jobs_router,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("🚀 [FastAPI] Initializing منصة مسارك (Masarak) AI Engine Microservice...")
    # Allow test suites that patch src.api_server.DB_PATH to override runtime DB path seamlessly
    api_facade = sys.modules.get("src.api_server")
    target_db_path = getattr(api_facade, "DB_PATH", state.db_path) if api_facade else state.db_path
    state.db_path = target_db_path

    state.extractor = AIExtractor()
    state.db = JobsDatabase(target_db_path)
    state.db.bootstrap_if_empty()
    state.matcher = JobMatcher()
    state.matcher._db = state.db
    state.matcher._ensure_neural_index()
    state.db.get_jobs_for_matching()
    state.agent = CareerAdvisorAgent()
    state.webhook_client = MasarakWebhookClient()
    state.interview_coach = MockInterviewCoach()
    print("✅ [FastAPI] منصة مسارك AI Engine Microservice is ready on port 8000!")
    yield
    print("🛑 [FastAPI] Shutting down منصة مسارك AI Engine Microservice...")


def create_app() -> FastAPI:
    application = FastAPI(
        title="منصة مسارك (Masarak) AI Engine Microservice",
        description="State-of-the-art AI CV Extraction, ATS Auditing & Hybrid Job Matching API for منصة مسارك (Masarak)",
        version="2.1.0",
        lifespan=lifespan,
    )

    cors_origins = [o.strip() for o in os.getenv("CORS_ALLOW_ORIGINS", "*").split(",") if o.strip()]
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(system_router)
    application.include_router(cv_router)
    application.include_router(matching_router)
    application.include_router(career_router)
    application.include_router(jobs_router)
    return application


app = create_app()
