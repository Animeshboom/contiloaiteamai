"""Project banners and profile pictures: who may change them, and keeping rows and files in step."""
import hashlib
import secrets

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.core.timeutils import utcnow
from app.models import ProjectBanner, User, UserAvatar
from app.services import audit, image_storage, images, scope

_NOT_READY = "This feature is not available yet: the database update it needs has not been applied."


def available(db: Session, model: type) -> bool:
    """False until migration 0019 has been applied."""
    return inspect(db.connection()).has_table(model.__tablename__)


def _require(db: Session, model: type) -> None:
    if not available(db, model):
        raise ValidationFailed(_NOT_READY)


# ---------------- project banners ----------------

def banner_versions(db: Session, project_ids: list[int]) -> dict[int, str]:
    if not project_ids or not available(db, ProjectBanner):
        return {}
    rows = db.execute(select(ProjectBanner.project_id, ProjectBanner.version)
                      .where(ProjectBanner.project_id.in_(project_ids)))
    return dict(rows.tuples().all())


def set_banner(db: Session, actor: User, project_id: int, data: bytes, ip: str | None) -> str:
    project = scope.get_project_for_edit(db, actor, project_id)
    _require(db, ProjectBanner)
    full, thumb, width, height = images.banner(data)
    version = secrets.token_hex(16)
    keys = (f"banners/{project.id}/{version}.webp", f"banners/{project.id}/{version}-thumb.webp")
    row = db.get(ProjectBanner, project.id)
    old = (row.image_key, row.thumb_key) if row else ()
    try:
        image_storage.put(keys[0], full)
        image_storage.put(keys[1], thumb)
        if not row:
            row = ProjectBanner(project_id=project.id)
            db.add(row)
        row.image_key, row.thumb_key = keys
        row.width, row.height, row.size_bytes = width, height, len(full)
        row.version, row.uploaded_by_id, row.updated_at = version, actor.id, utcnow()
        audit.record(db, actor_id=actor.id, action="project.banner_set", entity_type="project", entity_id=project.id,
                     after={"width": width, "height": height}, ip=ip)
        db.commit()
    except Exception:
        db.rollback()
        for key in keys:
            image_storage.delete(key)
        raise
    for key in old:
        image_storage.delete(key)
    return version


def remove_banner(db: Session, actor: User, project_id: int, ip: str | None) -> None:
    project = scope.get_project_for_edit(db, actor, project_id)
    if not available(db, ProjectBanner) or not (row := db.get(ProjectBanner, project.id)):
        return
    old = (row.image_key, row.thumb_key)
    db.delete(row)
    audit.record(db, actor_id=actor.id, action="project.banner_remove", entity_type="project", entity_id=project.id,
                 ip=ip)
    db.commit()
    for key in old:
        image_storage.delete(key)


def read_banner(db: Session, actor: User, project_id: int, thumb: bool) -> bytes:
    project = scope.get_project_for_view(db, actor, project_id)
    row = db.get(ProjectBanner, project.id) if available(db, ProjectBanner) else None
    if not row:
        raise NotFound("This project has no banner")
    return image_storage.get(row.thumb_key if thumb else row.image_key)


# ---------------- profile pictures (only ever your own) ----------------

def default_seed(user: User) -> str:
    """Stable for each person, and derived from nothing personal."""
    return "st-" + hashlib.sha256(f"studiotrack-avatar:{user.id}".encode()).hexdigest()[:16]


def profile(db: Session, user: User) -> dict:
    ready = available(db, UserAvatar)
    row = db.get(UserAvatar, user.id) if ready else None
    avatar = row and {"kind": row.kind, "style": row.style, "seed": row.seed, "version": row.version}
    return {"available": ready, "default_seed": default_seed(user), "avatar": avatar}


def _avatar_row(db: Session, user: User) -> tuple[UserAvatar, str | None]:
    row = db.get(UserAvatar, user.id)
    if not row:
        row = UserAvatar(user_id=user.id)
        db.add(row)
    return row, row.photo_key


def _save_avatar(db: Session, user: User, row: UserAvatar, ip: str | None) -> None:
    row.updated_at = utcnow()
    audit.record(db, actor_id=user.id, action="user.avatar_set", entity_type="user", entity_id=user.id,
                 after={"kind": row.kind}, ip=ip)
    db.commit()


def choose_drawn(db: Session, user: User, style: str, seed: str, ip: str | None) -> dict:
    _require(db, UserAvatar)
    row, old = _avatar_row(db, user)
    row.kind, row.style, row.seed, row.photo_key, row.version = "drawn", style, seed, None, None
    _save_avatar(db, user, row, ip)
    if old:
        image_storage.delete(old)
    return profile(db, user)


def set_photo(db: Session, user: User, data: bytes, ip: str | None) -> dict:
    _require(db, UserAvatar)
    content = images.photo(data)
    version = secrets.token_hex(16)
    key = f"avatars/{user.id}/{version}.webp"
    try:
        image_storage.put(key, content)
        row, old = _avatar_row(db, user)
        row.kind, row.style, row.seed, row.photo_key, row.version = "photo", None, None, key, version
        _save_avatar(db, user, row, ip)
    except Exception:
        db.rollback()
        image_storage.delete(key)
        raise
    if old:
        image_storage.delete(old)
    return profile(db, user)


def remove_avatar(db: Session, user: User, ip: str | None) -> None:
    if not available(db, UserAvatar) or not (row := db.get(UserAvatar, user.id)):
        return
    old = row.photo_key
    db.delete(row)
    audit.record(db, actor_id=user.id, action="user.avatar_remove", entity_type="user", entity_id=user.id, ip=ip)
    db.commit()
    if old:
        image_storage.delete(old)


def read_photo(db: Session, user: User) -> bytes:
    row = db.get(UserAvatar, user.id) if available(db, UserAvatar) else None
    if not row or not row.photo_key:
        raise NotFound("No photo")
    return image_storage.get(row.photo_key)
