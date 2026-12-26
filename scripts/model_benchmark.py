"""
The model benchmark, for Jess's developers (tech §1.17, D122): how well models do Jess's own jobs, and what it costs.

    export OPENROUTER_API_KEY=...
    uv run scripts/model_benchmark.py --models "vendor/one vendor/two" --job checker --limit 1

It runs the saved cases of scripts/benchmark/cases/ with Jess's own prompts and types, code judges each answer, and the
table goes to the standard output, in Markdown. It says first about what it will cost. A request is sent only if the
most it could cost still fits under the limit. By hand only: docs/guides/model-benchmark.md.
"""

import argparse
import asyncio
import os
import sys
import time
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx2
from benchmark.cases import FOLDER, JOBS, Case, Ended, Verdict, load
from benchmark.report import Row, money, report
from benchmark.spending import LimitReachedError, Offered, Spending, offered, weigh
from pydantic_ai.models import Model

from jess.ai.failures import ModelCallError, ModelKeyRefusedError, NoCreditError

KEY = "OPENROUTER_API_KEY"
# Pydantic AI's banner and its daily look for a new version
_QUIET = {"PYDANTIC_AI_NO_BANNER": "1", "PYDANTIC_AI_NO_VERSION_CHECK": "1"}
# One case, its second try included
_SECONDS = 120


def _limit(text: str) -> Decimal:
    try:
        limit = Decimal(text)
    except InvalidOperation:
        limit = Decimal(0)
    if not limit.is_finite() or limit <= 0:
        msg = f"{text!r} isn't an amount in dollars, such as 2 or 0.50"
        raise argparse.ArgumentTypeError(msg)
    return limit


def _models(text: str) -> list[str]:
    if not (names := list(dict.fromkeys(text.replace(",", " ").split()))):
        msg = "name at least one model"
        raise argparse.ArgumentTypeError(msg)
    return names


def _say(words: str) -> None:
    print(words, file=sys.stderr, flush=True)


async def _estimate(models: Sequence[Offered], jobs: dict[str, tuple[Case, ...]]) -> Decimal:
    """About what it all costs: an answer that thinks first costs more."""
    total = Decimal(0)
    for case in (case for cases in jobs.values() for case in cases):
        # The same for each model, but for its name
        read = await weigh(case.run, models[0].name)
        for each in models:
            total += each.price.read * read + each.price.written * case.written_tokens + each.price.call
    return total


async def _ask(case: Case, model: Model) -> Verdict:
    try:
        async with asyncio.timeout(_SECONDS):
            return await case.run(model)
    except LimitReachedError, ModelKeyRefusedError, NoCreditError:
        # The next cases would end the same
        raise
    except ModelCallError as error:
        return Verdict(Ended.NO_ANSWER, str(error))
    except TimeoutError:
        return Verdict(Ended.NO_ANSWER, f"nothing after {_SECONDS} s")


async def _run(row: Row, model: Model, spending: Spending) -> None:
    before, started = spending.spent, time.monotonic()
    try:
        for case in row.cases:
            row.verdicts.append(await _ask(case, model))
    finally:
        row.cost, row.seconds = spending.spent - before, time.monotonic() - started


async def benchmark(
    names: Sequence[str],
    jobs: dict[str, tuple[Case, ...]],
    limit: Decimal,
    key: str,
    outside: httpx2.AsyncBaseTransport,
) -> int:
    """Run it and print the table. Its exit code: 1 when it couldn't go on, for any reason but the limit."""
    listed = await offered(outside, key)
    if unknown := [each for each in names if each not in listed]:
        _say(f"error: OpenRouter lists no model with a price named {', '.join(unknown)}")
        return 1
    models = [listed[each] for each in names]
    cost = await _estimate(models, jobs)
    _say(f"About {money(cost)}, more for a model that thinks first. It stops at {money(limit)}.")
    spending, stopped, code = Spending(limit), None, 0
    rows = [Row(each.name, job, cases) for each in models for job, cases in jobs.items()]
    try:
        for row in rows:
            _say(f"{row.model}: {row.job}, {len(row.cases)} cases")
            await _run(row, listed[row.model].model(outside, key, spending), spending)
    except LimitReachedError:
        stopped = f"the next request could have gone over the limit of {money(limit)}"
    except ModelCallError as error:
        stopped, code = str(error), 1
    print(report(rows, limit, stopped))
    return code


async def _over_the_network(names: Sequence[str], jobs: dict[str, tuple[Case, ...]], limit: Decimal, key: str) -> int:
    async with httpx2.AsyncHTTPTransport() as outside:
        return await benchmark(names, jobs, limit, key, outside)


def main(
    argv: list[str] | None = None, *, outside: httpx2.AsyncBaseTransport | None = None, folder: Path = FOLDER
) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--models", required=True, type=_models, help="OpenRouter's names, with spaces or commas between"
    )
    parser.add_argument("--job", default="all", choices=["all", *JOBS], help="the job to run (default: %(default)s)")
    parser.add_argument(
        "--limit", default="2", type=_limit, help="the most to spend, in dollars (default: %(default)s)"
    )
    args = parser.parse_args(argv)
    if not (key := os.environ.get(KEY, "").strip()):
        _say(f"error: {KEY} is missing: set it to an OpenRouter key. Nothing was spent")
        return 1
    os.environ.update(_QUIET)
    jobs = {job: load(job, folder) for job in (JOBS if args.job == "all" else [args.job])}
    try:
        if outside is None:
            return asyncio.run(_over_the_network(args.models, jobs, args.limit, key))
        return asyncio.run(benchmark(args.models, jobs, args.limit, key, outside))
    except ModelCallError as error:
        _say(f"error: {error}. Nothing was spent")
        return 1


if __name__ == "__main__":
    sys.exit(main())
