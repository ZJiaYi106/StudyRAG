"""在停止后端时运行。仅向已存在的本机 admin 导入经过校验的公开资料。"""

import argparse
import asyncio
from getpass import getpass
import hashlib
import json
import os
from pathlib import Path
import secrets
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

BACKEND = Path(__file__).resolve().parent
LIBRARY = BACKEND.parent / "ai-library"
OWNER = "admin"
LOCAL_MODEL = "local-multilingual-minilm"
WEIGHTS = "https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/2c4055b12046f11709e9df2c122e59ffbdc2f900/"
MODEL_FILES = {
    "tokenizer.json": (17082913, "b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441"),
    "onnx/model_quantized.onnx": (118308126, "66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc"),
}


def verify(path, size, digest):
    with path.open("rb") as stream:
        if path.stat().st_size != size or hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"{path.name} 与清单不一致，请检查文件。不会覆盖已有文件。")


def ensure_file(path, size, digest, url=None):
    if not path.exists() and url:
        if not url.startswith(("https://arxiv.org/pdf/", "https://aclanthology.org/", WEIGHTS)):
            raise ValueError("清单中的下载地址不在资料来源范围内")
        print(f"下载 {path.name}", flush=True)
        path.parent.mkdir(exist_ok=True, parents=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as output:
            temp = Path(output.name)
        try:
            with urlopen(url, timeout=90) as response, temp.open("wb") as output:
                while block := response.read(1024 * 1024):
                    if output.tell() + len(block) > size:
                        raise ValueError(f"{path.name} 超过清单记录大小")
                    output.write(block)
            verify(temp, size, digest)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    verify(path, size, digest)


def files(fetch=False):
    entries = json.loads((LIBRARY / "catalog.json").read_text(encoding="utf-8"))
    result = []
    for entry in entries:
        path = (LIBRARY / entry["path"]).resolve()
        if path.parent not in (LIBRARY / "papers", LIBRARY / "originals", LIBRARY / "notes"):
            raise ValueError("资料路径超出范围")
        if path.suffix not in {".pdf", ".md"} or path in result:
            raise ValueError(f"文件类型或清单条目有误 {path.name}")
        ensure_file(path, entry["bytes"], entry["sha256"], entry.get("download") if fetch else None)
        result.append(path)
    print(f"已核验 {len(result)} 份资料", flush=True)
    return result


def prepare_model():
    directory = BACKEND / "models" / "multilingual-minilm"
    for remote, (size, digest) in MODEL_FILES.items():
        ensure_file(directory / Path(remote).name, size, digest, WEIGHTS + remote)


def init_settings():
    # 在新机器上只创建缺失的配置，不覆盖其它知识库的向量模型和密钥。
    env = BACKEND.parent / ".env"
    if not env.exists() and not (BACKEND / ".env").exists():
        with open(env, "x", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
            f.write(f"EMBEDDING_MODEL={LOCAL_MODEL}\nEMBEDDING_API_KEY=\n"
                    f"LLM_API_KEY=\nJWT_SECRET={secrets.token_urlsafe(48)}\n")
    from app.config import settings
    if settings.embedding_model != LOCAL_MODEL or settings.chroma_mode != "embedded":
        raise ValueError("需要嵌入式 Chroma 与 EMBEDDING_MODEL=local-multilingual-minilm。请勿混用不同模型的索引。")
    # 原文含文本层。本次离线导入不向视觉服务发送图片。
    settings.pdf_vision_enabled = False
    settings.graph_extraction_enabled = False


def require_admin(create=False):
    from app.utils.user_store import find_user, create_user
    if find_user(OWNER) is not None:
        return
    if not create:
        raise ValueError("未找到本机 admin，请先注册，或在新机器上加 --create-admin 交互创建")
    from app.models.user import UserRegister
    from app.utils.auth import hash_password
    password = getpass("设置本机 admin 密码（不会写入 Git） ")
    if len(password.strip()) < 4 or len(password.encode()) > 72 or password != getpass("再次输入密码 "):
        raise ValueError("两次密码必须一致，至少 4 个字符，最多 72 字节")
    account = UserRegister(username=OWNER, password=password)
    if not create_user(OWNER, hash_password(account.password)):
        raise ValueError("创建失败，请检查本地用户目录")


async def restore(paths):
    from fastapi import UploadFile
    from app.routers.documents import upload_document
    from app.services.vectorstore import get_vectorstore
    from app.utils.hash_store import is_duplicate
    from app.utils.registry import get_record

    store = get_vectorstore()
    added = total = 0
    for path in paths:
        existing = is_duplicate(str(path), owner=OWNER)
        if not existing:
            with path.open("rb") as source:
                result = await upload_document(
                    file=UploadFile(file=source, filename=path.name, size=path.stat().st_size),
                    user=OWNER, chunk_strategy="recursive", chunk_size=600, chunk_overlap=90,
                )
            existing = result.id
            added += 1
        record = get_record(existing)
        if not record or record.get("owner") != OWNER or record.get("state", "ready") != "ready":
            raise ValueError(f"归属或登记状态不一致 {path.name}")
        indexed = store.get(where={"document_id": existing}, include=["metadatas"])["metadatas"]
        if not indexed or len(indexed) != record["chunk_count"] or any(m.get("owner") != OWNER for m in indexed):
            raise ValueError(f"索引数量或归属不一致 {path.name}")
        total += len(indexed)
        print(f"{len(indexed):4d} 片段  {path.name}", flush=True)
    print(f"admin 核验通过，共 {len(paths)} 份、{total} 个片段，本次新增 {added} 份")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--check", action="store_true", help="离线核验所有资料")
    actions.add_argument("--fetch", action="store_true", help="只补齐并核验原文")
    actions.add_argument("--restore", action="store_true", help="补齐文件并导入本机 admin")
    parser.add_argument("--create-admin", action="store_true", help="首次恢复且无 admin 时交互创建")
    args = parser.parse_args()
    paths = files(fetch=not args.check)
    if args.restore:
        from filelock import FileLock
        os.environ["ANONYMIZED_TELEMETRY"] = "False"
        init_settings()
        (BACKEND / "data").mkdir(exist_ok=True)
        with FileLock(str(BACKEND / "data" / "ai-library.lock"), timeout=0):
            require_admin(args.create_admin)
            prepare_model()
            asyncio.run(restore(paths))


if __name__ == "__main__":
    main()
