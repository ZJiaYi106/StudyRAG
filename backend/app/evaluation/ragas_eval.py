"""使用 RAGAS 0.4 的单样本指标，直接传入文本和检索片段。"""

import logging
import math

from openai import AsyncOpenAI

from app.config import settings

logger = logging.getLogger(__name__)


class RAGASEvaluator:
    """同一轮评测复用模型客户端，结束后调用 aclose。"""

    def __init__(self):
        # 只在执行评测时导入，依赖异常由路由单独报告。
        from ragas.embeddings.base import embedding_factory
        from ragas.llms.base import llm_factory
        from ragas.metrics.collections import (
            AnswerRelevancy, ContextPrecisionWithReference, ContextPrecisionWithoutReference,
            ContextRecall, Faithfulness,
        )

        self.chat = AsyncOpenAI(
            api_key=settings.llm_api_key.get_secret_value(), base_url=settings.llm_api_base,
        )
        self.embedding = AsyncOpenAI(
            api_key=settings.embedding_api_key.get_secret_value(), base_url=settings.embedding_api_base,
        )
        llm = llm_factory(settings.llm_model, client=self.chat, temperature=0)
        embeddings = embedding_factory("openai", model=settings.embedding_model, client=self.embedding)
        self.faithfulness = Faithfulness(llm=llm)
        self.relevancy = AnswerRelevancy(llm=llm, embeddings=embeddings)
        self.precision = ContextPrecisionWithReference(llm=llm)
        self.precision_without_reference = ContextPrecisionWithoutReference(llm=llm)
        self.recall = ContextRecall(llm=llm)

    async def aclose(self):
        await self.chat.close()
        await self.embedding.close()

    async def evaluate_single(
        self, question: str, answer: str, contexts: list[str], ground_truth: str = "",
    ) -> dict[str, float | str]:
        tasks = {
            "faithfulness": (self.faithfulness, {"response": answer, "retrieved_contexts": contexts}),
            "answer_relevancy": (self.relevancy, {"response": answer}),
        }
        if ground_truth:
            reference = {"reference": ground_truth, "retrieved_contexts": contexts}
            tasks["context_precision"] = (self.precision, reference)
            tasks["context_recall"] = (self.recall, reference)
        else:
            tasks["context_precision"] = (
                self.precision_without_reference, {"response": answer, "retrieved_contexts": contexts}
            )

        scores = {}
        for name, (metric, inputs) in tasks.items():
            try:
                result = await metric.ascore(user_input=question, **inputs)
                score = float(result.value)
                if not math.isfinite(score):
                    raise ValueError("指标未返回有效数字")
                scores[name] = round(score, 4)
            except Exception as exc:
                logger.warning("评测指标 %s 失败: %s", name, exc)
                scores[name] = f"error: {exc}"
        return scores
