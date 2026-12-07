"""Offline comparison of one diagnostic agent with a bounded evidence verifier."""

import argparse
import asyncio
import json
from hashlib import sha256
from math import ceil
from os import environ
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import UUID

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field

from packages.agent.costs import CostPolicy
from packages.agent.loop import AgentLoop
from packages.knowledge.context import CANDIDATE_DEPTH, TOKEN_BUDGET
from packages.knowledge.embeddings import MockEmbedding
from packages.knowledge.repository import scope_key
from packages.storage.schema import chunks, document_versions, documents
from packages.tools.schemas import AuthContext, DocEvidence
from scripts.evaluate_day34 import isolated_database
from scripts.evaluate_day43 import (
    CASES,
    EXPECTED_REASON,
    ROOT,
    AblationExecutor,
    PromptRecordingMock,
    load_cases,
)

MAX_DIAGNOSIS_STEPS = 2
MAX_VERIFIER_STEPS = 1
MAX_VERIFIER_QUERIES = 1
ARMS = ("single_agent", "diagnosis_and_verifier")


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chunk_id: UUID
    source: str
    version_number: int
    body_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class Handoff(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str
    claims: list[Claim] = Field(max_length=5)


def fingerprint(value):
    return sha256(value.encode("utf-8")).hexdigest()


def make_handoff(result):
    evidence = [DocEvidence.model_validate(item) for item in result.citations]
    return Handoff(
        reason=result.reason,
        claims=[
            Claim(
                chunk_id=UUID(item.chunk_id),
                source=item.source,
                version_number=item.version_number,
                body_sha256=fingerprint(item.body),
            )
            for item in evidence
        ],
    )


def verify(connection, handoff, *, tenant_id, version):
    if handoff.reason != "answer":
        return ("rejected" if handoff.claims else "no_answer"), 0
    ids = {item.chunk_id for item in handoff.claims}
    if not version or not ids or len(ids) != len(handoff.claims):
        return "rejected", 0
    query = (
        sa.select(
            chunks.c.id,
            chunks.c.body,
            chunks.c.heading_path,
            documents.c.document_key,
            document_versions.c.version_number,
        )
        .select_from(chunks)
        .join(document_versions, chunks.c.version_id == document_versions.c.id)
        .join(documents, document_versions.c.document_id == documents.c.id)
        .where(
            chunks.c.id.in_(ids),
            documents.c.scope_key.in_(("public", scope_key(tenant_id))),
            document_versions.c.product_versions.contains([version]),
        )
    )
    found = {}
    for row in connection.execute(query):
        source = row.document_key
        if len(row.heading_path) > 1:
            source += "#" + row.heading_path[-1]
        found[row.id] = (source, row.version_number, fingerprint(row.body))
    accepted = all(
        found.get(item.chunk_id) == (item.source, item.version_number, item.body_sha256)
        for item in handoff.claims
    )
    return ("verified" if accepted else "rejected"), 1


async def observe(connection, embedding, case, arm):
    executor = AblationExecutor(connection, embedding, "bm25", False, TOKEN_BUDGET)
    provider = PromptRecordingMock(case.question, case.product_version)
    agent = AgentLoop(
        provider,
        executor,
        max_steps=MAX_DIAGNOSIS_STEPS,
        max_model_calls=MAX_DIAGNOSIS_STEPS,
        max_tool_calls=1,
        cost_policy=CostPolicy(),
    )
    context = AuthContext(user_id="ablation-fixture", tenant_id=case.tenant_id, role="member")
    start = perf_counter()
    result = await agent.run(case.question, context=context, grounded=True)
    status, reason, citations = result.status, result.reason, result.citations
    verifier_steps, verifier_queries, verdict = 0, 0, None
    handoff = None
    if arm == "diagnosis_and_verifier":
        handoff = make_handoff(result)
        handoff = Handoff.model_validate_json(handoff.model_dump_json())
        verdict, verifier_queries = verify(
            connection, handoff, tenant_id=context.tenant_id, version=case.product_version
        )
        verifier_steps = 1
        if verdict == "rejected":
            status, reason, citations = "failed", "evidence_rejected", []
    elapsed = (perf_counter() - start) * 1000
    labels = [executor.retrieval["by_id"][item["chunk_id"]] for item in citations]
    citation_match = bool(labels) and all(
        item["scope"] == "public" and item["source"] in case.relevant_sources for item in labels
    )
    passed = (
        status == "completed"
        and reason == EXPECTED_REASON[case.answerability]
        and (citation_match if case.answerability == "answer" else not labels)
    )
    if (
        result.model_calls > MAX_DIAGNOSIS_STEPS
        or result.tool_calls > 1
        or result.steps + verifier_steps > MAX_DIAGNOSIS_STEPS + MAX_VERIFIER_STEPS
        or verifier_queries > MAX_VERIFIER_QUERIES
        or result.write_calls
    ):
        raise ValueError(f"Trial exceeded its bounds: {case.id}")
    return {
        "id": case.id,
        "expected_behavior": case.answerability,
        "reason": reason,
        "citations": labels,
        "passed": passed,
        "model_calls": result.model_calls,
        "diagnostic_tool_calls": result.tool_calls,
        "total_steps": result.steps + verifier_steps,
        "verifier_steps": verifier_steps,
        "verifier_queries": verifier_queries,
        "verdict": verdict,
        "pipeline_ms": elapsed,
        "prompt_sha256": provider.prompt_sha256,
        "output_token_budget": provider.max_output_tokens,
    }, handoff


def test_integrity(connection, handoff, case):
    """Check the verifier on isolated copies of a successful handoff."""
    original = handoff.claims[0]
    cases = {
        "valid": (original, case.product_version, "verified"),
        "changed_excerpt": (
            original.model_copy(update={"body_sha256": "0" * 64}),
            case.product_version,
            "rejected",
        ),
        "inapplicable_version": (original, "9.9", "rejected"),
    }
    findings = {}
    for name, (claim, version, expected) in cases.items():
        probe = Handoff(reason="answer", claims=[claim])
        verdict, queries = verify(connection, probe, tenant_id=case.tenant_id, version=version)
        if verdict != expected or queries != 1:
            raise ValueError(f"Integrity probe failed: {name}")
        findings[name] = verdict
    return {"source_case": case.id, "results": findings}


def summarize(rows):
    durations = sorted(row["pipeline_ms"] for row in rows)
    return {
        "cases": len(rows),
        "behavior_passes": sum(row["passed"] for row in rows),
        "model_calls": sum(row["model_calls"] for row in rows),
        "diagnostic_tool_calls": sum(row["diagnostic_tool_calls"] for row in rows),
        "verifier_steps": sum(row["verifier_steps"] for row in rows),
        "verifier_queries": sum(row["verifier_queries"] for row in rows),
        "pipeline_ms_p50": median(durations),
        "pipeline_ms_p95": durations[ceil(len(durations) * 0.95) - 1],
    }


async def evaluate(connection):
    digest, cases, omitted = load_cases()
    embedding = MockEmbedding()
    rows = {arm: [] for arm in ARMS}
    probes = None
    for index, case in enumerate(cases):
        for arm in ARMS if index % 2 == 0 else reversed(ARMS):
            row, handoff = await observe(connection, embedding, case, arm)
            rows[arm].append(row)
            if probes is None and handoff and row["verdict"] == "verified":
                probes = test_integrity(connection, handoff, case)
    shared = {
        (row["prompt_sha256"], row["output_token_budget"])
        for group in rows.values()
        for row in group
    }
    if len(shared) != 1 or probes is None:
        raise ValueError("Expected one diagnostic prompt and a valid integrity probe fixture")
    prompt, output_budget = shared.pop()
    return {
        "dataset": CASES.relative_to(ROOT).as_posix(),
        "dataset_sha256": digest,
        "excluded_case_ids": omitted,
        "configuration": {
            "diagnostic_model": "knowledge-mock-v1",
            "embedding_model": embedding.model,
            "verifier": "deterministic_read_only_postgresql",
            "system_prompt_sha256": prompt,
            "output_token_budget": output_budget,
            "retrieval": "bm25",
            "candidate_depth": CANDIDATE_DEPTH,
            "context_budget_utf8_bytes": TOKEN_BUDGET,
            "max_diagnostic_steps": MAX_DIAGNOSIS_STEPS,
            "max_diagnostic_tool_calls": 1,
            "max_verifier_steps": MAX_VERIFIER_STEPS,
            "max_verifier_sql_queries": MAX_VERIFIER_QUERIES,
        },
        "live_model_requests": 0,
        "live_model_cost_usd": "0",
        "production_model_cost_usd": None,
        "trials": {arm: summarize(group) | {"rows": group} for arm, group in rows.items()},
        "separate_integrity_probes": probes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with isolated_database(environ["TEST_DATABASE_URL"]) as engine:
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            connection.execute(sa.text("SET TRANSACTION READ ONLY"))
            report = asyncio.run(evaluate(connection))
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
