import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..db import get_db
from ..models import Connector, User, utcnow
from ..vault import VaultError, decrypt, encrypt

router = APIRouter(prefix="/connectors", tags=["connectors"])


def F(name, label, secret=False, required=True, hint=""):
    return {"name": name, "label": label, "secret": secret, "required": required, "hint": hint}


# The apps a task can be connected to, and what each one needs.
DEFS = {
    "quickbooks": {"label": "QuickBooks Online (QBO)", "blurb": "Sync invoices, expenses, and monthly financial reports.",
                   "fields": [F("client_id", "Client ID / App ID"), F("client_secret", "Client secret", True),
                              F("api_key", "API key", True, False), F("access_token", "Access token / OAuth token", True),
                              F("realm_id", "Account / Workspace ID (optional)", False, False)]},
    "gmail": {"label": "Gmail", "blurb": "Read and draft email for your automations.",
              "fields": [F("email", "Gmail address"), F("app_password", "App password", True)]},
    "sheets": {"label": "Google Sheets", "blurb": "Read and write rows in a spreadsheet.",
               "fields": [F("spreadsheet_id", "Spreadsheet ID"), F("api_key", "API key or access token", True)]},
    "slack": {"label": "Slack", "blurb": "Post updates to a channel.",
              "fields": [F("webhook_url", "Incoming webhook URL", True, hint="Starts with https://hooks.slack.com/"),
                         F("channel", "Channel (optional)", False, False)]},
    "facebook": {"label": "Facebook", "blurb": "Manage page posts and messages.",
                 "fields": [F("page_id", "Page ID"), F("access_token", "Page access token", True)]},
    "instagram": {"label": "Instagram", "blurb": "Manage posts for a business account.",
                  "fields": [F("account_id", "Business account ID"), F("access_token", "Access token", True)]},
}


class ConnectorSave(BaseModel):
    fields: dict[str, str]


def _row(db: Session, user: User, key: str) -> Connector | None:
    return db.scalar(select(Connector).where(Connector.user_id == user.id, Connector.key == key))


def _data(row: Connector | None) -> dict:
    if not row or not row.data_enc:
        return {}
    try:
        return json.loads(decrypt(row.data_enc))
    except VaultError:
        return {}


def _view(key: str, row: Connector | None) -> dict:
    d, data = DEFS[key], _data(row)
    return {
        "key": key, "label": d["label"], "blurb": d["blurb"],
        "status": row.status if row else "disconnected",
        "fields": [
            {**f, "set": bool(data.get(f["name"])), "value": "" if f["secret"] else data.get(f["name"], "")}
            for f in d["fields"]
        ],
    }


def _missing(key: str, data: dict) -> list[str]:
    return [f["label"] for f in DEFS[key]["fields"] if f["required"] and not data.get(f["name"], "").strip()]


def _definition(key: str) -> None:
    if key not in DEFS:
        raise HTTPException(404, "Unknown app.")


@router.get("")
def list_connectors(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = {c.key: c for c in db.scalars(select(Connector).where(Connector.user_id == user.id))}
    return [_view(k, rows.get(k)) for k in DEFS]


@router.put("/{key}")
def save(key: str, body: ConnectorSave, db: Session = Depends(get_db), user: User = Depends(current_user)):
    _definition(key)
    row = _row(db, user, key)
    data = _data(row)
    for f in DEFS[key]["fields"]:
        if f["name"] not in body.fields:
            continue
        v = body.fields[f["name"]].strip()
        if v or not f["secret"]:  # a blank secret means "keep what is saved"
            data[f["name"]] = v
    status = "connected" if not _missing(key, data) else "needs_attention"
    if not row:
        row = Connector(user_id=user.id, key=key)
        db.add(row)
    row.data_enc, row.status, row.updated_at = encrypt(json.dumps(data)), status, utcnow()
    db.commit()
    return _view(key, row)


@router.post("/{key}/test")
def test(key: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Checks the saved details are complete and well-formed. It does not call the outside service."""
    _definition(key)
    data = _data(_row(db, user, key))
    missing = _missing(key, data)
    if missing:
        return {"ok": False, "message": "Missing: " + ", ".join(missing) + "."}
    if key == "slack" and not data["webhook_url"].startswith("https://hooks.slack.com/"):
        return {"ok": False, "message": "The webhook URL should start with https://hooks.slack.com/."}
    if key == "gmail" and "@" not in data["email"]:
        return {"ok": False, "message": "That doesn't look like an email address."}
    return {"ok": True, "message": "Details are complete and look valid. No live call was made to the service."}


@router.post("/{key}/disconnect")
def disconnect(key: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    _definition(key)
    row = _row(db, user, key)
    if row:
        db.delete(row)
        db.commit()
    return _view(key, None)
