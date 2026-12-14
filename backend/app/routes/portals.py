from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..db import get_db
from ..models import Portal, User
from ..vault import VaultError, decrypt, encrypt

router = APIRouter(prefix="/portals", tags=["portals"])


class PortalIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(default="", max_length=500)
    username: str = Field(default="", max_length=255)
    password: str = Field(default="", max_length=500)  # on update, empty = keep the saved password


class PortalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    url: str
    username: str
    has_password: bool = False


def _out(p: Portal) -> PortalOut:
    return PortalOut(id=p.id, name=p.name, url=p.url, username=p.username, has_password=bool(p.password_enc))


def _mine(db: Session, portal_id: str, user: User) -> Portal:
    p = db.get(Portal, portal_id)
    if not p or p.user_id != user.id:
        raise HTTPException(404, "Portal not found.")
    return p


@router.get("", response_model=list[PortalOut])
def list_portals(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [_out(p) for p in db.scalars(select(Portal).where(Portal.user_id == user.id).order_by(Portal.created_at))]


@router.post("", response_model=PortalOut, status_code=201)
def create_portal(body: PortalIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    p = Portal(user_id=user.id, name=body.name.strip(), url=body.url.strip(), username=body.username.strip(),
               password_enc=encrypt(body.password) if body.password else "")
    db.add(p)
    db.commit()
    return _out(p)


@router.put("/{portal_id}", response_model=PortalOut)
def update_portal(portal_id: str, body: PortalIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    p = _mine(db, portal_id, user)
    p.name, p.url, p.username = body.name.strip(), body.url.strip(), body.username.strip()
    if body.password:
        p.password_enc = encrypt(body.password)
    db.commit()
    return _out(p)


@router.get("/{portal_id}/secret")
def reveal_password(portal_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    p = _mine(db, portal_id, user)
    try:
        return {"password": decrypt(p.password_enc)}
    except VaultError as exc:
        raise HTTPException(409, str(exc))


@router.delete("/{portal_id}", status_code=204)
def delete_portal(portal_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    db.delete(_mine(db, portal_id, user))
    db.commit()
