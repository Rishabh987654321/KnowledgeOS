"""Many people at once, with made-up models: make load. Uses the test database.

Looks for mixed-up data, lost or double-counted questions and errors of ours. The times are only
about this computer.
"""

import asyncio
import json
import math
import os
import random
import socket
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import httpx  # noqa: E402
from conftest import TEST_DATABASE, URL_NAMES, alembic  # noqa: E402
from dotenv import dotenv_values  # noqa: E402
from knowledgeos_common.scanner import NoScanner  # noqa: E402
from knowledgeos_common.storage import open_storage  # noqa: E402
from knowledgeos_db import create_engine, create_session_factory  # noqa: E402
from server import PER_ORGANIZATION, PER_PERSON, SlowEmbeddings  # noqa: E402
from sqlalchemy import make_url, text  # noqa: E402
from support import (  # noqa: E402
    ROOT,
    Org,
    Person,
    create_collection,
    create_org,
    local_keys,
    storage_settings,
    upload_document,
)
from worker.ingest import Tools  # noqa: E402
from worker.queue import PostgresJobQueue  # noqa: E402
from worker.runner import take_jobs  # noqa: E402

ORGANIZATIONS = 15
SECONDS = 30
EXPECTED = {200, 201, 429}


class Tally:
    def __init__(self) -> None:
        self.times: dict[str, list[float]] = defaultdict(list)
        self.statuses: Counter[int] = Counter()
        self.answered: Counter[str] = Counter()
        self.refused: Counter[str] = Counter()
        self.problems: list[str] = []


def code_word(number: int) -> str:
    return f"falcon{number:03d}"


async def work(org: Org, person: Person, number: int, tally: Tally, until: float) -> None:
    """One person clicking around and asking, with short pauses."""

    async def timed(what: str, method: str, path: str, **request: Any) -> httpx.Response:
        started = time.perf_counter()
        response = await person.call(method, f"{org.path}{path}", **request)
        tally.times[what].append(time.perf_counter() - started)
        tally.statuses[response.status_code] += 1
        if response.status_code not in EXPECTED:
            tally.problems.append(f"{what}: {response.status_code} {response.text[:200]}")
        for other in range(ORGANIZATIONS):
            if other != number and code_word(other) in response.text:
                tally.problems.append(f"{what}: {org.slug} saw the data of organization {other}")
        return response

    chat = (await timed("new chat", "POST", "/conversations")).json()["id"]
    while time.monotonic() < until:
        await asyncio.sleep(random.uniform(0.1, 0.6))
        what = random.choice(("dashboard", "documents", "collections", "chats", "ask", "ask"))
        if what != "ask":
            await timed(what, "GET", f"/{'conversations' if what == 'chats' else what}")
            continue
        answer = await timed(
            "ask",
            "POST",
            f"/conversations/{chat}/messages/stream",
            json={
                "client_message_id": str(uuid4()),
                "message": "What is the code word of our organization?",
            },
        )
        if answer.status_code == 429 or "quota_exceeded" in answer.text:
            tally.refused[org.slug] += 1
            tally.times["ask, refused"].append(tally.times["ask"].pop())
        elif code_word(number) in answer.text:
            tally.answered[org.slug] += 1
        else:
            tally.problems.append(f"ask: no answer for {org.slug}: {answer.text[-300:]}")


async def wait_for(address: str) -> None:
    async with httpx.AsyncClient() as client, asyncio.timeout(30):
        while True:
            try:
                if (await client.get(f"{address}/health/ready")).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.2)


async def main() -> int:
    urls = {
        name: make_url(str(dotenv_values(ROOT / ".env")[name]))
        .set(database=TEST_DATABASE)
        .render_as_string(hide_password=False)
        for name in URL_NAMES
    }
    alembic(urls, "upgrade", "head")
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    address = f"http://127.0.0.1:{port}/api/v1"
    server = await asyncio.create_subprocess_exec(
        *(sys.executable, "-m", "uvicorn", "server:create", "--factory", "--port", str(port)),
        env=os.environ
        | urls
        | {"PYTHONPATH": f"{HERE}:{HERE.parent}", "TEST_KEYS": json.dumps(await local_keys())},
        stderr=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        cwd=ROOT,
    )
    owner = create_engine(urls["MIGRATION_DATABASE_URL"])
    worker = create_engine(urls["WORKER_DATABASE_URL"])
    tally = Tally()

    async def clean() -> None:
        async with owner.begin() as connection:
            await connection.execute(
                text("TRUNCATE users, organizations, provider_daily_usage CASCADE")
            )

    try:
        await clean()
        await wait_for(address)
        limits = httpx.Limits(max_connections=200)
        async with (
            httpx.AsyncClient(base_url=address, timeout=60, limits=limits) as client,
            open_storage(storage_settings()) as storage,
        ):
            sessions = create_session_factory(worker)
            tools = Tools(sessions, storage, SlowEmbeddings(), NoScanner())
            queue = PostgresJobQueue(sessions)
            workers = [asyncio.create_task(take_jobs(tools, queue)) for _ in range(2)]
            names = [f"load-{number:03d}" for number in range(ORGANIZATIONS)]
            orgs = await asyncio.gather(*(create_org(client, name) for name in names))
            started = time.perf_counter()

            async def fill(org: Org, number: int) -> None:
                collection = await create_collection(org)
                fact = f"# Code words\n\nThe code word of our organization is {code_word(number)}."
                for name in ("code.md", "copy.md"):
                    await upload_document(
                        org, org["member"], collection, filename=name, content=fact.encode()
                    )
                while True:
                    response = await org["member"].call("GET", f"{org.path}/dashboard", expect=200)
                    if response.json()["documents"]["ready"] == 2:
                        return
                    await asyncio.sleep(0.5)

            async with asyncio.timeout(120):
                await asyncio.gather(*(fill(org, n) for n, org in enumerate(orgs)))
            indexed = time.perf_counter() - started
            until = time.monotonic() + SECONDS
            await asyncio.gather(
                *(
                    work(org, person, number, tally, until)
                    for number, org in enumerate(orgs)
                    for person in org.people.values()
                )
            )
            for org in orgs:
                usage = await org["owner"].call("GET", f"{org.path}/usage", expect=200)
                used = usage.json()["questions_today"]["used"]
                if used != tally.answered[org.slug] or used > PER_ORGANIZATION:
                    tally.problems.append(
                        f"{org.slug}: counted {used}, answered {tally.answered[org.slug]}"
                    )
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
    finally:
        if server.returncode is None:
            server.terminate()
        await server.wait()
        await clean()
        await owner.dispose()
        await worker.dispose()
    requests = sum(tally.statuses.values())
    print(f"{ORGANIZATIONS * 4} people, {requests} requests in {SECONDS} s", dict(tally.statuses))
    print(f"{ORGANIZATIONS * 2} documents indexed in {indexed:.1f} s")
    print(
        f"{sum(tally.answered.values())} answers, {sum(tally.refused.values())} refused by the"
        f" limits of {PER_PERSON} a person and {PER_ORGANIZATION} an organization"
    )
    for what, times in sorted(tally.times.items()):
        ordered = sorted(times)
        p95 = ordered[math.ceil(len(ordered) * 0.95) - 1]
        speed = {"p50_ms": statistics.median(ordered) * 1000, "p95_ms": p95 * 1000}
        print(f"  {what:<12}", json.dumps({name: round(value) for name, value in speed.items()}))
    print("problems:", len(tally.problems))
    for problem, times_seen in Counter(tally.problems).most_common(10):
        print(f"  {times_seen}x {problem}")
    return int(bool(tally.problems))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
