"""离线验证图表渲染、问答网关复用和本地向量索引的兼容性。"""

import base64
import json
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import fitz
import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from PIL import Image
from pydantic import SecretStr

import import_ai_library
from app.config import settings
from app.services import chain, loader, ocr, splitter
from app.utils.registry import add_record


@pytest.fixture
def charts(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "embedding_model", "local-multilingual-minilm")
    monkeypatch.setattr(settings, "embedding_api_key", SecretStr("unused-embedding-key"))
    monkeypatch.setattr(settings, "llm_model", "deepseek-v4.1-flash")
    monkeypatch.setattr(settings, "pdf_vision_enabled", True)
    monkeypatch.setattr(settings, "pdf_ocr_min_chars", 0)
    path = tmp_path / "charts.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page()
        page.insert_text((40, 80), "Text without a figure")
        page.draw_line((30, 90), (400, 90))
        page = pdf.new_page()
        page.insert_text((40, 80), "Chart A")
        for x, height in [(50, 80), (120, 120), (190, 45)]:
            page.draw_rect((x, 240 - height, x + 50, 240), fill=(0, 0.4, 1))
        page = pdf.new_page(width=1500, height=900)
        buf = BytesIO()
        Image.new("RGB", (180, 120), "yellow").save(buf, format="JPEG")
        page.insert_image((25, 70, 800, 600), stream=buf.getvalue())
        page.insert_image((825, 70, 1450, 600), stream=buf.getvalue())
        pdf.save(path)
    return str(path)


def test_local_embeddings_do_not_disable_vision(charts):
    with patch.object(ocr, "ChatOpenAI") as client:
        invoke = client.return_value.invoke
        invoke.side_effect = [AIMessage(content="图 A 的第二组最高"), AIMessage(content="两幅黄色插图")]
        docs = loader.load_pdf(charts, "lesson")
    assert invoke.call_count == 2
    assert client.call_args.kwargs["model"] == "deepseek-v4.1-flash"
    assert client.call_args.kwargs["openai_api_base"] == settings.llm_api_base
    assert client.call_args.kwargs["openai_api_key"] == settings.llm_api_key.get_secret_value()
    for call in invoke.call_args_list:
        url = call.args[0][0].content[1]["image_url"]["url"]
        assert url.startswith("data:image/png;base64,")
        with Image.open(BytesIO(base64.b64decode(url.split(",", 1)[1]))) as png:
            assert png.format == "PNG" and max(png.size) <= 2048
    assert docs[0].page_content.strip() == "Text without a figure"
    assert "Chart A" in docs[1].page_content
    chunks = splitter.split_documents(docs, "pdf")
    assert [c.metadata["page"] for c in chunks] == [1, 2, 3]
    assert "第二组最高" in chunks[1].page_content
    assert "黄色插图" in chunks[2].page_content
    assert all(c.metadata["document_id"] == "lesson" for c in chunks)


@pytest.mark.parametrize("mode", ["disabled", "no-key", "offline-import"])
def test_do_not_send_images_when_offline(charts, mode, monkeypatch, tmp_path):
    if mode == "disabled":
        monkeypatch.setattr(settings, "pdf_vision_enabled", False)
    elif mode == "no-key":
        monkeypatch.setattr(settings, "llm_api_key", SecretStr(""))
    else:
        monkeypatch.setattr(import_ai_library, "BACKEND", tmp_path / "backend")
        import_ai_library.init_settings()
    with patch.object(ocr, "ChatOpenAI") as client, patch.object(ocr, "extract_images_from_pdf") as render:
        docs = loader.load_pdf(charts, "lesson")
        assert "Chart A" in docs[1].page_content
        render.assert_not_called()
        client.assert_not_called()


def test_failed_image_does_not_lose_text_or_break_next_page(charts, caplog):
    with patch.object(ocr, "ChatOpenAI") as client:
        client.return_value.invoke.side_effect = [
            RuntimeError("sensitive-gateway-body"),
            AIMessage(content="图中包含两个色块"),
        ]
        docs = loader.load_pdf(charts, "lesson")
    assert docs[1].page_content.strip() == "Chart A"
    assert "两个色块" in docs[2].page_content
    assert "sensitive-gateway-body" not in caplog.text


@pytest.mark.parametrize(("text", "reason"), [("SKIP", "stop"), ("未完成", "length")])
def test_unusable_descriptions_are_not_indexed(charts, text, reason):
    with patch.object(ocr, "ChatOpenAI") as client:
        client.return_value.invoke.return_value = AIMessage(content=text, response_metadata={"finish_reason": reason})
        docs = loader.load_pdf(charts, "lesson")
    assert all("图表解读" not in d.page_content for d in docs)


@pytest.fixture
def old_hits(charts):
    directory = Path(settings.upload_dir)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "original.pdf").write_bytes(Path(charts).read_bytes())
    add_record("original", "课程.pdf", "pdf", 3, 2, owner="student", stored_name="original.pdf")
    return [
        {"document_id": "original", "filename": "课程.pdf", "page": page, "content": "old text", "score": 1}
        for page in [1, 2, 2, 3]
    ]


def test_question_figures_follow_owner_intent_and_page(old_hits, monkeypatch):
    with patch.object(ocr, "extract_images_from_pdf") as render:
        assert not ocr.question_figures("图1是什么？", old_hits, "other")
        assert not ocr.question_figures("图1是什么？", old_hits, "")
        assert not ocr.question_figures("总结整篇论文", old_hits, "student")
        monkeypatch.setattr(settings, "pdf_vision_enabled", False)
        assert not ocr.question_figures("请解释这张图", old_hits, "student")
        render.assert_not_called()
    monkeypatch.setattr(settings, "pdf_vision_enabled", True)
    blocks = ocr.question_figures("Figure 1", old_hits, "student")
    assert len(blocks) == 4
    assert "[2] 第2页" in blocks[0]["text"] and "[4] 第3页" in blocks[2]["text"]
    assert blocks[1]["type"] == blocks[3]["type"] == "image_url"


@pytest.mark.parametrize("stream", [False, True])
async def test_old_index_figures_only_reach_the_model(old_hits, stream):
    def answer(prompt):
        content = prompt.messages[-1].content
        assert [item["type"] for item in content].count("image_url") == 2
        return AIMessage(content="图中共有三根柱子 [2]")

    with patch.object(chain, "_full_search_sync", return_value=old_hits), \
            patch.object(chain, "_build_llm", return_value=RunnableLambda(answer)):
        if stream:
            events = [json.loads(line.removeprefix("data: ")) async for line in chain.ask_stream("柱状图", "student")]
            result = events[-1]
        else:
            result = await chain.ask("图中有什么", "student")
    assert result["answer"] == "图中共有三根柱子 [1]"
    assert "data:image" not in json.dumps(result)
    assert result["sources"] == [old_hits[1]]
