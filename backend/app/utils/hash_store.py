"""
增量索引：文件 Hash 去重
基于 SHA256 判断文件是否已入库，避免重复处理。
"""

import hashlib
import os
import logging
from filelock import FileLock
from app.utils.json_store import read_json, write_json
from typing import Optional

logger = logging.getLogger(__name__)


def _get_store_path() -> str:
    base = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    data_dir = os.path.join(base, "data")
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "file_hashes.json")


def _load_hashes() -> dict:
    return read_json(_get_store_path(), {})


def indexed_digests(owner: str) -> dict[str, str]:
    """只复用同一账号已登记的指纹，避免每次打开图谱都要重新读原文件。"""
    return {item["document_id"]: key.split(":", 1)[0]
            for key, item in _load_hashes().items() if owner and item.get("owner") == owner}


def compute_file_hash(file_path: str) -> str:
    """计算文件的 SHA256 哈希"""
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(8192):
            sha256.update(chunk)
    return sha256.hexdigest()


def _hash_key(file_path: str, owner: str = "") -> str:
    """生成复合 key：file_hash + owner，多用户同文件不冲突"""
    h = compute_file_hash(file_path)
    return f"{h}:{owner}" if owner else h


def is_duplicate(file_path: str, owner: str = "") -> Optional[str]:
    """检查同一用户是否已上传过相同文件"""
    key = _hash_key(file_path, owner)
    hashes = _load_hashes()
    if key in hashes:
        existing = hashes[key]
        logger.info(f"[HashStore] 文件已存在(同用户): {existing['filename']} (id={existing['document_id']})")
        return existing["document_id"]
    return None


def remove_by_document_id(document_id: str) -> None:
    path = _get_store_path()
    with FileLock(path + ".lock"):
        hashes = _load_hashes()
        kept = {k: v for k, v in hashes.items() if v["document_id"] != document_id}
        if len(kept) != len(hashes):
            write_json(path, kept)


def mark_indexed(file_path: str, filename: str, document_id: str, owner: str = "") -> None:
    key = _hash_key(file_path, owner)
    path = _get_store_path()
    with FileLock(path + ".lock"):
        hashes = _load_hashes()
        hashes[key] = {"filename": filename, "document_id": document_id, "owner": owner}
        write_json(path, hashes)
