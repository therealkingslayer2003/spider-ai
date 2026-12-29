"""Prompt that situates filing passages so each can be found on its own."""

from collections.abc import Sequence

from app.domain.schemas.thesis_rag import FilingChunk

CONTEXT_PROMPT_VERSION = "sec-context-v1"

_CONTEXT = """\
Passages from one SEC filing will be searched one at a time, without the rest of the
filing. For each numbered passage write one sentence, at most 30 words, that says what
someone needs to know to find and understand it alone.

Rules:
- Say what the passage is about and the period it covers. For a table, say what it
  measures. Say what "it", "these" or "the program" refers to.
- When the filing uses a formal term, add the everyday words an investor would use.
- Use only what the filing text below says. Leave out a period or subject that is not
  clear.
- Do not copy figures, and do not judge whether something is good or bad.
- Do not repeat the company, form, filing date or section: they are added separately.
- Do not start with "This passage". Write one entry per passage, with its number.

Filing: {filing}

How the filing begins:
{opening}

Text just before the passages:
{before}

{passages}"""


def build_context_prompt(
    *, filing: str, opening: str, before: str, passages: Sequence[FilingChunk]
) -> str:
    return _CONTEXT.format(
        filing=filing,
        opening=opening,
        before=before or "(nothing)",
        passages="\n\n".join(
            f'<passage number="{number}" section="{" > ".join(chunk.section_path)}">\n'
            f"{chunk.text}\n</passage>"
            for number, chunk in enumerate(passages, 1)
        ),
    )
