"""Help before a question is asked: how many are left today, and what could be asked."""

import re
from collections.abc import Iterable
from datetime import UTC, datetime, time, timedelta
from uuid import UUID

from app.core.config import ApiSettings
from app.core.dependencies import Workspace
from app.repositories import retrieval, usage
from app.schemas.conversations import QuestionsLeft, Suggestion

SUGGESTIONS = 4
LONGEST_HEADING = 70
NUMBERING = re.compile(r"^(\d+(\.\d+)*[.)]?|[ivx]+[.)]|[a-z][.)])\s+", re.IGNORECASE)
# Named by a program, or by a layout, and not by what they are about.
EMPTY_NAMES = re.compile(
    r"(sheet|table|page|slide|section|chapter|part|appendix)\s*[\divx]*"
    r"|(table of )?contents|introduction|overview|summary",
    re.IGNORECASE,
)


async def questions_left(workspace: Workspace, limits: ApiSettings) -> QuestionsLeft:
    mine, ours = await usage.chats_today(workspace.session, workspace.tenant_id, workspace.user.id)
    everyone = await usage.chats_today_everywhere(workspace.session)
    left = min(
        limits.max_chats_per_user_day - mine,
        limits.max_chats_per_tenant_day - ours,
        limits.max_chats_global_day - everyone,
    )
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    return QuestionsLeft(
        left=max(left, 0),
        limit=limits.max_chats_per_user_day,
        resets_at=datetime.combine(tomorrow, time(), UTC),
    )


async def suggestions(workspace: Workspace, collection_id: UUID | None) -> list[Suggestion]:
    """Made from headings, without a model, so they cost nothing and are always covered."""
    rows = await retrieval.headings(
        workspace.session, workspace.tenant_id, workspace.user.id, collection_id
    )
    return [
        Suggestion(question=text) for text in questions_from((r.title, r.heading) for r in rows)
    ]


def questions_from(found: Iterable[tuple[str, str]]) -> list[str]:
    """One from each document in turn, so that a long one doesn't fill the list."""
    by_title: dict[str, list[str]] = {}
    for title, heading in found:
        # The text of a document can hold anything. One short line is all that is taken from it.
        title, heading = " ".join(title.split()), NUMBERING.sub("", " ".join(heading.split()))
        if (
            3 < len(heading) <= LONGEST_HEADING
            and len(title) <= LONGEST_HEADING
            and heading.casefold() != title.casefold()
            and any(letter.isalpha() for letter in heading)
            and not EMPTY_NAMES.fullmatch(heading)
        ):
            question = f"What does \u201c{title}\u201d say about \u201c{heading}\u201d?"
            questions = by_title.setdefault(title, [])
            if question not in questions:
                questions.append(question)
    chosen: list[str] = []
    for place in range(SUGGESTIONS):
        chosen += [questions[place] for questions in by_title.values() if place < len(questions)]
    return chosen[:SUGGESTIONS]
