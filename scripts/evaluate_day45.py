"""Compare evidence budgets with a single fixed mock model and tool contract."""

import argparse
import asyncio
import json
from os import environ
from pathlib import Path
from statistics import median

from sqlalchemy import text

from packages.knowledge.context import CANDIDATE_DEPTH, TOKEN_BUDGET
from packages.knowledge.embeddings import MockEmbedding
from scripts.evaluate_day34 import isolated_database
from scripts.evaluate_day43 import CASES, ROOT, load_cases, run_case, summarize

BUDGETS = (TOKEN_BUDGET, 1024, 512)
MIN_EVIDENCE_REDUCTION = 0.20


def compare(baseline, candidate):
    before = baseline["cases"]
    after = candidate["cases"]
    if [row["id"] for row in before] != [row["id"] for row in after]:
        raise ValueError("Trial case IDs differ")
    lost_hits = []
    lost_answers = []
    for old, new in zip(before, after, strict=True):
        if old["hit_at_5"] and not new["hit_at_5"]:
            lost_hits.append(old["id"])
        if old["mock_answer_pass"] and not new["mock_answer_pass"]:
            lost_answers.append(old["id"])
    reduction = 1 - candidate["evidence_bytes_p50"] / baseline["evidence_bytes_p50"]
    return {
        "lost_hit_ids": lost_hits,
        "lost_mock_answer_ids": lost_answers,
        "evidence_p50_reduction": reduction,
        "offline_gate_passed": not lost_hits
        and not lost_answers
        and reduction >= MIN_EVIDENCE_REDUCTION,
    }


async def evaluate(connection):
    dataset_digest, cases, unsupported = load_cases()
    embedding = MockEmbedding()
    rows = {budget: [] for budget in BUDGETS}
    for index, case in enumerate(cases):
        offset = index % len(BUDGETS)
        for budget in BUDGETS[offset:] + BUDGETS[:offset]:
            rows[budget].append(
                await run_case(connection, embedding, case, "bm25", False, context_budget=budget)
            )
    metadata = {
        (row["prompt_sha256"], row["tool_schema_sha256"], row["max_output_tokens"])
        for group in rows.values()
        for row in group
    }
    if len(metadata) != 1:
        raise ValueError("Prompt, tool schema or output budget changed between trials")
    prompt, schema, output_budget = metadata.pop()
    if not prompt or not schema or output_budget != 256:
        raise ValueError("Unexpected trial request configuration")
    variants = {}
    for budget, group in rows.items():
        searched = [row for row in group if row["evidence_utf8_bytes"] is not None]
        if not searched or any(row["evidence_utf8_bytes"] > budget for row in searched):
            raise ValueError("Missing evidence measurement or budget exceeded")
        variants[budget] = summarize(group) | {
            "evidence_bytes_p50": median(row["evidence_utf8_bytes"] for row in searched),
            "tool_output_bytes_p50": median(row["tool_output_utf8_bytes"] for row in searched),
        }
    baseline = variants[TOKEN_BUDGET]
    if baseline["evidence_bytes_p50"] <= 0:
        raise ValueError("Baseline ran without evidence")
    return {
        "evaluation": "single_mock_model_with_local_postgresql",
        "dataset": CASES.relative_to(ROOT).as_posix(),
        "dataset_sha256": dataset_digest,
        "excluded_case_ids": unsupported,
        "configuration": {
            "retrieval_mode": "bm25",
            "rerank": False,
            "candidate_depth": CANDIDATE_DEPTH,
            "max_context_passages": 5,
            "context_budgets_utf8_bytes": BUDGETS,
            "embedding_model": embedding.model,
            "answer_model": "knowledge-mock-v1",
            "system_prompt_sha256": prompt,
            "tool_schema_sha256": schema,
            "max_output_tokens": output_budget,
        },
        "acceptance": {
            "max_previously_passing_answer_losses": 0,
            "max_previously_hit_case_losses": 0,
            "minimum_evidence_p50_reduction": MIN_EVIDENCE_REDUCTION,
        },
        "variants": {str(budget): trial for budget, trial in variants.items()},
        "comparisons": {
            str(budget): compare(baseline, trial)
            for budget, trial in variants.items()
            if budget != TOKEN_BUDGET
        },
        "live_model_requests": 0,
        "live_provider_cost_usd": "0",
        "live_token_usage": None,
        "production_cost_projection_usd": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with isolated_database(environ["TEST_DATABASE_URL"]) as engine:
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            report = asyncio.run(evaluate(connection))
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
