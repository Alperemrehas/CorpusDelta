from fastapi import APIRouter, HTTPException

from corpusdelta.api.dependencies import DatabaseSession
from corpusdelta.core.config import get_settings
from corpusdelta.schemas.temporal_analysis import FamilyTemporalAnalysis
from corpusdelta.services.temporal_lineage import TemporalLineageService
from corpusdelta.services.temporal_plan import AmbiguousFamilyEditionError, TemporalPlanService

router = APIRouter(prefix="/temporal", tags=["temporal"])


@router.get("/families/{family_key}", response_model=FamilyTemporalAnalysis)
def get_family_temporal_analysis(
    family_key: str, session: DatabaseSession
) -> FamilyTemporalAnalysis:
    try:
        timeline = TemporalPlanService(get_settings()).build(session, family_key)
        lineage = TemporalLineageService().build(session, timeline)
    except ValueError as error:
        status_code = 409 if isinstance(error, AmbiguousFamilyEditionError) else 400
        raise HTTPException(status_code=status_code, detail=str(error)) from error
    return FamilyTemporalAnalysis(
        family_key=timeline.family_key,
        timeline=timeline,
        lineage=lineage,
    )
