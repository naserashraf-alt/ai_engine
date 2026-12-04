"""
=============================================================================
src/api/routes - Endpoint Routers for Masarak AI Engine
=============================================================================
"""

from src.api.routes.system import router as system_router
from src.api.routes.cv import router as cv_router
from src.api.routes.matching import router as matching_router
from src.api.routes.career import router as career_router
from src.api.routes.jobs import router as jobs_router

__all__ = [
    "system_router",
    "cv_router",
    "matching_router",
    "career_router",
    "jobs_router",
]
