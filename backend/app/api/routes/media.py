"""Project banners and your own profile picture."""
from typing import Literal

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import client_ip, get_current_user, require_lead_or_admin
from app.core.rate_limit import limiter
from app.models import User
from app.services import images, media

router = APIRouter(tags=["project banners & profile pictures"])


class DrawnAvatar(BaseModel):
    style: Literal["jonna-kids"]
    seed: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")


def _read(file: UploadFile) -> bytes:
    return file.file.read(images.MAX_BYTES + 1)  # one byte over is enough to refuse it


def _image(content: bytes) -> Response:
    return Response(content, media_type="image/webp", headers={
        "Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


# Plain `def`: image decoding and storage calls block, so FastAPI runs these in a worker thread.
@router.get("/projects/{project_id}/banner")
def get_banner(project_id: int, size: Literal["full", "thumb"] = "full", user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    return _image(media.read_banner(db, user, project_id, thumb=size == "thumb"))


@router.post("/projects/{project_id}/banner")
@limiter.limit("60/minute")
def upload_banner(request: Request, project_id: int, file: UploadFile = File(...),
                  user: User = Depends(require_lead_or_admin), db: Session = Depends(get_db)):
    return {"banner_version": media.set_banner(db, user, project_id, _read(file), client_ip(request))}


@router.delete("/projects/{project_id}/banner", status_code=status.HTTP_204_NO_CONTENT)
def delete_banner(project_id: int, request: Request, user: User = Depends(require_lead_or_admin),
                  db: Session = Depends(get_db)):
    media.remove_banner(db, user, project_id, client_ip(request))


@router.get("/profile/avatar")
def get_avatar(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return media.profile(db, user)


@router.put("/profile/avatar")
def put_avatar(body: DrawnAvatar, request: Request, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    return media.choose_drawn(db, user, body.style, body.seed, client_ip(request))


@router.delete("/profile/avatar", status_code=status.HTTP_204_NO_CONTENT)
def delete_avatar(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    media.remove_avatar(db, user, client_ip(request))


@router.get("/profile/avatar/photo")
def get_photo(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _image(media.read_photo(db, user))


@router.post("/profile/avatar/photo")
@limiter.limit("60/minute")
def upload_photo(request: Request, file: UploadFile = File(...), user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    return media.set_photo(db, user, _read(file), client_ip(request))
