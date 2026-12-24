"""Where banner and profile images are kept: the upload folder, or a private Supabase Storage bucket.

Nothing is ever public: every image is read back through the API, which checks who is asking.
"""
import os
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.core.errors import NotFound, ValidationFailed

_UNAVAILABLE = "Image storage is not available right now. Please try again."


def local_root() -> Path:
    return Path(get_settings().upload_dir).resolve() / "images"


def _local(key: str) -> Path:
    root = local_root()
    path = (root / key).resolve()
    if root not in path.parents:
        raise ValidationFailed("Invalid file path")
    return path


def ensure_can_store() -> None:
    """A serverless host has no lasting disk: refuse rather than accept an image that will disappear."""
    s = get_settings()
    if s.image_storage == "local" and os.environ.get("VERCEL"):
        raise ValidationFailed("Image uploads are off until file storage is set up (IMAGE_STORAGE=supabase).")


def _remote(method: str, key: str, *, data: bytes | None = None) -> httpx.Response:
    s = get_settings()
    if problem := s.dotenv_remote_problem("supabase_url"):
        raise ValidationFailed(problem)
    if not s.supabase_url or not s.supabase_service_role_key:
        raise ValidationFailed("Image storage is not set up (SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY).")
    token = s.supabase_service_role_key
    headers = {"apikey": token, "Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Content-Type"] = "image/webp"
    prefix = "object/authenticated" if method == "GET" else "object"
    url = f"{s.supabase_url.rstrip('/')}/storage/v1/{prefix}/{s.supabase_storage_bucket}/{key}"
    try:
        return httpx.request(method, url, headers=headers, content=data, timeout=20)
    except httpx.HTTPError as e:
        raise ValidationFailed(_UNAVAILABLE) from e


def put(key: str, data: bytes) -> None:
    ensure_can_store()
    if get_settings().image_storage == "supabase":
        if _remote("POST", key, data=data).status_code >= 400:
            raise ValidationFailed(_UNAVAILABLE)
        return
    path = _local(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def get(key: str) -> bytes:
    if get_settings().image_storage == "supabase":
        r = _remote("GET", key)
        if r.status_code >= 400:
            raise NotFound("Image not found")
        return r.content
    path = _local(key)
    if not path.is_file():
        raise NotFound("Image not found")
    return path.read_bytes()


def delete(key: str) -> None:
    """Best effort: a leftover file is harmless, a failed request must not undo a saved change."""
    try:
        if get_settings().image_storage == "supabase":
            _remote("DELETE", key)
        else:
            _local(key).unlink(missing_ok=True)
    except (OSError, ValidationFailed):
        pass
