"""The chain thesis as a readable page: six sections, then the references."""

import re

from app.domain.schemas.economic_chains import Chain, ChainThesis, Claim

_WHERE = {
    "results_letter": "Results letter (8-K, item 2.02)",
    "quarterly_report": "10-Q",
    "annual_report": "10-K",
    "current_report": "8-K announcement",
    "proxy_statement": "Proxy statement",
    "outside_source": "Outside the company's filings",
}


# An empty section must not look like a mistake.
_NONE = {
    "change": "No change with an effect already in the figures was found",
    "catalyst": "Nothing announced or scheduled with its effect still ahead was found",
    "risk": "No evidence working against a bet was found",
}


def render_chains(thesis: ChainThesis) -> str:
    b = thesis.business
    out = [
        f"# {thesis.company_name} ({thesis.asset})",
        f"Researched {thesis.researched_at.date()}; figures to "
        f"{thesis.latest_period_end}.",
        "",
        *(f"- {line}" for line in thesis.in_short),
        "",
        "## 1. The business",
        f"**Type: {thesis.label.type.replace('_', ' ')}.** {thesis.label.reason}",
    ]
    if thesis.label.distortion:
        out += ["", f"Careful: {thesis.label.distortion}"]
    out += ["", _claim(b.business_model), "", "How it makes money now:"]
    out += [f"- {_claim(c)}" for c in b.earns_now]
    out += ["", f"Strength: **{b.strength}**"]
    out += [f"- {_claim(c)}" for c in b.strength_reasons]
    out += ["", "## 2. What is changing"]
    out += _chains(thesis.chains, "change")
    out += ["", "## 3. Catalysts"]
    out += _chains(thesis.chains, "catalyst")
    out += ["", "## 4. Management's bets and the risks to them"]
    for bet in b.bets:
        lines = f" [{', '.join(bet.line_refs)}]" if bet.line_refs else ""
        out += [
            "",
            f"**Bet: {bet.name}** (today: {bet.today}{lines})",
            f"- What: {_claim(bet.what)}",
            f"- Stake: {_claim(bet.stake)}",
            *([f"- Management expects: {_claim(bet.expects)}"] if bet.expects else []),
            f"- How it is meant to pay (our reading): {bet.payoff}",
        ]
    out += _chains(thesis.chains, "risk")
    out += ["", "## 5. What is uncertain"]
    titles = {c.id: c for c in thesis.chains}
    for q in thesis.questions:
        chain = titles.get(q.chain)
        link = chain.steps[q.step - 1].text if chain else ""
        out += [
            "",
            f"**{q.question}**",
            f"- Tests: {q.chain} step {q.step}: {link}",
            f"- Why open: {_claim(q.why_open)}",
        ]
    out += ["", "## 6. What to watch"]
    for w in thesis.watch:
        out += [
            "",
            f"**{w.signal}** (for {w.chain})",
            f"- Where: {_WHERE[w.where]}: {w.where_detail}",
            f"- When: {w.when}",
            f"- If it confirms: {w.if_confirms}",
            f"- If it breaks: {w.if_breaks}",
            f"- Reaches: {w.reaches}; potential size: {w.size}{_refs(w.size_against)}",
        ]
    if thesis.data_gaps:
        out += ["", "## Not available", *(f"- {g}" for g in thesis.data_gaps)]
    out += ["", "## References"]
    for r in thesis.references:
        where = f" ({r.where})" if r.where else ""
        text = " ".join(r.text.split())
        out.append(f"- {r.id}{where}: {text[:600]}")
    return "\n".join(out) + "\n"


def _chains(chains: list[Chain], kind: str) -> list[str]:
    out: list[str] = []
    for c in chains:
        if c.kind != kind:
            continue
        out += [
            "",
            f"**{c.id}. {c.title}** ({c.direction.replace('_', ' ')}; reaches "
            f"{c.reaches}; potential size: {c.size}; timing: {c.timing})",
            f"- Known today: {_claim(c.start)}",
        ]
        for i, step in enumerate(c.steps, 1):
            if step.basis == "shown":
                out.append(f"- {i}. {step.text}{_refs(step.refs)}")
            else:
                why = f" (open: {step.check})" if step.check else ""
                out.append(f"- {i}. Our inference: {step.text}{_refs(step.refs)}{why}")
        out.append(f"- Size: {c.size_reason}{_refs(c.size_against)}")
    return out or ["", f"{_NONE[kind]} in the filings read."]


# References are listed once, after the sentence, however the model wrote them.
_INLINE = re.compile(r"\s*\(\s*[FE]\d+(?:\s*[,;]\s*[FE]\d+)*\s*\)")


def _claim(claim: Claim) -> str:
    return f"{_INLINE.sub('', claim.text)}{_refs(claim.refs)}"


def _refs(refs: list[str]) -> str:
    return f" [{', '.join(refs)}]" if refs else ""
