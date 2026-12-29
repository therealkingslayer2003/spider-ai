"""Prompt that reads a cited passage again and says what a sentence's figures are."""

FIGURE_PROMPT_VERSION = "sec-figure-v1"

_FIGURES = """\
A sentence was written from the passages below. Check whether it describes its \
figures as the passages do.

1. quote: copy the words or the table row that print the sentence's main figures.
2. figure_is: in one short line, what the passage says those figures are: of whom or \
of which part of the company, what is measured, and for which period.
3. difference: compare that with the sentence.
other_subject: the figure belongs to another part, customer, product or total than the \
sentence says
other_measure: it measures something else, such as an increase instead of an amount, \
or the sentence ties it to a claim the passage does not make about it
other_period: it is for another quarter, year or length of time
none: the sentence says the same. Other words, a rounded number, or a detail left out \
that changes nothing are fine.

Passages:
{passages}

Sentence: {sentence}"""


def build_figure_prompt(sentence: str, passages: str) -> str:
    return _FIGURES.format(sentence=sentence, passages=passages)
