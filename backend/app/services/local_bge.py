"""项目目录内的量化 BGE 跨编码器。仅获取固定版本的分词表和 ONNX 权重。"""

import hashlib
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
import onnxruntime as ort
from filelock import FileLock
from tokenizers import Tokenizer

from app.config import BACKEND_DIR

MODEL_ID = "bge-reranker-v2-m3-int8"
MODEL_DIR = BACKEND_DIR / "models" / MODEL_ID
BASE_URL = (
    "https://huggingface.co/onnx-community/bge-reranker-v2-m3-ONNX/"
    "resolve/6f5ff65298512715a1e669753bc754d2bc8f367b/"
)
FILES = {
    "tokenizer.json": (17082900, "8bf8afbfd11306bd872018c53bfdf2e160a56f8edbcf49933324404791c148d3"),
    "onnx/model_int8.onnx": (570727094, "912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d"),
}
TOTAL = sum(size for size, _ in FILES.values())


def prepare_files(progress):
    MODEL_DIR.mkdir(exist_ok=True, parents=True)
    completed = 0
    with FileLock(str(MODEL_DIR / ".download.lock"), timeout=90):
        for remote, (size, digest) in FILES.items():
            target = MODEL_DIR / Path(remote).name
            part = target.with_suffix(target.suffix + ".part")
            if not target.exists():
                offset = part.stat().st_size if part.exists() else 0
                if offset < size:
                    progress("downloading", completed + offset, TOTAL)
                    request = Request(BASE_URL + remote, headers={"Range": f"bytes={offset}-"} if offset else {})
                    with urlopen(request, timeout=90) as response:
                        resume = response.status == 206
                        if resume and not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                            raise ValueError("下载起点不匹配，请重新加载")
                        with part.open("ab" if resume else "wb") as output:
                            while block := response.read(1024 * 1024):
                                if output.tell() + len(block) > size:
                                    raise ValueError("重排模型文件超过预期大小")
                                output.write(block)
                                progress("downloading", completed + output.tell(), TOTAL)
            source = target if target.exists() else part
            if source.stat().st_size != size:
                raise ValueError("重排模型下载不完整，重新加载可继续下载")
            progress("verifying", completed + size, TOTAL)
            with source.open("rb") as stream:
                valid = hashlib.file_digest(stream, "sha256").hexdigest() == digest
            if not valid:
                if source == part:
                    part.unlink()
                raise ValueError(f"{source.name} 校验失败，已停止加载")
            if source == part:
                part.replace(target)
            completed += size
    progress("loading", TOTAL, TOTAL)


class LocalBGE:
    def __init__(self, progress):
        prepare_files(progress)
        self.tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("<pad>"), pad_token="<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(MODEL_DIR / "model_int8.onnx"), options, providers=["CPUExecutionProvider"],
        )

    def predict(self, pairs, show_progress_bar=False):
        """一次输入一小批问题与候选，返回 sigmoid 归一化分数。"""
        scores = []
        for start in range(0, len(pairs), 4):
            batch = self.tokenizer.encode_batch(pairs[start:start + 4])
            inputs = {
                "input_ids": np.asarray([item.ids for item in batch], dtype=np.int64),
                "attention_mask": np.asarray([item.attention_mask for item in batch], dtype=np.int64),
            }
            logits = self.session.run(None, inputs)[0].reshape(-1)
            scores.extend(1 / (1 + np.exp(-np.clip(logits, -50, 50))))
        return scores
