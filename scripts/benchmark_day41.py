"""Bounded ASGI/worker benchmarks against a disposable loopback PostgreSQL schema."""

import argparse
import asyncio
import json
import math
import os
import platform
import subprocess
from collections import Counter
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import httpx2
from sqlalchemy import event

from apps.api.main import app
from apps.api.runs import DemoProvider
from apps.api.sessions import COOKIE
from apps.api.worker import running_worker
from packages.agent.models import ProviderError
from packages.tools.executor import ToolExecutor
from scripts.evaluate_day34 import ROOT, isolated_database

ACTORS = ("user-alpha", "support-alpha")


def percentiles(values):
    ordered = sorted(values)
    return (
        {f"p{p}_ms": round(ordered[math.ceil(len(ordered) * p / 100) - 1], 2) for p in (50, 95)}
        if ordered
        else None
    )


async def benchmark(engine, concurrency, count, scenario):
    sql = Counter()
    generate, execute = DemoProvider.generate, ToolExecutor.execute_async
    injected = 0

    def observe(conn, cursor, statement, parameters, context, executemany):
        sql["statements"] += 1
        if (
            "CASE WHEN cancel_requested" in statement
            and "FOR UPDATE" in statement
            and "job_lease_id=" in statement
        ):
            sql["terminal_lease_checks"] += 1

    async def mock_generate(provider, request):
        nonlocal injected
        if scenario == "provider_429" and injected == 0:
            injected += 1
            raise ProviderError("rate_limit", retryable=True)
        return await generate(provider, request)

    async def mock_execute(executor, name, arguments, *, context):
        nonlocal injected
        if scenario == "tool_delay" and name == "get_workspace_usage":
            injected += 1
            await asyncio.sleep(0.25)
        return await execute(executor, name, arguments, context=context)

    async def sample(http, gate, tokens, index):
        async with gate:
            started = perf_counter()
            headers = {"Cookie": f"{COOKIE}={tokens[index % len(tokens)]}"}
            response = await http.post("/runs", json={"question": "ws-alpha 429"}, headers=headers)
            submit_ms = (perf_counter() - started) * 1000
            if response.status_code != 202:
                return {"submit_ms": submit_ms, "state": f"http_{response.status_code}"}
            run_id = response.json()["id"]
            try:
                async with asyncio.timeout(20):
                    while True:
                        response = await http.get(f"/runs/{run_id}", headers=headers)
                        if response.status_code != 200:
                            return {
                                "submit_ms": submit_ms,
                                "state": f"read_http_{response.status_code}",
                            }
                        run = response.json()
                        if run["status"] not in {"queued", "running"}:
                            return {
                                "submit_ms": submit_ms,
                                "completion_ms": (perf_counter() - started) * 1000,
                                "state": run["status"],
                                "reason": run["reason"],
                                "rate_limits": sum(
                                    e.get("kind") == "model.error" and e.get("code") == "rate_limit"
                                    for e in run["events"]
                                ),
                            }
                        await asyncio.sleep(0.1)
            except TimeoutError:
                return {"submit_ms": submit_ms, "state": "poll_timeout"}

    event.listen(engine, "before_cursor_execute", observe)
    try:
        async with (
            app.router.lifespan_context(app),
            running_worker(engine),
            httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app), base_url="http://test"
            ) as http,
        ):
            # The ASGI lifespan owns a separate pool. Count its SQL without replacing connections.
            api_engine = app.state.runs.repository.engine
            event.listen(api_engine, "before_cursor_execute", observe)
            try:
                tokens = [app.state.sessions.issue(actor) for actor in ACTORS]
                gate = asyncio.Semaphore(concurrency)
                started = perf_counter()
                with (
                    patch.object(DemoProvider, "generate", mock_generate),
                    patch.object(ToolExecutor, "execute_async", mock_execute),
                ):
                    rows = await asyncio.gather(
                        *(sample(http, gate, tokens, i) for i in range(count))
                    )
                wall = perf_counter() - started
            finally:
                event.remove(api_engine, "before_cursor_execute", observe)
    finally:
        event.remove(engine, "before_cursor_execute", observe)
    completed = [row for row in rows if row["state"] == "completed"]
    return {
        "scenario": scenario,
        "client_concurrency": concurrency,
        "requests": count,
        "completed": len(completed),
        "errors": count - len(completed),
        "error_rate": (count - len(completed)) / count,
        "states": dict(Counter(row["state"] for row in rows)),
        "reasons": dict(Counter(row["reason"] for row in rows if "reason" in row)),
        "submit": percentiles([row["submit_ms"] for row in rows]),
        "successful_completion": percentiles([row["completion_ms"] for row in completed]),
        "wall_seconds": round(wall, 3),
        "completed_per_second": round(len(completed) / wall, 3),
        "injected_faults": injected,
        "observed_provider_429": sum(row.get("rate_limits", 0) for row in rows),
        "sql": dict(sql),
        "p95_small_sample": len(completed) < 100,
        "samples": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=20, choices=range(1, 101), metavar="1..100")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    url = os.getenv("TEST_DATABASE_URL")
    if not url or args.output.exists():
        parser.error("Set TEST_DATABASE_URL and use a new output file")
    report = {
        "git_sha": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "dirty": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT).strip()),
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "python": platform.python_version(),
        "transport": "in-process ASGI with real PostgreSQL",
        "mode": "mock",
        "live_model_requests": 0,
        "worker_slots": 2,
        "per_actor_limit": 5,
        "global_queue_limit": 64,
        "poll_interval_seconds": 0.1,
        "scenarios": [],
    }
    with patch.dict(
        os.environ,
        {
            "OPENAI_API_KEY": "",
            "SUPPORTOPS_WORKER_CONCURRENCY": "2",
            "SUPPORTOPS_QUEUE_LIMIT": "64",
            "SUPPORTOPS_USER_RUN_LIMIT": "5",
            "SUPPORTOPS_RUN_TIMEOUT_SECONDS": "120",
            "SUPPORTOPS_PRICE_CATALOG": "",
            "SUPPORTOPS_RUN_BUDGET_USD": "",
        },
    ):
        # An absent budget leaves the normal mock flow enabled.
        del os.environ["SUPPORTOPS_RUN_BUDGET_USD"]
        with isolated_database(url) as engine:
            for concurrency, count, scenario in (
                (1, args.samples, "normal"),
                (5, args.samples, "normal"),
                (10, args.samples, "normal"),
                (5, 5, "tool_delay"),
                (1, 1, "provider_429"),
            ):
                report["scenarios"].append(
                    asyncio.run(benchmark(engine, concurrency, count, scenario))
                )
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    for entry in report["scenarios"]:
        print({key: value for key, value in entry.items() if key != "samples"})
    delay, limited = report["scenarios"][-2:]
    faults_observed = (
        delay["injected_faults"] == 5
        and limited["injected_faults"] == limited["observed_provider_429"] == 1
    )
    return int(not faults_observed or any(row["errors"] for row in report["scenarios"]))


if __name__ == "__main__":
    raise SystemExit(main())
