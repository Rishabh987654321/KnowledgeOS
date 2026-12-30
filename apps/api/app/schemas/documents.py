import unicodedata
from datetime import datetime
from pathlib import PurePosixPath
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.core.access import Access
from app.core.roles import Role

Visibility = Literal["org", "private"]
VersionStatus = Literal["pending_upload", "queued", "processing", "ready", "failed"]
CollectionName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


def clean_filename(value: str) -> str:
    """Kept only to show to people. It never becomes part of a storage key or a path."""
    name = PurePosixPath(value.replace("\\", "/")).name
    # Drops control and invisible characters, such as those that make "fdp.exe" read "exe.pdf".
    name = "".join(c for c in name if unicodedata.category(c) not in ("Cc", "Cf", "Cs")).strip()
    if not name or not PurePosixPath(name).stem.strip("."):
        raise ValueError("The file needs a name")
    return name


Filename = Annotated[
    str, StringConstraints(min_length=1, max_length=255), AfterValidator(clean_filename)
]


class CollectionCreate(BaseModel):
    name: CollectionName
    description: Description | None = None
    visibility: Visibility = "org"


class CollectionUpdate(BaseModel):
    """Only the fields that are sent change."""

    name: CollectionName | None = None
    description: Description | None = None
    visibility: Visibility | None = None


class CollectionOut(BaseModel):
    id: UUID
    name: str
    description: str | None
    visibility: Visibility
    access: Access
    created_at: datetime


class CollectionListItem(CollectionOut):
    document_count: int


class PrivateCollectionOut(BaseModel):
    id: UUID
    name: str
    created_by_email: str
    access: Access | None = Field(description="The caller's own access, if any.")
    created_at: datetime


class CollectionMemberOut(BaseModel):
    user_id: UUID
    email: str
    role: Role
    access_level: Access


class CollectionMemberPut(BaseModel):
    access_level: Access


class ReplacementStart(BaseModel):
    filename: Filename
    size_bytes: int = Field(ge=1)


class UploadStart(ReplacementStart):
    collection_id: UUID


class UploadStarted(BaseModel):
    document_id: UUID
    version_id: UUID
    upload_url: str
    headers: dict[str, str] = Field(description="Send exactly these with the PUT.")
    expires_at: datetime


class ActiveVersion(BaseModel):
    version_id: UUID


Stage = Literal["validate", "scan", "parse", "chunk", "embed", "index"]
DeleteStage = Literal["citations", "files", "rows"]


class JobOut(BaseModel):
    id: UUID
    document_id: UUID
    version_id: UUID | None
    kind: Literal["ingest", "reindex", "delete"]
    status: Literal["queued", "running", "succeeded", "dead"]
    stage: Stage | DeleteStage | None
    attempt_count: int
    last_error_code: str | None


class VersionOut(BaseModel):
    id: UUID
    version_number: int
    original_filename: str
    mime_type: str
    size_bytes: int
    page_count: int | None
    status: VersionStatus
    error_code: str | None
    created_at: datetime
    is_current: bool


class LatestVersion(BaseModel):
    id: UUID
    version_number: int
    original_filename: str
    mime_type: str
    size_bytes: int
    page_count: int | None
    status: VersionStatus
    error_code: str | None
    job_id: UUID | None
    stage: Stage | None = Field(description="What the worker is doing, while it is processing.")


class Reindex(BaseModel):
    """The active version is being processed again, or that failed. It works all the same."""

    job_id: UUID
    failed: bool


class DocumentOut(BaseModel):
    id: UUID
    title: str
    collection_id: UUID
    collection_name: str
    created_at: datetime
    current_version_id: UUID | None
    latest_version: LatestVersion
    reindex: Reindex | None
    access: Access
    can_delete: bool


class DownloadUrl(BaseModel):
    url: str
    expires_at: datetime
