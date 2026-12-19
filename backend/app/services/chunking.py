"""依赖文档结构、跨页位置或句向量的切分方法。"""

import math
import re
from bisect import bisect_right
from dataclasses import dataclass
from itertools import islice
from typing import Iterator

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter, TokenTextSplitter

from app.services import embeddings
from app.services.loader import markdown_headings


class UnicodeTokenSplitter(TokenTextSplitter):
    """GPT-2 的一个 token 可能只包含汉字的部分字节，窗口端点要落在字符边界上。"""

    def split_text(self, text: str) -> list[str]:
        ids = self._tokenizer.encode_ordinary(text)
        start = 0
        pieces = []
        while start < len(ids):
            end = min(start + self._chunk_size, len(ids))
            while end > start:
                try:
                    piece = self._tokenizer.decode(ids[start:end], errors="strict")
                    break
                except UnicodeDecodeError:
                    end -= 1
            else:
                raise ValueError("Token 上限太小，无法容纳单个字符")
            if piece.strip():
                pieces.append(piece)
            if end == len(ids):
                break
            start = max(start + 1, end - self._chunk_overlap)
            # 跳过 UTF-8 续字节，最多缩短几个 token 的重叠。
            while start < end and self._tokenizer.decode_single_token_bytes(ids[start])[0] & 0xC0 == 0x80:
                start += 1
        return pieces


def recursive_splitter(separators, size, overlap):
    return RecursiveCharacterTextSplitter(
        separators=separators, chunk_size=size, chunk_overlap=overlap,
        add_start_index=True, keep_separator="end",
    )


@dataclass
class Source:
    """跨页文本仍保留每一页的起点，用于还原引用。"""
    text: str
    metadata: dict
    page_starts: list[int]

    def document(self, start: int, end: int, chapter: str | None = None) -> Document:
        meta = {**self.metadata, "start_index": start}
        if chapter:
            meta["chapter"] = chapter
        text = self.text[start:end]
        if self.page_starts and text.strip():
            first = start + len(text) - len(text.lstrip())
            last = start + len(text.rstrip()) - 1
            base = self.metadata["page"] - 1
            meta["page"] = base + bisect_right(self.page_starts, first)
            last_page = base + bisect_right(self.page_starts, last)
            if last_page != meta["page"]:
                meta["page_end"] = last_page
        return Document(page_content=text, metadata=meta)


def sources(docs: list[Document], join_pdf: bool) -> Iterator[Source]:
    i = 0
    while i < len(docs):
        doc = docs[i]
        meta = doc.metadata
        i += 1
        if not join_pdf or not isinstance(meta.get("page"), int) or not meta.get("document_id"):
            yield Source(doc.page_content, meta, [])
            continue
        pages, starts = [doc.page_content], [0]
        while i < len(docs):
            next_doc = docs[i]
            if (next_doc.metadata.get("document_id") != meta["document_id"]
                    or next_doc.metadata.get("page") != meta["page"] + len(pages)):
                break
            starts.append(starts[-1] + len(pages[-1]) + 1)
            pages.append(next_doc.page_content)
            i += 1
        yield Source("\n".join(pages), meta, starts)


# 只识别独占短行的常见章节编号，避免把普通句子中的“第一章”当作边界。
_NUMBERED = re.compile(
    r"^(?:第[零〇一二三四五六七八九十百千万\d]+[章节篇部]|"
    r"[一二三四五六七八九十]+、|\d+(?:\.\d+)+\s+|chapter\s+\d+\b)", re.I
)


def sections(src: Source, file_type: str, paragraphs: bool) -> Iterator[Document]:
    text = src.text
    boundaries = {}
    if file_type in ("markdown", "txt", "pdf"):
        lines = text.splitlines(keepends=True)
        titles = dict(markdown_headings(lines))
        offset = 0
        for i, line in enumerate(lines):
            stripped = line.strip()
            if i in titles:
                boundaries[offset] = titles[i].lstrip("#").strip()
            elif (file_type != "markdown" and len(stripped) <= 80
                  and _NUMBERED.match(stripped) and not stripped.endswith(("。", "！", "？"))):
                boundaries[offset] = stripped
            offset += len(line)
        if paragraphs and not boundaries and file_type in ("txt", "pdf"):
            boundaries = {m.end(): None for m in re.finditer(r"\n[ \t]*\n+", text)}
    start, chapter = 0, src.metadata.get("chapter")
    for end, title in boundaries.items():
        if text[start:end].strip():
            yield src.document(start, end, chapter)
        start, chapter = end, title
    if text[start:].strip():
        yield src.document(start, len(text), chapter)


def _sentences(text: str, size: int) -> Iterator[tuple[int, str]]:
    start = 0
    for boundary in re.finditer(r"(?<=[。！？!?])|(?<=\.)(?=\s)|\n+|\Z", text):
        end = boundary.end()
        while start < end:
            stop = min(start + size, end)
            sentence = text[start:stop].strip()
            if sentence:
                yield start, sentence
            start = stop


def _topic_offsets(text: str, size: int, threshold: float) -> Iterator[int]:
    """分批比较相邻句向量。跨批次只保留上一句向量。"""
    units = _sentences(text, size)
    previous = None
    while batch := list(islice(units, 10)):
        if len(batch) == 1 and previous is None:
            return
        try:
            vectors = embeddings.embed_documents([s for _, s in batch])
        except Exception as exc:
            raise RuntimeError("语义分块无法获取句向量，请检查 Embedding 服务或改用递归分块") from exc
        if len(vectors) != len(batch):
            raise RuntimeError("语义分块收到的向量数量与句子数量不一致")
        for (offset, _), vector in zip(batch, vectors):
            norm = math.hypot(*vector)
            if not norm or not math.isfinite(norm) or (previous and len(previous) != len(vector)):
                raise RuntimeError("语义分块收到无效的句向量")
            current = [v / norm for v in vector]
            if previous is not None:
                similarity = sum(a * b for a, b in zip(previous, current))
                if similarity < threshold:
                    yield offset
            previous = current


@dataclass
class DocumentSplitter:
    file_type: str
    strategy: str
    size: int
    overlap: int
    separators: list[str]
    parent_size: int = 1500
    parent_overlap: int = 150
    semantic_threshold: float = 0.65

    def split_text(self, text: str) -> list[str]:
        """与基础分块器保持一致，便于对单段文本试切。"""
        return [part.page_content for part in self.split_documents([Document(page_content=text)])]

    def split_documents(self, docs: list[Document]) -> list[Document]:
        join = self.file_type == "pdf" and self.strategy in ("sliding_window", "parent_child")
        spans = sources(docs, join)
        if self.strategy == "sliding_window":
            return [part for src in spans for part in self._windows(src)]
        if self.strategy == "semantic":
            splitter = recursive_splitter(self.separators, self.size, self.overlap)
            return splitter.split_documents(topic for src in spans for topic in self._topics(src))
        if self.strategy == "structure":
            parts = (doc for src in spans for doc in sections(src, self.file_type, paragraphs=True))
            return [chunk for doc in parts for chunk in self._structured(doc)]
        if self.strategy == "parent_child":
            return list(self._children(spans))
        raise ValueError(f"未知分块策略 {self.strategy}")

    def _windows(self, src: Source):
        for start in range(0, len(src.text), self.size - self.overlap):
            end = start + self.size
            if src.text[start:end].strip():
                yield src.document(start, end)
            if end >= len(src.text):
                break

    def _topics(self, src: Source):
        start = 0
        for end in _topic_offsets(src.text, self.size, self.semantic_threshold):
            yield src.document(start, end)
            start = end
        if src.text[start:].strip():
            yield src.document(start, len(src.text))

    def _structured(self, doc: Document):
        """独立保留各节。长节重复标题，工作表尽量重复表名和首行。"""
        text = doc.page_content
        if len(text) <= self.size:
            yield doc
            return
        header = ""
        if self.file_type == "excel":
            header = "".join(text.splitlines(keepends=True)[:2])
        elif doc.metadata.get("chapter"):
            first = text.split("\n", 1)[0]
            if first.lstrip("# ").strip() == doc.metadata["chapter"]:
                header = first + "\n"
        if len(header) > self.size // 2 or not text[len(header):].strip():
            header = ""
        limit = self.size - len(header)
        splitter = recursive_splitter(self.separators, limit, min(self.overlap, limit - 1))
        for piece in splitter.split_text(text[len(header):]):
            yield Document(page_content=header + piece, metadata=dict(doc.metadata))

    def _parents(self, spans):
        splitter = recursive_splitter(self.separators, self.parent_size, self.parent_overlap)
        for src in spans:
            for section in sections(src, self.file_type, paragraphs=False):
                for parent in splitter.split_documents([section]):
                    start = section.metadata["start_index"] + parent.metadata["start_index"]
                    yield src.document(start, start + len(parent.page_content), section.metadata.get("chapter"))

    def _children(self, spans):
        child_splitter = recursive_splitter(self.separators, self.size, self.overlap)
        for index, parent in enumerate(self._parents(spans)):
            for i, child in enumerate(child_splitter.split_documents([parent])):
                child.metadata["parent_index"] = index
                # 父块只存一份，和首个子块一起提交、重启恢复和删除。向量只编码子块。
                if i == 0:
                    child.metadata["parent_ref"] = f"{child.metadata.get('document_id', '')}:{index}"
                    child.metadata["parent_text"] = parent.page_content
                yield child
