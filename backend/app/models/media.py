"""Project banners and profile pictures. Only the storage keys live here, never the image bytes.

Both are separate tables so that the app keeps working when the code is deployed before the migration.
"""
from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.timeutils import utcnow
from app.models.base import UTCDateTime


class ProjectBanner(Base):
    __tablename__ = "project_banners"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    image_key: Mapped[str] = mapped_column(String(200), nullable=False)
    thumb_key: Mapped[str] = mapped_column(String(200), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class UserAvatar(Base):
    """A person's chosen picture. No row means the initials shown before this feature existed."""
    __tablename__ = "user_avatars"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # drawn | photo
    style: Mapped[str | None] = mapped_column(String(40))
    seed: Mapped[str | None] = mapped_column(String(64))
    photo_key: Mapped[str | None] = mapped_column(String(200))
    version: Mapped[str | None] = mapped_column(String(32))  # changes with every new photo
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
