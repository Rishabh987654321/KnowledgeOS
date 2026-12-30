"""Checks an answer's citations. They must point to sources the model was really given."""

import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from typing import Literal

from knowledgeos_rag.context import NO_ANSWER

CitationStatus = Literal["verified", "unverified", "insufficient_evidence"]

NO_ANSWER_TEXT = "Your documents don't answer this."

# [S1], [S1, S2], [S1-S3] and the 【S1†L2】 form that some models fall back to.
_GROUP = re.compile(
    r"[\[【]\s*(S\d+(?:†[^\]】]*)?(?:\s*(?:[,;&]|and|[-\u2013\u2014])\s*S\d+(?:†[^\]】]*)?)*)\s*[\]】]",
    re.IGNORECASE,
)
_LABEL = re.compile(r"([-\u2013\u2014]?)\s*S(\d+)", re.IGNORECASE)

# Codes such as VPN-1042 or ISO27001. Models sometimes copy one wrong.
_CODE = re.compile(r"\b[A-Z]{2,}-?\d{2,}\b")
_HYPHENS = str.maketrans(dict.fromkeys("\u2010\u2011\u2012\u2013\u2212", "-"))


@dataclass(frozen=True)
class CheckedAnswer:
    text: str
    status: CitationStatus
    cited: list[str]  # in the order they first appear


def check_citations(
    answer: str, labels: Collection[str], given: str | None = None
) -> CheckedAnswer:
    """`verified` means every citation points to a source this person may read, and that every code
    in the answer is in what the model was `given`. It does not prove that the source supports the
    sentence: evaluation measures that."""
    said_no = NO_ANSWER in answer
    cited: list[str] = []
    unknown = False

    def rewrite(match: re.Match[str]) -> str:
        nonlocal unknown
        kept = []
        for label in _labels(match[1]):
            if label not in labels:
                unknown = True
                continue
            if label not in kept:
                kept.append(label)
            if label not in cited:
                cited.append(label)
        return "".join(f"[{label}]" for label in kept)

    text = _GROUP.sub(rewrite, answer.replace(NO_ANSWER, ""))
    text = re.sub(r"[ \t]+(?=[.,;:!?](?:\s|$))|[ \t]+$", "", text, flags=re.MULTILINE).strip()
    if said_no and not cited:
        return CheckedAnswer(NO_ANSWER_TEXT, "insufficient_evidence", [])
    if given is not None and not _codes(text) <= _codes(given):
        unknown = True
    return CheckedAnswer(text, "verified" if cited and not unknown else "unverified", cited)


def _codes(text: str) -> set[str]:
    return {code.replace("-", "") for code in _CODE.findall(text.translate(_HYPHENS))}


def check_partial(answer: str, labels: Collection[str]) -> CheckedAnswer:
    """For an answer that was stopped, perhaps in the middle of a citation."""
    return check_citations(re.sub(r"[\[【][^\]】]{0,40}$", "", answer), labels)


def _labels(group: str) -> Iterator[str]:
    last = 0
    for dash, digits in _LABEL.findall(re.sub(r"†[^,;&\]】]*", "", group)):
        number = int(digits)
        if dash and last < number <= last + 20:
            yield from (f"S{n}" for n in range(last + 1, number))
        yield f"S{number}"
        last = number
