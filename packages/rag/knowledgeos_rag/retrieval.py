"""What a search returns, and how two rankings become one. The SQL lives in the API."""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

RRF_K = 60


@dataclass(frozen=True)
class Candidate:
    """A chunk this person may read, with the section around it."""

    chunk_id: UUID
    section_id: UUID
    document_id: UUID
    version_id: UUID
    title: str
    heading: str | None
    page_start: int | None
    page_end: int | None
    content: str
    section_content: str
    section_page_start: int | None
    section_page_end: int | None

    @property
    def search_text(self) -> str:
        return "\n".join(filter(None, (self.heading, self.content)))


def fuse(*rankings: Sequence[UUID]) -> list[UUID]:
    """Reciprocal rank fusion: being near the top of either list counts, in both counts more."""
    scores: dict[UUID, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0) + 1 / (RRF_K + rank)
    return sorted(scores, key=lambda item: -scores[item])
