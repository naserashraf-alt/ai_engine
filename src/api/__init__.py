"""
=============================================================================
src/api - Modular FastAPI Microservice Package for Masarak (مسارك)
=============================================================================
"""

from src.api.app import app, create_app, lifespan
from src.api.services import state

__all__ = ["app", "create_app", "lifespan", "state"]
