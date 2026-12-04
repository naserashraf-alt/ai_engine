"""
=============================================================================
src/api/routes/system.py - Root & Health Check Endpoints
=============================================================================
"""

from datetime import datetime, timezone
from fastapi import APIRouter, status
from fastapi.responses import RedirectResponse

from src.api.services import state

router = APIRouter(tags=["System"])


@router.get("/", include_in_schema=False)
def root():
    """Redirect root traffic directly to interactive Swagger API docs."""
    return RedirectResponse(url="/docs")


@router.get("/health", status_code=status.HTTP_200_OK)
def health_check():
    """Health check endpoint for Docker container and orchestrators."""
    total_jobs = state.db.get_total_count() if state.db else 0
    return {
        "status": "healthy",
        "service": "masarak_ai_engine",
        "database_connected": state.db is not None,
        "indexed_jobs_count": total_jobs,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
