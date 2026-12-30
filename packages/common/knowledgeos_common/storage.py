"""Private file storage over the S3 API: SeaweedFS locally, Cloudflare R2 when hosted.

Never call these inside a database transaction.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from urllib.parse import quote
from uuid import UUID

from aiobotocore.config import AioConfig
from aiobotocore.session import get_session
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import SecretStr

from knowledgeos_common.settings import CommonSettings


class StorageSettings(CommonSettings):
    s3_endpoint_url: str
    s3_bucket: str = "knowledgeos-documents"
    s3_access_key_id: SecretStr
    s3_secret_access_key: SecretStr


class StorageError(Exception):
    """Storage could not be reached or refused the request."""


class ObjectMissingError(StorageError):
    pass


class ObjectChangedError(StorageError):
    """The object is no longer the one that was checked."""


@dataclass(frozen=True)
class StoredObject:
    size: int
    etag: str


@dataclass(frozen=True)
class StoredFile:
    key: str
    modified: datetime


def version_prefix(tenant_id: UUID, document_id: UUID, version_id: UUID) -> str:
    """Keys use internal IDs only, never a filename or anything else a person typed."""
    return f"{tenant_id}/documents/{document_id}/versions/{version_id}"


def original_key(tenant_id: UUID, document_id: UUID, version_id: UUID) -> str:
    return f"{version_prefix(tenant_id, document_id, version_id)}/original"


def normalized_key(tenant_id: UUID, document_id: UUID, version_id: UUID) -> str:
    """The parsed text, so that splitting it differently later needs no new parsing."""
    return f"{version_prefix(tenant_id, document_id, version_id)}/normalized.json"


def upload_key(final_key: str) -> str:
    """Where the browser uploads to. Its link stays usable for a while, so the file is checked and
    then copied to its final key, which no upload link can reach."""
    return f"uploads/{final_key}"


class Storage(Protocol):
    async def upload_url(
        self, key: str, *, content_type: str, size: int, expires_in: int
    ) -> str: ...
    async def download_url(self, key: str, *, filename: str, expires_in: int) -> str: ...
    async def head(self, key: str) -> StoredObject: ...
    async def read(self, key: str, *, etag: str) -> bytes: ...
    async def write(self, key: str, content: bytes, *, content_type: str) -> None: ...
    async def copy(self, source: str, target: str, *, etag: str) -> None: ...
    async def delete(self, key: str) -> None: ...
    def list_files(self) -> AsyncIterator[list[StoredFile]]: ...


@asynccontextmanager
async def _errors() -> AsyncIterator[None]:
    try:
        yield
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code in ("404", "NoSuchKey", "NotFound"):
            raise ObjectMissingError from exc
        if code in ("412", "PreconditionFailed"):
            raise ObjectChangedError from exc
        raise StorageError(code) from exc
    except (BotoCoreError, OSError, TimeoutError) as exc:
        raise StorageError(type(exc).__name__) from exc


class S3Storage:
    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    async def upload_url(self, key: str, *, content_type: str, size: int, expires_in: int) -> str:
        """Size and type are part of the signature, so storage refuses anything else."""
        async with _errors():
            url: str = await self._client.generate_presigned_url(
                "put_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": key,
                    "ContentType": content_type,
                    "ContentLength": size,
                },
                ExpiresIn=expires_in,
            )
        return url

    async def download_url(self, key: str, *, filename: str, expires_in: int) -> str:
        """Always downloads. An uploaded file is never shown as a page on the storage origin."""
        async with _errors():
            url: str = await self._client.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": key,
                    "ResponseContentDisposition": f"attachment; filename*=UTF-8''{quote(filename)}",
                    "ResponseContentType": "application/octet-stream",
                },
                ExpiresIn=expires_in,
            )
        return url

    async def head(self, key: str) -> StoredObject:
        async with _errors():
            found = await self._client.head_object(Bucket=self._bucket, Key=key)
        return StoredObject(size=found["ContentLength"], etag=found["ETag"])

    async def read(self, key: str, *, etag: str) -> bytes:
        async with _errors():
            found = await self._client.get_object(Bucket=self._bucket, Key=key, IfMatch=etag)
            async with found["Body"] as body:
                content: bytes = await body.read()
        return content

    async def write(self, key: str, content: bytes, *, content_type: str) -> None:
        async with _errors():
            await self._client.put_object(
                Bucket=self._bucket, Key=key, Body=content, ContentType=content_type
            )

    async def copy(self, source: str, target: str, *, etag: str) -> None:
        async with _errors():
            await self._client.copy_object(
                Bucket=self._bucket,
                Key=target,
                CopySource={"Bucket": self._bucket, "Key": source},
                CopySourceIfMatch=etag,
            )

    async def delete(self, key: str) -> None:
        async with _errors():
            await self._client.delete_object(Bucket=self._bucket, Key=key)

    async def list_files(self) -> AsyncIterator[list[StoredFile]]:
        """Every file, a page at a time."""
        after: dict[str, str] = {}
        while True:
            async with _errors():
                page = await self._client.list_objects_v2(Bucket=self._bucket, **after)
            yield [StoredFile(f["Key"], f["LastModified"]) for f in page.get("Contents", [])]
            if not page.get("IsTruncated"):
                return
            after = {"ContinuationToken": page["NextContinuationToken"]}


@asynccontextmanager
async def s3_client(settings: StorageSettings) -> AsyncIterator[Any]:
    async with get_session().create_client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        region_name="auto",
        aws_access_key_id=settings.s3_access_key_id.get_secret_value(),
        aws_secret_access_key=settings.s3_secret_access_key.get_secret_value(),
        config=AioConfig(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            connect_timeout=5,
            read_timeout=30,
            retries={"max_attempts": 3, "mode": "standard"},
            # R2 and SeaweedFS don't need the newer default checksums.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    ) as client:
        yield client


@asynccontextmanager
async def open_storage(settings: StorageSettings) -> AsyncIterator[S3Storage]:
    async with s3_client(settings) as client:
        yield S3Storage(client, settings.s3_bucket)
