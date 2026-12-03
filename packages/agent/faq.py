"""The deliberately narrow FAQ rule for the built-in knowledge demo."""

from .grounding import GroundedDecision
from .models import ModelResponse, ToolCall

FAQ_MODEL = "deterministic-faq"
FAQ_QUESTIONS = {"starter配额是多少", "starter 配额是多少"}
FAQ_SOURCE = "quotas#limits"


def faq_request(question, product_version):
    if product_version not in {"1.0", "2.0"}:
        return None
    if question.strip().casefold().replace("？", "?").removesuffix("?") not in FAQ_QUESTIONS:
        return None
    return ModelResponse(
        model=FAQ_MODEL,
        mode="mock",
        text="",
        tool_calls=[
            ToolCall(
                call_id="faq-docs",
                name="search_docs",
                arguments={"question": question, "product_version": product_version},
            )
        ],
    )


def faq_response(evidence, product_version):
    matches = [item for item in evidence.values() if item["source"] == FAQ_SOURCE]
    if not matches or any(item["product_version"] != product_version for item in matches):
        return None
    if len({item["body"] for item in matches}) != 1:
        return None
    return ModelResponse(
        model=FAQ_MODEL,
        mode="mock",
        text=GroundedDecision(
            status="answered", citation_ids=[matches[0]["chunk_id"]]
        ).model_dump_json(),
    )
