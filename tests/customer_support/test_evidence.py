import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from rag.evidence import DeepSeekEvidenceJudge, EvidenceDecision, validate_decision
from rag import policy


HIT = {"chunk_id": "c1", "title": "政策", "content": "原文", "source": "policy.md", "score": 0.8}


def test_judge_rejects_fabricated_citation():
    with pytest.raises(ValueError, match="不属于"):
        validate_decision({"status": "sufficient", "supported_chunk_ids": ["unknown"]}, [HIT])


@pytest.mark.parametrize("status", ["sufficient", "partial", "insufficient", "unavailable"])
def test_policy_uses_evidence_status(monkeypatch, status):
    import rag.retrieval as rag
    class KB:
        def search(self, *args, **kwargs):
            return [HIT]
    class Judge:
        def judge(self, question, candidates):
            return EvidenceDecision(status=status, supported_chunk_ids=["c1"] if status in {"sufficient", "partial"} else [], missing_information="缺少信息")
    monkeypatch.setattr(rag, "get_policy_knowledge_base", lambda: KB())
    result = policy.search_policy("问题", evidence_judge=Judge(), evidence_enabled=True)
    assert result["evidence_status"] == status
    assert bool(result["references"]) == (status in {"sufficient", "partial"})


def test_judge_failure_does_not_pass_unchecked_evidence(monkeypatch):
    import rag.retrieval as rag
    class KB:
        def search(self, *args, **kwargs):
            return [HIT]
    class BrokenJudge:
        def judge(self, *args):
            raise TimeoutError("模拟超时")
    monkeypatch.setattr(rag, "get_policy_knowledge_base", lambda: KB())
    result = policy.search_policy("问题", evidence_judge=BrokenJudge(), evidence_enabled=True)
    assert result["evidence_status"] == "unavailable"
    assert result["references"] == []


def test_disabled_evidence_keeps_original_result(monkeypatch):
    import rag.retrieval as rag
    class KB:
        def search(self, *args, **kwargs):
            return [HIT]
    monkeypatch.setattr(rag, "get_policy_knowledge_base", lambda: KB())
    result = policy.search_policy("问题", evidence_enabled=False)
    assert "evidence_status" not in result
    assert result["references"] == [HIT]


def test_policy_defaults_to_evidence_without_rerank(monkeypatch):
    import rag.retrieval as rag

    monkeypatch.delenv("RAG_EVIDENCE_CHECK_ENABLED", raising=False)
    monkeypatch.delenv("RAG_RERANK_ENABLED", raising=False)
    search = MagicMock(return_value=[HIT])
    monkeypatch.setattr(rag, "get_policy_knowledge_base", lambda: SimpleNamespace(search=search))
    judge = MagicMock()
    judge.judge.return_value = EvidenceDecision(status="insufficient")

    result = policy.search_policy("问题", evidence_judge=judge)

    assert result["evidence_status"] == "insufficient"
    assert result["references"] == []
    assert search.call_args.kwargs["use_reranker"] is False
    judge.judge.assert_called_once_with("问题", [HIT])


def test_policy_evidence_can_be_disabled_by_environment(monkeypatch):
    import rag.retrieval as rag

    monkeypatch.setenv("RAG_EVIDENCE_CHECK_ENABLED", "false")
    monkeypatch.setattr(rag, "get_policy_knowledge_base", lambda: SimpleNamespace(search=lambda *a, **k: [HIT]))
    judge = MagicMock()

    result = policy.search_policy("问题", evidence_judge=judge)

    assert "evidence_status" not in result
    judge.judge.assert_not_called()


def test_judge_parses_structured_output_and_only_sends_evidence():
    model = MagicMock()
    model.bind.return_value.invoke.return_value = SimpleNamespace(content=json.dumps({
        "status": "sufficient", "supported_chunk_ids": ["c1"], "missing_information": ""
    }))
    decision = DeepSeekEvidenceJudge(model=model).judge("政策问题", [HIT])
    assert decision.status == "sufficient"
    assert decision.supported_chunk_ids == ["c1"]
    model.bind.assert_called_once_with(response_format={"type": "json_object"})
    messages = model.bind.return_value.invoke.call_args.args[0]
    payload = json.loads(messages[1].content)
    assert payload["question"] == "政策问题"
    assert payload["candidates"][0]["chunk_id"] == "c1"
    assert "score" not in payload["candidates"][0]
