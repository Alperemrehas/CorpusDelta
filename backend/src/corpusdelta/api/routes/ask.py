from fastapi import APIRouter, HTTPException

from corpusdelta.api.dependencies import DatabaseSession
from corpusdelta.core.config import get_settings
from corpusdelta.schemas.ask import AskRequest, AskResponse
from corpusdelta.services.ask import AskService

router = APIRouter(prefix="/ask", tags=["ask"])


@router.post("", response_model=AskResponse)
def ask_corpusdelta(request: AskRequest, session: DatabaseSession) -> AskResponse:
    try:
        return AskService(get_settings()).answer(session, request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
