from app.agents.sec_analyst.analyst import CompanyAnswer, SecAnalyst
from app.core.config import get_settings
from app.domain.schemas.sec_analyst import SecAnswer
from app.llm.ollama_client import OllamaChatClient
from app.llm.prompts.system_prompts import BASE_SYSTEM_PROMPT


class ChatService:
    """Company questions are answered from SEC filings, everything else directly."""

    def __init__(
        self,
        llm_client: OllamaChatClient,
        analyst: SecAnalyst | None = None,
        *,
        analyst_model: str | None = None,
    ) -> None:
        self._llm_client = llm_client
        self._analyst = analyst
        self._analyst_model = analyst_model

    async def chat(self, message: str, asset: str | None = None) -> dict:
        if asset and self._analyst is not None:
            result = await self._analyst.answer(message, asset)
            if result is not None:
                return self._filing_answer(result)

        user_context = f"Asset: {asset}\n" if asset else ""

        prompt = f"""
                    {BASE_SYSTEM_PROMPT}

                    {user_context}
                    User question:
                    {message}
                """

        answer = await self._llm_client.generate(prompt)

        return {
            "answer": answer,
            "model": get_settings().ollama_chat_model,
        }

    def _filing_answer(self, result: CompanyAnswer) -> dict:
        answer = result.answer
        return {
            "answer": answer_text(answer),
            "model": self._analyst_model or get_settings().ollama_chat_model,
            "company": result.company,
            "status": answer.status,
            "judgement": answer.judgement,
            "facts": answer.facts,
            "reading": answer.reading,
            "missing": answer.missing,
            "sources": answer.sources,
        }


def answer_text(answer: SecAnswer) -> str:
    """The whole answer as text, with source numbers after each fact."""
    facts = [
        (f"{fact.candidate}: " if fact.candidate else "")
        + f"{fact.text} {''.join(f'[{number}]' for number in fact.sources)}"
        for fact in answer.facts
    ]
    missing = answer.missing
    if missing and not missing.startswith("The filings"):
        missing = f"Not in the filings: {missing}"
    parts = [answer.judgement] if answer.judgement else []
    parts.append("\n".join(facts))
    if answer.reading:
        parts.append(f"Our reading: {answer.reading}")
    if answer.status == "insufficient_evidence":
        parts.insert(0, missing or "")
    else:
        parts.append(missing or "")
    if answer.sources:
        parts.append(
            "Sources:\n"
            + "\n".join(
                f"[{s.number}] {s.form}{f' {s.exhibit}' if s.exhibit else ''}, "
                f"filed {s.filed}: {s.url}"
                for s in answer.sources
            )
        )
    return "\n\n".join(part for part in parts if part)
