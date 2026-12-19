"""持久化图谱提取任务。每个账号独立按文件内容去重，读取图谱没有模型调用。"""

from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
import logging
from pathlib import Path
import sqlite3
import time

from app.config import settings
from app.models.document import DocumentListItem
from app.services.graph_extraction import Extraction, extract
from app.utils.hash_store import indexed_digests
from app.utils import registry

logger = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="graph")
_VERSION = 1
_STALE = 600
_KEY = "owner=? AND digest=? AND model=? AND version=?"


@dataclass(frozen=True)
class Result:
    status: str
    features: Extraction | None = None


def enabled() -> bool:
    return settings.graph_extraction_enabled and bool(settings.llm_api_key.get_secret_value().strip())


def _path() -> Path:
    return Path(registry.get_registry_path()).with_name("graph_extraction.sqlite3")


@contextmanager
def _db():
    # 每个语句独立提交。绝不在网络请求中持有数据库锁或资料库写锁。
    db = sqlite3.connect(_path(), timeout=10, isolation_level=None)
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS extraction (
            owner TEXT, digest TEXT, model TEXT, version INTEGER,
            status TEXT NOT NULL, changed REAL NOT NULL, result TEXT,
            PRIMARY KEY (owner, digest, model, version))""")
        yield db
    finally:
        db.close()


def snapshot(owner: str, records: list[dict], *, labels: bool = True) -> dict[str, Result]:
    if not owner or not records or not _path().exists():
        return {}
    digests = indexed_digests(owner)
    active = {digests[r["id"]]: r["id"] for r in records
              if r.get("owner") == owner and r.get("state", "ready") == "ready" and r["id"] in digests}
    results = {}
    with _db() as db:
        hashes = list(active)
        for start in range(0, len(hashes), 400):
            batch = hashes[start:start + 400]
            marks = ",".join("?" for _ in batch)
            rows = db.execute(f"""SELECT digest, status, changed, {"result" if labels else "NULL"}
                                  FROM extraction WHERE owner=? AND model=? AND version=? AND digest IN ({marks})""",
                              (owner, settings.llm_model, _VERSION, *batch))
            for digest, status, changed, data in rows:
                if status == "pending" and not enabled():
                    continue
                if status == "running":
                    # 崩溃前可能已产生用量，禁止在重启或刷新时自动重发。
                    status = "failed" if time.time() - changed > _STALE else "pending"
                results[active[digest]] = Result(status, Extraction.model_validate_json(data) if data else None)
    return results


def library_items(records: list[dict], results: dict[str, Result]) -> list[DocumentListItem]:
    return [DocumentListItem(**r, graph_status=results[r["id"]].status if r["id"] in results else "local")
            for r in records]


def _run(document_id: str, key: tuple) -> None:
    owner, digest, model, _ = key
    record = registry.get_record(document_id)
    if (not enabled() or not record or record.get("owner") != owner or record.get("state", "ready") != "ready"
            or model != settings.llm_model or indexed_digests(owner).get(document_id) != digest):
        return
    started = time.time()
    with _db() as db:
        # 多个上传线程、服务进程和补跑程序竞争时，只有一次状态转换能成功。
        claim = db.execute(f"UPDATE extraction SET status='running', changed=? WHERE {_KEY} AND status='pending'",
                           (started, *key))
        if not claim.rowcount:
            return
    try:
        data = extract(record).model_dump_json()
        status = "ready"
    except Exception as exc:
        # 不写入原文、上游响应、凭据。失败后展示本地结果，由用户决定是否重试。
        logger.warning("图谱提取失败 %s (%s)", document_id, type(exc).__name__)
        data, status = None, "failed"
    with _db() as db:
        db.execute(f"UPDATE extraction SET status=?, changed=?, result=? WHERE {_KEY} AND changed=?",
                   (status, time.time(), data, *key, started))


def enqueue(owner: str, document_id: str, *, retry_failed: bool = False) -> Future | None:
    if not owner or not enabled():
        return None
    record = registry.get_record(document_id)
    if not record or record.get("owner") != owner or record.get("state", "ready") != "ready":
        return None
    digest = indexed_digests(owner).get(document_id)
    if not digest:
        return None
    key = (owner, digest, settings.llm_model, _VERSION)
    now = time.time()
    with _db() as db:
        db.execute("""INSERT OR IGNORE INTO extraction (owner,digest,model,version,status,changed)
                      VALUES (?,?,?,?,'pending',?)""", (*key, now))
        if retry_failed:
            db.execute(f"""UPDATE extraction SET status='pending', changed=? WHERE {_KEY}
                           AND (status='failed' OR (status='running' AND changed<?))""", (now, *key, now - _STALE))
        status, = db.execute(f"SELECT status FROM extraction WHERE {_KEY}", key).fetchone()
    if status == "pending":
        return _pool.submit(_run, document_id, key)
    return None


def resume_pending() -> None:
    """只恢复已排队且从未发出的请求。其他账号的旧资料不随启动自动发送。"""
    if not enabled() or not _path().exists():
        return
    with _db() as db:
        pending = set(db.execute("""SELECT owner, digest FROM extraction
                                    WHERE model=? AND version=? AND status='pending'""",
                                 (settings.llm_model, _VERSION)))
    for owner in {o for o, _ in pending}:
        for doc_id, digest in indexed_digests(owner).items():
            if (owner, digest) in pending:
                enqueue(owner, doc_id)
