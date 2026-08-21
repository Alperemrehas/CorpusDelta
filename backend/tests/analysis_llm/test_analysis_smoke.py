import os
from typing import Literal

import pytest
from pydantic import BaseModel, ConfigDict

from corpusdelta.core.config import get_settings
from corpusdelta.services.analysis_llm import AnalysisMessage, OllamaAnalysisClient

pytestmark = pytest.mark.analysis_llm


class AnalysisSmokeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    status: Literal["ready"]
    statement: str


@pytest.mark.skipif(
    os.getenv("RUN_ANALYSIS_LLM_TESTS") != "1",
    reason="Set RUN_ANALYSIS_LLM_TESTS=1 to run the real Ollama analysis smoke test",
)
def test_real_gpt_oss_structured_output() -> None:
    settings = get_settings()
    with OllamaAnalysisClient(settings) as client:
        model = client.resolve_model()
        result = client.chat_structured(
            [
                AnalysisMessage(
                    role="system",
                    content=(
                        "Return only the requested structured result. "
                        "Do not use external knowledge."
                    ),
                ),
                AnalysisMessage(
                    role="user",
                    content=(
                        "This is a transport smoke test. Return schema_version=1, status='ready', "
                        "and a short statement confirming that structured output is available."
                    ),
                ),
            ],
            model=model,
            output_type=AnalysisSmokeOutput,
            max_output_tokens=256,
        )

    assert result.output.schema_version == 1
    assert result.output.status == "ready"
    assert result.output.statement.strip()
    assert len(result.model.digest) == 64
