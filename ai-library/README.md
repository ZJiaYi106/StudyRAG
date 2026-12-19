# StudyRAG 人工智能资料库

收录 16 篇论文（248 页）和 3 份中文学习笔记。新机器可以只下载原文，也可以恢复到本机的 `admin` 账号。原始资料是公开出版物和学习笔记。仓库的读者能打开这些文件，账号隔离只适用于 StudyRAG 应用内的数据。

## 在另一台电脑上恢复

从 `master` 分支拉取项目和资料。以下命令在 macOS 或 Linux 上使用 Python 3.11。

```sh
git clone --branch master https://github.com/ZJiaYi106/studyrag.git
cd studyrag
python3.11 backend/import_ai_library.py --fetch
```

只想读论文时，到这里即可。`--fetch` 只补齐缺失的原文，逐一检查文件长度和 SHA-256。已下载的文件不会被覆盖。以后可以用 `--check` 离线核对。

想在网页中使用时，先确保这个副本的后端已停止，避免同时写入嵌入式 Chroma。新机器第一次使用可以执行以下命令。

```sh
python3.11 -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install -r backend/requirements.txt
python backend/import_ai_library.py --restore --create-admin
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

在 Windows PowerShell 里可用 `py -3.11` 替换 `python3.11`，用 `backend\.venv\Scripts\Activate.ps1` 激活环境。在另一个终端启动网页，需要 Node.js 22.12 或更新版本。

```sh
cd studyrag/frontend
npm ci
npm run dev -- --host 127.0.0.1
```

打开 [本机 StudyRAG](http://127.0.0.1:5173/)，选择登录，输入本机的 `admin` 账号和密码。

- 新副本没有配置文件时，恢复工具会生成本机专用的 `.env` 和随机签名密钥。仅在账号不存在且明确使用 `--create-admin` 时，才会交互设置本机密码。已有账号不会被修改。
- 已有本地账号时，在仓库根目录运行 `python backend/import_ai_library.py --restore` 即可。每个文件按内容和所有者去重。重复导入不会多建一份。主动删除后再次运行恢复命令，会把缺失的资料补回来。
- 首次导入从 [Hugging Face](https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2) 获取固定版本的量化模型和分词器，约 135 MB。使用 384 维本地向量和 BM25，递归分块长度 600 字符、重叠 90 字符。导入过程不需要外部模型密钥，也不发送论文配图。
- 恢复工具面向 `CHROMA_MODE=embedded` 和 `EMBEDDING_MODEL=local-multilingual-minilm`。已有其他向量模型的知识库请使用新的项目副本，避免混用模型或索引。导入后可在本机 `.env` 配置 `LLM_API_BASE`、`LLM_MODEL`、`LLM_API_KEY` 并重启后端，以启用生成式问答。
- 离线恢复期间不会调用模型提取主题和概念。配置好模型并重启后端后，可从「关系图谱 → 图谱控制」补提取，模型会收到资料标题和抽样文字。已有本机提取结果的资料会自动跳过。
- `backend/data` 下的账号、文档登记、上传副本、图谱缓存及索引留在本机。其他用户可以自行上传同一篇公开论文，应用会独立保存和检索。私有文件请使用网页上传，不要放进这个公开目录。

## 从哪篇开始读

| 方向 | 建议阅读 | 可以验证的问题 |
| --- | --- | --- |
| Transformer | [Attention Is All You Need](https://arxiv.org/abs/1706.03762v7) · [自注意力算例](notes/从一个算例读懂自注意力.md) | 为什么要缩放查询与键的点积？ |
| 表示学习 | [BERT](https://aclanthology.org/N19-1423/) · [Sentence-BERT](https://aclanthology.org/D19-1410/) | 比较两段话时如何避免对每一对句子重复编码？ |
| 检索与生成 | [DPR](https://aclanthology.org/2020.emnlp-main.550/) · [RAG](https://arxiv.org/abs/2005.11401v4) · [FiD](https://aclanthology.org/2021.eacl-main.74/) · [ColBERTv2](https://aclanthology.org/2022.naacl-main.272/) | 何时把问题与资料合在一起计算？ |
| 长上下文 | [Lost in the Middle](https://aclanthology.org/2024.tacl-1.9/) · [Found in the Middle](https://aclanthology.org/2024.findings-acl.890/) | 同一证据放在开头、中间和结尾，结果会怎样？ |
| 中文研究 | [检索增强综述](https://aclanthology.org/2024.ccl-2.9/) · [知识图谱与查询扩展](https://aclanthology.org/2025.ccl-1.31/) · [汉语框架语义解析](https://aclanthology.org/2025.ccl-1.15/) | 怎样利用外部知识补充简短查询？ |
| 评测 | [RAGAS](https://aclanthology.org/2024.eacl-demo.16/) · [ARES](https://aclanthology.org/2024.naacl-long.20/) · [MEMERAG](https://aclanthology.org/2025.acl-long.1101/) · [RAGVUE](https://aclanthology.org/2026.eacl-demo.35/) | 如何分别评估检索、生成与评分工具？ |
| 实践与动态 | [检索实验设计](notes/用同一批资料做检索增强生成实验.md) · [斯坦福 2026 年人工智能指数速读](notes/斯坦福2026年人工智能指数速读.md) | 如何设计一组能复核的课程实验？ |

## 来源与使用范围

[资料清单](catalog.json) 记录每篇论文的作者、标题、出版页面、下载链接、页数和文件摘要。论文保留原始内容和署名，仅缩短部分文件名。

- [papers](papers/) 下的 11 篇 ACL 出版物依据 [ACL Anthology 许可说明](https://aclanthology.org/faq/copyright/) 分发。3 篇中国计算语言学大会论文依据各自 PDF 内的许可声明分发，版权归原权利人所有。上述文件均采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。
- 两篇 arXiv 论文的站点标注为[非独占分发许可](https://arxiv.org/licenses/nonexclusive-distrib/1.0/license.html)。仓库记录固定版本、来源与校验值，执行恢复命令后原文位于本目录的 `originals/`。这两个本机文件未被 Git 忽略，公开提交时请单独选择要提交的路径。
- [notes](notes/) 中的中文笔记包含来源链接、教学算例和实验建议。需要正式引用时请以原论文或报告为准。
