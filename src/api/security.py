"""
=============================================================================
src/api/security.py - API Key Auth & Sandboxed CV File Resolution
=============================================================================
"""

import os
import tempfile
import ipaddress
from urllib.parse import urlparse
from typing import Optional

import httpx
from fastapi import HTTPException, Header, status

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ALLOWED_CV_EXTENSIONS = (".pdf", ".docx", ".doc", ".txt")
MAX_CV_DOWNLOAD_BYTES = 15 * 1024 * 1024


async def verify_api_key(x_api_key: Optional[str] = Header(default=None, alias="X-API-Key")):
    """Enforces optional X-API-Key authentication when MASARAK_API_KEY is configured."""
    expected_key = os.getenv("MASARAK_API_KEY", "").strip()
    if expected_key and x_api_key != expected_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header"
        )


def cleanup_temp(path: Optional[str]):
    """Safely removes temporary downloaded/uploaded CV files."""
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except Exception:
            pass


async def resolve_cv_file(file_path_or_url: str) -> tuple[str, Optional[str]]:
    """
    Safely resolves a local CV path (restricted to allowed project/temp directories)
    or streams a remote HTTP/HTTPS CV URL with scheme/metadata guards and size caps.
    Returns (usable_local_path, temp_file_path_to_cleanup).
    """
    raw = (file_path_or_url or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="CV path or URL cannot be empty.")

    lower = raw.lower()
    if "://" in raw and not (lower.startswith("http://") or lower.startswith("https://")):
        raise HTTPException(status_code=400, detail="Unsupported URI scheme. Only http://, https://, or valid CV files are permitted.")

    if lower.startswith("http://") or lower.startswith("https://"):
        parsed = urlparse(raw)
        hostname = (parsed.hostname or "").strip().lower()
        if not hostname:
            raise HTTPException(status_code=400, detail="Invalid remote CV URL.")
        try:
            ip_obj = ipaddress.ip_address(hostname)
            if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
                raise HTTPException(status_code=403, detail="Access to link-local or metadata endpoints is forbidden.")
        except ValueError:
            if hostname in ("metadata.google.internal", "metadata"):
                raise HTTPException(status_code=403, detail="Access to metadata endpoints is forbidden.")

        try:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                async with client.stream("GET", raw) as resp:
                    if resp.status_code != 200:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Failed to fetch CV file from URL (HTTP {resp.status_code})"
                        )
                    suffix = ".docx" if ".docx" in lower else (".doc" if ".doc" in lower else ".pdf")
                    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                    total_bytes = 0
                    try:
                        async for chunk in resp.aiter_bytes(65536):
                            total_bytes += len(chunk)
                            if total_bytes > MAX_CV_DOWNLOAD_BYTES:
                                temp_file.close()
                                cleanup_temp(temp_file.name)
                                raise HTTPException(status_code=413, detail="Remote CV file exceeds 15 MB limit.")
                            temp_file.write(chunk)
                        temp_file.close()
                        return temp_file.name, temp_file.name
                    except HTTPException:
                        raise
                    except Exception:
                        temp_file.close()
                        cleanup_temp(temp_file.name)
                        raise
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Error downloading CV file: {e}")

    real_path = os.path.realpath(raw)
    ext = os.path.splitext(real_path)[1].lower()
    if ext not in ALLOWED_CV_EXTENSIONS:
        raise HTTPException(
            status_code=403,
            detail=f"Forbidden local CV file type '{ext}'. Allowed: {', '.join(ALLOWED_CV_EXTENSIONS)}"
        )

    if os.getenv("ALLOW_ARBITRARY_LOCAL_CV_PATHS", "").strip().lower() not in ("1", "true", "yes"):
        allowed_roots = [
            os.path.realpath(os.path.join(BASE_DIR, "data", "sample_cvs")),
            os.path.realpath(os.path.join(BASE_DIR, "data", "uploads")),
            os.path.realpath(tempfile.gettempdir()),
        ]
        in_allowed_root = False
        for root in allowed_roots:
            try:
                if os.path.commonpath([real_path, root]) == root:
                    in_allowed_root = True
                    break
            except ValueError:
                continue
        if not in_allowed_root:
            raise HTTPException(
                status_code=403,
                detail="Access denied: local CV path is outside allowed CV directories."
            )

    if not os.path.isfile(real_path):
        raise HTTPException(status_code=404, detail=f"CV file not found: {raw}")
    return real_path, None
