from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    database_url: str = Field(min_length=1)
    celery_broker_url: str = Field(min_length=1)
    celery_result_backend: str = Field(min_length=1)
    ollama_base_url: str = Field(min_length=1)
    ollama_embedding_model: str = Field(min_length=1)
    embedding_dimension: int = Field(gt=0)
    embedding_batch_size: int = Field(gt=0)
    embedding_connect_timeout_seconds: float = Field(gt=0)
    embedding_read_timeout_seconds: float = Field(gt=0)
    embedding_http_max_retries: int = Field(ge=0)
    embedding_http_retry_backoff_seconds: float = Field(gt=0)
    celery_embedding_max_retries: int = Field(ge=0)
    celery_embedding_retry_backoff_seconds: int = Field(gt=0)
    embedding_document_template: str = Field(min_length=1)
    embedding_query_template: str = Field(min_length=1)
    embedding_input_format_version: int = Field(gt=0)
    log_level: str = "INFO"
    document_storage_root: str = Field(min_length=1)
    max_upload_bytes: int = Field(gt=0)
    upload_stream_chunk_bytes: int = Field(gt=0)
    chunk_tokenizer_model: str = Field(min_length=1)
    chunk_max_tokens: int = Field(gt=0)
    hf_home: str = Field(min_length=1)
    celery_ingestion_max_retries: int = Field(ge=0)
    celery_ingestion_retry_backoff_seconds: int = Field(gt=0)
    comparison_algorithm_version: int = Field(gt=0)
    section_fuzzy_similarity_threshold: float = Field(ge=0, le=1)
    section_semantic_similarity_threshold: float = Field(ge=0, le=1)
    section_alignment_ambiguity_margin: float = Field(ge=0, le=1)
    section_position_change_threshold: float = Field(ge=0, le=1)
    table_header_similarity_threshold: float = Field(ge=0, le=1)
    comparison_semantic_top_k: int = Field(gt=0, le=100)
    celery_comparison_max_retries: int = Field(ge=0)
    celery_comparison_retry_backoff_seconds: int = Field(gt=0)
    ollama_analysis_model: str = Field(min_length=1)
    auto_interpret_comparisons: bool = True
    analysis_connect_timeout_seconds: float = Field(gt=0)
    analysis_read_timeout_seconds: float = Field(gt=0)
    analysis_http_max_retries: int = Field(ge=0)
    analysis_http_retry_backoff_seconds: float = Field(gt=0)
    analysis_temperature: float = Field(ge=0, le=1)
    analysis_think_level: str = Field(min_length=1)
    analysis_context_window: int = Field(gt=0)
    analysis_prompt_version: int = Field(gt=0)
    analysis_schema_version: int = Field(gt=0)
    analysis_packet_format_version: int = Field(gt=0)
    analysis_selection_version: int = Field(gt=0)
    analysis_packet_max_characters: int = Field(gt=0)
    analysis_packet_max_evidence: int = Field(gt=0)
    analysis_packet_max_numeric_changes: int = Field(gt=0)
    analysis_max_packets: int = Field(gt=0)
    analysis_packet_max_output_tokens: int = Field(gt=0)
    analysis_synthesis_max_output_tokens: int = Field(gt=0)
    analysis_synthesis_max_observations: int = Field(default=20, gt=0, le=200)
    analysis_repair_attempts: int = Field(ge=0)
    celery_analysis_queue: str = Field(min_length=1)
    analysis_worker_concurrency: int = Field(gt=0)
    celery_analysis_max_retries: int = Field(ge=0)
    celery_analysis_retry_backoff_seconds: int = Field(gt=0)
    ask_max_semantic_evidence: int = Field(default=8, gt=0, le=25)
    ask_max_table_rows: int = Field(default=12, gt=0, le=50)
    ask_max_comparison_items: int = Field(default=16, gt=0, le=100)
    ask_max_temporal_lineages: int = Field(default=12, gt=0, le=50)
    ask_max_output_tokens: int = Field(default=4096, gt=0)
    ask_max_context_characters: int = Field(default=60_000, gt=0)
    ask_max_analysis_rows: int = Field(default=250, gt=0, le=2000)
    ask_max_analysis_model_rows: int = Field(default=20, gt=0, le=100)
    ask_max_analysis_key_changes_per_metric: int = Field(default=5, gt=0, le=25)

    @model_validator(mode="after")
    def validate_embedding_configuration(self) -> "Settings":
        if self.embedding_dimension != 768:
            raise ValueError("EMBEDDING_DIMENSION must be 768 for the current vector schema")
        self._validate_template(
            self.embedding_document_template,
            required={"title", "text"},
            name="EMBEDDING_DOCUMENT_TEMPLATE",
        )
        self._validate_template(
            self.embedding_query_template,
            required={"query"},
            name="EMBEDDING_QUERY_TEMPLATE",
        )
        if self.analysis_think_level not in {"false", "low", "medium", "high"}:
            raise ValueError("ANALYSIS_THINK_LEVEL must be one of: false, low, medium, high")
        return self

    @staticmethod
    def _validate_template(template: str, *, required: set[str], name: str) -> None:
        import string

        fields = {
            field_name
            for _, field_name, _, _ in string.Formatter().parse(template)
            if field_name is not None
        }
        if fields != required:
            expected = ", ".join(sorted(required))
            raise ValueError(f"{name} must contain exactly these placeholders: {expected}")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
