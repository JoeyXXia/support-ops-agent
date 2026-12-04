"""Compare retrieval modes with a fixed, offline knowledge-answer pipeline."""

import argparse
import asyncio
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter

from sqlalchemy import text

from evals.schema import EvalCase
from packages.agent.costs import CostPolicy
from packages.agent.knowledge_mock import KnowledgeScenarioMock
from packages.agent.loop import AgentLoop
from packages.knowledge.context import CANDIDATE_DEPTH, TOKEN_BUDGET, build_context
from packages.knowledge.embeddings import MockEmbedding
from packages.knowledge.retrieval import search_query
from packages.storage.database import engine_from_environment
from packages.tools.executor import ToolExecutor
from packages.tools.schemas import (
    AuthContext,
    DocEvidence,
    SearchDocsArgs,
    SearchDocsResult,
    ToolResult,
)

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "evals/day-14-rag.jsonl"
VARIANTS = (
    ("vector", "vector", False),
    ("hybrid", "hybrid", False),
    ("hybrid_rerank", "hybrid", True),
    ("bm25_reference", "bm25", False),
)
EXPECTED_REASON = {
    "answer": "answer",
    "clarify": "clarification",
    "abstain": "insufficient_evidence",
}


class AblationExecutor(ToolExecutor):
    def __init__(self, connection, provider, mode, rerank, context_budget):
        super().__init__()
        self.connection = connection
        self.provider = provider
        self.mode = mode
        self.rerank = rerank
        self.context_budget = context_budget
        self.retrieval = None

    async def execute_async(self, name, arguments, *, context):
        if name != "search_docs" or self.retrieval is not None:
            raise ValueError("Expected a single document search")
        args = SearchDocsArgs.model_validate(arguments)
        started = perf_counter()
        candidates = search_query(
            self.connection,
            args.question,
            self.provider,
            tenant_id=context.tenant_id,
            product_version=args.product_version,
            mode=self.mode,
            k=CANDIDATE_DEPTH,
        )
        selection = build_context(
            args.question, candidates, rerank=self.rerank, token_budget=self.context_budget
        )
        by_id = {row["chunk_id"]: row for row in candidates}
        sources = []
        for picked in selection["sources"]:
            row = by_id[picked["chunk_id"]]
            sources.append(
                DocEvidence(
                    chunk_id=str(row["chunk_id"]),
                    source=row["source"],
                    body=row["body"],
                    source_path=row["source_path"],
                    version_number=row["version_number"],
                    product_version=args.product_version,
                    start_line=row["start_line"],
                    end_line=row["end_line"],
                )
            )
        self.retrieval = {
            "candidates": [source_label(row) for row in candidates],
            "selected": [source_label(row) for row in selection["sources"]],
            "by_id": {str(row["chunk_id"]): source_label(row) for row in selection["sources"]},
            "rerank_status": selection["rerank_status"],
            "evidence_utf8_bytes": selection["utf8_bytes"],
            "ms": (perf_counter() - started) * 1000,
        }
        return ToolResult(tool=name, ok=True, data=SearchDocsResult(sources=sources))


def source_label(row):
    return {"source": row["source"], "scope": row["scope_key"]}


class PromptRecordingMock(KnowledgeScenarioMock):
    async def generate(self, request):
        system_prompt = request.messages[0].content
        self.prompt_sha256 = sha256(system_prompt.encode("utf-8")).hexdigest()
        schema = json.dumps(
            [tool.model_dump(mode="json") for tool in request.tools], sort_keys=True
        )
        self.tool_schema_sha256 = sha256(schema.encode("utf-8")).hexdigest()
        self.max_output_tokens = request.max_output_tokens
        return await super().generate(request)


async def run_case(connection, embedding, case, mode, rerank, *, context_budget=TOKEN_BUDGET):
    executor = AblationExecutor(connection, embedding, mode, rerank, context_budget)
    provider = PromptRecordingMock(case.question, case.product_version)
    loop = AgentLoop(provider, executor, cost_policy=CostPolicy())
    context = AuthContext(user_id="ablation-fixture", tenant_id=case.tenant_id, role="member")
    started = perf_counter()
    result = await loop.run(case.question, context=context, grounded=True)
    elapsed = (perf_counter() - started) * 1000
    retrieval = executor.retrieval
    citations = [retrieval["by_id"][item["chunk_id"]] for item in result.citations]
    tool_outputs = [
        len(ToolResult.model_validate(event["result"]).model_dump_json().encode("utf-8"))
        for event in result.events
        if event["kind"] == "tool.finished"
    ]
    candidates = retrieval["candidates"] if retrieval else []
    expected = [{"source": source, "scope": "public"} for source in case.relevant_sources]
    selected = retrieval["selected"] if retrieval else []
    retrieval_eligible = bool(case.product_version and expected)
    hit = any(source in expected for source in selected) if retrieval_eligible else None
    candidate_hit = any(source in expected for source in candidates) if retrieval_eligible else None
    reason_match = (
        result.status == "completed" and result.reason == EXPECTED_REASON[case.answerability]
    )
    citation_match = bool(citations) and all(item in expected for item in citations)
    passed = reason_match and (citation_match if case.answerability == "answer" else not citations)
    return {
        "id": case.id,
        "answerability": case.answerability,
        "expected_sources": case.relevant_sources,
        "candidate_hit": candidate_hit,
        "hit_at_5": hit,
        "selected": selected,
        "rerank_status": retrieval["rerank_status"] if retrieval else None,
        "reason": result.reason,
        "citations": citations,
        "mock_answer_pass": passed,
        "retrieval_ms": retrieval["ms"] if retrieval else None,
        "answer_pipeline_ms": elapsed,
        "prompt_sha256": provider.prompt_sha256,
        "tool_schema_sha256": provider.tool_schema_sha256,
        "max_output_tokens": provider.max_output_tokens,
        "evidence_utf8_bytes": retrieval["evidence_utf8_bytes"] if retrieval else None,
        "tool_output_utf8_bytes": sum(tool_outputs) if tool_outputs else None,
    }


def load_cases():
    raw = CASES.read_bytes()
    cases = [EvalCase.model_validate_json(line) for line in raw.splitlines() if line.strip()]
    if len({case.id for case in cases}) != len(cases):
        raise ValueError("Duplicate development case ID")
    unsupported = [case.id for case in cases if case.answerability not in EXPECTED_REASON]
    cases = [case for case in cases if case.answerability in EXPECTED_REASON]
    if not cases or not any(case.product_version and case.relevant_sources for case in cases):
        raise ValueError("Development cases must include labeled retrieval examples")
    return sha256(raw).hexdigest(), cases, unsupported


async def evaluate(connection):
    dataset_digest, cases, unsupported = load_cases()
    embedding = MockEmbedding()
    rows = {name: [] for name, _, _ in VARIANTS}
    for index, case in enumerate(cases):
        offset = index % len(VARIANTS)
        for name, mode, rerank in VARIANTS[offset:] + VARIANTS[:offset]:
            rows[name].append(await run_case(connection, embedding, case, mode, rerank))
    prompts = {row["prompt_sha256"] for group in rows.values() for row in group}
    if len(prompts) != 1 or None in prompts:
        raise ValueError("Expected exactly one shared system prompt")
    return {
        "evaluation": "synthetic_mock_only",
        "dataset": CASES.relative_to(ROOT).as_posix(),
        "dataset_sha256": dataset_digest,
        "excluded_unsupported_case_ids": unsupported,
        "embedding_model": embedding.model,
        "answer_model": "knowledge-mock-v1",
        "system_prompt_sha256": prompts.pop(),
        "candidate_depth": CANDIDATE_DEPTH,
        "context_budget_utf8_bytes": TOKEN_BUDGET,
        "variants": {name: summarize(group) for name, group in rows.items()},
    }


def summarize(rows):
    labeled = [row for row in rows if row["hit_at_5"] is not None]
    misses = Counter(
        "outside_candidates" if not row["candidate_hit"] else "after_context_selection"
        for row in labeled
        if not row["hit_at_5"]
    )
    hits = sum(row["hit_at_5"] for row in labeled)
    passes = sum(row["mock_answer_pass"] for row in rows)
    retrieval_times = [row["retrieval_ms"] for row in rows if row["retrieval_ms"] is not None]
    return {
        "hit_at_5": hits / len(labeled),
        "retrieval_hits": hits,
        "retrieval_cases": len(labeled),
        "mock_answer_passes": passes,
        "mock_answer_cases": len(rows),
        "retrieval_ms_p50": median(retrieval_times),
        "answer_pipeline_ms_p50": median(row["answer_pipeline_ms"] for row in rows),
        "retrieval_misses": dict(misses),
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    engine = engine_from_environment()
    try:
        if engine.url.host not in {"127.0.0.1", "::1", "localhost"} or not (
            engine.url.database or ""
        ).endswith("_test"):
            parser.error("Use a seeded loopback PostgreSQL database ending in _test")
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            report = asyncio.run(evaluate(connection))
    finally:
        engine.dispose()
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
