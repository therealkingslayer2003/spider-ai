"""The economic thesis as a readable page: six sections, then the references."""

from app.domain.schemas.economic_thesis import EconomicThesis, Fact
from app.workflows.asset_thesis.economic.letter import amount_range


def render(thesis: EconomicThesis) -> str:
    o = thesis.overview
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
    out += ["", _fact(o.business_model), "", "How it made money:"]
    out += [f"- {_fact(f)}" for f in o.how_it_makes_money]
    out += ["", f"Strength: **{o.strength}**"]
    out += [f"- {_fact(f)}" for f in o.strength_reasons]
    out += ["", "## 2. What is changing"]
    for c in thesis.changes:
        out += [
            "",
            f"**{c.title}** ({c.lasting})",
            f"- Fact: {_fact(c.fact)}",
            f"- Our reading: {c.meaning}",
            f"- Why {c.lasting}: {c.lasting_reason}",
        ]
    out += ["", "## 3. Catalysts"]
    for c in thesis.catalysts:
        out += [
            "",
            f"**{c.title}** ({c.direction.replace('_', ' ')}; first affects "
            f"{c.affects.replace('_', ' ')}; {c.timing})",
            f"- Fact: {_fact(c.fact)}",
            f"- Our reading: {c.effect}",
        ]
    out += ["", "## 4. Management's plans and the risks to them"]
    if thesis.outlook or thesis.outlook_record:
        out += ["", "Management's own numbers:"]
    for item in thesis.outlook:
        out.append(
            f"- {item.measure}, {item.period}: {amount_range(item)}{_refs(item.refs)}"
        )
    for check in thesis.outlook_record:
        out.append(f"- Last time: {check.text} ({check.result}){_refs(check.refs)}")
    for p in thesis.plans:
        out += ["", f"**{p.id}.** {_fact(p.plan)}"]
        if p.target:
            out.append(f"- Target: {p.target}")
        if p.progress:
            out.append(f"- So far: {_fact(p.progress)}")
    for r in thesis.risks:
        plan = f", threatens {r.threatens_plan}" if r.threatens_plan else ""
        source = "named by management" if r.source == "management" else "our analysis"
        out += [
            "",
            f"**Risk: {r.title}** ({source}{plan})",
            f"- Fact: {_fact(r.fact)}",
            f"- Our reading: {r.effect}",
        ]
    out += ["", "## 5. What is uncertain"]
    for u in thesis.uncertainties:
        out += [
            "",
            f"**{u.question}**",
            f"- Why open: {_fact(u.why_open)}",
            f"- Our reading: {u.reading}",
            f"- It holds if: {u.holds_if}",
            f"- It breaks if: {u.breaks_if}",
        ]
    out += ["", "## 6. What to watch"]
    for w in thesis.watch:
        out += [
            "",
            f"**{w.measure}**",
            *([f"- Answers: {w.question}"] if w.question else []),
            f"- Level: {w.level}{_refs(w.refs)}",
            f"- Test: {w.threshold}",
            f"- If it holds: {w.if_holds}",
            f"- If it breaks: {w.if_breaks}",
            f"- When: {w.when}",
            f"- Where: {w.where}",
        ]
    if thesis.data_gaps:
        out += ["", "## Not available", *(f"- {g}" for g in thesis.data_gaps)]
    out += ["", "## References"]
    for r in thesis.references:
        where = f" ({r.where})" if r.where else ""
        text = " ".join(r.text.split())
        out.append(f"- {r.id}{where}: {text[:600]}")
    return "\n".join(out) + "\n"


def _fact(fact: Fact) -> str:
    return f"{fact.text}{_refs(fact.refs)}"


def _refs(refs: list[str]) -> str:
    return f" [{', '.join(refs)}]" if refs else ""
