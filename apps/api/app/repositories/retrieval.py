"""Search. The access rules are inside the SQL, so a forbidden chunk is never read at all."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from knowledgeos_rag.retrieval import Candidate, fuse
from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncSession

# Equal results are ordered by title and position: IDs are random, so the same documents uploaded
# again would give another order.

# Shared by every query here. `:collection_ids` can only narrow it, never widen it.
ALLOWED = """
WITH allowed AS (
  SELECT d.current_version_id AS version_id, d.id AS document_id, d.title
  FROM documents d
  JOIN collections c ON c.tenant_id = d.tenant_id AND c.id = d.collection_id
  WHERE d.tenant_id = :tenant_id AND d.deleted_at IS NULL AND d.current_version_id IS NOT NULL
    AND (CAST(:collection_ids AS uuid[]) IS NULL OR c.id = ANY(CAST(:collection_ids AS uuid[])))
    AND (c.visibility = 'org' OR EXISTS (
      SELECT 1 FROM collection_members cm
      WHERE cm.tenant_id = c.tenant_id AND cm.collection_id = c.id AND cm.user_id = :user_id))
)
"""

VECTOR = text(
    ALLOWED
    + """
SELECT ch.id FROM chunks ch JOIN allowed a ON a.version_id = ch.version_id
WHERE ch.tenant_id = :tenant_id AND ch.embedding_model = :embedding_model
ORDER BY ch.embedding <=> CAST(:query_embedding AS vector), a.title, ch.chunk_index, ch.id
LIMIT :limit
"""
)

# Matches any term, not all of them: a whole question rarely has every word in one chunk.
KEYWORD = text(
    ALLOWED
    + """
, q AS (
  SELECT CAST(replace(CAST(plainto_tsquery('english', :query) AS text), '&', '|') AS tsquery) AS tsq
)
SELECT ch.id FROM chunks ch JOIN allowed a ON a.version_id = ch.version_id CROSS JOIN q
WHERE ch.tenant_id = :tenant_id AND ch.search_vector @@ q.tsq
ORDER BY ts_rank_cd(ch.search_vector, q.tsq) DESC, a.title, ch.chunk_index, ch.id
LIMIT :limit
"""
)

LOAD = text(
    ALLOWED
    + """
SELECT ch.id AS chunk_id, p.id AS section_id, a.document_id, a.version_id, a.title, ch.heading,
       ch.page_start, ch.page_end, ch.content, p.content AS section_content,
       p.page_start AS section_page_start, p.page_end AS section_page_end, p.section_path
FROM chunks ch JOIN allowed a ON a.version_id = ch.version_id
JOIN parent_sections p ON p.tenant_id = ch.tenant_id AND p.version_id = ch.version_id
  AND p.id = ch.parent_section_id
WHERE ch.tenant_id = :tenant_id AND ch.id = ANY(CAST(:chunk_ids AS uuid[]))
"""
)


# The first headings of the newest documents.
HEADINGS = text(
    ALLOWED
    + """
, newest AS (
  SELECT a.version_id, a.title, d.created_at FROM allowed a
  JOIN documents d ON d.tenant_id = :tenant_id AND d.id = a.document_id
  ORDER BY d.created_at DESC, d.id LIMIT 8
)
SELECT n.title, p.section_path[array_upper(p.section_path, 1)] AS heading
FROM newest n JOIN parent_sections p ON p.version_id = n.version_id
WHERE p.tenant_id = :tenant_id AND p.section_index < 20 AND cardinality(p.section_path) > 0
ORDER BY n.created_at DESC, n.title, p.section_index
"""
)


async def headings(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, collection_id: UUID | None
) -> Sequence[Row[Any]]:
    who = {
        "tenant_id": tenant_id,
        "user_id": user_id,
        "collection_ids": [collection_id] if collection_id else None,
    }
    return (await session.execute(HEADINGS, who)).all()


async def search(
    session: AsyncSession,
    tenant_id: UUID,
    user_id: UUID,
    *,
    queries: Sequence[str],
    embeddings: Sequence[Sequence[float]] | None,
    embedding_model: str,
    collection_ids: Sequence[UUID] | None = None,
    keywords: bool = True,
    each: int = 40,
    keep: int = 25,
) -> list[Candidate]:
    """Best first. Several queries are ways to ask the same thing: what most of them find wins.

    Without embeddings it searches by keyword only.
    """
    who = {
        "tenant_id": tenant_id,
        "user_id": user_id,
        "collection_ids": None if collection_ids is None else list(collection_ids),
    }
    rankings = []
    for embedding in embeddings or ():
        found = await session.scalars(
            VECTOR,
            {
                **who,
                "embedding_model": embedding_model,
                "query_embedding": str(list(embedding)),
                "limit": each,
            },
        )
        rankings.append(found.all())
    for query in queries if keywords else ():
        found = await session.scalars(KEYWORD, {**who, "query": query, "limit": each})
        rankings.append(found.all())
    best = fuse(*rankings)[:keep]
    if not best:
        return []
    rows = await session.execute(LOAD, {**who, "chunk_ids": best})
    loaded = {row.chunk_id: Candidate(**row._mapping) for row in rows}
    return [loaded[chunk_id] for chunk_id in best if chunk_id in loaded]
