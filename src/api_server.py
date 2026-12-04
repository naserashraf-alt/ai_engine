"""
=============================================================================
src/api_server.py - Backward-Compatible Entrypoint for src.api Package
=============================================================================
"""

from config import DB_PATH
from src.api.app import app, create_app, lifespan
from src.api.services import state

matching_results_cache = state.matching_results_cache

__all__ = ["app", "create_app", "lifespan", "state", "DB_PATH", "matching_results_cache"]

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.api_server:app", host="0.0.0.0", port=8000, reload=True)
