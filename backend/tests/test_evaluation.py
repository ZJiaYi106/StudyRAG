"""实际执行 RAGAS 指标，仅替换模型的联网方法。"""

from contextlib import aclosing
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.evaluation.ragas_eval import RAGASEvaluator
from app.main import app


async def test_real_metrics_with_offline_responses(monkeypatch):
    monkeypatch.setenv("RAGAS_DO_NOT_TRACK", "true")
    answers = {
        "StatementGeneratorOutput": {"statements": ["1+1=2"]},
        "NLIStatementOutput": {"statements": [{"statement": "1+1=2", "reason": "yes", "verdict": 1}]},
        "ContextPrecisionOutput": {"reason": "yes", "verdict": 1},
        "ContextRecallOutput": {"classifications": [
            {"statement": "1+1=2", "reason": "yes", "attributed": 1}
        ]},
        "AnswerRelevanceOutput": {"question": "1+1=?", "noncommittal": 0},
    }

    async def generate(prompt, model):
        return model(**answers[model.__name__])

    async with aclosing(RAGASEvaluator()) as evaluator:
        monkeypatch.setattr(evaluator.faithfulness.llm, "agenerate", generate)
        embeddings = evaluator.relevancy.embeddings
        monkeypatch.setattr(embeddings, "aembed_text", AsyncMock(return_value=[1.0, 0.0]))
        monkeypatch.setattr(embeddings, "aembed_texts", AsyncMock(return_value=[[1.0, 0.0]] * 3))

        scores = await evaluator.evaluate_single("1+1=?", "2", ["1+1=2"], "2")
        assert scores == {
            "faithfulness": 1.0, "context_precision": 1.0,
            "context_recall": 1.0, "answer_relevancy": 1.0,
        }
        without_reference = await evaluator.evaluate_single("1+1=?", "2", ["1+1=2"])
        assert "context_recall" not in without_reference
        assert without_reference["context_precision"] == 1.0


def test_unavailable_dependency_reported_before_asking():
    with patch("app.routers.eval._load_dataset", return_value=[{"question": "Q"}]), \
            patch("app.routers.eval.RAGASEvaluator", side_effect=ImportError("unsupported version")), \
            patch("app.routers.eval.ask") as ask:
        response = TestClient(app).post("/api/eval/run")
    assert response.status_code == 503
    assert "unsupported version" in response.json()["detail"]
    ask.assert_not_called()


def test_failed_metrics_do_not_report_empty_success():
    evaluator = AsyncMock()
    evaluator.evaluate_single.return_value = {"faithfulness": "error: test"}
    with patch("app.routers.eval._load_dataset", return_value=[{"question": "Q"}]), \
            patch("app.routers.eval.RAGASEvaluator", return_value=evaluator), \
            patch("app.routers.eval.ask", return_value={"answer": "A", "sources": []}):
        response = TestClient(app).post("/api/eval/run")
    assert response.status_code == 502
    evaluator.aclose.assert_awaited_once()
