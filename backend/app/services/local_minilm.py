"""多语言 MiniLM 的本地推理。权重由 import_ai_library.py 校验后放到 models。"""

from pathlib import Path

import numpy as np
import onnxruntime as ort
from langchain_core.embeddings import Embeddings
from tokenizers import Tokenizer

MODEL_DIR = Path(__file__).resolve().parents[2] / "models" / "multilingual-minilm"


class LocalMiniLM(Embeddings):
    """对每个 128 token 窗口做掩码平均池化，按有效长度合并，避免长段落丢掉后半部分。"""

    def __init__(self, directory: Path = MODEL_DIR):
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.no_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        self.model = ort.InferenceSession(
            str(directory / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"]
        )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        windows = []
        for index, encoding in enumerate(self.tokenizer.encode_batch(texts)):
            windows.extend((index, item.ids) for item in [encoding, *encoding.overflowing])
        pooled = np.zeros((len(texts), 384), dtype=np.float32)
        for start in range(0, len(windows), 16):
            batch = windows[start:start + 16]
            width = max(len(ids) for _, ids in batch)
            ids = np.full((len(batch), width), 1, dtype=np.int64)  # XLM-R 的 <pad> 是 1
            mask = np.zeros_like(ids)
            for row, (_, tokens) in enumerate(batch):
                ids[row, :len(tokens)] = tokens
                mask[row, :len(tokens)] = 1
            hidden, = self.model.run(["last_hidden_state"], {
                "input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids),
            })
            for row, (index, tokens) in enumerate(batch):
                pooled[index] += hidden[row, :len(tokens)].sum(axis=0)
        # 余弦归一化时窗口总长度因子抵消。
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or (norms == 0).any():
            raise ValueError("本地向量模型返回无效向量")
        return (pooled / norms).tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]
