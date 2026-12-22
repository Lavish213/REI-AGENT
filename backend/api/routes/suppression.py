from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from loguru import logger
from pydantic import BaseModel, Field

from backend.lib import db
from backend.lib.log_safety import error_type

router = APIRouter()

_MAX_CHECK = 5
_MAX_RECORD = 100


class SuppressionCheck(BaseModel):
    phones: list[str] = Field(min_length=1, max_length=_MAX_CHECK)


class SuppressionRecord(BaseModel):
    phones: list[str] = Field(min_length=1, max_length=_MAX_RECORD)
    reason: str = Field(min_length=1, max_length=128)
    source: str = Field(min_length=1, max_length=64)


def _normalized(phones: list[str]) -> list[str]:
    try:
        return list(dict.fromkeys(db.suppression_phone(phone) for phone in phones))
    except ValueError as error:
        raise HTTPException(status_code=422, detail="Invalid phone number") from error


@router.post("/suppression/check")
async def check(payload: SuppressionCheck):
    phones = _normalized(payload.phones)
    try:
        for phone in phones:
            if await asyncio.to_thread(db.phone_is_do_not_call, phone):
                return {"suppressed": True}
    except Exception as error:
        logger.error("shared_suppression_check_failed error_type={}", error_type(error))
        raise HTTPException(status_code=503, detail="Suppression check unavailable") from error
    return {"suppressed": False}


@router.post("/suppression/record")
async def record(payload: SuppressionRecord):
    phones = _normalized(payload.phones)
    try:
        added = await asyncio.to_thread(db.record_shared_suppressions, phones, payload.reason, payload.source)
    except Exception as error:
        logger.error("shared_suppression_record_failed count={} error_type={}", len(phones), error_type(error))
        raise HTTPException(status_code=503, detail="Suppression storage unavailable") from error
    return {"recorded": len(phones), "added": added}
