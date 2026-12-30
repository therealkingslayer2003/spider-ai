"""The SEC analyst: search, answer writer and links."""

from datetime import timedelta
from functools import cache

from app.composition.filings import (
    build_filing_context_builder,
    get_filing_chat_token_counter,
    get_filing_ingestion_service,
    get_filing_retrieval_service,
    get_filing_table_labeller,
)
from app.composition.shared import get_database, get_generation_policy, get_sec_client
from app.core.config import get_settings
from app.filings.corpus_selector import SecFilingCorpusSelector
from app.filings.html_parser import SecHtmlFilingParser
from app.filings.raw_store import FileRawFilingStore
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from app.llm.base import BaseChatModelClient
from app.llm.ollama_client import OllamaChatClient
from app.llm.onnx_reranker import OnnxPassageReranker
from app.llm.tokenization import EstimatedChatTokenCounter
from app.workflows.sec_analyst.analyst import CompanyFilingsReader, SecAnalyst
from app.workflows.sec_analyst.answer import SecAnswerWriter
from app.workflows.sec_analyst.figure_reader import FigureReader
from app.workflows.sec_analyst.links import PassageLinker
from app.workflows.sec_analyst.search import PassageReranker, SecAnalystSearch


@cache
def get_sec_passage_reranker() -> OnnxPassageReranker | None:
    settings = get_settings()
    if not settings.sec_analyst_rerank_enabled:
        return None
    return OnnxPassageReranker(
        model=settings.sec_analyst_rerank_model,
        revision=settings.sec_analyst_rerank_model_revision,
        file=settings.sec_analyst_rerank_model_file,
        cache_dir=settings.thesis_rag_tokenizer_cache_path,
        max_tokens=settings.sec_analyst_rerank_max_tokens,
        batch_size=settings.sec_analyst_rerank_batch_size,
        threads=settings.sec_analyst_rerank_threads,
    )


def build_sec_reword_client(model: str, *, can_think: bool) -> OllamaChatClient:
    """A small model with a small window: the prompt is short, the reply shorter."""
    settings = get_settings()
    return OllamaChatClient(
        # Rewording is a copying-style task: thinking only adds time.
        reasoning=False,
        can_think=can_think,
        model=model,
        num_ctx=settings.sec_analyst_reword_num_ctx,
        num_predict=settings.sec_analyst_reword_num_predict,
    )


def build_sec_analyst_search(
    llm: BaseChatModelClient, reranker: PassageReranker | None
) -> SecAnalystSearch:
    settings = get_settings()
    return SecAnalystSearch(
        get_filing_retrieval_service(),
        SqlFilingMetadataRepository(get_database()),
        llm,
        phrases=settings.sec_analyst_phrases,
        phrase_top_k=settings.sec_analyst_phrase_top_k,
        question_weight=settings.sec_analyst_question_weight,
        question_slots=settings.sec_analyst_question_slots,
        opinion_question_passages=settings.sec_analyst_opinion_question_passages,
        reranker=reranker,
        rerank_candidates=settings.sec_analyst_rerank_candidates,
        rerank_weight=settings.sec_analyst_rerank_weight,
        table_labeller=get_filing_table_labeller(),
    )


@cache
def get_sec_analyst_search() -> SecAnalystSearch:
    settings = get_settings()
    return build_sec_analyst_search(
        build_sec_reword_client(
            settings.sec_analyst_reword_model,
            can_think=settings.sec_analyst_reword_can_think,
        ),
        get_sec_passage_reranker(),
    )


@cache
def get_sec_answer_writer() -> SecAnswerWriter:
    settings = get_settings()
    model = settings.sec_analyst_answer_model
    counter = (
        get_filing_chat_token_counter()
        if model == settings.ollama_chat_model
        else EstimatedChatTokenCounter(model)
    )
    return SecAnswerWriter(
        OllamaChatClient(model=model, reasoning=settings.sec_analyst_answer_reasoning),
        build_filing_context_builder(counter),
        policy=get_generation_policy(),
        figures=(
            FigureReader(
                OllamaChatClient(
                    model=model, reasoning=settings.sec_analyst_check_figures_reasoning
                )
            )
            if settings.sec_analyst_check_figures
            else None
        ),
    )


@cache
def get_sec_analyst() -> SecAnalyst:
    settings = get_settings()
    sec = get_sec_client()
    return SecAnalyst(
        CompanyFilingsReader(
            sec,
            SecFilingCorpusSelector(sec, get_filing_ingestion_service()),
            max_age=timedelta(minutes=settings.sec_analyst_filings_max_age_minutes),
        ),
        get_sec_analyst_search(),
        get_sec_answer_writer(),
        top_k=settings.sec_analyst_top_k,
        links=PassageLinker(
            FileRawFilingStore(settings.spider_ai_sec_filings_path),
            SqlFilingMetadataRepository(get_database()),
            SecHtmlFilingParser(),
        ),
    )
