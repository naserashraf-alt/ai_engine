"""
=============================================================================
src/database.py - Backward-Compatible Facade for src.db Package
=============================================================================
"""

from src.db import JobsDatabase, get_db, migrate_json_to_db

__all__ = ["JobsDatabase", "get_db", "migrate_json_to_db"]
