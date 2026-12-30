"""Tries other ways to search, on the same questions: make eval-experiments.

Changes nothing. Read the results, then change the product by hand. `--groq` also lets the answer
model rewrite the follow-up questions, which uses about 10 of Groq's daily requests.
"""

import argparse
import asyncio
import json
import logging
import statistics
from collections.abc import Awaitable, Callable
from contextlib import aclosing
from dataclasses import replace
from typing import Any

import run
from app.services.answering import search_queries
from knowledgeos_rag import chunking
from knowledgeos_rag.context import Prompt, build_prompt
from knowledgeos_rag.providers import open_providers
from knowledgeos_rag.retrieval import Candidate, fuse
from knowledgeos_rag.tokens import count_tokens

type Case = dict[str, Any]
type Found = list[Candidate]
type Way = Callable[[Case], Awaitable[Found]]

REWRITE = """Rewrite the last question so that it can be understood alone. Take what is missing \
from the question before it. Keep names, codes and the language. Reply with the question only."""


def reading(*parts: str) -> Callable[[Found], Found]:
    """What the reranker reads above the text of a passage."""

    def change(found: Found) -> Found:
        return [
            replace(
                c,
                title=c.title if "title" in parts else "",
                section_path=c.section_path if "path" in parts else (),
                heading=c.heading if "heading" in parts else None,
            )
            for c in found
        ]

    return change


def back(ranked: Found, found: Found) -> Found:
    originals = {c.chunk_id: c for c in found}
    return [originals[c.chunk_id] for c in ranked]


def weighted(first: Found, second: Found, times: int) -> Found:
    """The first ranking counts `times` as much."""
    known = {c.chunk_id: c for c in [*first, *second]}
    rankings = [[c.chunk_id for c in first]] * times + [[c.chunk_id for c in second]]
    return [known[chunk_id] for chunk_id in fuse(*rankings)][:25]


async def compare(here: run.World, cases: list[Case], ways: dict[str, Way]) -> dict[str, Any]:
    """Every way sees the same questions. Wins and losses are against the first one."""
    table: dict[str, Any] = {}
    first: list[float] = []
    for name, way in ways.items():

        async def one(case: Case, way: Way = way) -> tuple[dict[str, float], float, float, int]:
            found = await way(case)
            prompt = build_prompt(case["question"], found, case.get("earlier", ()))
            tokens = sum(count_tokens([prompt.system, prompt.user]))
            score = run.scores(case, run.named(here, found))
            text = prompt.user.lower()
            facts = [any(o.lower() in text for o in options) for options in case["must_include"]]
            evidence = run.in_prompt(case, prompt.sources, here)
            return score, evidence, statistics.mean(facts or [1]), tokens

        rows = await run.for_all(cases, one)
        ranks = [score["mrr"] for score, *_ in rows]
        first = first or ranks
        table[name] = run.average([score for score, *_ in rows]) | {
            "in prompt": round(statistics.mean(evidence for _, evidence, *_ in rows), 3),
            "facts": round(statistics.mean(facts for *_, facts, _ in rows), 3),
            "tokens": round(statistics.mean(tokens for *_, tokens in rows)),
            "better": sum(a > b for a, b in zip(ranks, first, strict=True)),
            "worse": sum(a < b for a, b in zip(ranks, first, strict=True)),
        }
        print(f"{name:<34}", json.dumps(table[name]), flush=True)
    return table


async def orders(here: run.World, cases: list[Case], *, few: bool = False) -> dict[str, Any]:
    """Which searches to combine, and what the reranker should read."""

    async def everything(case: Case) -> dict[str, Found]:
        both, vector, keyword = await asyncio.gather(
            run.candidates(here, case),
            run.candidates(here, case, keywords=False),
            run.candidates(here, case, vector=False),
        )
        return {"hybrid": both, "vector": vector, "keyword": keyword}

    found = dict(
        zip(
            [case["id"] for case in cases],
            await run.for_all(cases, everything),
            strict=True,
        )
    )

    def plain(name: str) -> Way:
        async def way(case: Case) -> Found:
            return found[case["id"]][name]

        return way

    def ranked(name: str, *parts: str) -> Way:
        async def way(case: Case) -> Found:
            mine = found[case["id"]][name]
            return back(await run.reranked(here, case, reading(*parts)(mine)), mine)

        return way

    async def heavier(case: Case) -> Found:
        mine = found[case["id"]]
        return weighted(mine["vector"], mine["keyword"], 3)

    ways = {
        "hybrid, reranker: title and path": ranked("hybrid", "title", "path"),
        "vector, reranker: title and path": ranked("vector", "title", "path"),
        "vector only": plain("vector"),
        "hybrid": plain("hybrid"),
    }
    if not few:
        ways |= {
            "keyword only": plain("keyword"),
            "hybrid, vector counts 3 times": heavier,
            "hybrid, reranker: title": ranked("hybrid", "title", "heading"),
            "hybrid, reranker: path": ranked("hybrid", "path"),
            "hybrid, reranker: heading (old)": ranked("hybrid", "heading"),
        }
    return await compare(here, cases, ways)


async def sections(here: run.World, cases: list[Case]) -> dict[str, Any]:
    async def whole(case: Case) -> Found:
        return await run.reranked(here, case, await run.candidates(here, case))

    async def passages(case: Case) -> Found:
        return [replace(c, section_content=c.content) for c in await whole(case)]

    return await compare(here, cases, {"whole sections": whole, "passages only": passages})


async def follow_ups(here: run.World, cases: list[Case], *, groq: bool) -> dict[str, Any]:
    cases = [case for case in cases if case.get("earlier")]
    rewritten: dict[str, str] = {}
    if groq:
        for case in cases:
            user = f"Question before: {case['earlier'][-1]}\nLast question: {case['question']}"
            answer = ""
            stream = here.asker.providers.llms[0].stream(Prompt(REWRITE, user, user, []))
            async with aclosing(stream) as pieces:
                async for piece in pieces:
                    answer += piece if isinstance(piece, str) else ""
            rewritten[case["id"]] = answer.strip()
            print("  ", search_queries(case["question"], case["earlier"])[-1].split("\n"), answer)
            await asyncio.sleep(7)  # ten a minute

    def asking(change: Callable[[Case], Case]) -> Way:
        async def way(case: Case) -> Found:
            changed = change(case)
            return await run.reranked(here, changed, await run.candidates(here, changed))

        return way

    ways = {
        "searched twice (today)": asking(lambda case: case),
        "alone": asking(lambda case: case | {"earlier": []}),
    }
    if groq:
        ways["rewritten by the model"] = asking(
            lambda case: case | {"earlier": [], "question": rewritten[case["id"]]}
        )
    return await compare(here, cases, ways)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--groq", action="store_true")
    parser.add_argument("--size", type=int, help="tokens per passage, instead of 350")
    args = parser.parse_args()
    logging.disable(logging.WARNING)
    cases = [case for case in run.load_cases() if case["expected_sources"]]
    results: dict[str, Any] = {}
    async with open_providers(run.real_settings()) as providers:
        if target := args.size:
            chunking.CHUNK_TARGET, chunking.CHUNK_MAX = target, target + 50
            chunking.OVERLAP = target * 12 // 100
            async with run.world(providers) as here:
                results["order"] = await orders(here, cases, few=True)
        else:
            async with run.world(providers) as here:
                for name, work in (
                    ("order", orders(here, cases)),
                    ("sections", sections(here, cases)),
                    ("follow-ups", follow_ups(here, cases, groq=args.groq)),
                ):
                    print(f"\n{name}")
                    results[name] = await work
    path = run.HERE / "results" / (f"size_{args.size}.json" if args.size else "experiments.json")
    path.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
