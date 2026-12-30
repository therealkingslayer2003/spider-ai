from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def default_database_path() -> Path:
    project_root = Path(__file__).resolve().parents[2]
    return project_root / "data" / "spider-ai.db"


def default_cli_log_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "cli.log"


def default_sec_filings_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "sec-filings"


def default_chroma_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "chroma"


def default_tokenizer_cache_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "huggingface"


class Settings(BaseSettings):
    app_name: str = "Spider"
    app_env: str = "local"
    app_debug: bool = True
    app_pretty_logs: bool = True
    app_log_flow_steps: bool = True
    app_log_llm_prompts: bool = False
    app_log_llm_outputs: bool = False
    app_log_preview_chars: int = 3000

    api_v1_prefix: str = "/api/v1"

    spider_ai_db_path: Path = Field(default_factory=default_database_path)
    spider_ai_cli_log_path: Path = Field(default_factory=default_cli_log_path)
    # In the home folder, so the answers outlive a project folder.
    spider_ai_trust_path: Path = Field(
        default_factory=lambda: Path.home() / ".spider-ai" / "trusted_folders.json"
    )
    spider_ai_sec_filings_path: Path = Field(default_factory=default_sec_filings_path)
    spider_ai_chroma_path: Path = Field(default_factory=default_chroma_path)
    thesis_rag_tokenizer_cache_path: Path = Field(
        default_factory=default_tokenizer_cache_path
    )

    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "qwen3:14b"
    thesis_rag_chat_tokenizer_model: str = "qwen3:14b"
    thesis_rag_chat_tokenizer_id: str = "Qwen/Qwen3-14B"
    thesis_rag_chat_tokenizer_revision: str = "40c069824f4251a91eefaf281ebe4c544efd3e18"
    ollama_embedding_model: str = "voyage-4-nano:q8_0"
    ollama_embedding_model_revision: str = "q8_0-c6ed6cc8"
    ollama_embedding_batch_size: int = Field(default=32, gt=0)
    ollama_embedding_expected_dimensions: int = Field(default=1024, gt=0)
    ollama_embedding_max_input_chars: int = Field(default=1600, gt=0)
    ollama_embedding_max_input_tokens: int = Field(default=450, gt=0)
    ollama_embedding_num_ctx: int = Field(default=4096, gt=0)
    thesis_rag_chunk_max_chars: int = Field(default=1600, ge=200)
    thesis_rag_chunk_max_tokens: int = Field(default=450, ge=50)
    thesis_rag_chunk_overlap_tokens: int = Field(default=40, ge=0)
    # Index a short written context with press-release passages, which have no heading.
    thesis_rag_context_enabled: bool = True
    thesis_rag_context_model: str = "qwen3.5:latest"
    thesis_rag_context_num_ctx: int = Field(default=8192, gt=0)
    thesis_rag_context_num_predict: int = Field(default=1200, gt=0)
    thesis_rag_context_group_size: int = Field(default=6, gt=0)
    thesis_rag_context_max_chars: int = Field(default=600, gt=0)
    thesis_rag_retrieval_top_k: int = Field(default=6, gt=0)
    thesis_rag_retrieval_candidate_k: int = Field(default=80, gt=0)
    thesis_rag_retrieval_rerank_enabled: bool = True
    thesis_rag_retrieval_dense_weight: float = Field(default=0.7, ge=0, le=1)
    thesis_rag_retrieval_hybrid_enabled: bool = True
    thesis_rag_retrieval_facet_diversity_enabled: bool = True
    thesis_rag_retrieval_numeric_table_bonus: float = Field(default=0.15, ge=0, le=1)
    thesis_rag_retrieval_lexical_k: int = Field(default=80, gt=0)
    thesis_rag_retrieval_fusion_dense_weight: float = Field(default=0.5, ge=0, le=1)
    # 8-K attachments left out of search: underwriting, charter, notes, opinions,
    # and contracts. The 8-K itself says what was signed.
    thesis_rag_retrieval_skip_exhibits: str = "EX-1,EX-3,EX-4,EX-5,EX-10"
    thesis_rag_retrieval_fusion_rrf_k: int = Field(default=60, gt=0)
    thesis_rag_generation_reserved_output_tokens: int = Field(default=2048, gt=0)
    thesis_rag_generation_safety_margin_tokens: int = Field(default=128, ge=0)
    thesis_rag_generation_fallback_safety_margin_tokens: int = Field(default=512, ge=0)
    ollama_temperature: float = 0.2
    ollama_num_ctx: int = 24576
    # Most tokens one chat call may generate, reasoning included; a thinking
    # model that loops past the context window loses its prompt otherwise.
    ollama_num_predict: int = Field(default=8192, gt=0)
    # True returns a thinking model's reasoning with its answer (needed for
    # traces); None keeps the model default. Non-thinking models need None.
    # gpt-oss takes a level instead: low, medium, or high.
    ollama_chat_reasoning: bool | Literal["low", "medium", "high"] | None = None
    # Sampling each model family's makers recommend, by model-name prefix, as JSON:
    # {"qwen3": {"temperature": 0.6, "top_p": 0.95, "top_k": 20}}. The longest
    # matching prefix wins; a model with none uses ollama_temperature.
    ollama_sampling: dict[str, dict[str, float]] = Field(default_factory=dict)
    # The level a model that thinks in levels uses when reasoning is true, by
    # model-name prefix, as JSON: {"gpt-oss": "medium"}. High reasoning on gpt-oss
    # spent whole answers on re-checking and returned nothing.
    ollama_reasoning_levels: dict[str, Literal["low", "medium", "high"]] = Field(
        default_factory=dict
    )
    # Plain-text LLM traces, one file per Thesis run; None writes none.
    llm_trace_dir: Path | None = None
    fmp_enabled: bool = False
    fmp_api_key: str | None = None
    fmp_base_url: str = "https://financialmodelingprep.com/stable"
    sec_user_agent: str | None = None
    sec_requests_per_second: float = Field(default=5, gt=0, le=10)
    thesis_llm_infra_retries: int = Field(default=2, ge=0)
    thesis_llm_infra_backoff_seconds: float = Field(default=1.0, ge=0)
    thesis_market_quote_max_age_minutes: int = Field(default=15, gt=0)
    thesis_market_history_period: str = "5y"
    thesis_market_benchmark: str = "SPY"
    thesis_freshness_lookback_days: int = Field(default=30, gt=0)
    thesis_freshness_min_reaction: float = Field(default=2.0, gt=0)
    thesis_freshness_caught_up_share: float = Field(default=0.5, gt=0, le=1)
    thesis_freshness_volatility_days: int = Field(default=60, ge=20)
    thesis_stance_min_analysts: int = Field(default=3, ge=1)
    thesis_stance_guidance_tolerance: float = Field(default=0.02, ge=0, lt=0.5)
    thesis_signal_min_revisions: int = Field(default=5, ge=1)
    thesis_signal_revision_balance: float = Field(default=0.4, ge=0, lt=1)
    thesis_signal_max_growth_gap: float = Field(default=0.15, ge=0, lt=1)
    thesis_signal_growth_tolerance: float = Field(default=0.01, ge=0, lt=1)
    thesis_signal_margin_tolerance: float = Field(default=0.005, ge=0, lt=1)
    thesis_expectations_max_age_minutes: int = Field(default=60, gt=0)
    thesis_expectations_target_window_days: int = Field(default=365, gt=0)
    thesis_expectations_split_min_firms: int = Field(default=8, ge=4)
    thesis_expectations_max_option_spread: float = Field(default=0.25, gt=0, le=1)
    thesis_expectations_earnings_moves: int = Field(default=8, gt=0)
    thesis_expectations_revenue_base_tolerance: float = Field(
        default=0.01, ge=0, lt=0.1
    )
    thesis_section_retrieval_top_k: int = Field(default=6, gt=0)
    sec_analyst_phrases: int = Field(default=3, ge=0)
    sec_analyst_reword_model: str = "granite4.2:3b"
    sec_analyst_reword_can_think: bool = True
    sec_analyst_reword_num_ctx: int = Field(default=4096, gt=0)
    sec_analyst_reword_num_predict: int = Field(default=512, gt=0)
    sec_analyst_top_k: int = Field(default=20, gt=0)
    sec_analyst_phrase_top_k: int = Field(default=80, gt=0)
    sec_analyst_question_weight: float = Field(default=2, gt=0)
    sec_analyst_question_slots: int = Field(default=3, ge=0)
    sec_analyst_opinion_question_passages: int = Field(default=4, ge=0)
    sec_analyst_rerank_enabled: bool = True
    sec_analyst_rerank_model: str = "Alibaba-NLP/gte-reranker-modernbert-base"
    sec_analyst_rerank_model_revision: str = "f7481e6055501a30fb19d090657df9ec1f79ab2c"
    sec_analyst_rerank_model_file: str = "onnx/model_int8.onnx"
    sec_analyst_rerank_candidates: int = Field(default=60, gt=0)
    sec_analyst_rerank_weight: float = Field(default=0.3, ge=0, le=1)
    sec_analyst_rerank_max_tokens: int = Field(default=768, gt=0, le=8192)
    sec_analyst_rerank_batch_size: int = Field(default=8, gt=0)
    sec_analyst_rerank_threads: int = Field(default=6, gt=0)
    sec_analyst_table_label_filings: int = Field(default=64, gt=0)
    # Writes the Asset Snapshot; None follows OLLAMA_CHAT_MODEL and its reasoning.
    asset_snapshot_model: str | None = None
    asset_snapshot_reasoning: bool | None = None
    # Writes the cited answer; reasoning None follows OLLAMA_CHAT_REASONING.
    sec_analyst_answer_model: str = "gpt-oss:20b"
    sec_analyst_answer_reasoning: bool | None = None
    # The answer model reads each cited figure's passage again. Levels suit gpt-oss;
    # other thinking models take true or false.
    sec_analyst_check_figures: bool = True
    sec_analyst_check_figures_reasoning: (
        bool | Literal["low", "medium", "high"] | None
    ) = "low"
    sec_analyst_filings_max_age_minutes: int = Field(default=60, gt=0)
    economic_letter_max_chars: int = Field(default=36000, gt=0)
    economic_passages_max_chars: int = Field(default=26000, gt=0)
    economic_new_passages_max_chars: int = Field(default=12000, gt=0)
    economic_letter_excerpt_max_chars: int = Field(default=10000, gt=0)
    economic_fast_growth: float = Field(default=0.2, gt=0)
    economic_cyclical_drop: float = Field(default=0.1, gt=0, lt=1)
    economic_peer_candidates: int = Field(default=8, ge=0)
    economic_peers: int = Field(default=4, ge=0)
    economic_events: int = Field(default=4, ge=0)
    # Chain thesis prototype: one chain call on all material, or one per topic.
    economic_chain_mode: Literal["single", "split"] = "split"
    economic_chain_topic_max_chars: int = Field(default=12000, gt=0)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def snapshot_model(self) -> str:
        return self.asset_snapshot_model or self.ollama_chat_model

    @field_validator(
        "ollama_chat_reasoning",
        "asset_snapshot_model",
        "asset_snapshot_reasoning",
        "sec_analyst_answer_reasoning",
        "sec_analyst_check_figures_reasoning",
        "llm_trace_dir",
        mode="before",
    )
    @classmethod
    def empty_as_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def validate_thesis_rag_limits(self) -> "Settings":
        if self.thesis_rag_chunk_max_chars > self.ollama_embedding_max_input_chars:
            raise ValueError("Thesis RAG chunks exceed the embedding character limit")
        if self.thesis_rag_chunk_max_tokens > self.ollama_embedding_max_input_tokens:
            raise ValueError("Thesis RAG chunks exceed the embedding token limit")
        if self.thesis_rag_retrieval_candidate_k < self.thesis_rag_retrieval_top_k:
            raise ValueError("Thesis RAG candidate limit must cover the final limit")
        if (
            self.thesis_rag_generation_reserved_output_tokens
            + max(
                self.thesis_rag_generation_safety_margin_tokens,
                self.thesis_rag_generation_fallback_safety_margin_tokens,
            )
            >= self.ollama_num_ctx
        ):
            raise ValueError("Thesis RAG output reserve exceeds chat context window")
        if (
            self.thesis_rag_chunk_overlap_tokens
            >= self.thesis_rag_chunk_max_tokens // 2
        ):
            raise ValueError(
                "Thesis RAG overlap must be less than half the chunk limit"
            )
        if self.ollama_num_predict >= self.ollama_num_ctx:
            raise ValueError("Chat output limit must be below the context window")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
