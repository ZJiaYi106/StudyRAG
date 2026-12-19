"""文档注册表。旧数据未标记 state 的记录视为已提交。"""

from datetime import datetime
from pathlib import Path

from filelock import FileLock

from app.utils.json_store import read_json, write_json


def get_registry_path() -> str:
    directory = Path(__file__).resolve().parents[2] / "data"
    directory.mkdir(parents=True, exist_ok=True)
    return str(directory / "documents.json")


def operation_lock() -> FileLock:
    """文档变更和启动恢复共用写锁。列表和检索不用等待耗时的向量化。"""
    return FileLock(get_registry_path() + ".operations.lock")


def load_registry() -> list[dict]:
    return read_json(get_registry_path(), [])


def _upsert(record: dict) -> dict:
    path = get_registry_path()
    with FileLock(path + ".lock"):
        records = [r for r in load_registry() if r["id"] != record["id"]]
        records.append(record)
        write_json(path, records)
    return record


def stage_record(document_id: str, owner: str, stored_name: str) -> None:
    _upsert({"id": document_id, "state": "uploading", "owner": owner, "stored_name": stored_name})


def mark_deleting(record: dict) -> None:
    _upsert({**record, "state": "deleting"})


def add_record(
    document_id: str,
    filename: str,
    file_type: str,
    page_count: int,
    chunk_count: int,
    chunk_strategy: str = "recursive",
    owner: str = "",
    stored_name: str | None = None,
) -> dict:
    return _upsert({
        "id": document_id,
        "filename": filename,
        "stored_name": stored_name,
        "file_type": file_type,
        "page_count": page_count,
        "chunk_count": chunk_count,
        "chunk_strategy": chunk_strategy,
        "owner": owner,
        "state": "ready",
        "created_at": datetime.now().isoformat(),
    })


def get_record(document_id: str) -> dict | None:
    return next((r for r in load_registry() if r["id"] == document_id), None)


def list_records(owner: str = "") -> list[dict]:
    records = [
        r for r in load_registry()
        if r.get("state", "ready") == "ready" and (not owner or r.get("owner") == owner)
    ]
    return sorted(records, key=lambda r: r.get("created_at", ""), reverse=True)


def delete_record(document_id: str) -> dict | None:
    path = get_registry_path()
    with FileLock(path + ".lock"):
        records = load_registry()
        for i, record in enumerate(records):
            if record["id"] == document_id:
                records.pop(i)
                write_json(path, records)
                return record
    return None
