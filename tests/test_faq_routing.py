"""Focused regression for exact FAQ routing and evidence-driven fallback."""

import unittest

from packages.agent.graph import GraphAgent
from packages.agent.knowledge_mock import KnowledgeScenarioMock
from packages.tools.executor import ToolExecutor
from packages.tools.schemas import AuthContext, DocEvidence, SearchDocsResult, ToolResult

OWNER = AuthContext(user_id="user-alpha", tenant_id="tenant-alpha", role="member")


class EvidenceExecutor(ToolExecutor):
    def __init__(self, sources):
        super().__init__()
        self.sources = sources
        self.requests = []

    async def execute_async(self, name, arguments, *, context):
        self.requests.append((name, arguments, context))
        return ToolResult(tool=name, ok=True, data=SearchDocsResult(sources=self.sources))


def item(chunk_id, body):
    return DocEvidence(
        chunk_id=chunk_id,
        body=body,
        source="quotas#limits",
        source_path="data/demo/docs/quotas.md",
        version_number=1,
        product_version="2.0",
        start_line=10,
        end_line=10,
    )


class FaqRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def run_with(self, question, sources):
        executor = EvidenceExecutor(sources)
        agent = GraphAgent(
            KnowledgeScenarioMock(question, "2.0"), executor, faq_product_version="2.0"
        )
        result = await agent.run(question, context=OWNER, grounded=True)
        return result, executor.requests

    async def test_exact_faq_uses_scoped_lookup_and_verified_citation_without_model(self):
        question = "starter配额是多少？"
        result, requests = await self.run_with(question, [item("1", "每分钟60次")])
        self.assertEqual(
            (result.status, result.reason, result.model_calls), ("completed", "answer", 0)
        )
        self.assertEqual([citation["chunk_id"] for citation in result.citations], ["1"])
        self.assertEqual(
            requests, [("search_docs", {"question": question, "product_version": "2.0"}, OWNER)]
        )
        self.assertFalse(result.accounting.calls)

    async def test_conflict_or_missing_evidence_falls_back_without_repeating_lookup(self):
        for sources, reason in (
            ([], "insufficient_evidence"),
            ([item("1", "每分钟60次"), item("2", "每分钟30次")], "conflicting_evidence"),
        ):
            with self.subTest(reason=reason):
                result, requests = await self.run_with("starter配额是多少？", sources)
                self.assertEqual((result.reason, result.model_calls, len(requests)), (reason, 1, 1))
                self.assertFalse(result.citations)

    async def test_compound_question_keeps_ordinary_agent_path(self):
        result, requests = await self.run_with(
            "starter配额是多少？也解释最近 429。", [item("1", "每分钟60次")]
        )
        self.assertEqual((result.model_calls, len(requests)), (2, 1))
        self.assertFalse(any(event.get("call_id") == "faq-docs" for event in result.events))
