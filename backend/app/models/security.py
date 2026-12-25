"""Who has to use two-step login. New tables only (migration 0020), so code deployed before it keeps working."""
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.timeutils import utcnow
from app.models.base import UTCDateTime


class UserTwoStep(Base):
    """A person's own On/Off choice. No row means they never chose: admins are On, everyone else Off."""
    __tablename__ = "user_two_step"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False)


class StudioSecurity(Base):
    """One row (id 1): the studio-wide requirement, which overrides every personal Off."""
    __tablename__ = "studio_security"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    require_two_step: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False)


class TwoStepBackupCode(Base):
    """A single-use recovery code. Only its SHA-256 is kept (the code itself has about 78 random bits)."""
    __tablename__ = "two_step_backup_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class TwoStepReset(Base):
    """When this person's authenticator was last removed. Sign-ins made up to then are refused."""
    __tablename__ = "two_step_resets"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    valid_from: Mapped[int] = mapped_column(Integer, nullable=False)  # epoch seconds, like the token's "amr"
