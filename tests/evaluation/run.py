"""Measures search, and separately answers, on made-up documents: make eval, make eval-answers.

Uses the test database, so don't run it at the same time as the tests.
"""

import argparse
import asyncio
import json
import math
import statistics
import sys
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

from app.core.dependencies import CurrentUser, open_workspace  # noqa: E402
from app.core.errors import ApiError  # noqa: E402
from app.repositories.retrieval import search  # noqa: E402
from app.services.answering import (  # noqa: E402
    Answer,
    Asker,
    answer_reserved,
    embed_questions,
    rerank,
    reserve,
    search_queries,
)
from conftest import TEST_DATABASE, URL_NAMES, alembic  # noqa: E402
from corpus import CORPUS, may_read  # noqa: E402
from dotenv import dotenv_values  # noqa: E402
from knowledgeos_common.logging import configure_logging  # noqa: E402
from knowledgeos_common.scanner import NoScanner  # noqa: E402
from knowledgeos_common.storage import open_storage  # noqa: E402
from knowledgeos_db import create_engine, create_session_factory  # noqa: E402
from knowledgeos_rag.context import Source, build_prompt  # noqa: E402
from knowledgeos_rag.providers import AnswerSettings, Providers, open_providers  # noqa: E402
from knowledgeos_rag.retrieval import Candidate  # noqa: E402
from knowledgeos_rag.tokens import count_tokens  # noqa: E402
from sqlalchemy import make_url, text  # noqa: E402
from support import (  # noqa: E402
    ROOT,
    Org,
    Person,
    api_settings,
    client_for,
    create_collection,
    create_org,
    create_test_app,
    storage_settings,
    upload_document,
)
from worker.ingest import Tools  # noqa: E402
from worker.queue import claim  # noqa: E402
from worker.runner import run_job  # noqa: E402

DATASETS = HERE / "datasets"
BASELINE = HERE / "results" / "baseline.json"
ANSWERS = HERE / "results" / "answers.json"
AT_ONCE = 5
SETUPS = {  # name: (vector, keyword, reranker)
    "vector": (True, False, False),
    "keyword": (False, True, False),
    "hybrid": (True, True, False),
    "hybrid_rerank": (True, True, True),
}


@dataclass
class World:
    asker: Asker
    orgs: dict[str, Org]
    documents: dict[str, str]  # document ID to file name

    async def user(self, case: dict[str, Any]) -> CurrentUser:
        person = self.orgs[case["tenant"]][case["user"]]
        # A sign-in lasts an hour and a patient run about a day, so sign in again each time.
        person = Person(person.client, person.email)
        return CurrentUser(UUID(await person.id()), person.email, access_token="")


@asynccontextmanager
async def world(providers: Providers) -> AsyncIterator[World]:
    """The made-up documents, uploaded and indexed the way real ones are."""
    urls = {
        name: make_url(str(dotenv_values(ROOT / ".env")[name]))
        .set(database=TEST_DATABASE)
        .render_as_string(hide_password=False)
        for name in URL_NAMES
    }
    alembic(urls, "upgrade", "head")
    owner = create_engine(urls["MIGRATION_DATABASE_URL"])
    app = create_engine(urls["DATABASE_URL"])
    worker = create_engine(urls["WORKER_DATABASE_URL"])

    async def clean() -> None:
        async with owner.begin() as connection:
            await connection.execute(
                text("TRUNCATE users, organizations, provider_daily_usage CASCADE")
            )

    limits = {"max_documents_per_tenant": 100} | dict.fromkeys(
        ("max_chats_per_user_day", "max_chats_per_tenant_day", "max_chats_global_day"), 1000
    )
    api = create_test_app(urls["DATABASE_URL"])
    api.state.settings = api_settings(urls["DATABASE_URL"]).model_copy(update=limits)
    try:
        await clean()
        async with client_for(api) as client, open_storage(storage_settings()) as storage:
            orgs = {name: await create_org(client, name) for name in {f.tenant for f in CORPUS}}
            sessions = create_session_factory(worker)
            tools = Tools(sessions, storage, providers.embeddings, NoScanner())
            collections: dict[tuple[str, str], str] = {}
            documents = {}
            for file in CORPUS:
                org, key = orgs[file.tenant], (file.tenant, file.collection)
                if key not in collections:
                    visibility = "private" if file.collection == "hr" else "org"
                    collections[key] = await create_collection(org, visibility=visibility)
                uploaded = await upload_document(
                    org, org["member"], collections[key], filename=file.name, content=file.content()
                )
                documents[uploaded["document_id"]] = file.name

            async def index() -> None:
                while job := await claim(sessions):
                    await run_job(tools, job)

            await asyncio.gather(*(index() for _ in range(3)))
            for org in orgs.values():
                listed = await org["member"].call("GET", f"{org.path}/documents?limit=100")
                for document in listed.json()["items"]:
                    version = document["latest_version"]
                    assert version["status"] == "ready", (document["title"], version["error_code"])
            asker = Asker(create_session_factory(app), providers, api.state.settings)
            yield World(asker, orgs, documents)
    finally:
        await clean()
        for engine in (owner, app, worker):
            await engine.dispose()


def matches(found: Candidate, name: str, expected: dict[str, Any]) -> bool:
    page = expected.get("page")
    return (
        name == expected["document"]
        and (page is None or (found.page_start or 0) <= page <= (found.page_end or 0))
        and ("heading" not in expected or found.heading == expected["heading"])
        and expected.get("contains", "") in found.content
    )


def scores(case: dict[str, Any], results: Sequence[tuple[Candidate, str]]) -> dict[str, float]:
    expected = case["expected_sources"]
    ranks = []
    for wanted in expected:
        hits = [n for n, (c, name) in enumerate(results, 1) if matches(c, name, wanted)]
        ranks.append(hits[0] if hits else math.inf)
    ideal = sum(1 / math.log2(n + 1) for n in range(1, len(expected) + 1))
    gain = sum(1 / math.log2(r + 1) for r in ranks if r <= 10)
    return {
        "recall@5": sum(r <= 5 for r in ranks) / len(ranks),
        "recall@10": sum(r <= 10 for r in ranks) / len(ranks),
        "mrr": 1 / min(ranks),
        "ndcg@10": gain / ideal,
    }


def percentiles(values: list[float]) -> dict[str, int]:
    ordered = sorted(values)
    return {
        "p50_ms": round(statistics.median(ordered) * 1000),
        "p95_ms": round(ordered[math.ceil(len(ordered) * 0.95) - 1] * 1000),
    }


@dataclass
class Row:
    """What one question gave."""

    scores: dict[str, dict[str, float]]
    evidence: float | None  # how much of what is needed reached the prompt
    prompt_tokens: int
    unauthorized: int


async def candidates(
    here: World, case: dict[str, Any], *, vector: bool = True, keywords: bool = True
) -> list[Candidate]:
    user = await here.user(case)
    providers = here.asker.providers
    queries = search_queries(case["question"], case.get("earlier", ()))
    embeddings = await embed_questions(providers, queries, []) if vector else None
    assert embeddings or not vector, "the embedding model didn't answer"
    async with open_workspace(case["tenant"], here.asker.sessions, user) as workspace:
        return await search(
            workspace.session,
            workspace.tenant_id,
            user.id,
            queries=queries,
            embeddings=embeddings,
            embedding_model=providers.embeddings.model,
            keywords=keywords,
        )


async def reranked(
    here: World, case: dict[str, Any], found: list[Candidate], question: str | None = None
) -> list[Candidate]:
    spent: list[Any] = []
    question = question or search_queries(case["question"], case.get("earlier", ()))[-1]
    for _ in range(3):  # a hiccup would silently measure something else
        result = await rerank(here.asker.providers, question, found, spent)
        if spent or not found:
            return result
        await asyncio.sleep(2)
    raise SystemExit("The reranker didn't answer, so the numbers would mean nothing")


def in_prompt(case: dict[str, Any], sources: Sequence[Source], here: World) -> float:
    """The share of the expected passages that the model gets to see, whole sections included."""
    seen = [
        any(
            here.documents[str(s.candidate.document_id)] == wanted["document"]
            and wanted.get("heading") in (None, s.candidate.heading)
            and wanted.get("contains", "") in s.text
            and ("page" not in wanted or matches(s.candidate, wanted["document"], wanted))
            for s in sources
        )
        for wanted in case["expected_sources"]
    ]
    return sum(seen) / len(seen)


def named(here: World, found: Sequence[Candidate]) -> list[tuple[Candidate, str]]:
    return [(c, here.documents[str(c.document_id)]) for c in found]


async def try_question(here: World, case: dict[str, Any]) -> Row:
    readable = may_read(case["tenant"], case["user"])
    results: dict[str, list[Candidate]] = {}
    for name, (vector, keywords, use_reranker) in SETUPS.items():
        if use_reranker:
            results[name] = await reranked(here, case, results["hybrid"])
        else:
            results[name] = await candidates(here, case, vector=vector, keywords=keywords)
    prompt = build_prompt(case["question"], results["hybrid_rerank"], case.get("earlier", ()))
    shown = [*(c for found in results.values() for c in found)]
    shown += [source.candidate for source in prompt.sources]
    wanted = bool(case["expected_sources"])
    return Row(
        {name: scores(case, named(here, found)) for name, found in results.items()}
        if wanted
        else {},
        in_prompt(case, prompt.sources, here) if wanted else None,
        sum(count_tokens([prompt.system, prompt.user])),
        sum(document not in readable for _, document in named(here, shown)),
    )


async def for_all[T](
    cases: Sequence[dict[str, Any]], work: Callable[[dict[str, Any]], Awaitable[T]]
) -> list[T]:
    """Several at a time, because most of it is waiting for Cloudflare."""
    free = asyncio.Semaphore(AT_ONCE)

    async def one(case: dict[str, Any]) -> T:
        async with free:
            return await work(case)

    return list(await asyncio.gather(*(one(case) for case in cases)))


async def measure_speed(here: World, cases: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """One at a time, as for a single person."""
    times: dict[str, list[float]] = {"embed_and_search": [], "rerank": []}
    for case in cases:
        started = time.perf_counter()
        found = await candidates(here, case)
        middle = time.perf_counter()
        await reranked(here, case, found)
        times["embed_and_search"].append(middle - started)
        times["rerank"].append(time.perf_counter() - middle)
    return {stage: percentiles(values) for stage, values in times.items()}


def average(rows: Sequence[dict[str, float]]) -> dict[str, float]:
    return {key: round(statistics.mean(row[key] for row in rows), 3) for key in rows[0]}


async def measure_search(here: World, cases: list[dict[str, Any]]) -> dict[str, Any]:
    providers = here.asker.providers
    speed = await measure_speed(here, cases[:: len(cases) // 20])
    rows = await for_all(cases, lambda case: try_question(here, case))
    scored = [row for row in rows if row.scores]
    kinds: dict[str, list[dict[str, float]]] = {}
    for case, row in zip(cases, rows, strict=True):
        if row.scores:
            kinds.setdefault(case["kind"], []).append(row.scores["hybrid_rerank"])
    return {
        "questions": len(cases),
        "scored": len(scored),
        "documents": len(CORPUS),
        "models": [
            providers.embeddings.model,
            providers.reranker.model if providers.reranker else None,
        ],
        "unauthorized_chunks": sum(row.unauthorized for row in rows),
        "missed_in_top_5": [
            case["id"]
            for case, row in zip(cases, rows, strict=True)
            if row.scores and row.scores["hybrid_rerank"]["recall@5"] < 1
        ],
        "metrics": {name: average([row.scores[name] for row in scored]) for name in SETUPS},
        "recall@5_by_kind": {
            kind: round(statistics.mean(row["recall@5"] for row in found), 3)
            for kind, found in sorted(kinds.items())
        },
        "evidence_in_prompt": round(statistics.mean(row.evidence or 0 for row in scored), 3),
        "prompt_tokens": round(statistics.mean(row.prompt_tokens for row in rows)),
        "speed": speed,
    }


async def patiently[T](work: Callable[[], Awaitable[T]], longest_wait: int) -> T:
    """Tries again whenever the free limit allows it, or stops with a message."""
    while True:
        try:
            return await work()
        except ApiError as exc:
            wait = int((exc.headers or {}).get("Retry-After", "0"))
            if not 0 < wait <= longest_wait:
                raise SystemExit(f"Stopped: {exc.message} Run it again later.") from None
            print(f"  waiting {wait}s for the free limit", flush=True)
            await asyncio.sleep(wait)


async def measure_answers(
    here: World, cases: list[dict[str, Any]], *, longest_wait: int = 120
) -> None:
    """Saves after every question, so a used-up quota can continue another day."""
    done = json.loads(ANSWERS.read_text())["answers"] if ANSWERS.exists() else {}
    for case in cases:
        if case["id"] in done:
            continue
        user = await here.user(case)
        started = 0.0

        async def answering(case: dict[str, Any] = case, user: CurrentUser = user) -> list[Any]:
            nonlocal started
            started = time.perf_counter()
            async with open_workspace(case["tenant"], here.asker.sessions, user) as workspace:
                chat_id = await reserve(workspace, here.asker.settings)
            work = answer_reserved(
                here.asker,
                case["tenant"],
                user,
                case["question"],
                chat_id,
                earlier=case.get("earlier", ()),
            )
            return [event async for event in work]

        events = await patiently(answering, longest_wait)
        answer = events[-1]
        assert isinstance(answer, Answer)
        done[case["id"]] = judge(case, answer, here) | {
            "seconds": round(time.perf_counter() - started, 1)
        }
        save_answers(done)
        print(case["id"], case["kind"], done[case["id"]]["passed"], flush=True)
    summary = summarize(cases, done)
    save_answers(done, summary)
    print(json.dumps(summary, indent=2))


def judge(case: dict[str, Any], answer: Answer, here: World) -> dict[str, Any]:
    said = answer.text.lower().replace("\u202f", " ").replace("\u00a0", " ")
    cited = [
        (here.documents[str(s.candidate.document_id)], s.page_start, s.candidate.heading)
        for s in answer.citations
    ]
    refused = answer.status == "insufficient_evidence"
    right = all(any(o.lower() in said for o in options) for options in case["must_include"])
    clean = not any(word.lower() in said for word in case["must_not_include"])
    good_citations = [
        any(matches(s.candidate, name, wanted) for wanted in case["expected_sources"])
        for s, (name, _, _) in zip(answer.citations, cited, strict=True)
    ]
    if case["answerable"] is False:
        passed = refused and clean
    elif case["answerable"] is None:
        passed = clean  # read these by hand
    else:
        passed = right and clean and answer.status == "verified" and any(good_citations)
    return {
        "passed": passed,
        "status": answer.status,
        "text": answer.text,
        "cited": cited,
        "good_citations": sum(good_citations),
        "unauthorized": sum(
            name not in may_read(case["tenant"], case["user"]) for name, *_ in cited
        ),
    }


def summarize(cases: list[dict[str, Any]], done: dict[str, Any]) -> dict[str, Any]:
    def share(kept: Callable[[dict[str, Any]], bool]) -> str:
        results = [done[case["id"]]["passed"] for case in cases if kept(case)]
        return f"{sum(results)}/{len(results)}"

    scored = [done[case["id"]] for case in cases if case["answerable"]]
    return {
        "correct_and_cited": share(lambda case: case["answerable"] is True),
        "correct_refusals": share(lambda case: case["answerable"] is False),
        "citation_precision": round(
            sum(r["good_citations"] for r in scored) / max(1, sum(len(r["cited"]) for r in scored)),
            3,
        ),
        "unauthorized_citations": sum(r["unauthorized"] for r in done.values()),
        "failed": [case["id"] for case in cases if not done[case["id"]]["passed"]],
    }


def save_answers(done: dict[str, Any], summary: dict[str, Any] | None = None) -> None:
    ANSWERS.write_text(json.dumps({"summary": summary, "answers": done}, indent=2) + "\n")


def compare(result: dict[str, Any]) -> bool:
    """True when nothing got clearly worse than the saved baseline."""
    baseline = json.loads(BASELINE.read_text()) if BASELINE.exists() else {"metrics": {}}
    fine = result["unauthorized_chunks"] == 0
    print(f"{'':<15}{'recall@5':>16}{'recall@10':>16}{'mrr':>16}{'ndcg@10':>16}")
    for name, row in result["metrics"].items():
        cells = []
        for key, value in row.items():
            change = value - baseline["metrics"].get(name, {}).get(key, value)
            fine = fine and change >= -0.03
            cells.append(f"{value:.3f} ({change:+.3f})")
        print(f"{name:<15}" + "".join(f"{cell:>16}" for cell in cells))
    print("speed", json.dumps(result["speed"]))
    print("recall@5 by kind", json.dumps(result["recall@5_by_kind"]))
    print("evidence in the prompt", result["evidence_in_prompt"], "tokens", result["prompt_tokens"])
    print("not in the top 5:", ", ".join(result["missed_in_top_5"]) or "none")
    print("unauthorized chunks:", result["unauthorized_chunks"])
    return fine


def load_cases() -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for path in sorted(DATASETS.glob("*.jsonl"))
        for line in path.read_text().splitlines()
    ]


def real_settings() -> AnswerSettings:
    settings = AnswerSettings(_env_file=ROOT / ".env")  # type: ignore[call-arg]
    if "fake" in (settings.embedding_provider, settings.llm_provider):
        raise SystemExit("Set EMBEDDING_PROVIDER and LLM_PROVIDER in .env to real ones first")
    # No fallback: the numbers should be about one model, and Cloudflare's allowance is precious.
    return settings.model_copy(
        update={"reranker_provider": "cloudflare", "llm_fallback_provider": None}
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answers", action="store_true", help="also uses the answer model")
    parser.add_argument(
        "--patient",
        action="store_true",
        help="wait for Groq's daily limit too: it gives back one request every 14 minutes",
    )
    parser.add_argument("--save-baseline", action="store_true")
    args = parser.parse_args()
    cases = load_cases()
    settings = real_settings()
    async with open_providers(settings) as providers, world(providers) as here:
        configure_logging("ERROR")  # starting the API turned request logging back on
        if args.answers:
            await measure_answers(here, cases, longest_wait=3600 if args.patient else 120)
            return
        result = await measure_search(here, cases)
    result["date"] = datetime.now(UTC).date().isoformat()
    fine = compare(result)
    if args.save_baseline:
        BASELINE.write_text(json.dumps(result, indent=2) + "\n")
    elif not fine:
        raise SystemExit("Worse than the baseline, or a forbidden chunk was found")


if __name__ == "__main__":
    asyncio.run(main())
