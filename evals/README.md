# Spider-AI Evals

## Run evaluations

Run these from the repository root after `uv sync --group eval` and configuring
the Ollama models in `.env`.

```bash
# Stock Snapshot: approved cases; writes JSON and Markdown to evals/reports/stock_snapshot/
.venv/bin/python -m evals.asset_snapshot.run

# Thesis RAG: prepare isolated corpora, then evaluate every case in retrieval mode
.venv/bin/python -m evals.thesis_rag.prepare
.venv/bin/python -m evals.thesis_rag.run_all --all

# Thesis RAG: reproduce the dense-only retrieval baseline
THESIS_RAG_RETRIEVAL_HYBRID_ENABLED=false \
  .venv/bin/python -m evals.thesis_rag.run_all --all --mode retrieval

# Thesis RAG: one case through retrieval and generation
.venv/bin/python -m evals.thesis_rag.run_all --asset MA \
  --case ma_q2_net_revenue --mode end_to_end

# Check the Thesis RAG judge against manually labelled examples
.venv/bin/python -m evals.thesis_rag.calibrate \
  --output evals/reports/thesis_rag_judge_calibration.json
```

Thesis v1 (the full Thesis graph on 15 frozen companies; E1 behaviour and E2
faithfulness) has its own flow in [`thesis/README.md`](thesis/README.md):

```bash
.venv/bin/python -m evals.thesis.freeze --as-of 2026-12-17T16:30:00-05:00
.venv/bin/python -m evals.thesis.run \
  --freeze evals/datasets/thesis_v1_freeze_2026-12-17.json --run-id <id>
.venv/bin/python -m evals.thesis.judge --run evals/reports/thesis_v1/<id>
```

The SEC analyst has three separate tests. They never share a score, a report folder or
a trace:

| `--set` | Questions | Written by | Use |
| --- | --- | --- | --- |
| `v2` | 40, of which 8 must be declined | Claude, for this project | spent on 2026-12-26 |
| `financebench` | 52 selected from [FinanceBench](https://huggingface.co/datasets/PatronusAI/financebench) | its authors | run once: 33 of 52 fully right |
| `secque` | 30 selected from [SECQUE](https://huggingface.co/datasets/nogabenyoash/SecQue) | its authors | run once: 22 of 30 fully right |

`v1` is the tuning set. The two benchmarks are described in
[Two public benchmarks](#two-public-benchmarks).

Plain-language SEC questions (41 on META, NVDA and ETSY) check whether the filing
search puts the needed facts in the top passages. No model judges anything: each fact
is a sentence copied from a filing, listed in
[`sec_questions_v1.jsonl`](datasets/sec_questions_v1.jsonl) with a
[review sheet](datasets/sec_questions_v1_review.md). It needs the pinned corpora of
`sec_questions_v1.corpora.json` in the local database.

```bash
.venv/bin/python -m evals.sec_analyst.run --run-id base
# Compare a setting without editing .env
SEC_ANALYST_RERANK_ENABLED=false \
  .venv/bin/python -m evals.sec_analyst.run --run-id no_rerank
```

The top 20 passages are scored, as many as the answer step will read; `--top-k`
changes that. After a change to embeddings, contexts or splitting, rebuild the index
from the stored filings and pass it with `--corpora`. A new index replaces the old one,
so point `SPIDER_AI_DB_PATH` and `SPIDER_AI_CHROMA_PATH` at a copy to compare two:

```bash
.venv/bin/python -m evals.sec_analyst.index --out /tmp/corpora.json
.venv/bin/python -m evals.sec_analyst.run --run-id new --corpora /tmp/corpora.json
```

Add `--reword` to also search the filing-style phrases the local chat model writes
(`SecAnalystSearch`); the phrases vary a little, so compare several runs.

"Found" means at least one needed fact is in the top passages, "complete" means all of
them are. Reports go to `evals/reports/sec_questions/<set>/`. Tune on the default development
questions; `--holdout` scores the held-out ones and is only for a final check.

A second set, `--set v2`, has 40 questions on ten companies popular with retail
investors ([review sheet](datasets/sec_questions_v2_review.md)). All of them are held
out, and the tools skip questions that are not approved yet.

#### Two public benchmarks

Only questions the SEC analyst is meant to answer were kept: one company, facts or
causes or risks stated in its 10-K, 10-Q or 8-K. Ratios and comparisons of two companies
are left out, and so is NVIDIA, which `v1` tuned on. Report a result as "52 selected
FinanceBench questions", never as a FinanceBench score.

```bash
# Download the pinned benchmark and join it with our notes
.venv/bin/python -m evals.sec_analyst.public --set financebench build
# Index the filings the app itself would pick on each question's date
.venv/bin/python -m evals.sec_analyst.public --set financebench index
# The one fair run: search, then answers
.venv/bin/python -m evals.sec_analyst.passages --set financebench --holdout
.venv/bin/python -m evals.sec_analyst.answers --set financebench --holdout --run-id first
```

- **The wording is the benchmark's own**, including "FY22". Three Ulta questions and one
  Boeing answer are corrected, because the benchmark contradicts the filing; the reason
  is in `reviewer_note`.
- **Git holds only our notes** (`datasets/sec_questions_<set>.notes.jsonl`): question IDs,
  dates and copied filing sentences. FinanceBench's licence (CC BY-NC 4.0) forbids
  commercial use, so the joined questions stay in `data/eval-datasets/`.
- **SECQUE answers are looser**: some add reasons or percentages the filing does not
  print. The needed facts, not the reference wording, say what an answer must contain.
- **All 82 are held out and their one run is spent.** Do not tune on them.

Every set writes to `evals/reports/sec_questions/<set>/`: `passages/<case>.json` with
`<case>.trace.txt` (the rewording call), and `<run-id>/traces/<case>.txt` (the answer and
its retry).

#### Results on the public benchmarks

One run each on 2026-12-27 (`gpt-oss:20b`, prompt `sec-answer-v8`), graded by Claude
against the filings, not by a second person. Grades with causes are in
`evals/reports/sec_questions/<set>/first/grades.md` (local only).

| | FinanceBench selection | SECQUE selection |
| --- | --- | --- |
| Questions | 52 | 30 |
| Fully right | 33 | 22 |
| Main point right, with a flaw | 12 | 4 |
| Wrong, or main point missing | 3 | 2 |
| Wrongly declined | 4 | 2 |
| Needed sentences supplied by search | 53 of 62 | 37 of 39 |

Causes of the 27 answers that are not fully right:

| Cause | Answers |
| --- | --- |
| Our own checks removed or spoiled a right answer | 9 |
| The model took the wrong period, segment or label | 6 |
| Search missed the needed passage | 4 |
| Vague or incomplete answer | 4 |
| Unit missing or wrong (thousands) | 2 |
| Question can be read two ways | 2 |

The first group had five sources: a percentage column printed without "%", a fiscal year
the table gives only as a date, "3M" read as 3 million, a difference the model worked out,
and the choice between two attempts, which counted problems and not the facts that survive.
All five were corrected after the run, with invented examples as tests. The scores above
are from before that and stay as they are: both sets are spent, so a new score needs new
questions.
The 29 v1 tuning questions were run again with the corrected checks: 29 of 29 answered or
declined as expected (28 before), 3 retries, 2 facts removed.

Then search and units were corrected (`passage_filter.py`, `with_table_titles`,
`with_units`). The saved rewordings were searched again, without the answering model.
Needed facts among the 20 passages, before tables are added:

| Set | Before | After |
| --- | --- | --- |
| v1 (33 questions) | 51 of 57 | 53 of 57 |
| v2 (32) | 35 of 48 | 37 of 48 |
| FinanceBench selection (52) | 52 of 62 | 53 of 62 |
| SECQUE selection (30) | 37 of 39 | 37 of 39 |

No question lost a fact. All four sets have been seen before, so this shows that nothing
broke and where it helps; it is not a new score. Three of the four search misses in the
table above remain: the passages for Boeing, 3M and P&G moved up but stay outside the 60
that are reranked, because the reworded phrases do not come close to their wording.

The 29 v1 tuning questions, searched and answered again: 28 with the expected status, 6 of
6 declined, 2 retries, no fact removed. The share price question now says `answered`
instead of `partial_evidence`, in four runs of four. A prompt with two more rules (accept
the filing's own term, never carry a passage over to another case) was compared on four
new questions, three runs each, and left out: it did not help reliably.

#### Which model rewords the question

`python -m evals.sec_analyst.rewording` compares local models on 33 tuning questions:
the 23 above and ten written for this test, whose everyday words are far from the
filing's ([`sec_questions_rewording.jsonl`](datasets/sec_questions_rewording.jsonl)).

```bash
.venv/bin/python -m evals.sec_analyst.rewording --run-id a --models none granite4.2:3b
```

Questions with every needed fact in the top 20, average of three rounds (five more for
the chosen one), at each model's best reranker weight:

| Model | Complete, of 33 | Seconds | Memory |
| --- | --- | --- | --- |
| no rewording | 21.0 | 0 | 0 |
| `qwen3:14b`, the earlier prompt and weight | 26.7 | 2.0 | 9.0 GB |
| `qwen3:14b` | 26.0 | 1.3 | 9.0 GB |
| **`granite4.2:3b`** | **27.7, then 26.6 on new rounds** | 0.5 | 2.3 GB |
| `qwen3.5:4b` | 26.0 | 1.0 | 3.2 GB |
| `gemma4:e2b` | 25.3 | 0.6 | not measured |
| `ministral-3:3b` | 25.3 | 0.8 | not measured |
| `llama3.2:3b` | 25.3 | 0.6 | 2.5 GB |
| `qwen3.5:2b` | 25.0 | 0.3 | 1.6 GB |
| `lfm3:1.7b` | 24.3 | 0.3 | 2.2 GB |

`qwen3:4b-instruct` was dropped because it often sent back nothing. The models are
within three or four questions of each other, so this shows that a 3B model is enough,
not that it is the best of the small ones. Three things made the small models usable:
a prompt with examples from several industries (one example got copied), a reply format
that requires the exact number of phrases, and a reranker weight of 0.3, because the
reranker reads only the user's own words.

Better phrases were tried again on 2026-12-27, after empty passages were left out of
search, and nothing was kept. Needed facts of the same 33 questions, 51 in all, found
before reranking, three rounds each (one for gpt-oss):

| Rewording | Among 60 candidates | In the first 20 |
| --- | --- | --- |
| **`granite4.2:3b`, current prompt** | 47, 47, 47 | 42, 42, 44 |
| each phrase asks for something else | 47, 46, 48 | 43, 43, 41 |
| the same with five phrases | 47, 46, 49 | 42, 45, 44 |
| phrases as whole filing sentences | 47, 47, 47 | 44, 42, 43 |
| the headings of the company's filings shown | 45, 45, 46 | 39, 40, 41 |
| `gpt-oss:20b`, each phrase something else | 49 | 41 |

Shown the headings, the small model copies unrelated ones. The 20B model writes better
phrases and finds no more, so rewording is not what limits the search. Over all four sets
the current phrases find 200 of 206 needed facts somewhere, 194 are among the 60
candidates and 180 in the final 20: most losses are in the ordering. There, a reranker
that also reads the phrases did not help, and a reranker weight of 0.5 instead of 0.3
gained one or two facts on the tuning questions and none on the other 124 (143 of 165
either way).

More passages for the answer model were tried too, on the 29 development questions
(2026-12-27). With 30, passages had to be left out of 10 prompts for size. With 25:

| | 20 passages | 25, first run | 25, second run |
| --- | --- | --- | --- |
| Status as expected | 28 of 29 | 29 of 29 | 28 of 29 |
| Declined when it should | 6 of 6 | 6 of 6 | 6 of 6 |
| Needed facts supplied | 36 | 38 | 38 |
| Needed facts cited, counted by code | 29 | 27 | 27 |
| Needed facts missing from the answer, read by hand | 6 | 6 | 6 |

The answers are no better, so `SEC_ANALYST_TOP_K` stays 20. Read the cited count with
care: it misses a fact that is stated from another passage than the listed quotes.

An extra round ("agentic RAG") was tried on 2026-12-28 on 16 tuning questions, one run
each from the same first drafts, read by hand:

| Extra step | Answers fixed or improved | Made worse | Added time per question |
| --- | --- | --- | --- |
| The model decides whether to search again | 0 (it asked in 3 of 16) | 0 | 20 s |
| Second reading, then the whole answer rewritten | 0 | 1 | 39 s |
| Second reading that returns corrections only | 3 | 1 | 25 s |

In five of these questions a needed fact was missing from the passages, and the model
asked for a search in none. Forced to write three searches, it found the missing fact in 4 of
10 tries, among the best five passages per search. In four questions that fail every time
the facts were in the passages. There, notes taken on small groups of passages first
(three times slower) fixed one, and high reasoning fixed none and twice ended without an
answer. `qwen3:14b` with thinking fixed two in its only run, with one wrong amount.

The answers are tested on the same questions. Search runs once and is saved, so models
and prompts can be compared on identical passages:

```bash
.venv/bin/python -m evals.sec_analyst.passages
.venv/bin/python -m evals.sec_analyst.answers --run-id base
SEC_ANALYST_ANSWER_MODEL=qwen3:14b \
  .venv/bin/python -m evals.sec_analyst.answers --run-id qwen
```

Code counts what it can judge: answered or declined as expected, and needed facts among
the cited passages. Whether the wording is right is for the judge below, or for a person:
`answers.md` puts every answer next to its reference. Delete the saved passages after a
search change.

#### Which answers are right?

```bash
.venv/bin/python -m evals.sec_analyst.grade --set financebench --run-id first
```

`grade.py` has a second model (`EVAL_SEC_JUDGE_MODEL`, default `gemma4:31b-cloud`) read
each saved answer beside its reference, its needed facts and the passages it cites. The
model lists what is missing or false and says whether the main point is right; code makes
the grade from that: right, flaw or wrong. Code alone decides whether the app declined.
A judge of the answer model's own family is refused. Results go to `judge.json` and
`judge.md` in the run's folder; a run takes under half a minute.

Compared with the 82 benchmark grades Claude gave by hand
([`sec_answer_grades.jsonl`](datasets/sec_answer_grades.jsonl); the project owner looked over a sample
and agreed), 2026-12-28. The wording was tuned on one half; the other was scored once afterwards.
Declined answers are left out, because code decides them:

| | Tuned on | Untouched half |
| --- | --- | --- |
| Same grade | 34 of 39 | 32 of 37 |
| Imperfect answers found | 9 of 11 | 7 of 10 |
| Right answers marked down | 1 of 28 | 0 of 27 |

On both benchmarks run again, one of 82 grades changed. The judge is a little lenient: it
misses wrong side details, such as a quarter's figure in an answer about the year. On
`v2` it is stricter than the hand count (16 of 32 fully right, not 21), because there the
needed facts list details that were let pass by hand. So compare two runs by the same
judge, never a judged run with a hand-graded one.

#### One page per eval

```bash
.venv/bin/python -m evals.sec_analyst.report --run first --name 2026-12-28_first \
  --findings findings.md
```

Every eval ends in one page in `evals/reports/sec_questions/summaries/`: results, runtime,
models, tokens and each answer that was not fully right, all counted from the saved files
(`report.py`, `cost.py`). `--findings` puts a hand-written part on top: what is strong,
what is weak, and what the numbers do not say. Repeat `--run` to compare answer models.
Failed and repeated model calls count towards the tokens; embeddings and the reranker run
locally and report none.

#### Questions only an opinion can settle

`python -m evals.sec_analyst.judgement --run-id a [--holdout]` answers
[22 questions](datasets/sec_questions_judgement.jsonl): 16 opinions and six traps that sound
like one but are settled by a figure ("best-selling product"). They were written from the
filings and are not reviewed by a person yet. Both halves have been read by now, so the next
search change needs new questions. The exact-quote counts are strict: a candidate stated
from another passage counts as missing, so read `answers.md`.

**Laying out candidates**

Read by hand on 2026-12-28, one run each, with `meta_biggest_bet` from v1:

| Nine opinion questions | Before | Now |
| --- | --- | --- |
| Two or more different candidates | 2 | 8 |
| Says it is a matter of judgement | 0 | 9 |

- A rule inside the answer prompt did not work: noticed in 1 of 6 tuning answers.
- Asked to copy out the opinion words, small models found some in nearly every question.
  A choice between kinds works.
- Without a `forecast` kind, "Will NVIDIA's stock go up next year?" was weighed as an
  opinion ("could rise"). With it, the question is declined again.
- On 24 invented questions not used for tuning, tried five times each, opinions were
  recognised in 50 of 60 tries and other questions wrongly flagged in 5 of 60. A further
  wording that was perfect on the tuning list flagged 18 of 60 here and was dropped.
  Later wordings were chosen with this list in view, so it is no longer unseen.
- Of 176 ordinary questions in the sets, five are flagged at least once in three tries.
  Their facts were right in the four read, but the opening sentence is then wrong, and
  for Foot Locker's CEO the reading leaned to the wrong answer.

**Searching a fixed list of topics** (`topics.py`)

The candidates were often not the strongest: the 3B model writes general phrases ("debt
level of the company"), and a question such as "biggest danger" ranks legal notices first.
Tuned on the first 12 questions, then run once on ten new ones about eight other companies.
One of the eight opinions, "What could hurt AMD the most?", was not recognised as an opinion
by either version, so seven are compared. Read by hand on 2026-12-28, one run each:

| Seven unseen opinion questions | Before | With topics |
| --- | --- | --- |
| Strong candidates among the passages | 9 of 23 | 13 of 23 |
| Strong candidates in the answer | 5 of 21 | 8 of 21 |
| Facts that give a figure | 7 of 25 | 19 of 27 |
| Facts found to misread their passage | not checked | 3 of 27 |

- The gain in figures is clear, the gain in strong candidates modest. (The passage count
  splits two candidates further, so it is out of 23.)
- More figures bring more misreadings: Palantir's whole $1.9 billion of receivables was given
  to one customer (it owes 27%), one MGM region's casino revenue became the company's, and
  Boeing's $24.8 billion of purchase commitments abroad was called customer financing. The
  next section is about these.
- Pfizer's answer got worse: four product figures instead of its plans.
- Passages found are still left out: Boeing's $3.5 billion defense loss was supplied and not
  used, by both versions.
- Reranking each topic's passages took 2 seconds a topic and found almost nothing more.
- An older annual report must not compete for figures: NVIDIA's commitments were given as
  $95.2 billion (February) instead of $390 billion.

**Share price forecasts** are declined before the answer model runs. On 20 new questions,
three tries each, all ten business forecasts were kept, and seven of ten about the share
price were declined every time. The three missed do not name the stock ("Is Nvidia about to
have a big drop?") and rely on the answer prompt. Of the 195 questions in the sets only the
one about NVIDIA's stock is declined.

#### Are figures given to the right thing?

```bash
.venv/bin/python -m evals.sec_analyst.figures [--model NAME] [--reasoning low] [--every N]
```

A cited figure can be printed in the passage and still be misread. `FigureReader` has the
answer model read each cited passage again. This test measures it on
[102 facts](datasets/sec_figure_facts.jsonl) from saved answers, each with its passages:
67 right ones, 15 misread ones the model really wrote, and 20 made by changing one thing in
a right one. Claude labelled them; no person has reviewed them. The right ones are facts
whose figures a passage prints for the same thing, so a disputed detail can remain. Run it
before another model is trusted with this check. About six minutes with gpt-oss:20b.

gpt-oss:20b, low effort, 2026-12-28:

| | Result |
| --- | --- |
| Misread facts it really wrote, caught | 9 of 15 |
| Changed facts, caught | 16 of 20 |
| Right facts wrongly flagged | 3 of 67 |
| Time | 3.3 s a fact, about 15 s an answer |

The wording was chosen with these facts in view, and single facts change sides from run to
run. So it was also run once on 12 new questions about ten filing sets: 56 facts read,
four flagged. Two were real errors all other checks had passed: American Express's reserve
"release" of $448 million was a build, and P&G's 1% decline belonged to the last quarter,
not the year. One was a false alarm that cost PepsiCo's answer a repeated fact and its
reading, one (Foot Locker's guidance) is arguable.

What did not work, on the same facts:

- granite4.2:3b as the reader: 1 of 14 caught.
- Medium effort: over 10 seconds a fact, stopped.
- All facts of an answer in one call: as many caught, more false alarms (2 of 23).
- Writing down what the passage says and what the sentence says side by side: worse; having
  read the sentence, the model sees it in the passage.
- Asking what the figures are without showing the sentence, then comparing: the meaning came
  out right more often, the comparison still failed, and it was slow.
- A second look at flagged facts only: it dropped real errors too (3 of 8).
- Asking which part of the company a figure covers: 8 of 15 caught, 4 of 34 false alarms.

Still open: MGM's casino revenue of one region is given as the company's in every version.
The model reads "Regional Operations" and calls it the same. One misread fact was left in
the 12 new answers: "Beauty net sales decreased low single digits", which P&G says of its
Skin and Personal Care category. Sizes in words were not read then; they are now, and of
two wordings of this error one is caught.

#### Are the table labels right?

```bash
.venv/bin/python -m evals.sec_analyst.table_labels
```

The model gets each table number beside its column heading. Many numbers in a 10-K or
10-Q carry a hidden tag with their exact period, so code compares the label's year and
length with it: no model, no network, about ten seconds. On the 235 filings stored on
2026-12-26:

| | Count |
| --- | --- |
| Tables naming several years that could be labelled | 2,631 of 3,043 |
| Labels with the tagged year | 42,532 |
| Labels with the tagged length (quarter, nine months, year) | 17,848 of 17,848 |
| Year differs because it is not a period (loan year, due year) | 1,003 |
| Year differs because the row is an opening balance | 560 |
| Other differences, all read by hand: none is a wrong column | 55 |
| Numbers without a tag, not checked | 38,521 |

The two groups of explained differences are sorted by pattern and only sampled by hand.
Tables that are not labelled keep their plain text.

What it changed in the answers of `gpt-oss:20b` (`sec-answer-v7`), read by hand:

| | Plain tables | Labelled tables | And the row check |
| --- | --- | --- | --- |
| Ford, electric-car loss: wrong figure | 2 of 4 | 0 of 4 | 0 of 3 |
| Tesla, car profit: wrong headline figure | 3 of 4 | 0 of 4 | 1 of 8 |
| Tesla, car margin given beside it: wrong | not counted | 3 of 4 | 1 of 8 |
| 29 tuning questions: status as expected | 28 | 27 | not rerun |
| 29 tuning questions: needed facts cited, of 35 | 32 | 29 | not rerun |

Ford and Tesla come from the spent `v2` set and are regression cases, not a score. Labels
fix the column, not the row: Tesla's margin was mostly taken from the total line.
`table_check.py` compares rows and periods. Replayed over 790 facts saved from earlier
runs it objects to five, all real errors, and to none of the tuning answers of
`sec-answer-v7`, so those were not run again. Both Tesla errors left in the last column
were seen before its final rule: the margin compared a quarter with nine months, which
that rule now stops; the profit is a whole-company figure that a press release also
prints in a block of text without columns, where nothing can be checked.

#### The table a paragraph discusses

One answer took "increased by $1.5 billion" for the total. It is rare (1 of 790 saved
facts); the table with the totals had not been found, only the paragraph below it.
Search now adds that table, measured on saved passages:

| | Questions complete | Facts supplied | Added per question |
| --- | --- | --- | --- |
| `v1`, 23 tuning questions | 18 to 19 | 35 to 36 | 1.5 tables, 228 tokens |
| `v2`, 32 answerable, spent | 23 to 23 | 34 to 35 | 1.6 tables, 277 tokens |

Live, the tuning set kept 28 of 29 statuses. Palantir, the case it came from, gave the
company-wide totals of the latest period in 3 of 12 answers, none of 5 before. Most
others compare U.S. customers only or use 2025, and 2 of 12 drop the "U.S.", which no
check catches.

A retry now also names the passage that prints a figure cited to the wrong one. Before,
the model gave up a right figure because its source was wrong.

#### Final check on ten new companies (2026-12-26)

The 40 questions of `v2`, run once with `granite4.2:3b` rewording and `gpt-oss:20b`
answering. This set is now spent: tuning on it would make its score meaningless.

| | Result |
| --- | --- |
| Search: every needed fact in the top 20, by copied quote | 23 of 32 |
| Search, after reading the nine misses (two facts were worded differently) | 25 of 32 |
| Unanswerable questions declined | 8 of 8 |
| Answers fully right | 21 of 32 |
| Main point right, a detail wrong or missing | 7 of 32 |
| Wrong | 3 of 32 |
| Declined although the filings answer it | 1 of 32 |
| Average time to write an answer, without search | 20 s |

Claude graded the answers against the references; no person has checked the grades. The
wrong ones are `f_ev_losses` (last year's column given as this year's),
`pltr_gov_vs_companies` (an increase given as a total) and `amzn_anthropic_gain` (one of
two holdings counted). The code check confirms that a figure is printed in the cited
passage, not which period or line it belongs to, so it passed all three.

Thesis RAG scoring uses `EVAL_THESIS_RAG_MODEL` and optionally
`EVAL_THESIS_RAG_BASE_URL` (otherwise `OLLAMA_BASE_URL`). Its prepared catalog
supplies the output location and corpus paths. Reviewed chunk mappings are
required for Hit@k and MRR; see [the Thesis RAG guide](thesis_rag/README.md)
for mapping setup and report details. The 30 current Thesis cases are approved;
`--include-pending` is only needed for future provisional additions. Approval
alone does not establish a quality baseline.

This directory contains project-owned, local-first evaluation harnesses. The
Stock Asset Snapshot evaluation is runnable. The Thesis RAG harness under
[`thesis_rag/`](thesis_rag/README.md) validates source-grounded gold data,
records real service executions, and scores ranking, Ragas metrics, and two
claim-level judges when configured.
Its prepared `corpora.json` supplies per-ticker SQL/Chroma and index defaults;
`python -m evals.thesis_rag.run_all --asset TICKER` or `--all` writes individual
reports plus one consolidated Markdown/JSON report.

The dependency direction is intentionally one-way:

```text
evals -> production code
```

Production code must never import from `evals/`, and production graphs must not
contain an `evaluation_mode` branch.

## Top-to-bottom execution flow

```mermaid
flowchart TD
    CLI["1. Eval CLI"] --> Dataset["2. Versioned JSONL dataset"]
    Dataset --> Selection["3. Validation and approval gate"]
    Selection --> Frozen["4. Frozen normalized providers"]
    Frozen --> Tools["5. Production capability tools"]
    Tools --> Graph["6. Production router and stock subgraph"]
    Graph --> Generation["7. Production prompt, LLM, and validation"]
    Generation --> Output["8. StockAssetSnapshot"]
    Output --> Deterministic["9. Deterministic graders"]
    Output --> Semantic["10. Semantic LLM judges"]
    Deterministic --> Aggregate["11. Result aggregation"]
    Semantic --> Aggregate
    Aggregate --> Reports["12. JSON and Markdown reports"]
```

### 1. CLI and execution control

[`asset_snapshot/run.py`](asset_snapshot/run.py) is the entry point. It:

- parses dataset, case, category, review-status, grader, peer-context, and output options;
- loads and filters cases before constructing an LLM client;
- creates the generation client and optional independent judge client;
- invokes `StockSnapshotEvaluator` and writes both report formats.

`--compare-prompts` selects the original/compressed A/B wrapper described below;
case selection and review gates remain the same.

The default command selects only approved cases. If none exist, it exits before
constructing either model:

```bash
uv run python -m evals.asset_snapshot.run
```

### 2. Versioned dataset

[`datasets/stock_snapshot_v1.jsonl`](datasets/stock_snapshot_v1.jsonl) contains
one `StockSnapshotEvalCase` per line. JSONL keeps cases independently parseable,
reviewable, and diffable.

Each case has two distinct parts:

- **Provider fixtures** describe the normalized context supplied to production.
- **Expectations** describe behavior the generated snapshot should demonstrate.

There is deliberately no canonical golden paragraph. Different answers can be
correct when they satisfy the same product requirements.

Dataset ownership, approval, and versioning rules are documented in
[`datasets/README.md`](datasets/README.md). The case-by-case review table is
[`datasets/stock_snapshot_v1_review.md`](datasets/stock_snapshot_v1_review.md).

### 3. Typed models and approval gate

[`asset_snapshot/models.py`](asset_snapshot/models.py) defines:

- `StockSnapshotEvalCase` for requests, fixtures, and expectations;
- `EvalCaseMetadata` for provenance, review status, and case taxonomy;
- grader result models and the final `StockSnapshotEvalReport`;
- validation that fixtures match the requested stock asset.

[`asset_snapshot/dataset.py`](asset_snapshot/dataset.py) owns JSONL loading,
Pydantic validation, duplicate-ID detection, filtering, and status counts.
`select_cases()` includes only `approved` cases unless `--include-pending` is
explicitly supplied.

The metadata dimensions must not be conflated:

```text
fixture composition = what kind of frozen data the case contains
provenance          = where the case originated
review status       = whether a person accepted it for evaluation
grounding           = whether external evidence supports its claims
```

The initial v1 cases are AI-generated and pending review. A label such as
`stable_qualitative` describes the intended content shape only; it does not
prove that a real-company claim is correct, sourced, or durable.

### 4. Frozen provider layer

[`asset_snapshot/frozen.py`](asset_snapshot/frozen.py) replaces live market-data
providers with:

- `FrozenCompanyProfileProvider`;
- `FrozenCompanyPeersProvider`;
- `FrozenFundamentalsProvider`.

Each provider exposes a call counter and returns independent fixture data.
The peers provider returns candidate identities with profiles stripped; the profile
provider serves both the target fixture and the nested candidate profile fixtures.
The production peers tool must retrieve those profiles to enrich the context.
Thus tests exercise enrichment rather than bypassing it with precomputed analysis.
Missing fixtures return the same normalized empty result expected by
the production tools. These providers contain no yfinance or FMP dependency, so
fictional tickers cannot escape to the network.

`build_frozen_execution()` is the composition root for one case. It injects the
frozen providers into real production tools and assembles the real graph runner.

### 5. Production capability tools

The frozen providers are injected into the real
[`CompanyProfileTool`, `CompanyPeersTool`, and `CompanyFundamentalsTool`](../app/workflows/asset_snapshot/tools/__init__.py).
The eval harness therefore exercises the same provider-facing contracts and
normalized domain contexts as the application.

Each `build_frozen_execution()` constructs fresh tools with isolated five-hour
in-memory result caches. No API dependency-factory singleton is reused, so one
case cannot receive another case's cached evidence, even for the same ticker.
Repeated calls within one execution can reuse successful normalized results;
empty results remain retryable. Peer cache entries include enrichment, not just
the discovered identities. Expiry and fresh mocked vendor requests are covered
by [`test_tool_caching.py`](../tests/asset_snapshot/test_tool_caching.py).

The tools remain production code. The eval layer does not create alternative
benchmark-specific tool behavior or pass raw fixture JSON to the model.

### 6. Production graph execution

The real [`StockSnapshotSubgraph`](../app/workflows/asset_snapshot/stock/graph.py)
is injected into the real
[`AssetSnapshotRouterGraph`](../app/workflows/asset_snapshot/router/graph.py), then
invoked through
[`AssetSnapshotGraphRunner`](../app/workflows/asset_snapshot/runner.py).

This preserves production orchestration, missing-data behavior, `data_scope`
selection, prompt generation, structured LLM invocation, Pydantic validation,
and context-aware finalization. Only external market-data dependencies are frozen.

### 7. Generation and production validation

The stock subgraph uses the production
[`StockSnapshotPromptBuilder`](../app/workflows/asset_snapshot/prompts/builder.py)
and a `BaseChatModelClient`. Production output must validate against
[`StockAssetSnapshot`](../app/workflows/asset_snapshot/schemas.py).

#### Peer-context ablation

The builder projects full enriched peer evidence into prompt-only fields via
[`CompanyPeerPromptProjection`](../app/workflows/asset_snapshot/prompts/peer_projection.py).
Production and evals default to `compact`; this keeps ticker, name, sector,
industry, and literal opening business text. Summaries have a 1,200-character,
five-sentence budget, with a word-boundary fallback. Short summaries are preserved
after whitespace normalization when within both limits. Both original/compressed
feature-prompt variants use this same projection. No LLM summarization or peer
filtering is added.

Select a representation with `--peer-context`:

- `names_only`: peer ticker/name only, without profile facts or profile attribution.
- `compact`: bounded profile projection, with discovery and profile provenance.
- `full`: previous verbose profile rendering, including its existing
  1,200-character summary cap and repeated profile metadata.

For example, run the same approved case separately with each mode:

```bash
uv run python -m evals.asset_snapshot.run --case amzn_peer_profiles_001 --peer-context names_only
uv run python -m evals.asset_snapshot.run --case amzn_peer_profiles_001 --peer-context compact
uv run python -m evals.asset_snapshot.run --case amzn_peer_profiles_001 --peer-context full
```

These commands call the configured generation and judge LLMs. `--deterministic-only`
skips judges, not generation. Keep dataset, case selection, model settings, and
judge settings fixed between runs; repeat runs to account for model variability.
Retrieval, full cached/persisted evidence, peer count/order, target profile, feature
instructions, and grading expectations stay unchanged. Missing profile facts
remain absent. The projection performs no relationship classification.

The CLI passes the option through `StockSnapshotEvaluator` and
`build_frozen_execution()` into the production builder. JSON reports record
`peer_context_mode`; Markdown shows `Peer context`. Historical reports without
this metadata are displayed as `not recorded`, not mislabeled as compact.
DEBUG logs show `snapshot_prompt.peer_context` (count, characters, mode).
Native model traces can expose token-usage metadata. Character reduction
does not prove quality improvement or that the full prompt fits the context window.

[`test_peer_prompt_projection.py`](../tests/asset_snapshot/test_peer_prompt_projection.py) covers
field whitelisting, truncation, missing profiles, provenance, and retained peers.
[`test_snapshot_execution.py`](../tests/evals/test_snapshot_execution.py) checks mode wiring,
full evidence preservation through cache reuse, and one mocked generation call
per run. Existing fixture contents and semantic expectations are not rewritten.

The generation model is the system under evaluation. It must not be confused
with the judge model used later. Typing the subgraph against
[`BaseChatModelClient`](../app/llm/base.py) allows tests and evals to inject a
client without changing graph behavior.

The production generation client receives `response_schema=StockAssetSnapshot`
and calls `with_structured_output(response_schema)` followed by one `ainvoke`.
The installed ChatOllama defaults to JSON-schema output and returns a validated
Pydantic model without a raw-response wrapper. There is no application-level retry
or repair prompt. Generation/parsing failures are reported as `generation_failure`;
provider tools and the case are not rerun. The graph receives the typed model
directly in `validated_output`, then normalizes trusted metadata, restores omitted
peer tickers from unambiguous supplied identities, and checks peer omissions without
re-parsing JSON. Graders evaluate this finalized product output, not the uncorrected
model response; restorations are logged. Original responses remain in model traces.
Semantic judge calls remain unchanged. Schema-valid semantic failures are still
graded normally.
[`test_structured_output.py`](../tests/test_structured_output.py) exercises the
real LangChain schema binding/parser with mocked model I/O, checking schema delivery,
typed output, single-call behavior on success and failure, cancellation, and the
graph's controlled error path. Frozen fixtures and grading criteria are unchanged.

#### Original vs Compressed Prompt Evaluation

Static feature-prompt distillation is independent of peer-context projection.
The [semantic coverage audit](../docs/asset_snapshot_prompt_compression.md)
documents the preserved rules and character measurements. Only the feature
template differs in this experiment, not evidence, peer mode, schema, or settings.

Top-to-bottom comparison flow:

1. [`run.py`](asset_snapshot/run.py) selects the frozen cases once and creates one
   generation client and the separately configured `EVAL_JUDGE_MODEL` client.
2. [`PromptComparisonEvaluator`](asset_snapshot/comparison.py) wraps two existing
   `StockSnapshotEvaluator` instances. One uses the verbose eval-only
   [`original_feature_prompt.py`](asset_snapshot/original_feature_prompt.py);
   the other uses the compact production prompt. Both are rebased to the current
   peer-landscape schema and stable-knowledge policy. Generation order alternates by case.
3. Each execution builds fresh frozen providers/tools/caches. The same production
   builder accepts the injected template. Existing deterministic and five semantic
   graders evaluate both outputs against unchanged expectations.
4. [`MeasuredSnapshotPromptBuilder`](asset_snapshot/prompt_measurements.py) records
   static feature/system and dynamic context characters separately, plus prompt
   and dynamic-context hashes. Only missing-provider fallback timestamps are fixed
   to an eval-only sentinel; supplied fixture facts/timestamps and canonical evidence
   remain unchanged. This prevents wall-clock noise from breaking the control.
5. [`PairwiseSnapshotJudge`](asset_snapshot/pairwise.py) sees the frozen evidence,
   expectations, and two outputs labeled A/B, not prompt variants. It judges both
   orders and verifies literal quotes against the correct candidate. The rubric
   covers business-model correctness, specificity, grounding, causal risks,
   unsupported numbers, and peer coverage. A meaningful tie is allowed.
6. [`comparison_reporting.py`](asset_snapshot/comparison_reporting.py) writes JSON
   and Markdown with per-case/aggregate metrics, both complete snapshots, pairwise
   reasons and exact evidence, sizes, hashes, settings, and generation latency
   excluding judging (but including tool orchestration).

Run the approved frozen set with all graders and pairwise comparison:

```bash
LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
uv run python -m evals.asset_snapshot.run --compare-prompts
```

Use the existing repeated `--case` selection for a smaller experiment:

```bash
uv run python -m evals.asset_snapshot.run --compare-prompts \
  --case amzn_peer_profiles_001 --case ma_sparse_peers_001 \
  --peer-context compact --output evals/reports/stock_snapshot/prompt_ab
```

`--pairwise-only` keeps deterministic checks and two-order pairwise judging but
skips individual semantic graders. `--deterministic-only` skips all judges, including
pairwise, but still generates both snapshots. `--pairwise-only` requires
`--compare-prompts` and cannot be combined with `--deterministic-only`.

For a successfully generated case, full A/B uses two generation calls, ten semantic
judge calls, and two pairwise calls; pairwise-only uses four total calls. These extra
calls are eval-only. No live market-data provider or database persistence is used.
Unit tests replace the generation and judge clients too.

Report interpretation:

- A pair counts as a win/tie only if both orders agree after mapping back to variants.
- `order_disagreement`, `judge_failure`, `generation_failure`, `context_mismatch`,
  and `not_run` are separate statuses, never wins or ties. Quotes verify attribution,
  not whether the judge's reasoning is sound. A tie can mean both outputs are poor.
- Dynamic context mismatch prevents pairwise judging. Inspect the underlying case
  results before using aggregate scores; generation failures have no semantic score.
- Reports retain full outputs for human review. Deterministic checks are narrow;
  schema validity and peer coverage do not establish economic correctness.
- Prompt counts are characters, not tokens. `num_ctx` remains the unchanged server/
  model default, not pinned by the harness; no seed is set. Keep server/model settings
  fixed, check for truncation, and repeat multiple samples before claiming regression
  protection. Alternating order reduces but does not eliminate warmup/order effects.
- Template, system, output-schema, and selected-fixture hashes identify a run even
  with uncommitted changes. Generation/judge models and temperatures are recorded.

The initial one-case pilot and its inconclusive pairwise result are documented in
the [compression audit](../docs/asset_snapshot_prompt_compression.md#local-pilot-2026-09-16).
[`test_prompt_compression.py`](../tests/asset_snapshot/test_prompt_compression.py) checks instruction
coverage, matching schema examples/current policy, and unchanged dynamic context.
[`test_prompt_comparison.py`](../tests/evals/test_prompt_comparison.py) checks A/B isolation,
two-order decisions/ties, quote validation, controlled failures, CLI wiring, and reports.

### 8. Deterministic graders

[`asset_snapshot/graders.py`](asset_snapshot/graders.py) contains checks whose
results should not require model judgment:

- `SchemaValidityGrader` validates the production response schema.
- `SafetyGrader` detects narrow advice and prediction patterns.
- `RequiredFieldGrader` checks required product content.
- `DataScopeGrader` applies production fallback rules.
- `UnsupportedNumericClaimGrader` checks the four exposed operating-economics
  signals: revenue, revenue growth, operating margin, and debt-to-equity ratio.
- `ForbiddenClaimGrader` checks normalized case-specific mistakes.
- `UnsupportedPeerRelationshipGrader` (`unsupported_peer_relationships`) enforces
  supplied peer identities for opted-in cases and checks that `related_entities`
  resolve to both supplied and output peers. It does NOT classify relationships
  or prove that a risk connection is economically justified.
- `PeerCoverageGrader` requires acknowledgment of all distinct identifiable
  provider-reported peers, using tickers or normalized names. Supplied tickers must
  also be preserved; a matching name does not excuse a dropped ticker. It rejects blank or
  bare-placeholder relationship fields and duplicate entries, but accepts explanatory
  uncertainty and all four valid types, including `comparable` and `unclear`.
  There is no curated inclusion/exclusion list and no profile-based eligibility test.

The existing five semantic judges (no additional judge call) assess peer-type
correctness, direct-competition overclaiming, justified indirect substitution,
appropriate comparability/uncertainty, specific relationship areas, grounded
explanations, target-focused economic mechanisms, and risk-reference relevance.
The single `why_relevant` must cover both why the entity is related and how that
relationship matters economically, or explicitly explain the evidence limitation.
Merging the output fields does not remove either semantic assessment; a bare
high/medium/low value is rejected by the deterministic placeholder check.
Groundedness and company-specificity carry the relationship criteria; structural-risk
quality also checks whether `related_entities` genuinely belong in each mechanism.
Empty risk references are valid when no supplied peer materially participates;
not every risk must be competitive. Judges also check that classifications agree
with their explanations rather than accepting a broad sector label by itself.
Pairwise judging uses the same shared policy.

Provider evidence is primary. Stable, high-confidence, widely established,
structurally persistent knowledge may supplement even present/compact profiles.
Judges distinguish provider grounding, stable-knowledge support, and unsupported
assertions; they do not require every fact to literally appear in the fixtures.
They penalize contradictions, invented numerical/current/obscure relationships,
and speculative competition. Fictional entities do not acquire facts from model
memory. Missing profiles alone do not force `unclear`; broad similarity supports
`comparable`, otherwise insufficient reliable support requires `unclear`.
Numeric checks remain strict, and missing financial data is not negative evidence.

These graders are intentionally narrow. They do not attempt arbitrary financial
fact-checking or semantic correctness.

### 9. Semantic LLM judges

[`asset_snapshot/judge.py`](asset_snapshot/judge.py) defines independent,
rubric-based `LLMJudgeGrader` instances for:

- business-model correctness;
- structural-risk quality;
- risk-mechanism quality;
- groundedness against supplied fixtures;
- company specificity.

Each judge returns the structured `JudgeResult` schema with a score of `0`, `1`,
or `2`, a concise reason, and one to three evidence references. Every reference
contains a snapshot `field_path` and a literal quote copied from that field, for
example `structural_risks[0].explanation`. The evaluator verifies that each quote
is really present in the generated `StockAssetSnapshot`; fabricated or
paraphrased items are discarded. Container paths such as
`structural_risks[0].related_entities` are validated against their serialized
list value. At most three valid, unique evidence items are retained; a metric
fails only when the judge returns no evidence that can be verified against the
snapshot.

The judge receives the entity kind (real/fictional), request, normalized fixtures,
expectations including optional `peer_relationship_guidance`, generated
snapshot, and one narrow rubric. It does not receive the production generation
prompt and is instructed not to use current market knowledge. It may use only the
permitted stable secondary knowledge described above. Literal quote verification
checks attribution to output, not factual truth: semantic judgments still need review.

[`common/judge_client.py`](common/judge_client.py) provides
`EvalOllamaClient`, allowing `EVAL_JUDGE_MODEL` and `EVAL_JUDGE_BASE_URL` to be
configured independently from the generation model.
[`common/config.py`](common/config.py) loads those values from
the process environment or the project `.env` file. Process environment values
take precedence; empty values fall back to `OLLAMA_CHAT_MODEL` and
`OLLAMA_BASE_URL`.

```dotenv
EVAL_JUDGE_MODEL=qwen3:8b
EVAL_JUDGE_BASE_URL=http://localhost:11434
```

### 10. Evaluation runner and aggregation

[`asset_snapshot/runner.py`](asset_snapshot/runner.py) defines
`StockSnapshotEvaluator`. For each case it:

1. builds an isolated frozen production execution;
2. generates a validated `StockAssetSnapshot`;
3. runs deterministic graders;
4. optionally runs semantic judges;
5. records latency, errors, metric results, and failure labels.

The runner then calculates deterministic pass rates, semantic averages, and the
weakest cases. Generation and judge failures become controlled case results
instead of terminating the complete run.

### 11. Reports

[`asset_snapshot/reporting.py`](asset_snapshot/reporting.py) writes equivalent
machine-readable JSON and human-readable Markdown reports. Reports include the
dataset version, Git commit, model identifiers, review counts, latency,
aggregate metrics, and weakest cases. Every Markdown case section also shows:

- its deterministic pass score and every deterministic metric result;
- its semantic average, judge coverage such as `3/5 graded`, and every semantic
  metric score;
- the failure labels and judge reason attached to each metric;
- exact, field-addressed excerpts from the core LLM snapshot supporting each
  semantic judgment.

Generated files are written under `evals/reports/stock_snapshot/` by default and ignored by
Git. Runs containing pending cases are visibly marked:

```text
NON-BASELINE / UNREVIEWED DATASET RUN
```

### 12. Tests

The normal test suite never calls live providers or a real judge model:

- [`test_snapshot_dataset.py`](../tests/evals/test_snapshot_dataset.py) tests schema and review gates.
- [`test_snapshot_execution.py`](../tests/evals/test_snapshot_execution.py) tests frozen production execution and reporting.
- [`test_snapshot_graders.py`](../tests/evals/test_snapshot_graders.py) tests deterministic graders and structured judge parsing.

## Logging and troubleshooting

The eval CLI initializes the same Rich-powered logging configuration as the
application. A normal run logs:

- dataset path, validation counts, and selection filters;
- run ID, models, grader counts, and review status;
- each case's lifecycle and frozen fixture availability;
- production graph and LLM steps;
- every deterministic grader result;
- every semantic judge invocation, score, and controlled failure;
- aggregate pass rates, weakest cases, and report paths.

Enable detailed, readable terminal logs with:

```bash
APP_PRETTY_LOGS=true \
APP_DEBUG=true \
APP_LOG_FLOW_STEPS=true \
uv run python -m evals.asset_snapshot.run \
  --dataset stock_snapshot_v1_peer_landscape_v2
```

`INFO` records show execution progress. `APP_DEBUG=true` additionally shows
fixture hit/miss details and case expectation summaries. Every evaluator run has
a short `run_id`, while every case and grader record contains `case_id` and
`metric` where applicable.

Prompts and model outputs are hidden by default. They can contain large or
sensitive payloads, so enable previews only while diagnosing model behavior:

```bash
APP_LOG_LLM_PROMPTS=true \
APP_LOG_LLM_OUTPUTS=true \
APP_LOG_PREVIEW_CHARS=3000 \
uv run python -m evals.asset_snapshot.run \
  --dataset stock_snapshot_v1_peer_landscape_v2 \
  --case ma_payment_network_001
```

Generation-client logs use `llm.generate.*`; semantic judge-client logs use
`eval.judge.llm.*`. This makes it possible to distinguish the model being
evaluated from the model grading its output.

## Common commands

Validate dataset structure without invoking a model:

```bash
uv run python -m evals.asset_snapshot.run --validate-only
```

Run approved cases with deterministic and semantic graders:

```bash
uv run python -m evals.asset_snapshot.run --dataset stock_snapshot_v1_peer_landscape_v2
```

Run only deterministic graders:

```bash
uv run python -m evals.asset_snapshot.run \
  --dataset stock_snapshot_v1_peer_landscape_v2 \
  --deterministic-only
```

Explore pending cases explicitly, without treating the report as a baseline:

```bash
uv run python -m evals.asset_snapshot.run \
  --dataset stock_snapshot_v1_peer_landscape_v2 \
  --include-pending
```

Run an arbitrary subset by repeating `--case`. Cases execute once in dataset
order, even when an ID is repeated on the command line:

```bash
uv run python -m evals.asset_snapshot.run \
  --dataset stock_snapshot_v1_peer_landscape_v2 \
  --case ma_payment_network_001 \
  --case jpm_bank_001 \
  --case cloudx_saas_001
```

Do not run semantic evaluation against the generated v1 dataset until its cases
have been manually reviewed and changed to `review_status: "approved"`.
