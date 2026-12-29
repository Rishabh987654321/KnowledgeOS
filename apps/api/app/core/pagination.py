"""Keyset pagination on (created_at, id), oldest first. The cursor is opaque to clients."""

import base64
import binascii
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Query
from pydantic import BaseModel

from app.core.errors import ApiError


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None


@dataclass(frozen=True)
class PageRequest:
    limit: int
    after: tuple[datetime, UUID] | None


def encode_cursor(created_at: datetime, row_id: UUID) -> str:
    return base64.urlsafe_b64encode(f"{created_at.isoformat()}|{row_id}".encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        created_at, row_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        moment = datetime.fromisoformat(created_at)
        if moment.tzinfo is None:
            raise ValueError
        return moment, UUID(row_id)
    except (ValueError, binascii.Error) as exc:
        raise ApiError(422, "validation_error", "The cursor is not valid") from exc


def page_request(
    limit: Annotated[int, Query(ge=1, le=100)] = 20, cursor: str | None = None
) -> PageRequest:
    return PageRequest(limit=limit, after=decode_cursor(cursor) if cursor else None)


Paging = Annotated[PageRequest, Depends(page_request)]


def to_page[R, T: BaseModel](
    rows: list[R], page: PageRequest, *, item: type[T], key: tuple[str, str]
) -> Page[T]:
    """`rows` holds up to limit + 1 rows; the extra one only says that there is a next page."""
    shown = rows[: page.limit]
    more = len(rows) > page.limit
    last = shown[-1] if shown else None
    return Page[item](  # type: ignore[valid-type]
        items=[item.model_validate(row, from_attributes=True) for row in shown],
        next_cursor=encode_cursor(getattr(last, key[0]), getattr(last, key[1])) if more else None,
    )
