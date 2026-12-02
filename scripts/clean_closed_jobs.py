"""
=============================================================================
scripts/clean_closed_jobs.py - High-Speed Async Closed Jobs Verification Engine
=============================================================================

Senior Systems Architecture for Fast Job Status Verification:
1. Bulk Board API Set-Diff (O(1) HTTP Calls):
   - Fetches entire active job sets for Greenhouse (Canonical, GitLab, Elastic)
     and RemoteOK in 4 single JSON API calls instead of 1,200+ individual requests.
2. Async Connection Pooling (httpx.AsyncClient):
   - Eliminates thousands of repeated TCP/TLS handshakes via Keep-Alive pooling.
3. Per-Host Rate-Limiting Semaphores:
   - Balances high global concurrency (up to 80 concurrent checks) while throttling
     sensitive hosts (LinkedIn/Wuzzuf) to prevent HTTP 429 bans.
4. Early-Abort Streaming:
   - Reads only the initial chunk needed for status/expired markers.
5. Soft-Delete Lifecycle + TTL Skip (--ttl-hours):
   - Marks closed jobs as status='closed' in SQLite via batched SQL while
     preserving historical audit logs, and supports TTL skip on recent checks.

Usage:
    python scripts/clean_closed_jobs.py               # Full async verification
    python scripts/clean_closed_jobs.py --ttl 12      # Skip jobs verified < 12h ago
    python scripts/clean_closed_jobs.py --limit 200   # Test on first 200 jobs
=============================================================================
"""

import os
import sys
import re
import json
import time
import shutil
import asyncio
import argparse
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Set, Tuple

import httpx

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

ai_project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ai_project_dir not in sys.path:
    sys.path.append(ai_project_dir)

try:
    from scripts.partition_jobs import partition_and_save_jobs
except ImportError:
    from partition_jobs import partition_and_save_jobs


# ---------------------------------------------------------------------------
# Phase 1: Bulk Board Set-Diff Prefetchers (Replaces 1,200+ HTTP calls with ~4!)
# ---------------------------------------------------------------------------

GREENHOUSE_BOARDS = ["canonical", "gitlab", "elastic"]


async def fetch_bulk_active_sets(client: httpx.AsyncClient, headers: Dict[str, str]) -> Dict[str, Set[str]]:
    """
    Fetches full live active job ID/URL sets for bulk JSON APIs in parallel.
    """
    active_sets: Dict[str, Set[str]] = {
        "greenhouse_urls": set(),
        "greenhouse_ids": set(),
        "greenhouse_ready": set(),
        "remoteok_urls": set(),
        "remoteok_ids": set(),
    }

    async def _fetch_gh(board: str):
        url = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs"
        try:
            res = await client.get(url, headers=headers, timeout=12.0)
            if res.status_code == 200:
                jobs_data = res.json().get("jobs", [])
                for j in jobs_data:
                    if j.get("absolute_url"):
                        active_sets["greenhouse_urls"].add(str(j["absolute_url"]).rstrip("/").lower())
                    if j.get("id") is not None:
                        active_sets["greenhouse_ids"].add(f"gh_{board}_{j['id']}".lower())
                active_sets["greenhouse_ready"].add(board)
        except Exception:
            pass

    async def _fetch_remoteok():
        try:
            res = await client.get("https://remoteok.com/api", headers=headers, timeout=12.0)
            if res.status_code == 200:
                data = res.json()
                for item in data[1:]:  # Index 0 is legal metadata
                    if isinstance(item, dict):
                        if item.get("url"):
                            active_sets["remoteok_urls"].add(str(item["url"]).rstrip("/").lower())
                        if item.get("id"):
                            active_sets["remoteok_ids"].add(f"remoteok_{item['id']}".lower())
        except Exception:
            pass

    await asyncio.gather(*[_fetch_gh(b) for b in GREENHOUSE_BOARDS], _fetch_remoteok())
    return active_sets


# ---------------------------------------------------------------------------
# Phase 2: Async Per-Job Check with Connection Pool & Per-Domain Semaphores
# ---------------------------------------------------------------------------

WUZZUF_CLOSED_MARKERS = (
    "this job is closed",
    "job has expired",
    '"status":"expired"',
    '"closed":"closed"',
    '"closed":"مغلقة"',
    "no longer available to apply for",
    "هذه الوظيفة لم تعد متاحة",
    "لم تعد متاحة للتقديم",
    "closed-label",
    "expired-badge",
)

ARBEITNOW_CLOSED_MARKERS = (
    "this job is closed",
    "no longer available",
    "job has expired",
    "position has been filled",
    "abgelaufen",
    "diese anzeige",
)

GENERAL_CLOSED_MARKERS = (
    "job is closed",
    "no longer available",
    "position has been filled",
)


async def _read_head_chunk(client: httpx.AsyncClient, url: str, headers: Dict[str, str], timeout: float, max_bytes: int = 16384) -> Tuple[int, str, str]:
    """
    Streams only the first `max_bytes` of a page to avoid downloading massive HTML bodies,
    returning (status_code, final_url, lowercased_snippet).
    """
    async with client.stream("GET", url, headers=headers, timeout=timeout, follow_redirects=True) as res:
        status_code = res.status_code
        final_url = str(res.url)
        if status_code in (404, 410) or status_code >= 500:
            return status_code, final_url, ""
        chunks = []
        read_so_far = 0
        async for chunk in res.aiter_text():
            chunks.append(chunk)
            read_so_far += len(chunk)
            if read_so_far >= max_bytes:
                break
        return status_code, final_url, "".join(chunks).lower()


async def check_single_job(
    job: Dict[str, Any],
    client: httpx.AsyncClient,
    headers: Dict[str, str],
    bulk_sets: Dict[str, Set[str]],
    semaphores: Dict[str, asyncio.Semaphore],
    verified_cache: Dict[str, str],
    ttl_hours: float
) -> Tuple[Dict[str, Any], bool, str]:
    """
    Verifies a single job using O(1) bulk diff first, TTL cache second,
    and throttled async streaming HTTP third.
    """
    source_api = job.get("source_api", "")
    url = (job.get("source_url") or "").strip()
    job_id = str(job.get("job_id") or "")
    url_norm = url.rstrip("/").lower()
    jid_norm = job_id.lower()

    # 0. TTL Check (Skip jobs verified recently if requested)
    if ttl_hours > 0 and job_id in verified_cache:
        try:
            ts_str = verified_cache[job_id].replace("Z", "")
            last_dt = datetime.fromisoformat(ts_str)
            age_hours = (datetime.utcnow() - last_dt).total_seconds() / 3600.0
            if age_hours < ttl_hours:
                return job, False, "Active (TTL Cached)"
        except Exception:
            pass

    # 1. Instant Bulk Set-Diff for Greenhouse (Canonical, GitLab, Elastic)
    if "Greenhouse" in source_api or "greenhouse.io" in url_norm:
        board_match = re.search(r'greenhouse\s*\(([^)]+)\)', source_api, re.IGNORECASE)
        board_name = board_match.group(1).strip().lower() if board_match else ""
        if board_name in bulk_sets["greenhouse_ready"]:
            if jid_norm in bulk_sets["greenhouse_ids"] or url_norm in bulk_sets["greenhouse_urls"]:
                return job, False, "Active (Bulk Board Match)"
            return job, True, f"Greenhouse [{board_name}] Filled/Removed (Bulk Diff)"

    # 2. Instant Bulk Set-Diff for RemoteOK
    if ("RemoteOK" in source_api or "remoteok.com" in url_norm) and bulk_sets["remoteok_urls"]:
        if jid_norm in bulk_sets["remoteok_ids"] or url_norm in bulk_sets["remoteok_urls"]:
            return job, False, "Active (Bulk RemoteOK Match)"
        return job, True, "RemoteOK Expired (Bulk Diff)"

    # 3. LinkedIn Guest API Check (per-host semaphore)
    if "LinkedIn" in source_api or "linkedin" in jid_norm or "linkedin.com" in url_norm:
        id_match = re.search(r'(\d{8,12})', job_id) or re.search(r'/view/(\d+)', url) or re.search(r'-(\d+)', url)
        if id_match:
            detail_url = f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id_match.group(1)}"
            async with semaphores["linkedin"]:
                try:
                    code, _, text = await _read_head_chunk(client, detail_url, headers, timeout=5.0, max_bytes=12288)
                    if code in (404, 410):
                        return job, True, "LinkedIn 404/410 Not Found"
                    if code == 200 and ("no longer accepting applications" in text or "this job is no longer available" in text):
                        return job, True, "LinkedIn 'No longer accepting applications'"
                    return job, False, "Active"
                except Exception:
                    return job, False, "Active (Timeout)"

    # 4. Wuzzuf Check (per-host semaphore + early-abort stream)
    if "Wuzzuf" in source_api or "wuzzuf.net" in url_norm:
        wuzzuf_headers = {**headers, "Referer": "https://www.google.com/"}
        async with semaphores["wuzzuf"]:
            try:
                code, _, text = await _read_head_chunk(client, url, wuzzuf_headers, timeout=6.0, max_bytes=45000)
                if code in (404, 410):
                    return job, True, "Wuzzuf 404 Not Found"
                if code == 200 and any(m in text for m in WUZZUF_CLOSED_MARKERS):
                    return job, True, "Wuzzuf Expired/Closed Badge"
                return job, False, "Active"
            except Exception:
                return job, False, "Active (Timeout)"

    # 5. Tanqeeb Check
    if "Tanqeeb" in source_api or "tanqeeb.com" in url_norm:
        async with semaphores["tanqeeb"]:
            try:
                code, final_url, _ = await _read_head_chunk(client, url, headers, timeout=5.0, max_bytes=4096)
                if code in (404, 410):
                    return job, True, "Tanqeeb 404 Not Found"
                if "/jobs/search" in final_url or final_url.rstrip("/").endswith("tanqeeb.com"):
                    return job, True, "Tanqeeb Redirected to Search (Expired)"
                return job, False, "Active"
            except Exception:
                return job, False, "Active (Timeout)"

    # 6. Arbeitnow Check
    if "Arbeitnow" in source_api or "arbeitnow.com" in url_norm:
        async with semaphores["arbeitnow"]:
            try:
                code, final_url, text = await _read_head_chunk(client, url, headers, timeout=5.0, max_bytes=8192)
                if code in (404, 410) or code != 200:
                    return job, True, f"Arbeitnow HTTP {code} Not Found"
                if final_url.rstrip("/") in ("https://www.arbeitnow.com", "https://www.arbeitnow.com/jobs"):
                    return job, True, "Arbeitnow Redirected to Home/Jobs (Expired)"
                if any(m in text for m in ARBEITNOW_CLOSED_MARKERS):
                    return job, True, "Arbeitnow Expired/Closed Page"
                return job, False, "Active"
            except Exception:
                return job, True, "Arbeitnow Dead/Unreachable Link"

    # 7. General URL Check (Jobicy, WeWorkRemotely, Himalayas, Remotive, remaining Greenhouse)
    if url:
        async with semaphores["general"]:
            try:
                code, _, text = await _read_head_chunk(client, url, headers, timeout=5.0, max_bytes=8192)
                if code in (404, 410):
                    return job, True, f"HTTP {code} Not Found"
                if any(m in text for m in GENERAL_CLOSED_MARKERS):
                    return job, True, "Page indicates position filled"
            except Exception:
                pass

    return job, False, "Active"


def sync_cleaned_data_to_final_project(dataset_path: str, by_country_dir: str):
    """Syncs the cleaned master dataset, jobs.db, and all by_country files to final project/ai_engine/."""
    final_proj_dir = os.path.join(os.path.dirname(ai_project_dir), "final project", "ai_engine")
    if not os.path.exists(final_proj_dir):
        return

    try:
        dest_dataset = os.path.join(final_proj_dir, "data", "processed", "jobs_dataset.json")
        dest_by_country = os.path.join(final_proj_dir, "data", "processed", "by_country")
        db_path = os.path.join(ai_project_dir, "data", "processed", "jobs.db")
        dest_db = os.path.join(final_proj_dir, "data", "processed", "jobs.db")

        os.makedirs(os.path.dirname(dest_dataset), exist_ok=True)
        shutil.copy2(dataset_path, dest_dataset)
        if os.path.exists(db_path):
            shutil.copy2(db_path, dest_db)
        if os.path.exists(by_country_dir):
            os.makedirs(dest_by_country, exist_ok=True)
            for f in os.listdir(by_country_dir):
                src_f = os.path.join(by_country_dir, f)
                dst_f = os.path.join(dest_by_country, f)
                if os.path.isfile(src_f):
                    shutil.copy2(src_f, dst_f)
        print("🔄 [SYNC SUCCESS] Synchronized clean dataset, jobs.db & by_country/.", flush=True)
    except Exception as e:
        print(f"⚠️ [SYNC NOTE] Could not sync to final project: {e}", flush=True)


async def clean_all_closed_jobs_async(
    sample_limit: Optional[int] = None,
    ttl_hours: float = 0.0,
    hard_delete: bool = False
):
    dataset_path = os.path.join(ai_project_dir, "data", "processed", "jobs_dataset.json")
    by_country_dir = os.path.join(ai_project_dir, "data", "processed", "by_country")
    db_path = os.path.join(ai_project_dir, "data", "processed", "jobs.db")

    if not os.path.exists(dataset_path):
        print("❌ Dataset file not found.", flush=True)
        return

    with open(dataset_path, "r", encoding="utf-8") as f:
        jobs = json.load(f)

    total_initial = len(jobs)
    target_jobs = jobs[:sample_limit] if sample_limit else jobs

    # Pre-load last_verified_at timestamps if TTL optimization is enabled
    verified_cache: Dict[str, str] = {}
    if ttl_hours > 0 and os.path.exists(db_path):
        try:
            import sqlite3
            conn = sqlite3.connect(db_path)
            for row in conn.execute("SELECT job_id, last_verified_at FROM jobs WHERE last_verified_at != ''"):
                verified_cache[row[0]] = row[1]
            conn.close()
        except Exception:
            pass

    print("=" * 75, flush=True)
    print("⚡ STARTING HIGH-SPEED ASYNC CLOSED JOBS VERIFICATION ENGINE", flush=True)
    print(f"   Total Jobs: {total_initial} | To Verify: {len(target_jobs)} | TTL Skip: {ttl_hours}h", flush=True)
    print("=" * 75, flush=True)

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9,ar;q=0.8"
    }

    limits = httpx.Limits(max_connections=120, max_keepalive_connections=60)
    semaphores = {
        "linkedin": asyncio.Semaphore(10),
        "wuzzuf": asyncio.Semaphore(12),
        "tanqeeb": asyncio.Semaphore(12),
        "arbeitnow": asyncio.Semaphore(18),
        "general": asyncio.Semaphore(45),
    }

    start_time = time.time()
    active_jobs: List[Dict[str, Any]] = []
    closed_jobs: List[Dict[str, Any]] = []
    checked_count = 0
    bulk_hits = 0

    async with httpx.AsyncClient(limits=limits, http2=False, follow_redirects=True) as client:
        print("📡 Phase 1: Prefetching bulk live job boards (Greenhouse + RemoteOK)...", flush=True)
        bulk_sets = await fetch_bulk_active_sets(client, headers)
        print(
            f"   ✅ Bulk cache ready in {time.time() - start_time:.2f}s | "
            f"GH boards={len(bulk_sets['greenhouse_ready'])}, RemoteOK={len(bulk_sets['remoteok_urls'])}",
            flush=True
        )

        print("🚀 Phase 2: Verifying remaining jobs asynchronously with pooled HTTP...", flush=True)
        tasks = [
            check_single_job(job, client, headers, bulk_sets, semaphores, verified_cache, ttl_hours)
            for job in target_jobs
        ]

        for fut in asyncio.as_completed(tasks):
            job, closed, reason = await fut
            checked_count += 1
            if "Bulk" in reason:
                bulk_hits += 1
            if closed:
                closed_jobs.append(job)
                title = job.get("title", "N/A")
                comp = job.get("company", "N/A")
                src = job.get("source_api", "Unknown")
                print(f"  ❌ [{checked_count}/{len(target_jobs)}] Purged: {title[:35]} @ {comp[:20]} [{src}] -> ({reason})", flush=True)
            else:
                active_jobs.append(job)

            if checked_count % 500 == 0 or checked_count == len(target_jobs):
                print(f"  ⏳ Progress: {checked_count}/{len(target_jobs)} verified ({len(closed_jobs)} closed, {bulk_hits} O(1) bulk checks)", flush=True)

    if sample_limit and sample_limit < total_initial:
        active_jobs.extend(jobs[sample_limit:])

    elapsed = round(time.time() - start_time, 2)
    print("\n" + "=" * 75, flush=True)
    print(f"📊 ASYNC CLEANING COMPLETE (Time: {elapsed}s):", flush=True)
    print(f"  ├ Initial Database Size   : {total_initial} jobs", flush=True)
    print(f"  ├ O(1) Bulk Verified Hits : {bulk_hits} jobs", flush=True)
    print(f"  ├ Closed / Expired Purged : {len(closed_jobs)} jobs", flush=True)
    print(f"  └ Retained Active Jobs    : {len(active_jobs)} jobs", flush=True)
    print("=" * 75, flush=True)

    # Deduplicate retained active jobs by normalized source_url/job_id so JSON mirrors SQLite UNIQUE constraint
    seen_urls: Set[str] = set()
    seen_jids: Set[str] = set()
    deduped_active: List[Dict[str, Any]] = []
    for j in active_jobs:
        u_key = (j.get("source_url") or "").strip().rstrip("/").lower()
        jid_key = str(j.get("job_id") or "").strip().lower()
        if u_key and u_key in seen_urls:
            continue
        if jid_key and jid_key in seen_jids:
            continue
        if u_key:
            seen_urls.add(u_key)
        if jid_key:
            seen_jids.add(jid_key)
        deduped_active.append(j)
    active_jobs = deduped_active

    # 1. Save active dataset JSON
    with open(dataset_path, "w", encoding="utf-8") as f:
        json.dump(active_jobs, f, ensure_ascii=False, indent=2)
    print(f"💾 [SAVED] Master dataset updated: {dataset_path} ({len(active_jobs)} unique active jobs)", flush=True)

    # 2. Update SQLite database (Soft-Delete lifecycle by default + timestamp touch)
    if os.path.exists(db_path):
        try:
            from src.database import JobsDatabase
            db = JobsDatabase(db_path)
            if closed_jobs:
                closed_ids = [j.get("job_id") for j in closed_jobs if j.get("job_id")]
                if hard_delete:
                    cnt = db.delete_jobs_batch(closed_ids)
                    print(f"🗄️ [DB UPDATE] Hard-deleted {cnt} closed jobs from SQLite.", flush=True)
                else:
                    cnt = db.soft_delete_jobs_batch(closed_ids, new_status="closed")
                    print(f"🗄️ [DB UPDATE] Soft-deleted (status='closed') {cnt} expired jobs while preserving history.", flush=True)

            # Stamp active jobs as verified right now for future TTL skipping
            active_ids = [j.get("job_id") for j in active_jobs if j.get("job_id")]
            with db._get_conn() as conn:
                for i in range(0, len(active_ids), 500):
                    chunk = active_ids[i:i + 500]
                    ph = ",".join("?" for _ in chunk)
                    conn.execute(f"UPDATE jobs SET last_verified_at = datetime('now') WHERE job_id IN ({ph})", chunk)
        except Exception as e:
            print(f"⚠️ [DB NOTE] Could not update database: {e}", flush=True)

    # 3. Trigger automatic partitioning for by_country/*.json
    print("\n📂 Re-partitioning by_country/ files to reflect active jobs...", flush=True)
    partition_and_save_jobs(dataset_path)

    # 4. Keep neural job_embeddings.npz synchronized with active SQLite rows
    try:
        from scripts.build_embeddings import main as rebuild_embeddings
        print("\n🧠 Synchronizing neural job_embeddings.npz with active jobs...", flush=True)
        rebuild_embeddings()
    except Exception as e:
        print(f"⚠️ [EMBEDDINGS NOTE] Skipping embedding sync: {e}", flush=True)

    sync_cleaned_data_to_final_project(dataset_path, by_country_dir)
    print("\n✅ Entire database and all region partitions are 100% updated and synchronized!\n", flush=True)


def clean_all_closed_jobs(max_workers: int = 25, sample_limit: Optional[int] = None, ttl_hours: float = 0.0):
    """Backward-compatible synchronous entrypoint."""
    asyncio.run(clean_all_closed_jobs_async(sample_limit=sample_limit, ttl_hours=ttl_hours))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="High-speed Async Closed Jobs Cleaner")
    parser.add_argument("limit", nargs="?", type=int, default=None, help="Optional positional sample limit")
    parser.add_argument("--limit", dest="limit_flag", type=int, default=None, help="Sample limit")
    parser.add_argument("--ttl", dest="ttl_hours", type=float, default=0.0, help="Skip jobs verified within last N hours")
    parser.add_argument("--hard-delete", action="store_true", help="Hard delete closed jobs instead of soft-delete")
    args = parser.parse_args()

    effective_limit = args.limit_flag if args.limit_flag is not None else args.limit
    asyncio.run(clean_all_closed_jobs_async(sample_limit=effective_limit, ttl_hours=args.ttl_hours, hard_delete=args.hard_delete))
