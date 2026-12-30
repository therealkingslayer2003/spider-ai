"""Indexing and search of SEC filings."""

import logging
from functools import cache

from app.composition.shared import get_database
from app.core.config import Settings, get_settings
from app.filings.chroma_index import ChromaFilingVectorIndex
from app.filings.context_builder import SecFilingContextBuilder
from app.filings.contextualizer import FilingChunkContextualizer
from app.filings.embeddings import (
    OllamaFilingEmbeddingGenerator,
    build_filing_embeddings,
)
from app.filings.html_parser import SecHtmlFilingParser
from app.filings.raw_store import FileRawFilingStore
from app.filings.reranking import HybridFilingCandidateRanker, LexicalFilingReranker
from app.filings.services import SecFilingIngestionService, SecFilingRetrievalService
from app.filings.splitter import SecFilingChunkSplitter, SplitterSettings
from app.filings.storage import FilingCorpusStorageService
from app.filings.table_labels import FilingTableLabeller
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from app.llm.ollama_client import OllamaChatClient
from app.llm.tokenization import (
    ChatTokenCounter,
    ChatTokenizerUnavailableError,
    EstimatedChatTokenCounter,
    LocalChatTokenCounter,
    NomicTokenCounter,
)

logger = logging.getLogger(__name__)


@cache
def get_nomic_token_counter() -> NomicTokenCounter:
    return NomicTokenCounter(get_settings().thesis_rag_tokenizer_cache_path)


@cache
def get_filing_embeddings() -> OllamaFilingEmbeddingGenerator:
    return build_filing_embeddings(get_settings(), get_nomic_token_counter())


@cache
def get_filing_contextualizer() -> FilingChunkContextualizer | None:
    settings = get_settings()
    if not settings.thesis_rag_context_enabled:
        return None
    return FilingChunkContextualizer(
        SqlFilingMetadataRepository(get_database()),
        OllamaChatClient(
            reasoning=False,
            model=settings.thesis_rag_context_model,
            num_ctx=settings.thesis_rag_context_num_ctx,
            num_predict=settings.thesis_rag_context_num_predict,
        ),
        model=settings.thesis_rag_context_model,
        group_size=settings.thesis_rag_context_group_size,
        max_chars=settings.thesis_rag_context_max_chars,
        skip_exhibits=_skipped_exhibits(settings),
    )


def _skipped_exhibits(settings: Settings) -> list[str]:
    return [
        item.strip()
        for item in settings.thesis_rag_retrieval_skip_exhibits.split(",")
        if item.strip()
    ]


@cache
def get_filing_vector_index() -> ChromaFilingVectorIndex:
    return ChromaFilingVectorIndex(get_settings().spider_ai_chroma_path)


@cache
def get_filing_retrieval_service() -> SecFilingRetrievalService:
    """Independent RAG entry point; graph wiring follows in a later stage."""
    settings = get_settings()
    metadata = SqlFilingMetadataRepository(get_database())
    contextualizer = get_filing_contextualizer()
    return SecFilingRetrievalService(
        metadata,
        get_filing_embeddings(),
        get_filing_vector_index(),
        reranker=(
            LexicalFilingReranker(
                dense_weight=settings.thesis_rag_retrieval_dense_weight,
                numeric_table_bonus=(
                    settings.thesis_rag_retrieval_numeric_table_bonus
                    if settings.thesis_rag_retrieval_hybrid_enabled
                    else 0.0
                ),
            )
            if settings.thesis_rag_retrieval_rerank_enabled
            else None
        ),
        candidate_k=settings.thesis_rag_retrieval_candidate_k,
        hybrid_ranker=(
            HybridFilingCandidateRanker(
                lexical_k=settings.thesis_rag_retrieval_lexical_k,
                dense_weight=settings.thesis_rag_retrieval_fusion_dense_weight,
                rrf_k=settings.thesis_rag_retrieval_fusion_rrf_k,
                facet_diversity=settings.thesis_rag_retrieval_facet_diversity_enabled,
            )
            if settings.thesis_rag_retrieval_hybrid_enabled
            else None
        ),
        skip_exhibits=_skipped_exhibits(settings),
        contexts=metadata if contextualizer else None,
        context_version=contextualizer.version if contextualizer else None,
    )


@cache
def get_filing_chat_token_counter() -> ChatTokenCounter:
    settings = get_settings()
    if settings.ollama_chat_model != settings.thesis_rag_chat_tokenizer_model:
        logger.warning(
            "thesis_rag.chat_tokenizer.fallback model=%s reason=model_mismatch",
            settings.ollama_chat_model,
        )
        return EstimatedChatTokenCounter(settings.ollama_chat_model)
    counter = LocalChatTokenCounter(
        model=settings.ollama_chat_model,
        tokenizer_model=settings.thesis_rag_chat_tokenizer_model,
        tokenizer_id=settings.thesis_rag_chat_tokenizer_id,
        tokenizer_revision=settings.thesis_rag_chat_tokenizer_revision,
        cache_dir=settings.thesis_rag_tokenizer_cache_path,
    )
    try:
        counter.ensure_available()
    except ChatTokenizerUnavailableError as exc:
        logger.warning(
            "thesis_rag.chat_tokenizer.fallback model=%s reason=%s",
            settings.ollama_chat_model,
            exc,
        )
        return EstimatedChatTokenCounter(settings.ollama_chat_model)
    return counter


def build_filing_context_builder(counter: ChatTokenCounter) -> SecFilingContextBuilder:
    return SecFilingContextBuilder(counter, **context_limits(counter))


def context_limits(counter: ChatTokenCounter) -> dict[str, int]:
    """The window and what of it a packed context must leave free."""
    settings = get_settings()
    margin = settings.thesis_rag_generation_safety_margin_tokens
    if counter.count_kind == "estimated":
        margin = max(
            margin, settings.thesis_rag_generation_fallback_safety_margin_tokens
        )
    return {
        "context_window_tokens": settings.ollama_num_ctx,
        # The prompt and the longest allowed answer must fit the window together;
        # Ollama silently drops the start of the prompt otherwise.
        "reserved_output_tokens": max(
            settings.thesis_rag_generation_reserved_output_tokens,
            settings.ollama_num_predict,
        ),
        "safety_margin_tokens": margin,
    }


@cache
def get_filing_ingestion_service() -> SecFilingIngestionService:
    settings = get_settings()
    return SecFilingIngestionService(
        FilingCorpusStorageService(
            FileRawFilingStore(settings.spider_ai_sec_filings_path),
            SqlFilingMetadataRepository(get_database()),
            get_filing_vector_index(),
        ),
        SecHtmlFilingParser(),
        get_filing_chunk_splitter(),
        get_filing_embeddings(),
        get_filing_contextualizer(),
    )


@cache
def get_filing_chunk_splitter() -> SecFilingChunkSplitter:
    settings = get_settings()
    return SecFilingChunkSplitter(
        SplitterSettings(
            max_tokens=settings.thesis_rag_chunk_max_tokens,
            max_chars=settings.thesis_rag_chunk_max_chars,
            overlap_tokens=settings.thesis_rag_chunk_overlap_tokens,
            embedding_max_tokens=settings.ollama_embedding_max_input_tokens,
            embedding_max_chars=settings.ollama_embedding_max_input_chars,
        ),
        get_nomic_token_counter(),
    )


@cache
def get_filing_table_labeller() -> FilingTableLabeller:
    settings = get_settings()
    return FilingTableLabeller(
        FileRawFilingStore(settings.spider_ai_sec_filings_path),
        SqlFilingMetadataRepository(get_database()),
        SecHtmlFilingParser(),
        max_documents=settings.sec_analyst_table_label_filings,
    )
