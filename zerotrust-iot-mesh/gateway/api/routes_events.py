from fastapi import APIRouter
from gateway.core import db_models

router = APIRouter()

@router.get("")
def get_events(limit: int = 50):
    return db_models.get_events(limit)
