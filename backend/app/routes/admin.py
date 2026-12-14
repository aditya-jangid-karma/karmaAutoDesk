from fastapi import APIRouter, Depends

from .. import bus
from ..auth import require_admin

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/lanes")
def lanes():
    """How many tasks are waiting in each lane and how many workers are serving it."""
    return bus.lane_stats()
