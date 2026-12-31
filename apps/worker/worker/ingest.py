"""One document version, from stored file to searchable chunks.

Every step can be repeated, because a worker can die at any point. Nothing is visible to search
until the last step, which does everything in one transaction.
"""

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from knowledgeos_common.scanner import Scanner
from knowledgeos_common.storage import ObjectMissingError, Storage, normalized_key
from knowledgeos_common.titles import title_from_filename
from knowledgeos_common.tracing import Trace, traced
from knowledgeos_db.models import Chunk, Document, DocumentVersion, ParentSection, UsageEvent
from knowledgeos_db.session import SessionFactory, tenant_session
from knowledgeos_db.usage import add_provider_usage
from knowledgeos_rag.blocks import DocumentError
from knowledgeos_rag.chunking import Section, chunk_document
from knowledgeos_rag.embeddings import EmbeddingProvider
from knowledgeos_rag.sandbox import MEMORY_BYTES, TIMEOUT_SECONDS, parse_safely
from knowledgeos_rag.tokens import count_tokens
from sqlalchemy import delete, exists, insert, select, update

from worker.queue import Job, enter_stage, finish, holding, set_version_status

INSERT_BATCH = 200


@dataclass(frozen=True)
class Tools:
    sessions: SessionFactory
    storage: Storage
    embeddings: EmbeddingProvider
    scanner: Scanner
    parser_memory_bytes: int = MEMORY_BYTES
    parser_timeout: float = TIMEOUT_SECONDS


async def ingest(tools: Tools, job: Job) -> None:
    assert job.version_id  # noqa: S101 -- only a delete has none
    async with holding(tools.sessions, job) as session:
        version = (
            await session.execute(
                select(
                    DocumentVersion.storage_key,
                    DocumentVersion.mime_type,
                    DocumentVersion.content_hash,
                )
                .join(
                    Document,
                    (Document.tenant_id == DocumentVersion.tenant_id)
                    & (Document.id == DocumentVersion.document_id),
                )
                .where(
                    DocumentVersion.tenant_id == job.tenant_id,
                    DocumentVersion.id == job.version_id,
                    Document.deleted_at.is_(None),
                )
            )
        ).one_or_none()
        if version is None:
            raise DocumentError("document_deleted")
        await set_version_status(session, job, "processing")

    async with _stage(tools, job, "validate"):
        content = await _load(tools.storage, version.storage_key, version.content_hash)

    async with _stage(tools, job, "scan"):
        if not await tools.scanner.is_clean(content):
            raise DocumentError("malware_found")

    async with _stage(tools, job, "parse"):
        parsed = await parse_safely(
            version.mime_type,
            content,
            timeout=tools.parser_timeout,
            memory_bytes=tools.parser_memory_bytes,
        )
        await tools.storage.write(
            normalized_key(job.tenant_id, job.document_id, job.version_id),
            json.dumps(parsed.to_json(), ensure_ascii=False).encode(),
            content_type="application/json",
        )

    async with _stage(tools, job, "chunk"):
        sections = await asyncio.to_thread(chunk_document, parsed)

    async with _stage(tools, job, "embed") as trace:
        texts = [section.embedding_text(chunk) for section in sections for chunk in section.chunks]
        trace.add(model=tools.embeddings.model, count=len(texts))
        vectors = await tools.embeddings.embed(texts)
        await _count_tokens(tools, job, texts)

    async with _stage(tools, job, "index"):
        await _activate(tools, job, sections, vectors, parsed.page_count)


@asynccontextmanager
async def _stage(tools: Tools, job: Job, name: str) -> AsyncIterator[Trace]:
    """Shown to people while it runs, and timed."""
    with traced(name) as trace:
        await enter_stage(tools.sessions, job, name)
        yield trace


async def _count_tokens(tools: Tools, job: Job, texts: list[str]) -> None:
    """Uploads and questions share one free allowance. Every attempt counts, as it was spent."""
    tokens = sum(await asyncio.to_thread(count_tokens, texts))
    provider, model = tools.embeddings.provider, tools.embeddings.model
    async with tenant_session(tools.sessions, tenant_id=job.tenant_id) as session:
        await session.execute(
            # inline: don't ask for the new ID, because this role may not read the table.
            insert(UsageEvent)
            .inline()
            .values(
                tenant_id=job.tenant_id,
                kind="embedding",
                provider=provider,
                model=model,
                input_tokens=tokens,
            )
        )
        await add_provider_usage(session, provider, model, tokens=tokens)


async def _load(storage: Storage, key: str, content_hash: str | None) -> bytes:
    try:
        found = await storage.head(key)
        content = await storage.read(key, etag=found.etag)
    except ObjectMissingError as exc:
        raise DocumentError("file_missing") from exc
    if hashlib.sha256(content).hexdigest() != content_hash:
        raise DocumentError("file_changed")
    return content


async def _activate(
    tools: Tools,
    job: Job,
    sections: list[Section],
    vectors: list[list[float]],
    page_count: int | None,
) -> None:
    """Replace the version's chunks, mark it ready and make it the active one, all or nothing."""
    section_rows: list[dict[str, Any]] = []
    chunk_rows: list[dict[str, Any]] = []
    remaining = iter(vectors)
    for section_index, section in enumerate(sections):
        section_id = uuid4()
        section_rows.append(
            {
                "id": section_id,
                "tenant_id": job.tenant_id,
                "version_id": job.version_id,
                "section_index": section_index,
                "section_path": list(section.path),
                "page_start": section.page_start,
                "page_end": section.page_end,
                "content": section.content,
                "token_count": section.token_count,
            }
        )
        for chunk in section.chunks:
            chunk_rows.append(
                {
                    "tenant_id": job.tenant_id,
                    "version_id": job.version_id,
                    "parent_section_id": section_id,
                    "chunk_index": len(chunk_rows),
                    "heading": chunk.heading,
                    "page_start": chunk.page_start,
                    "page_end": chunk.page_end,
                    "content": chunk.content,
                    "token_count": chunk.token_count,
                    "embedding": next(remaining),
                    "embedding_model": tools.embeddings.model,
                }
            )

    async with holding(tools.sessions, job) as session:
        document = await session.scalar(
            select(Document)
            .where(
                Document.tenant_id == job.tenant_id,
                Document.id == job.document_id,
                Document.deleted_at.is_(None),
            )
            .with_for_update()
        )
        if document is None:
            raise DocumentError("document_deleted")
        await session.execute(
            delete(ParentSection).where(  # its chunks go with it
                ParentSection.tenant_id == job.tenant_id,
                ParentSection.version_id == job.version_id,
            )
        )
        await session.execute(insert(ParentSection), section_rows)
        for start in range(0, len(chunk_rows), INSERT_BATCH):
            await session.execute(insert(Chunk), chunk_rows[start : start + INSERT_BATCH])
        version = (
            await session.execute(
                update(DocumentVersion)
                .where(
                    DocumentVersion.tenant_id == job.tenant_id,
                    DocumentVersion.id == job.version_id,
                )
                .values(status="ready", error_code=None, page_count=page_count)
                .returning(DocumentVersion.version_number, DocumentVersion.original_filename)
            )
        ).one()
        # A slow older version must not replace a newer one, and processing a version again must
        # not undo someone's choice of which one is active.
        newest = not await session.scalar(
            select(
                exists().where(
                    DocumentVersion.tenant_id == job.tenant_id,
                    DocumentVersion.document_id == job.document_id,
                    DocumentVersion.status == "ready",
                    DocumentVersion.version_number > version.version_number,
                )
            )
        )
        if document.current_version_id is None or (newest and job.kind == "ingest"):
            document.current_version_id = job.version_id
            document.title = title_from_filename(version.original_filename)
        await finish(session, job)
