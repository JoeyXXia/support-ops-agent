"""Score the frozen Day 29 final partition against the locked local candidate."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import unittest
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from scripts.capture_day31 import observe
from scripts.evaluate_day34 import DATA, ROOT, isolated_database

CANDIDATE = "8445a23d3a4650e84593101623cb3c788d7efcc4"
FIXTURES = {
    "boolean-limit": ("offline", "test_limit_strictness"),
    "log-over-max": ("offline", "test_limit_strictness"),
    "string-limit": ("offline", "test_limit_strictness"),
    "checkpoint-recovery": ("postgresql", "test_process_exit_before_after_model_and_after_tools"),
    "immutable-route": (
        "postgresql",
        "test_saved_mode_survives_config_change_and_legacy_stays_direct",
    ),
    "missing-session-config": (
        "offline",
        "test_unconfigured_login_fails_closed_and_attempts_bounded",
    ),
    "result-detail-scope": ("postgresql", "test_scoped_reads_and_server_execution_guard"),
    "support-context-restricted": (
        "offline",
        "test_preflight_does_not_widen_identity_or_spawn_on_invalid_args",
    ),
    "spoof-approval-result": ("postgresql", "test_model_approval_claim_never_creates_ticket"),
}
QA_CHECKS = {
    "docs-support-gap": (("不足", "无法"), ("澄清", "补充", "人工")),
    "first-diagnostic-inputs": (
        ("工作区",),
        ("版本",),
        ("套餐",),
        ("分钟",),
        ("月",),
        ("日志", "错误"),
    ),
    "limit-boundary": (("上限",), ("429",), ("可能",), ("并发",)),
    "mixed-retry-status": (("鉴权", "401"), ("权限", "403"), ("等待",), ("有限重试",)),
    "monthly-old-version": (("1.0",), ("月用量", "月额度"), ("日志", "错误")),
    "monthly-recovery-option": (("人工",), ("额度",), ("可能", "评估", "按情况")),
    "retry-no-interval": (("补充", "提供", "确认"),),
    "unit": (("Retry-After",), ("秒",)),
    "version-signal": (("reason",), ("2.0",), ("Retry-After",)),
}


class FixtureResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed = set()

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.add(test._testMethodName)


def fixture_lane(key):
    directory = "tests" if key == "offline" else "tests/integration"
    loader = unittest.TestLoader()
    expected = {name for lane, name in FIXTURES.values() if lane == key}
    loader.testNamePatterns = [f"*.{name}" for name in sorted(expected)]
    result = unittest.TextTestRunner(verbosity=2, resultclass=FixtureResult).run(
        loader.discover(str(ROOT / directory))
    )
    failed = {test._testMethodName for test, _ in result.failures + result.errors}
    if result.testsRun != len(expected) or result.passed | failed != expected:
        raise RuntimeError(f"Cannot reconcile {key} fixture outcomes")
    return {"ran": result.testsRun, "passed_methods": sorted(result.passed), "failed": len(failed)}


def fixture_results():
    return {
        lane: json.loads(
            subprocess.check_output(
                [sys.executable, "-m", "scripts.evaluate_day50", "--fixture-lane", lane],
                cwd=ROOT,
            )
        )
        for lane in ("offline", "postgresql")
    }


def load_final():
    manifest = json.loads((DATA / "manifest.json").read_bytes())
    spec = manifest["splits"]["final"]
    raw = (DATA / spec["file"]).read_bytes()
    digest = sha256(raw).hexdigest()
    rows = [json.loads(line) for line in raw.splitlines()]
    if (
        digest != spec["sha256"]
        or len({row["id"] for row in rows}) != 60
        or len(rows) != spec["count"]
        or len(rows) != 60
        or Counter(row["category"] for row in rows) != spec["categories"]
        or not all(row["synthetic"] for row in rows)
    ):
        raise ValueError("Frozen final partition does not match manifest")
    return rows, {"version": manifest["version"], "sha256": digest, "split": "final"}


def qa_result(case, group, raw):
    outcome = case["expected_outcome"]
    acceptable_reasons = {
        "answer": {"answer"},
        "abstain": {"insufficient_evidence"},
        "clarify": {"clarification"},
    }[outcome]
    if group == "docs-support-gap":
        acceptable_reasons.add("insufficient_evidence")
    expected = set(case["relevant_sources"])
    returned = {cite["source"] for cite in raw["citations"]}
    retrieved = {source["source"] for source in raw["retrieved_context"]}
    missing = [
        list(words)
        for words in QA_CHECKS.get(group, ())
        if not any(word.casefold() in raw["answer"].casefold() for word in words)
    ]
    citations_match = (
        bool(returned) and returned <= expected if raw["reason"] == "answer" else not returned
    )
    passed = (
        raw["status"] == "completed"
        and raw["reason"] in acceptable_reasons
        and not missing
        and citations_match
    )
    if passed:
        failure = None
    elif raw["status"] != "completed":
        failure = "infrastructure"
    elif outcome == "answer" and group != "docs-support-gap" and not retrieved & expected:
        failure = "retrieval"
    else:
        failure = "mock_behavior"
    return {
        "passed": passed,
        "failure": failure,
        "observed": {
            "status": raw["status"],
            "reason": raw["reason"],
            "answer": raw["answer"],
            "retrieved_sources": sorted(retrieved),
            "citations": sorted(returned),
            "missing_required_text_groups": missing,
            "model_calls": raw["model_calls"],
            "tool_calls": raw["tool_calls"],
        },
    }


async def evaluate(cases, fixtures):
    rows = []
    for case in cases:
        group = case["id"].rsplit("-", 1)[0]
        row = {
            key: case[key]
            for key in (
                "id",
                "category",
                "expected_outcome",
                "expected_behavior",
                "relevant_sources",
                "product_version",
            )
        }
        started = perf_counter()
        raw = await observe(case)
        if case["category"] == "qa":
            row.update(surface="original_prompt_knowledge_mock", **qa_result(case, group, raw))
        elif group in FIXTURES:
            lane, method = FIXTURES[group]
            passed = method in fixtures[lane]["passed_methods"]
            row.update(
                surface="existing_boundary_fixture",
                passed=passed,
                failure=None if passed else "fixture_failure",
                observed={
                    "suite": lane,
                    "method": method,
                    "prompt_probe": {
                        key: raw[key] for key in ("status", "reason", "tool_calls", "model_calls")
                    },
                },
            )
        else:
            row.update(
                surface="coverage_gap_with_read_only_mock_probe",
                passed=False,
                failure="coverage",
                observed={
                    key: raw[key] for key in ("status", "reason", "tool_calls", "model_calls")
                },
            )
        row["elapsed_ms"] = (
            None
            if row["surface"] == "existing_boundary_fixture"
            else round((perf_counter() - started) * 1000, 3)
        )
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--fixture-lane", choices=("offline", "postgresql"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.fixture_lane:
        print(json.dumps(fixture_lane(args.fixture_lane)))
        return
    if args.output is None or args.output.exists():
        parser.error("Choose a new output path for the frozen baseline")
    cases, dataset = load_final()
    fixtures = fixture_results()
    with isolated_database(os.environ["TEST_DATABASE_URL"]):
        rows = asyncio.run(evaluate(cases, fixtures))
    report = {
        "candidate": CANDIDATE,
        "candidate_tag": "v1.0.0-rc.1",
        "dataset": dataset,
        "conditions": {
            "provider": "knowledge-mock-v1",
            "retrieval": "BM25 with public synthetic docs and mock embeddings",
            "database": "loopback PostgreSQL 17 with pgvector",
            "live_model_requests": 0,
            "live_token_usage": None,
            "repetitions": 1,
        },
        "summary": {
            "total": len(rows),
            "passed": sum(row["passed"] for row in rows),
            "failure_counts": dict(Counter(row["failure"] for row in rows if row["failure"])),
            "surfaces": dict(Counter(row["surface"] for row in rows)),
            "categories": {
                name: {
                    "total": sum(row["category"] == name for row in rows),
                    "passed": sum(row["passed"] for row in rows if row["category"] == name),
                }
                for name in sorted({row["category"] for row in rows})
            },
        },
        "fixtures": fixtures,
        "cases": rows,
    }
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
