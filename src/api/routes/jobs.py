"""
=============================================================================
src/api/routes/jobs.py - Jobs Search, Market Stats & CDC Changes Endpoints
=============================================================================
"""

from typing import Optional
from fastapi import APIRouter, Depends, Query

from src.api.security import verify_api_key
from src.api.services import state

router = APIRouter(tags=["Jobs & Market Telemetry"])


@router.get("/jobs/search", dependencies=[Depends(verify_api_key)])
def search_jobs(
    q: Optional[str] = Query(default=None, description="Full-text or symbol-safe query (e.g., 'Flutter', '.NET', 'C++')"),
    country: Optional[str] = Query(default=None, description="Filter by country (e.g., 'Egypt', 'Saudi Arabia', 'UAE')"),
    remoteOnly: bool = Query(default=False, description="Only return remote roles"),
    limit: int = Query(default=20, ge=1, le=100)
):
    """Fast FTS5 & geographic search across active vetted job postings."""
    if not state.db:
        return {"total": 0, "jobs": []}
    if q and q.strip():
        results = state.db.search_jobs(q.strip(), limit=limit, country=country, remote_only=remoteOnly)
    else:
        results = state.db.get_jobs_for_matching(country=country, remote_only=remoteOnly)[:limit]
    return {"total": len(results), "jobs": results}


@router.get("/jobs/stats", dependencies=[Depends(verify_api_key)])
def get_jobs_stats():
    """Returns market statistics (total active jobs, top skills, country distribution)."""
    if not state.db:
        return {"total_jobs": 0}
    return state.db.get_stats()


@router.get("/jobs/changes", dependencies=[Depends(verify_api_key)])
def get_jobs_changes(
    since: str = Query(..., description="ISO timestamp cutoff for incremental sync (e.g. '2026-12-01 00:00:00')"),
    limit: int = Query(default=200, ge=1, le=1000)
):
    """Incremental CDC sync endpoint returning active/closed jobs updated since `since` for .NET SQL Server."""
    if not state.db:
        return {"total": 0, "changes": []}
    changes = state.db.get_changed_jobs_since(since_iso=since, limit=limit)
    return {"since": since, "total": len(changes), "changes": changes}
