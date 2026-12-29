from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class EvalSettings(BaseSettings):
    eval_judge_model: str | None = None
    eval_judge_base_url: str | None = None
    eval_thesis_rag_model: str | None = None
    eval_thesis_rag_base_url: str | None = None
    eval_thesis_rag_num_ctx: int = Field(default=16384, gt=0)
    eval_thesis_rag_num_predict: int = Field(default=2048, gt=0)
    eval_thesis_rag_reasoning: bool = False
    eval_thesis_judge_model: str | None = None
    eval_thesis_judge_base_url: str | None = None
    eval_thesis_judge_num_ctx: int = Field(default=16384, gt=0)
    eval_thesis_judge_timeout_seconds: float = Field(default=180, gt=0)
    eval_thesis_judge_reasoning: Literal["low", "medium", "high"] | None = None
    eval_sec_judge_model: str | None = None
    eval_sec_judge_base_url: str | None = None
    eval_sec_judge_num_ctx: int = Field(default=16384, gt=0)
    eval_sec_judge_timeout_seconds: float = Field(default=180, gt=0)
    eval_sec_judge_reasoning: Literal["low", "medium", "high"] | None = None
    eval_sec_judge_concurrency: int = Field(default=3, ge=1, le=8)
    eval_rag_timeout_seconds: float = Field(default=90, gt=0)
    eval_rag_context_precision_per_chunk_timeout_seconds: float = Field(
        default=30, gt=0
    )
    eval_rag_factual_timeout_seconds: float = Field(default=180, gt=0)
    eval_rag_retries: int = Field(default=1, ge=0, le=3)
    eval_rag_concurrency: int = Field(default=2, ge=1, le=8)
    eval_rag_corpora_root: Path = Path("evals/reports/thesis_rag_corpora")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator(
        "eval_judge_model",
        "eval_judge_base_url",
        "eval_thesis_rag_model",
        "eval_thesis_rag_base_url",
        "eval_thesis_judge_model",
        "eval_thesis_judge_base_url",
        "eval_thesis_judge_reasoning",
        "eval_sec_judge_model",
        "eval_sec_judge_base_url",
        "eval_sec_judge_reasoning",
        mode="before",
    )
    @classmethod
    def empty_string_as_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value


@lru_cache
def get_eval_settings() -> EvalSettings:
    return EvalSettings()
