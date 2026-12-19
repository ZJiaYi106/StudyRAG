"""从已提交的分块提取图谱条目。只缓存单篇资料的特征，跨文件关系按当前账号重算。"""

from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass
from pathlib import Path
import re
from threading import Lock
import unicodedata

import jieba.analyse
import numpy as np

from app.models.document import DocumentListItem, GraphEntry, GraphSource, KnowledgeGraph
from app.services import graph_jobs
from app.services.document_graph import _centroids, document_edges
from app.services.graph_extraction import Extraction, clean, find_anchor, sample_indices
from app.utils.registry import list_records


# 双语别名只用于命中原文，未出现的术语不创建节点。其他领域从标题和正文提取。
_TOPICS = {
    "注意力机制": r"自注意力|多头注意力|\battention\b|transformer架构",
    "语义检索": r"向量检索|语义检索|句向量|sentence embedding|dense (?:passage )?retrieval|late interaction|\b(?:colbert\w*|s?bert)\b|双向编码",
    "检索增强生成": r"检索增强|retrieval.augmented generation|(?<!dense )passage retrieval|fusion.in.decoder|\brag\b",
    "生成质量评估": r"(?:rag|检索增强).*?(?:测评|评估|评测)|(?:evaluation|evaluating|benchmark).{0,65}(?:rag\b|retrieval.augmented)",
    "长上下文": r"长上下文|long.contexts?|positional attention bias|lost in the middle",
    "语言模型应用": r"语义解析|知识图谱|查询扩展|人工智能指数|ai index|大语言模型|large language models?",
}
_CONCEPTS = {
    "自注意力": r"自注意力|self.attention", "多头注意力": r"多头注意力|multi.head attention",
    "位置编码": r"位置编码|positional encod\w*", "Transformer": r"\btransformers?\b",
    "编码器": r"编码器|\bencoders?\b", "解码器": r"解码器|\bdecoders?\b",
    "预训练": r"预训练|\bpre.?train(?:ing|ed)\b", "微调": r"微调|fine.tun(?:ing|ed)",
    "词向量": r"词向量|word embedding", "句向量": r"句向量|sentence embedding",
    "向量检索": r"向量检索|dense (?:passage )?retriev\w*", "余弦相似度": r"余弦相似度|cosine similarity",
    "交叉编码器": r"交叉编码器|cross.encoder", "对比学习": r"对比学习|contrastive learning",
    "重排序": r"重排序?|re.ranking|\breranking\b", "知识图谱": r"知识图谱|knowledge graphs?",
    "问题改写": r"问题改写|query rewriting", "查询扩展": r"查询扩展|query expansion",
    "分块策略": r"分块|chunking", "提示工程": r"提示工程|prompt engineering",
    "语义解析": r"语义解析|semantic parsing", "大语言模型": r"大语言模型|large language models?|\bllms?\b",
    "开放域问答": r"开放域问答|open.domain (?:qa|question answering)", "问答系统": r"问答系统|question.answering",
    "位置偏差": r"位置偏差|position(?:al)? bias|positional attention bias",
    "上下文窗口": r"上下文窗口|context (?:window|length)", "长文本": r"长文本|long.contexts?",
    "忠实度": r"忠实度|faithfulness", "相关性": r"相关性|(?:context|answer) relevance",
    "事实性": r"事实性|factuality|factual consistency", "幻觉": r"幻觉|\bhallucination",
    "人工评估": r"人工评估|human (?:evaluation|judg(?:e)?ment|annotation)",
    "多语言": r"多语言|multilingual", "召回率": r"召回率|\brecall\b",
    "准确率": r"准确率|\baccuracy\b", "机器翻译": r"机器翻译|machine translation",
    "BERT": r"\bbert\b", "BM25": r"\bbm25\b", "DPR": r"\bdpr\b", "GPT": r"\bgpt\b",
    "RAG": r"\brag\b|检索增强生成|retrieval.augmented generation",
    "人工智能": r"人工智能|artificial intelligence",
    "AI 指数": r"人工智能指数|ai index", "算力": r"算力|computing power",
    "推理成本": r"推理成本|inference cost",
}
_TOPICS_RE = {k: re.compile(v, re.I | re.ASCII) for k, v in _TOPICS.items()}
_CONCEPTS_RE = {k: re.compile(v, re.I | re.ASCII) for k, v in _CONCEPTS.items()}
_NOISE = set("介绍 问题 笔记 课程 资料 文档 研究 学习 实验 前言 目录 方法 总结 分析 方案 概述 通过 可以 一个 我们 年份 报告 任务 模型 数据 内容 结果 来源 标题".split())
_STOP_EN = set("the for and with about are from this that into how what not their was have were these they other using use can which more than chapter introduction review".split())
_ABSTRACT = re.compile(r"(?:\babstract\b|摘\s*要)\s*[：:—.-]?\s*", re.I | re.ASCII)
_FRONT_MATTER = re.compile(
    r"@|copyright|all rights reserved|grants permission|proceedings of|arxiv:|equal contribution|"
    r"listing order|crucially involved|author contributions|acknowledg[e]?ments\b", re.I)


@dataclass
class Profile:
    centroid: np.ndarray | None
    topic: str | None
    terms: dict[str, GraphSource]
    sections: list[GraphSource]
    topic_source: GraphSource | None = None


_cache: OrderedDict[tuple, Profile] = OrderedDict()
_lock = Lock()


def _location(meta: dict) -> str:
    if meta.get("chapter"):
        return str(meta["chapter"])[:90]
    if meta.get("page"):
        unit = "张" if meta.get("file_type") == "pptx" else "页"
        return f"第 {meta['page']} {unit}"
    return f"片段 {int(meta.get('chunk_index', 0)) + 1}"


def _source(doc_id: str, location: str, text: str, start: int = 0) -> GraphSource:
    if start > 130:
        left = max(0, start - 72)
        text = "…" + text[left:]
    return GraphSource(document_id=doc_id, location=location,
                       excerpt=text[:240].strip() + ("…" if len(text) > 240 else ""))


def _keywords(title: str, sample: str) -> list[str]:
    """未覆盖的领域使用中文名词和反复出现的英文词，避免补出没有依据的主题。"""
    words = []
    chinese = " ".join(re.findall(r"[\u4e00-\u9fff]{2,}", sample[:16000]))
    if chinese:
        for word in jieba.analyse.extract_tags(chinese, topK=16, allowPOS=("n", "ns", "nz", "vn", "nr", "nt")):
            if word not in _NOISE and len(word) <= 12:
                words.append(word)
    tokens = re.findall(r"\b[a-zA-Z][a-zA-Z-]{3,24}\b", sample)
    counts = Counter(t.casefold() for t in tokens)
    for name, hits in counts.most_common(24):
        if name not in _STOP_EN and (hits > 1 or name in title.casefold()):
            words.append(next(t for t in tokens if t.casefold() == name))
    return sorted(words, key=lambda w: w.casefold() not in title.casefold())[:6]


def _profile(node: DocumentListItem, chunks: list, vector: np.ndarray | None,
             features: Extraction | None = None) -> Profile:
    title = unicodedata.normalize("NFKC", Path(node.filename).stem)
    rows = sorted(chunks)
    if not rows:
        return Profile(vector, None, {}, [])
    # 论文第一页经常以授权声明、会议名称和作者列表开头。优先选同一页内的摘要正文。
    abstracts = {}
    for index, location, text in rows[:12]:
        match = _ABSTRACT.search(text)
        if match and len(text) - match.end() >= 65:
            abstracts.setdefault(location, (index, location, text[match.end():]))
    locations = {}
    for _, location, text in rows:
        if location not in locations:
            snippet = abstracts[location][2] if location in abstracts else text
            locations[location] = _source(node.id, location, snippet)
        if len(locations) >= 10:
            break

    preferred = list(abstracts.values()) + sorted(rows, key=lambda row: bool(_FRONT_MATTER.search(row[2])))
    if features is not None:
        # 缓存不保存旧文档 ID、页码和段落。改名重传或换分块方案时重新从当前文件定位。
        def locate(anchor: str, label: str | None = None) -> GraphSource | None:
            for _, location, text in preferred:
                pos = find_anchor(text, anchor)
                if pos is not None:
                    if label in _CONCEPTS_RE and _FRONT_MATTER.search(text):
                        for _, alt_loc, alt_text in preferred:
                            match = _CONCEPTS_RE[label].search(alt_text)
                            if match and not _FRONT_MATTER.search(alt_text):
                                return _source(node.id, alt_loc, alt_text, match.start())
                    return _source(node.id, location, text, pos)
            return None

        evidence = locate(features.topic[1]) if features.topic else None
        # 同一术语作为上位主题或具体技术时，分别保留主题和跨主题的概念关系。
        aliases = {"检索增强生成": "RAG", "检索增强生成(RAG)": "RAG", "RAG技术": "RAG"}
        terms = {aliases.get(name, name): s for name, anchor in features.concepts if (s := locate(anchor, name))}
        topic = features.topic[0] if evidence else None
        if not topic and terms:
            # 模型给出的主题缺少原文证据时，以首个可验证的核心概念归类，不再次请求。
            topic = next(iter(terms))
            evidence = terms.pop(topic)
        return Profile(vector, topic, terms, list(locations.values()), evidence)

    # 离线、待提取或失败时保留本地图谱。
    sample = "\n".join(text for _, _, text in rows)
    scores = {}
    for name, pattern in _TOPICS_RE.items():
        count = len(pattern.findall(sample[:10000]))
        scores[name] = (100 + list(_TOPICS).index(name) * 10 if pattern.search(title) else 0) + min(count, 9)
    topic = max(scores, key=scores.get)
    if scores[topic] < 3:
        topic = None
    hits = []
    for label, pattern in _CONCEPTS_RE.items():
        count = len(pattern.findall(sample))
        if count:
            score = min(count, 24) + 50 * bool(pattern.search(title)) + 6 * bool(pattern.search(sample[:2400]))
            hits.append((score, label, pattern))
    hits.sort(key=lambda h: -h[0])
    candidates = [(label, pattern) for _, label, pattern in hits[:6]]
    if not topic or not candidates:
        for word in _keywords(title, sample):
            if not any(word.casefold() == k.casefold() for k, _ in candidates):
                candidates.append((word, re.compile(re.escape(word), re.I)))
    terms = {}
    for label, pattern in candidates[:7]:
        for _, location, text in preferred:
            match = pattern.search(text)
            if match:
                terms[label] = _source(node.id, location, text, match.start())
                break
    return Profile(vector, topic, terms, list(locations.values()))


def _profiles(owner: str, nodes: list[DocumentListItem], results: dict[str, graph_jobs.Result]) -> dict[str, Profile]:
    features = {doc_id: row.features for doc_id, row in results.items() if row.features is not None}
    keys = {n.id: (owner, n.id, n.created_at, n.chunk_count, n.filename,
                   features[n.id].model_dump_json() if n.id in features else None) for n in nodes}
    by_id = {n.id: n for n in nodes}
    active = set(keys.values())
    result = {}
    with _lock:
        for key in list(_cache):
            if key[0] == owner and key not in active:
                del _cache[key]
        for doc_id, key in keys.items():
            if key in _cache:
                result[doc_id] = _cache[key]
                _cache.move_to_end(key)
    missing = [doc_id for doc_id in keys if doc_id not in result]
    for pos in range(0, len(missing), 32):
        batch = set(missing[pos:pos + 32])
        texts = defaultdict(list)
        samples = {d: sample_indices(by_id[d].chunk_count) for d in batch}
        anchors = {}
        for d in batch & features.keys():
            f = features[d]
            anchors[d] = {s for _, s in f.concepts}
            if f.topic:
                anchors[d].add(f.topic[1])

        def collect(doc_id, meta, text):
            index = int(meta.get("chunk_index", 0))
            keep = index < 96 or index in samples[doc_id]
            looking = anchors.get(doc_id)
            if not (keep or looking) or not text.strip():
                return
            fragment = clean(text if looking else text[:1200])
            # 同内容以其他分块方案重新入库时，证据位置可能已变化。只额外保留命中的片段。
            hits = {a for a in looking if find_anchor(fragment, a) is not None} if looking else set()
            if hits:
                looking.difference_update(hits)
            if keep or hits:
                texts[doc_id].append((index, _location(meta), fragment if hits else fragment[:1200]))

        vectors = _centroids(owner, batch, collect)
        for doc_id in batch:
            profile = _profile(by_id[doc_id], texts[doc_id], vectors.get(doc_id), features.get(doc_id))
            result[doc_id] = profile
            if profile.sections:
                with _lock:
                    _cache[keys[doc_id]] = profile
                    while len(_cache) > 256:
                        _cache.popitem(last=False)
    return result


def build_knowledge_graph(owner: str) -> KnowledgeGraph:
    records = list_records(owner=owner) if owner else []
    results = graph_jobs.snapshot(owner, records)
    nodes = graph_jobs.library_items(records, results)
    profiles = _profiles(owner, nodes, results)
    vectors = {d: p.centroid for d, p in profiles.items() if p.centroid is not None}
    edges = document_edges(records, vectors)
    topics, concepts = defaultdict(list), defaultdict(list)
    sections = []
    frequency = Counter(term for p in profiles.values() if not p.topic for term in p.terms)
    for doc in nodes:
        profile = profiles[doc.id]
        if not profile.sections:
            continue
        sections.extend(profile.sections)
        topic = profile.topic
        if not topic and doc.graph_status != "ready":
            topic = next((w for w in profile.terms if frequency[w] > 1), None)
        if topic:
            topics[topic].append(profile.topic_source or profile.terms.get(topic, profile.sections[0]))
        for term, source in list(profile.terms.items())[:6 if doc.graph_status == "ready" else 5]:
            if term != topic:
                concepts[term].append(source)

    entries = [GraphEntry(id=f"topic:{label}", kind="topic", label=label, sources=sources)
               for label, sources in topics.items()]
    for label, sources in concepts.items():
        if label not in topics:
            entries.append(GraphEntry(id=f"concept:{label}", kind="concept", label=label, sources=sources))
    return KnowledgeGraph(nodes=nodes, edges=edges, entries=entries, sections=sections)
