"""普通和流式问答共用的证据检查与引用编号整理。"""

import re

from app.services.prompt import NO_EVIDENCE

# 兼容模型没有完全遵守提示、在拒答后面又列举无关资料的情况。
_REFUSAL = re.compile(
    r"^(?:很?抱歉[，,]?)?(?:(?:根据|依据|在|从|就)[^。！？]{0,32}[，,])?"
    r"(?:"
    r"(?:(?:根据|依据|从|在|就|当前|现有|所给|给定|提供的|所提供的|相关|参考|这些|已有|上述|以下|本|您提供的)*"
    r"(?:资料|知识库|文档|上下文|材料|信息)(?:库|中|里|内|显示|并|暂|都|均|还|[，,])*)"
    r"(?:未(?:能)?(?:找到|检索到|提及|提供|包含|涉及|说明|给出)|没(?:有|找到|能找到)|无|不足|缺少|缺乏)"
    r"|(?:当前|暂时)?(?:没有|未找到|未检索到|缺乏|无)(?:任何|足够|充分|相关|可靠|可用|直接|明确|的)*(?:依据|资料|信息|证据|材料)"
    r"|无法(?:直接|准确)?(?:回答|根据(?:上述|现有|所给)?资料回答)"
    r")"
)
# 只重排普通正文中的编号，跳过 Markdown 代码、链接和脚注定义。
_REFERENCE = re.compile(
    r"```[\s\S]*?```|`[^`\n]*`|"
    r"(?<![\\!\w])\[(?:[^\]\n]+)\]\([^\n)]*\)|"
    r"(?<![\\!])(?:\[|【)(?P<ids>\d{1,2}(?:\s*[,，、]\s*\d{1,2})*)(?:\]|】)(?![(:])"
)


def insufficient(text: str) -> bool:
    lead = re.sub(r'[\s*"“”「」#>_\x60]', '', text[:120])
    return lead.startswith(NO_EVIDENCE.rstrip("。")) or bool(_REFUSAL.match(lead))


def answer_with_sources(answer: str, retrieved: list[dict]) -> dict:
    """按正文首次引用的次序返回片段，移除不存在的来源编号。"""
    if not retrieved or not answer.strip() or insufficient(answer):
        return {"answer": NO_EVIDENCE, "sources": []}
    numbers = {}

    def renumber(match: re.Match) -> str:
        if not match["ids"]:
            return match[0]
        labels = []
        for number in dict.fromkeys(map(int, re.findall(r"\d+", match["ids"]))):
            if 1 <= number <= len(retrieved):
                labels.append(f"[{numbers.setdefault(number, len(numbers) + 1)}]")
        return "".join(labels)

    text = _REFERENCE.sub(renumber, answer).strip()
    return {"answer": text or NO_EVIDENCE, "sources": [retrieved[n - 1] for n in numbers]}
