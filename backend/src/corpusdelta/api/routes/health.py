import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from corpusdelta.db.session import check_database

logger = logging.getLogger(__name__)
router = APIRouter(tags=["system"])


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: Literal["corpusdelta-api"] = "corpusdelta-api"


class ReadinessChecks(BaseModel):
    database: Literal["ok", "unavailable"]


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: ReadinessChecks


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse()


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
def readiness(
    database_check: Annotated[None, Depends(check_database)],
) -> ReadinessResponse:
    del database_check
    return ReadinessResponse(status="ready", checks=ReadinessChecks(database="ok"))


def database_unavailable_response(error: SQLAlchemyError) -> ReadinessResponse:
    logger.warning("Database readiness check failed: %s", type(error).__name__)
    return ReadinessResponse(
        status="not_ready",
        checks=ReadinessChecks(database="unavailable"),
    )
