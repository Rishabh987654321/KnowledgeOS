"""Backs up the local database and the files its documents own, and restores them somewhere else.

    make backup                                   into backups/<time>/
    make restore FROM=backups/<time> DATABASE=... BUCKET=...

A backup holds everybody's documents and addresses: keep it private. Restoring never overwrites: the
database must not exist yet, and the bucket must be empty.
"""

import argparse
import asyncio
import hashlib
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from botocore.exceptions import ClientError
from knowledgeos_common.storage import (
    ObjectMissingError,
    S3Storage,
    StorageSettings,
    normalized_key,
    s3_client,
)

ROOT = Path(__file__).resolve().parent.parent
DUMP, MANIFEST = "database.dump", "manifest.json"
NAME = re.compile(r"[a-z][a-z0-9_-]{2,40}")
AT_ONCE = 8


def in_database(*command: str, given: bytes | None = None) -> bytes:
    """Runs a PostgreSQL tool inside its own container, as the administrator."""
    done = subprocess.run(  # noqa: S603
        ["docker", "compose", "exec", "-T", "db", *command],  # noqa: S607
        cwd=ROOT,
        input=given,
        capture_output=True,
        check=False,
    )
    if done.returncode:
        raise SystemExit(f"{command[0]} failed: {done.stderr.decode()[-500:]}")
    return done.stdout


def query(database: str, sql: str) -> list[Any]:
    """The rows as JSON objects."""
    found = in_database(
        *("psql", "-U", "postgres", "-d", database, "-v", "ON_ERROR_STOP=1", "-Atc"),
        f"SELECT coalesce(json_agg(r), '[]') FROM ({sql}) r",  # noqa: S608 -- only our own SQL
    )
    rows: list[Any] = json.loads(found)
    return rows


def count_rows(database: str) -> dict[str, int]:
    tables = query(database, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    return {
        name: query(database, f'SELECT count(*) AS n FROM "{name}"')[0]["n"]  # noqa: S608
        for name in sorted(row["tablename"] for row in tables)
    }


def owned_files(database: str) -> dict[str, str]:
    """Key and type of each file that a document owns. An unfinished upload has none yet."""
    files = {}
    for row in query(
        database,
        "SELECT tenant_id, document_id, id, storage_key, mime_type, status FROM document_versions"
        " WHERE status <> 'pending_upload'",
    ):
        files[row["storage_key"]] = row["mime_type"]
        if row["status"] == "ready":
            ids = (UUID(row[name]) for name in ("tenant_id", "document_id", "id"))
            files[normalized_key(*ids)] = "application/json"
    return files


async def each(items: Any, work: Any) -> None:
    free = asyncio.Semaphore(AT_ONCE)

    async def one(item: Any) -> None:
        async with free:
            await work(item)

    async with asyncio.TaskGroup() as group:
        for item in items:
            group.create_task(one(item))


async def create(database: str, bucket: str, settings: StorageSettings, target: Path) -> Path:
    folder = target / datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    unfinished = folder.with_name(f"{folder.name}.unfinished")
    unfinished.mkdir(parents=True, mode=0o700)
    (unfinished / "files").mkdir()
    # The database first: a file added later has no row in it, which does no harm.
    dump = in_database("pg_dump", "-U", "postgres", "-Fc", database)
    (unfinished / DUMP).write_bytes(dump)
    files = await asyncio.to_thread(owned_files, database)
    saved: dict[str, dict[str, str]] = {}
    missing: list[str] = []
    async with s3_client(settings) as client:
        storage = S3Storage(client, bucket)

        async def save(key: str) -> None:
            try:
                content = await storage.read(key, etag=(await storage.head(key)).etag)
            except ObjectMissingError:
                missing.append(key)
                return
            digest = hashlib.sha256(content).hexdigest()
            (unfinished / "files" / digest).write_bytes(content)  # equal files are kept once
            saved[key] = {"sha256": digest, "type": files[key]}

        await each(files, save)
    manifest = {
        "database": database,
        "database_sha256": hashlib.sha256(dump).hexdigest(),
        "rows": await asyncio.to_thread(count_rows, database),
        "files": dict(sorted(saved.items())),
        "missing": sorted(missing),
    }
    (unfinished / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n")
    unfinished.rename(folder)  # only a whole backup gets the real name
    print(f"{folder}: {sum(manifest['rows'].values())} rows, {len(saved)} files")
    if missing:
        print(f"{len(missing)} files are gone from storage: see {MANIFEST}")
    return folder


async def restore(folder: Path, database: str, bucket: str, settings: StorageSettings) -> None:
    manifest = json.loads((folder / MANIFEST).read_text())
    dump = (folder / DUMP).read_bytes()
    if hashlib.sha256(dump).hexdigest() != manifest["database_sha256"]:
        raise SystemExit("The database file is damaged")
    names = query("postgres", "SELECT datname FROM pg_database")
    if database in {row["datname"] for row in names}:
        raise SystemExit(f"The database {database} already exists, and nothing is overwritten")
    async with s3_client(settings) as client:
        try:
            await client.create_bucket(Bucket=bucket)
        except ClientError as exc:
            taken = ("BucketAlreadyOwnedByYou", "BucketAlreadyExists")
            if exc.response["Error"]["Code"] not in taken:
                raise
        if (await client.list_objects_v2(Bucket=bucket, MaxKeys=1)).get("Contents"):
            raise SystemExit(f"The bucket {bucket} isn't empty, and nothing is overwritten")
        in_database("createdb", "-U", "postgres", database)
        setup = ("psql", "-U", "postgres", "-q", "-d", database, "-v", "ON_ERROR_STOP=1")
        in_database(*setup, "-f", "/bootstrap.sql")
        # One transaction: after an error nothing is left half restored.
        options = ("--exit-on-error", "--single-transaction")
        in_database("pg_restore", "-U", "postgres", *options, "-d", database, given=dump)
        storage = S3Storage(client, bucket)

        async def load(item: tuple[str, dict[str, str]]) -> None:
            key, found = item
            content = (folder / "files" / found["sha256"]).read_bytes()
            if hashlib.sha256(content).hexdigest() != found["sha256"]:
                raise SystemExit(f"A file is damaged: {found['sha256']}")
            await storage.write(key, content, content_type=found["type"])

        await each(manifest["files"].items(), load)
    rows = await asyncio.to_thread(count_rows, database)
    if differs := {name for name, count in manifest["rows"].items() if rows.get(name) != count}:
        # People may have been working between the dump and the count.
        print("row counts differ from the backup's own list:", ", ".join(sorted(differs)))
    print(f"{database} and {bucket}: {sum(rows.values())} rows, {len(manifest['files'])} files")


def name(value: str) -> str:
    if not NAME.fullmatch(value):
        raise argparse.ArgumentTypeError("use small letters, digits, - and _")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    creating = commands.add_parser("create")
    creating.add_argument("--database", type=name, default="knowledgeos")
    creating.add_argument("--to", type=Path, default=ROOT / "backups")
    restoring = commands.add_parser("restore")
    restoring.add_argument("folder", type=Path)
    restoring.add_argument("--database", type=name, required=True)
    for command in (creating, restoring):
        command.add_argument("--bucket", type=name, required=command is restoring)
    args = parser.parse_args()
    settings = StorageSettings(_env_file=ROOT / ".env")  # type: ignore[call-arg]
    if args.command == "create":
        work = create(args.database, args.bucket or settings.s3_bucket, settings, args.to)
        asyncio.run(work)
    else:
        asyncio.run(restore(args.folder, args.database, args.bucket, settings))


if __name__ == "__main__":
    sys.exit(main())
