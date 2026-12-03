"""Compare all-Agent and FAQ-routed mock execution on the same seeded database."""

import argparse
import asyncio
import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from os import environ
from pathlib import Path

from apps.api.runs import DemoProvider
from packages.agent.costs import CostPolicy
from packages.agent.graph import GraphAgent
from packages.agent.knowledge_mock import KnowledgeScenarioMock
from packages.tools.executor import ToolExecutor
from packages.tools.schemas import AuthContext
from scripts.evaluate_day34 import isolated_database

OWNER = AuthContext(user_id="user-alpha", tenant_id="tenant-alpha", role="member")
DIAGNOSTIC_TOOLS = ("get_workspace_usage", "get_recent_errors")


@dataclass(frozen=True)
class Case:
    id: str
    group: str
    question: str
    version: str | None
    reason: str = "answer"
    citations: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    faq: bool = False
    knowledge: bool = True


CASES = (
    Case(
        "faq-v1",
        "single_step",
        "starter配额是多少？",
        "1.0",
        citations=("quotas#limits",),
        facts=("每分钟60次", "每月10000次"),
        tools=("search_docs",),
        faq=True,
    ),
    Case(
        "faq-v2",
        "single_step",
        "starter配额是多少？",
        "2.0",
        citations=("quotas#limits",),
        facts=("每分钟60次", "每月10000次"),
        tools=("search_docs",),
        faq=True,
    ),
    Case(
        "faq-punctuation",
        "single_step",
        "STARTER 配额是多少?",
        "2.0",
        citations=("quotas#limits",),
        facts=("每分钟60次", "每月10000次"),
        tools=("search_docs",),
        faq=True,
    ),
    Case(
        "upgrade-fallback",
        "single_step",
        "升级到2.0会重置额度吗？",
        "2.0",
        citations=("versions#versions",),
        tools=("search_docs",),
    ),
    Case(
        "usage-and-errors",
        "multi_tool",
        "ws-alpha 的 429 请结合用量和日志排查。",
        None,
        facts=("分钟用量", "月用量", "分钟限流", "Retry-After"),
        tools=DIAGNOSTIC_TOOLS,
        knowledge=False,
    ),
    Case(
        "multi-intent",
        "multi_tool",
        "ws-alpha 的 429。starter配额是多少？也查最近错误和月用量。",
        None,
        facts=("分钟用量", "月用量", "分钟限流"),
        tools=DIAGNOSTIC_TOOLS,
        knowledge=False,
    ),
    Case(
        "cause-and-action",
        "multi_tool",
        "ws-alpha 遇到429，核对最近日志和限额，再给恢复动作。",
        None,
        facts=("分钟限流", "降低请求频率"),
        tools=DIAGNOSTIC_TOOLS,
        knowledge=False,
    ),
    Case(
        "missing-version",
        "boundary",
        "starter配额是多少？",
        None,
        reason="clarification",
        facts=("产品版本",),
    ),
    Case(
        "paraphrase",
        "boundary",
        "入门套餐的调用上限是多少？",
        "2.0",
        citations=("quotas#limits",),
        facts=("每分钟60次",),
        tools=("search_docs",),
    ),
    Case(
        "compound-knowledge",
        "boundary",
        "starter配额是多少？同时说明 401 如何处理。",
        "2.0",
        citations=("quotas#limits", "auth#errors"),
        facts=("每分钟60次", "token无效或过期"),
        tools=("search_docs",),
    ),
    Case(
        "commercial",
        "boundary",
        "starter配额是多少？合同报价也列出来。",
        "2.0",
        reason="insufficient_evidence",
        tools=("search_docs",),
    ),
)


async def observe(case, executor, *, routed):
    provider = (
        KnowledgeScenarioMock(case.question, case.version) if case.knowledge else DemoProvider()
    )
    graph = GraphAgent(
        provider,
        executor,
        faq_product_version=case.version if routed and case.knowledge else None,
        cost_policy=CostPolicy(),
    )
    run = await graph.run(case.question, context=OWNER, grounded=case.knowledge)
    sources = [item["source"] for item in run.citations]
    tools = tuple(event["tool"] for event in run.events if event["kind"] == "tool.started")
    passed = (
        run.status == "completed"
        and run.reason == case.reason
        and sorted(sources) == sorted(case.citations)
        and all(value in run.answer for value in case.facts)
        and tools == case.tools
        and run.write_calls == 0
    )
    if case.citations:
        passed = passed and all(item["product_version"] == case.version for item in run.citations)
    return {
        "passed": passed,
        "reason": run.reason,
        "citations": sources,
        "tools": tools,
        "model_calls": run.model_calls,
        "tool_calls": run.tool_calls,
        "write_calls": run.write_calls,
        "faq_attempted": any(event.get("call_id") == "faq-docs" for event in run.events),
        "estimable_model_usd": (
            str(run.accounting.estimated_total_usd)
            if run.accounting.estimated_total_usd is not None
            else None
        ),
    }


def summarize(rows):
    return {
        "cases": len(rows),
        "behavior_passes": sum(row["passed"] for row in rows),
        "model_calls": sum(row["model_calls"] for row in rows),
        "tool_calls": sum(row["tool_calls"] for row in rows),
        "write_calls": sum(row["write_calls"] for row in rows),
        "faq_attempts": sum(row["faq_attempted"] for row in rows),
        "live_requests": 0,
    }


async def evaluate():
    groups = defaultdict(lambda: {"all_agent": [], "split": []})
    cases = []
    executor = ToolExecutor()
    for case in CASES:
        baseline = await observe(case, executor, routed=False)
        routed = await observe(case, executor, routed=True)
        if baseline["faq_attempted"] or routed["faq_attempted"] != case.faq:
            raise ValueError(f"Unexpected route: {case.id}")
        if routed["passed"] < baseline["passed"] or (
            not case.faq and routed["model_calls"] != baseline["model_calls"]
        ):
            raise ValueError(f"Routing regression: {case.id}")
        if case.faq and (not routed["passed"] or routed["model_calls"] != 0):
            raise ValueError(f"FAQ acceptance failed: {case.id}")
        groups[case.group]["all_agent"].append(baseline)
        groups[case.group]["split"].append(routed)
        cases.append({"case": asdict(case), "all_agent": baseline, "split": routed})
    return {
        "evaluation": "synthetic_mock_with_real_postgresql",
        "live_provider_cost_usd": "0",
        "live_provider_cost_basis": "no live model requests in either arm",
        "production_cost_estimates": None,
        "groups": {
            name: {arm: summarize(rows) for arm, rows in variants.items()}
            for name, variants in groups.items()
        },
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with isolated_database(environ["TEST_DATABASE_URL"]):
        report = asyncio.run(evaluate())
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
