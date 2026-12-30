"""The model steps of the chain thesis, and the few checks code makes on them.

The model picks facts and explains how one leads to the next; code prints each
picked fact word for word, so a figure's direction, period, or owner cannot be
retold wrongly. Code checks only what it can check without understanding the
business: a picked sentence is in its passage, every number in the model's own
words is printed in something it was shown, and the IDs it names exist. Whether a
link follows from its references is judged by a separate checking call that sees
only those references. An item that still fails after one retry is dropped alone.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date

from pydantic import BaseModel

from app.domain.schemas.economic_chains import (
    Bet,
    BusinessView,
    Chain,
    Claim,
    OpenQuestion,
    Step,
    WatchSignal,
    Where,
)
from app.grounding.generation import GenerationPolicy, generate_checked
from app.llm.base import BaseChatModelClient
from app.workflows.asset_thesis.economic.chain_drafts import (
    BetDraft,
    BusinessDraft,
    ChainDraft,
    ChainsDraft,
    ChecksDraft,
    ClaimChecksDraft,
    ConclusionsDraft,
    FactPick,
    RepeatsDraft,
    SignalDraft,
)
from app.workflows.asset_thesis.economic.references import ReferenceBook
from app.workflows.asset_thesis.economic.watch import NextReport
from app.workflows.asset_thesis.prompts.economic import CompanyFrame
from app.workflows.asset_thesis.prompts.economic_chains import (
    SYSTEM,
    business_check_prompt,
    business_prompt,
    chains_prompt,
    check_prompt,
    conclusions_prompt,
    repeats_prompt,
    retry_prompt,
)

_MONTH_NAME = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*"
_MONTH = rf"{_MONTH_NAME}\.?\s+\d{{1,2}}(?!\d)"
# Years, quarter and fiscal-year names, IDs, and the day in a date are not the
# numbers the rule is about.
_ALLOWED = re.compile(
    rf"\b(?:19|20)\d\d-\d\d-\d\d\b|{_MONTH}|\b\d{{1,2}}\s+{_MONTH_NAME}\b"
    r"|\b(?:(?:19|20)\d\d|Q[1-4]|FY ?\d{2,4}|[FEC]\d+|H[12])\b"
    # Legal ages name a group of people: "under 18", "under-13s".
    r"|\b(?:under|over)[- ](?:13|16|18|21)s?\b(?!\s?(?:%|percent|[.,]\d))"
    # Names of filings and of their parts: "10-Q", "Item 2.02", "Note 8".
    r"|\b(?:10-K|10-Q|8-K|20-F|S-[14]|DEF ?14A)\b"
    r"|\b(?:Note|Item|Part|Rule|Section)\s+[\dIVX]+(?:\.\d+)?[A-Za-z]?\b"
)
# An amount, a percentage, a decimal, or any number of two or more digits; a
# lone digit stays allowed, because product names carry them ("Llama 4").
_NUMBER = re.compile(
    r"(?<![A-Za-z\d.])\d[\d,]*(?:\.\d+)?\s?(?:%|percent\b)"
    r"|(?<![A-Za-z\d.])(?:[$€£]\s?\d[\d,.]*\d|[$€£]\s?\d|\d[\d,]*\.\d+"
    r"|\d{1,3}(?:,\d{3})+|\d{2,})(?![A-Za-z\d])"
)
_PLAIN = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ROUNDING = 0.01
# A line break before a small letter only wraps the line.
_SENTENCES = re.compile(r"(?<=[.;!?])\s+(?=[A-Z•])|\n+(?![a-z])")
# How much of a copied sentence must be in the passage for code to print it.
_COPIED = 0.7
_SENTENCE_MAX_CHARS = 420
_STEPS = range(1, 5)


def numbers_in(text: str) -> list[str]:
    """The numbers a sentence states, leaving out dates, names, and IDs."""
    return _NUMBER.findall(_ALLOWED.sub(" ", text))


def unprinted_numbers(text: str, source: str) -> list[str]:
    """Numbers ``source`` does not print, allowing for rounding.

    "$34.9 billion" stands for a printed $34.91 billion, and "$18.5 billion" for
    18,476 in a table in millions.
    """
    printed = [float(n.replace(",", "")) for n in _PLAIN.findall(source)]
    printed += [n / 1000 for n in printed if n >= 1000]
    return [
        n
        for n in numbers_in(text)
        if not any(abs(p - _value(n)) <= _ROUNDING * _value(n) for p in printed)
    ]


def _value(number: str) -> float:
    return float(_PLAIN.findall(number)[0].replace(",", ""))


@dataclass
class ChainWriter:
    llm: BaseChatModelClient
    book: ReferenceBook
    policy: GenerationPolicy
    notes: list[str] = field(default_factory=list)
    _count: int = 0

    # -- the business and its bets ----------------------------------------------

    async def business(
        self, frame: CompanyFrame, figures: str, passages: list[str]
    ) -> BusinessView:
        shown = _ids(figures) | set(passages)
        prompt = business_prompt(frame, figures, self.passages(passages))

        def problems(draft: BusinessDraft) -> list[str]:
            return [p for _, p in self._business_problems(draft, shown)]

        def usable(draft: BusinessDraft) -> int:
            bad = {where for where, _ in self._business_problems(draft, shown)}
            facts = [*draft.earns_now, *draft.strength_for, *draft.strength_against]
            return len(facts) + len(draft.bets) - len(bad)

        draft = await self._write(prompt, BusinessDraft, problems, "business", usable)
        bad = {where for where, _ in self._business_problems(draft, shown)}
        for where in sorted(bad):
            self.notes.append(f"business: dropped {where}")

        def printed(refs: list[str], side: str = "") -> list[Claim]:
            return [
                Claim(text=f"{side}{self.book.text([r])}", refs=[r])
                for r in refs
                if r not in bad
            ]

        return BusinessView(
            business_model=draft.business_model,
            earns_now=printed(draft.earns_now),
            strength=draft.strength,
            strength_reasons=[
                *printed(draft.strength_for, "For: "),
                *printed(draft.strength_against, "Against: "),
            ],
            bets=[
                Bet(
                    stake=self.facts(b.stake),
                    expects=self.facts(b.expects) if b.expects else None,
                    **b.model_dump(exclude={"stake", "expects"}),
                )
                for i, b in enumerate(draft.bets)
                if f"bet{i}" not in bad
            ],
        )

    def _business_problems(
        self, draft: BusinessDraft, shown: set[str]
    ) -> list[tuple[str, str]]:
        source = self.book.text(shown)
        found = [
            ("model", p)
            for p in claim_problems(
                "business_model", draft.business_model, shown, source
            )
        ]
        for name in ("earns_now", "strength_for", "strength_against"):
            for ref in getattr(draft, name):
                if ref not in shown or not ref.startswith("F"):
                    found.append((ref, f"{name}: {ref} is not a figure shown here"))
        for i, bet in enumerate(draft.bets):
            found += [(f"bet{i}", p) for p in self.bet_problems(bet, shown, source)]
        return found

    # -- facts the model picks and code prints ---------------------------------

    def facts(self, picks: list[FactPick]) -> Claim:
        """The picked facts word for word: figures whole, one sentence a passage."""
        texts = []
        for pick in picks:
            text = self.book.text([pick.ref])
            if pick.ref.startswith("E"):
                text = f"“{sentence_like(pick.words, text)}”"
            texts.append(text)
        return Claim(
            text=" ".join(dict.fromkeys(texts)),
            refs=list(dict.fromkeys(p.ref for p in picks)),
        )

    def pick_problems(
        self, name: str, picks: list[FactPick], shown: set[str]
    ) -> list[str]:
        found = ref_problems(name, (p.ref for p in picks), shown)
        found += [
            f"{name}: the words given for {p.ref} are not in it; copy one sentence"
            for p in picks
            if p.ref in shown
            and p.ref.startswith("E")
            and not sentence_like(p.words, self.book.text([p.ref]))
        ]
        return found

    def bet_problems(self, bet: BetDraft, shown: set[str], source: str) -> list[str]:
        name = f"bet '{bet.name}'"
        found = claim_problems(f"{name} what", bet.what, shown, source)
        found += self.pick_problems(f"{name} stake", bet.stake, shown)
        if not any(p.ref.startswith("E") for p in bet.stake):
            found.append(
                f"{name} stake: pick the passage (E) that shows the commitment"
            )
        found += self.pick_problems(f"{name} expects", bet.expects, shown)
        found += ref_problems(f"{name} line_refs", bet.line_refs, shown)
        if bet.today != "new" and not bet.line_refs:
            found.append(f"{name}: give the business-line figure that shows its size")
        found += text_problems(f"{name} payoff", bet.payoff, source)
        return found

    def chain_problems(
        self, chain: ChainDraft, shown: set[str], source: str
    ) -> list[str]:
        name = f"'{chain.title}'"
        found = self.pick_problems(f"{name} start", chain.start, shown)
        if not chain.start:
            found.append(f"{name} start: pick the facts it starts from")
        if chain.kind == "catalyst" and not any(
            p.ref.startswith("E") for p in chain.start
        ):
            found.append(f"{name} start: a catalyst starts from a passage (E)")
        if len(chain.steps) not in _STEPS:
            found.append(f"{name}: give one to four steps")
        for i, step in enumerate(chain.steps, 1):
            found += text_problems(f"{name} step {i}", step.text, source)
            found += ref_problems(f"{name} step {i}", step.refs, shown)
            if step.basis == "shown" and not step.refs:
                found.append(
                    f"{name} step {i}: a shown step cites the refs that show it"
                )
        found += ref_problems(f"{name} size_against", chain.size_against, shown)
        if not any(r.startswith("F") for r in chain.size_against):
            found.append(f"{name}: give the figures (F) that show its size")
        for key in ("title", "reaches"):
            found += text_problems(f"{name} {key}", getattr(chain, key), source)
        return found

    # -- chains ----------------------------------------------------------------

    async def chains(
        self,
        frame: CompanyFrame,
        *,
        topic: str,
        business: BusinessView,
        figures: str,
        passages: list[str],
        today: date,
        found: list[Chain] = (),
        count: str = "none to three",
        at_least: int = 0,
        detail: str = "",
        bets_in_full: bool = True,
    ) -> list[Chain]:
        context = (
            self.business_text(business) if bets_in_full else _bets_in_short(business)
        )
        shown = _ids(figures) | set(passages) | _ids(context)
        source = self.book.text(shown)
        # Without references: an ID shown only here is not one the topic can cite.
        earlier = "\n".join(f"- {c.title}. Starts from: {c.start.text}" for c in found)
        prompt = chains_prompt(
            frame,
            f"{topic}. {detail}" if detail else f"{topic}.",
            context,
            figures,
            self.passages(passages),
            str(today),
            earlier,
            count,
        )

        def problems(draft: ChainsDraft) -> list[str]:
            found = [
                p for c in draft.chains for p in self.chain_problems(c, shown, source)
            ]
            if len(draft.chains) < at_least:
                found.append(
                    f"only {len(draft.chains)} chains; the material holds at least "
                    f"{at_least}"
                )
            return found

        def usable(draft: ChainsDraft) -> int:
            return sum(not self.chain_problems(c, shown, source) for c in draft.chains)

        draft = await self._write(
            prompt, ChainsDraft, problems, f"chains: {topic}", usable
        )
        kept: list[Chain] = []
        for c in draft.chains:
            if self.chain_problems(c, shown, source):
                self.notes.append(f"chains: dropped '{c.title}'")
                continue
            start = self.facts(c.start)
            if any(
                (e.start.text, e.direction) == (start.text, c.direction)
                for e in [*found, *kept]
            ):
                self.notes.append(f"chains: '{c.title}' repeats an earlier start")
                continue
            self._count += 1
            against = [r for r in c.size_against if r.startswith("F")][:2]
            kept.append(
                Chain(
                    id=f"C{self._count}",
                    topic=topic,
                    start=start,
                    steps=[Step(**s.model_dump()) for s in c.steps],
                    size_against=against,
                    size_reason=self.book.text(against),
                    **c.model_dump(exclude={"start", "steps", "size_against"}),
                )
            )
        return kept

    # -- the checker -----------------------------------------------------------

    async def check(self, chains: list[Chain], stage: str) -> list[Chain]:
        if not chains:
            return []
        refs = sorted(_chain_ids(chains), key=_order)
        prompt = check_prompt(self.chains_text(chains), self.references(refs))
        steps = {(c.id, i) for c in chains for i in range(1, len(c.steps) + 1)}

        def problems(draft: ChecksDraft) -> list[str]:
            given = {(v.chain, v.step) for v in draft.verdicts}
            missing = sorted(steps - given)
            extra = sorted(given - steps)
            found = [f"no verdict for {c} step {i}" for c, i in missing]
            found += [f"{c} has no step {i}" for c, i in extra]
            reviewed = {r.chain for r in draft.reviews}
            found += [f"no review for {c.id}" for c in chains if c.id not in reviewed]
            return found

        draft = await self._write(prompt, ChecksDraft, problems, f"check: {stage}")
        shown = {c.id: self.book.text(_chain_ids([c])) for c in chains}
        return applied(chains, draft, self.notes, shown)

    async def check_business(self, view: BusinessView) -> BusinessView:
        """Drop a bet the filings contradict: every later step builds on them."""
        claims = {f"B{i}": bet.what for i, bet in enumerate(view.bets, 1)}
        if not claims:
            return view
        rows = [f"{key}: {_claim(claim)}" for key, claim in claims.items()]
        refs = sorted({r for c in claims.values() for r in c.refs}, key=_order)
        prompt = business_check_prompt("\n".join(rows), self.references(refs))

        def problems(draft: ClaimChecksDraft) -> list[str]:
            given = {v.claim for v in draft.verdicts}
            return [f"no verdict for {key}" for key in claims if key not in given]

        draft = await self._write(prompt, ClaimChecksDraft, problems, "check: business")
        wrong = {
            v.claim: v.reason
            for v in draft.verdicts
            if v.verdict == "contradicted"
            and v.claim in claims
            and quoted(v.quote, self.book.text(claims[v.claim].refs))
        }
        for key, reason in wrong.items():
            self.notes.append(f"check: business claim '{claims[key].text}': {reason}")
        kept = [b for i, b in enumerate(view.bets, 1) if f"B{i}" not in wrong]
        return view.model_copy(update={"bets": kept})

    async def distinct(self, chains: list[Chain]) -> list[Chain]:
        """Leave out a chain that tells another one's story again."""
        if len(chains) < 2:
            return chains
        ids = {c.id for c in chains}

        def problems(draft: RepeatsDraft) -> list[str]:
            return [
                f"keep {r.keep}, drop {r.drop}: name two different chains shown"
                for r in draft.repeats
                if r.keep == r.drop or not {r.keep, r.drop} <= ids
            ]

        prompt = repeats_prompt(self.chains_text(chains))
        draft = await self._write(prompt, RepeatsDraft, problems, "repeats")
        dropped: set[str] = set()
        for r in draft.repeats:
            # "Keep A, drop B" and "keep B, drop A" must not lose both.
            if r.keep in dropped or r.keep == r.drop or not {r.keep, r.drop} <= ids:
                continue
            dropped.add(r.drop)
            self.notes.append(f"repeats: {r.drop} repeats {r.keep}: {r.same_cause}")
        return [c for c in chains if c.id not in dropped]

    # -- conclusions -----------------------------------------------------------

    async def conclusions(
        self,
        frame: CompanyFrame,
        business: BusinessView,
        chains: list[Chain],
        report: NextReport | None,
    ) -> tuple[list[str], list[OpenQuestion], list[WatchSignal]]:
        schedule = filing_schedule(report)
        by_id = {c.id: c for c in chains}
        shown = _chain_ids(chains) | _ids(self.business_text(business))
        source = self.book.text(shown)
        prompt = conclusions_prompt(
            frame,
            self.business_text(business),
            self.chains_text(chains),
            self.references(sorted(shown, key=_order)),
            "\n".join(f"- {k}: {v}" for k, v in schedule.items()),
        )

        def problems(draft: ConclusionsDraft) -> list[str]:
            found = [
                p for s in draft.in_short for p in text_problems("in_short", s, source)
            ]
            found += [
                p
                for q in draft.questions
                for p in question_problems(q, by_id, shown, source)
            ]
            found += [p for w in draft.watch for p in signal_problems(w, by_id, source)]
            return found

        def usable(draft: ConclusionsDraft) -> int:
            return sum(
                not question_problems(q, by_id, shown, source) for q in draft.questions
            ) + sum(not signal_problems(w, by_id, source) for w in draft.watch)

        draft = await self._write(
            prompt, ConclusionsDraft, problems, "conclusions", usable
        )
        short = [s for s in draft.in_short if not text_problems("in_short", s, source)]
        questions = []
        for q in draft.questions:
            if question_problems(q, by_id, shown, source):
                self.notes.append(f"conclusions: dropped question '{q.question}'")
            else:
                questions.append(q)
        watch = []
        for w in draft.watch:
            if signal_problems(w, by_id, source):
                self.notes.append(f"conclusions: dropped watch '{w.signal}'")
                continue
            chain = by_id[w.chain]
            watch.append(
                WatchSignal(
                    **w.model_dump(),
                    when=schedule[w.where],
                    reaches=chain.reaches,
                    size=chain.size,
                    size_against=chain.size_against,
                )
            )
        return short, questions, watch

    # -- text the prompts show -------------------------------------------------

    def passages(self, refs: Iterable[str]) -> str:
        rows = []
        for ref in refs:
            item = self.book.get(ref)
            if item is not None:
                rows.append(f"[{ref}] ({item.where}) {item.text}")
        return "\n\n".join(rows)

    def references(self, refs: Iterable[str]) -> str:
        rows = []
        for ref in refs:
            item = self.book.get(ref)
            if item is None:
                continue
            where = f" ({item.where})" if item.where else ""
            rows.append(f"[{ref}]{where} {item.text}")
        return "\n\n".join(rows)

    @staticmethod
    def business_text(view: BusinessView) -> str:
        out = [f"Business model: {_claim(view.business_model)}", "Earns now:"]
        out += [f"- {_claim(c)}" for c in view.earns_now]
        out.append(f"Strength: {view.strength}.")
        out += [f"- {_claim(c)}" for c in view.strength_reasons]
        out.append("Bets:")
        for bet in view.bets:
            lines = f"; lines {', '.join(bet.line_refs)}" if bet.line_refs else ""
            out.append(f"- {bet.name} (today: {bet.today}{lines})")
            out.append(f"  What: {_claim(bet.what)}")
            out.append(f"  Stake: {_claim(bet.stake)}")
            if bet.expects:
                out.append(f"  Management expects: {_claim(bet.expects)}")
            out.append(f"  Payoff (our reading): {bet.payoff}")
        return "\n".join(out)

    @staticmethod
    def chains_text(chains: list[Chain]) -> str:
        blocks = []
        for c in chains:
            rows = [
                f"{c.id}: {c.title}",
                f"  kind {c.kind}; reaches {c.reaches}; {c.direction}; size {c.size} "
                f"against {', '.join(c.size_against)}; timing: {c.timing}",
                f"  start, word for word: {_claim(c.start)}",
            ]
            for i, step in enumerate(c.steps, 1):
                note = f" (inferred: {step.check})" if step.check else ""
                rows.append(
                    f"  {i}. {step.text}{_refs(step.refs)} [{step.basis}]{note}"
                )
            blocks.append("\n".join(rows))
        return "\n\n".join(blocks)

    async def _write[T: BaseModel](
        self,
        prompt: str,
        schema: type[T],
        problems: Callable[[T], list[str]],
        stage: str,
        usable: Callable[[T], int] | None = None,
    ) -> T:
        result = await generate_checked(
            self.llm,
            prompt,
            schema,
            problems,
            retry_prompt,
            stage=stage,
            policy=self.policy,
            system=SYSTEM,
            usable=usable,
        )
        self.notes += result.notes
        return result.draft


# -- checks ------------------------------------------------------------------


def text_problems(name: str, text: str, source: str) -> list[str]:
    numbers = unprinted_numbers(text, source)
    if not numbers:
        return []
    return [
        f"{name}: {', '.join(numbers)} is not printed in the material; "
        "leave the number out or copy it exactly"
    ]


def ref_problems(name: str, refs: Iterable[str], shown: set[str]) -> list[str]:
    unknown = [r for r in refs if r not in shown]
    return [f"{name}: {', '.join(unknown)} is not shown here"] if unknown else []


def claim_problems(name: str, claim: Claim, shown: set[str], source: str) -> list[str]:
    found = text_problems(name, claim.text, source)
    found += ref_problems(name, claim.refs, shown)
    if not claim.refs:
        found.append(f"{name}: cite the references that state it")
    return found


def question_problems(
    question: OpenQuestion,
    chains: dict[str, Chain],
    shown: set[str],
    source: str,
) -> list[str]:
    name = f"question '{question.question}'"
    found = claim_problems(f"{name} why_open", question.why_open, shown, source)
    chain = chains.get(question.chain)
    if chain is None:
        return [*found, f"{name}: {question.chain} is not a chain"]
    found += text_problems(name, question.question, source)
    if not 1 <= question.step <= len(chain.steps):
        return [*found, f"{name}: {chain.id} has no step {question.step}"]
    inferred = [i for i, s in enumerate(chain.steps, 1) if s.basis == "inferred"]
    if inferred and question.step not in inferred:
        found.append(
            f"{name}: step {question.step} of {chain.id} is shown, not open; test "
            f"an inferred step ({', '.join(map(str, inferred))})"
        )
    return found


def signal_problems(
    signal: SignalDraft, chains: dict[str, Chain], source: str
) -> list[str]:
    name = f"watch '{signal.signal}'"
    if signal.chain not in chains:
        return [f"{name}: {signal.chain} is not a chain"]
    found = []
    for key in ("signal", "if_confirms", "if_breaks"):
        found += text_problems(f"{name} {key}", getattr(signal, key), source)
    return found


def sentence_like(words: str, passage: str) -> str:
    """The passage's own sentence behind a copied one, or nothing.

    A small model shortens or joins what it copies. Printing the whole sentence
    keeps the condition it may have left out ("may", "up to", "over ten years").
    """
    wanted = _words(words)
    if len(wanted) < 3:
        return ""
    # Of two sentences holding all the words, the shorter one is meant.
    best = max(
        (" ".join(s.split()).strip("• ") for s in _SENTENCES.split(passage)),
        key=lambda s: (len(wanted & _words(s)), -len(s)),
    )
    if len(wanted & _words(best)) < _COPIED * len(wanted):
        return ""
    if len(best) <= _SENTENCE_MAX_CHARS:
        return best
    return best[:_SENTENCE_MAX_CHARS].rsplit(" ", 1)[0] + " …"


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def quoted(quote: str, source: str) -> bool:
    """Whether the source has these words, whatever their spacing and punctuation."""
    words, text = (
        " ".join(re.findall(r"[a-z0-9]+", t.lower())) for t in (quote, source)
    )
    return len(words.split()) >= 3 and words in text


def applied(
    chains: list[Chain], checks: ChecksDraft, notes: list[str], shown: dict[str, str]
) -> list[Chain]:
    """Mark each link as the checker found it; cut a chain at a contradicted link.

    A contradiction counts only with the words that contradict: a small model also
    says contradicted where the references are silent, which is an inference.
    """
    verdicts = {
        (v.chain, v.step): v
        if v.verdict != "contradicted" or quoted(v.quote, shown.get(v.chain, ""))
        else v.model_copy(update={"verdict": "inference"})
        for v in checks.verdicts
    }
    reviews = {r.chain: r for r in checks.reviews}
    kept = []
    for chain in chains:
        steps = []
        for i, step in enumerate(chain.steps, 1):
            v = verdicts.get((chain.id, i))
            if v is None:
                steps.append(step)
                continue
            if v.verdict == "contradicted":
                notes.append(f"check: cut {chain.id} at step {i}: {v.reason}")
                break
            if v.verdict == "supported":
                steps.append(step.model_copy(update={"basis": "shown", "check": None}))
            else:
                steps.append(
                    step.model_copy(update={"basis": "inferred", "check": v.reason})
                )
        if not steps:
            notes.append(f"check: dropped {chain.id}: no link held")
            continue
        update: dict[str, object] = {"steps": steps}
        review = reviews.get(chain.id)
        if review is not None:
            update["size"] = review.size
            if review.size != chain.size:
                notes.append(f"check: {chain.id} was {chain.size}, now {review.size}")
        kept.append(chain.model_copy(update=update))
    return kept


def _bets_in_short(view: BusinessView) -> str:
    """Only what a chain can reach: a topic's own passages should lead it.

    Shown the bets in full, a small model writes the same chain about them for
    every topic.
    """
    rows = [f"Business model: {view.business_model.text}", "Bets:"]
    for bet in view.bets:
        lines = f"; lines {', '.join(bet.line_refs)}" if bet.line_refs else ""
        rows.append(f"- {bet.name} (today: {bet.today}{lines})")
    return "\n".join(rows)


def filing_schedule(report: NextReport | None) -> dict[Where, str]:
    """When each kind of source next says something, as code knows it."""
    results = report.when if report else "With the next results; no date is known."
    q4 = report is not None and report.period.startswith("Q4")
    return {
        "results_letter": results,
        "quarterly_report": (
            "In the first 10-Q after the annual report."
            if q4
            else "In the next 10-Q, filed a few weeks after the results."
        ),
        "annual_report": (
            "In the 10-K, filed a few weeks after the results."
            if q4
            else "In the next 10-K, after the fourth-quarter results."
        ),
        "current_report": "Any time: an 8-K is due within four business days.",
        "proxy_statement": "In the proxy statement, before the annual meeting.",
        "outside_source": "No fixed date: when the court, agency, or company acts.",
    }


# -- helpers -----------------------------------------------------------------

_ID = re.compile(r"\b[FE]\d+\b")


def _ids(text: str) -> set[str]:
    return set(_ID.findall(text))


def _chain_ids(chains: list[Chain]) -> set[str]:
    refs: set[str] = set()
    for c in chains:
        refs |= set(c.start.refs) | set(c.size_against)
        for s in c.steps:
            refs |= set(s.refs)
    return refs


def _order(ref: str) -> tuple[str, int]:
    return ref[0], int(ref[1:])


def _claim(claim: Claim) -> str:
    return f"{claim.text}{_refs(claim.refs)}"


def _refs(refs: list[str]) -> str:
    return f" [{', '.join(refs)}]" if refs else ""
