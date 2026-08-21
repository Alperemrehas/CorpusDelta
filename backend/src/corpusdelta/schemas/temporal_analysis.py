from pydantic import BaseModel, ConfigDict

from corpusdelta.schemas.temporal_lineage import TemporalLineageResult
from corpusdelta.schemas.temporal_plan import TemporalAnalysisPlan


class FamilyTemporalAnalysis(BaseModel):
    model_config = ConfigDict(frozen=True)

    family_key: str
    timeline: TemporalAnalysisPlan
    lineage: TemporalLineageResult
