from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..db import get_db
from ..models import Skill, User

router = APIRouter(prefix="/skills", tags=["skills"])


class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=300)
    instructions: str = Field(min_length=1, max_length=50000)


class SkillOut(SkillIn):
    model_config = ConfigDict(from_attributes=True)
    id: str


def _mine(db: Session, skill_id: str, user: User) -> Skill:
    s = db.get(Skill, skill_id)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Skill not found.")
    return s


@router.get("", response_model=list[SkillOut])
def list_skills(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return db.scalars(select(Skill).where(Skill.user_id == user.id).order_by(Skill.created_at)).all()


@router.post("", response_model=SkillOut, status_code=201)
def create_skill(body: SkillIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = Skill(user_id=user.id, **body.model_dump())
    db.add(s)
    db.commit()
    return s


@router.put("/{skill_id}", response_model=SkillOut)
def update_skill(skill_id: str, body: SkillIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = _mine(db, skill_id, user)
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    db.commit()
    return s


@router.delete("/{skill_id}", status_code=204)
def delete_skill(skill_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    db.delete(_mine(db, skill_id, user))
    db.commit()
