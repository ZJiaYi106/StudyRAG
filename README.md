# 📚 StudyRAG

面向课程资料、论文和个人笔记的 **RAG（检索增强生成）知识库问答系统**。

## 项目定位

- 上传 PDF、Markdown、TXT、Word、PowerPoint 和 Excel 资料，构建个人知识库
- 基于检索到的资料片段，由大模型生成**有据可查**的中文回答
- 只展示回答实际引用的来源（文件名、页码、章节、原文片段）。资料不足时不显示引用。
- 资料不足时明确说明，绝不编造

## 系统架构

```
┌─────────────────────────────────────────────────┐
│              用户浏览器 (React + Vite)            │
│   上传文件 │ 提问 │ 查看答案+来源 │ 管理文档       │
└──────────────────┬──────────────────────────────┘
                   │ HTTP REST API
┌──────────────────▼──────────────────────────────┐
│              FastAPI 后端 (Python 3.11)          │
│                                                   │
│  POST /upload  ──► Loader ──► Splitter            │
│                      │          │                  │
│                      ▼          ▼                  │
│                   Embeddings  VectorStore (Chroma) │
│                                                   │
│  POST /chat    ──► Retriever ──► PromptTemplate    │
│                      │               │             │
│                      ▼               ▼             │
│                   Chroma          ChatOpenAI (LLM) │
└──────────────────┬──────────────────────────────┘
                   │
    ┌──────────────┼──────────────┐
    ▼              ▼              ▼
┌────────┐  ┌──────────┐  ┌──────────────┐
│ Chroma │  │ Embedding│  │   OpenAI API  │
│ (向量库)│  │  API     │  │  兼容 LLM     │
└────────┘  └──────────┘  └──────────────┘
```

### RAG 数据流

```
文件上传：
  上传文件 → Document Loader → List[Document] → Text Splitter
  → 分块 → Embeddings → Chroma 持久化与 BM25 索引 → 提交文档记录

问答：
  用户提问 → 分类与改写 → 语义与关键词检索 → 融合与可选重排 → 父块去重与回填 → 构建 Prompt
  → ChatOpenAI 生成 → StrOutputParser → 返回答案 + 引用来源
```

## 功能

- [x] 文档解析、分块与重复检测
- [x] 文档自动切分与向量化
- [x] 基于文档的 RAG 问答
- [x] 引用来源展示（文件名、页码、章节、原文片段）
- [x] 文档管理（列表、删除）
- [x] 资料关系图谱，随上传和删除自动更新

## 关系图谱

在 [StudyRAG 工作区](http://127.0.0.1:5173/) 切换「知识库问答」和「关系图谱」，地址栏保持不变，聊天和草稿会保留。桌面端左侧资料库可以直接上传、删除或点击文件名定位到图中。画布右上角可以临时收起资料库。窄屏设备通过顶部标签切换。底部图例可以按主题高亮，支持搜索、局部图、拖拽、双指缩放、暂停动效和键盘操作。

- 带光环的大圆是主题，实心点是资料，紫色小圆环是概念。点开资料可查看直接关联、展开原文位置或下载原件。原文位置使用实际章节名、页码或片段编号，每份资料最多保留前 10 个位置。全库位置图层默认关闭，开启时每份资料显示前 4 个。
- 上传成功后，后台通过 `LLM_MODEL`（示例为 `deepseek-v4.1-flash`）一次提取主主题和最多 6 个概念。该请求使用 `LLM_API_BASE`、`LLM_API_KEY`，发送文件标题和最多 16 个抽样片段，每段最多 550 个字符。优先覆盖摘要与正文不同位置。模型提取可能有遗漏，本地会核对原文定位词，并从当前文件重建页码和摘录。主题缺少依据时采用首个可核实的核心概念。
- 请求按账号、文件内容指纹、模型和提取版本去重，结果保存在 `backend/data/graph_extraction.sqlite3`。切换视图、刷新、重启、重新切分、同账号删除后改名重传都可复用成功结果。删除文件后相关节点和引用立即失效。为避免重传付费，本地保留指纹、提取标签及短定位词，不保留旧文档 ID 和整段原文。不同账号不共享缓存。
- 未配置密钥、关闭 `GRAPH_EXTRACTION_ENABLED`、离线导入、排队中或失败时，缺少模型结果的资料使用本地规则。异步提取不阻塞问答，完成后图谱自动刷新。程序重启只恢复尚未开始的任务。超时或结果不合格不会反复扣费重试。可在「图谱控制 → AI 主题与概念」手动补提取缺失项，已完成和正在处理的资料会跳过。
- 灰线表示内容相近。将片段向量归一化后聚合，再计算文档间的余弦相似度。每份资料最多主动选取两份相似度不低于 70% 的近邻，其他资料也可能连向它。百分比仅表示内容相似度。紫色虚线表示文档显式链接或原文提及，概念之间的点线表示至少两份资料共同提及它们。
- Markdown 和 TXT 支持 `[[文件名#章节|别名]]` 和 `[标题](./文件名.pdf)`。按账号内唯一匹配的文件名解析，忽略外部地址、自链接和有歧义的同名文件。
- 「知识百科」展示主题、概念及其来源。打开图谱和查阅摘录只读取本地结果，不重新嵌入。另行点击「AI 解读」会将该词条与最多 6 段摘录发给模型生成说明，此操作会单独产生用量。
- 其他标签页会收到上传和删除通知。前台页面每 15 秒检查资料列表，有待处理资料时每 2.5 秒更新状态。跨文档关系按当前账号可见集合计算。

## 选择分块策略

登录页右上角和工作区的「添加新资料」中都能打开「分块指南」。选择「横向对比」查看优劣和适用范围，点击策略名可查看示例与调参建议。工作区内点击「使用」会应用到后续上传。已收录的资料保留原索引，同一用户重复上传相同文件仍会返回 409。

网页默认选中递归分块，每种策略都有独立的「高级参数」。表中两项数值分别是网页预设的块长和重叠量，可按资料调整。

| 策略 | `chunk_strategy` | 网页预设 | 适用范围与主要限制 |
| --- | --- | --- | --- |
| 递归分块 | `recursive` | 1000 / 200 字符 | 通用讲义。优先在段落和标点处切分，实际重叠量可能更少。 |
| 结构分块 | `structure` | 1000 / 100 字符 | 章节、课件和工作表。长节尽量保留标题或表头，依赖源文件排版。 |
| 父子分块 | `parent_child` | 子块 400 / 80，父块 1500 / 150 字符 | 长教材和推导。用子块检索和重排，父块补齐上下文，会增加生成时的输入。 |
| 语义分块 | `semantic` | 1000 / 100 字符 | 话题切换频繁的正文。相邻句向量余弦相似度低于阈值时切开，同话题内超长再递归切分。句向量会产生额外的 Embedding 调用。 |
| 滑动窗口 | `sliding_window` | 600 / 200 字符 | 连续叙述。步长等于块长减重叠量，重叠会增加索引量。 |
| Token 分块 | `token` | 512 / 64 Token | 按 GPT-2 词表计算并保留完整字符。若模型词表不同，用量仅作估算。 |
| 固定字符 | `character` | 800 / 0 字符 | 等长记录或基线对照。可能在句中截断。 |

滑动窗口和父子分块可拼接同一 PDF 的连续页。跨页引用使用 `page` 和 `page_end` 标出页码范围。父子分块先按章节划分，再递归切父块和子块。只有子块建立向量和 BM25 索引，每个父块的正文保存在首个子块的元数据中。排序后按文档和父块序号去重，再按用户批量读取父块。引用摘要保留命中子块的前 200 字，片段统计只计算子块。

### 上传接口参数

`POST /api/documents` 通过 multipart 表单字段 `file` 接收文件，分块选项放在查询字符串中。

- `chunk_strategy` 省略时读取 `CHUNK_STRATEGY`，默认 `recursive`。
- `chunk_size` 为 50–8000，`chunk_overlap` 为 0–2000 且小于块长。直接调用 API 时如未指定，普通策略读取 `CHUNK_SIZE` 和 `CHUNK_OVERLAP`，网页会显式发送所选预设或自定义值。
- `parent_child` 使用 `chunk_size` 和 `chunk_overlap` 控制子块，默认 400 和 80。父块由 `parent_size`（51–8000）和 `parent_overlap`（0–2000）控制，默认 1500 和 150。父块须大于子块，父块重叠须小于父块大小。
- `semantic` 的 `semantic_threshold` 取值为 0–1，默认 0.65。阈值越高，越容易切出新话题。服务不可用时上传失败，可调整配置后重试。

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端框架 | FastAPI (Python 3.11) |
| LLM 框架 | LangChain（7 个核心组件） |
| 向量数据库 | Chroma（持久化内嵌模式） |
| 文档解析 | PyMuPDF |
| LLM / Embedding | OpenAI API 兼容接口（通过 `.env` 配置） |
| 前端 | React + Vite + TypeScript + D3 力导向布局 |
| 容器化 | Docker Compose |

## API 清单

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/api/health` | 健康检查（含 Chroma 状态、文档数） |
| `POST` | `/api/documents` | 上传文档，支持分块参数，重复返回 409 |
| `GET` | `/api/documents` | 列出所有已上传文档 |
| `GET` | `/api/documents/graph` | 获取当前账号已收录的资料节点和关联 |
| `GET` | `/api/documents/graph/knowledge` | 获取资料、主题、概念、关系与原文摘录 |
| `POST` | `/api/documents/graph/extract` | 仅补提取当前账号未处理或失败的资料，返回排队数量 |
| `POST` | `/api/documents/graph/explain` | 按当前账号可见的 `entry_id` 生成解读 |
| `GET` | `/api/documents/{id}/original` | 下载已收录的本人原文件 |
| `DELETE` | `/api/documents/{id}` | 删除指定文档及其向量 |
| `POST` | `/api/chat` | RAG 问答 |
| `POST` | `/api/chat/stream` | 流式问答，返回 SSE 事件 |
| `POST` | `/api/eval/run` | 评测 `backend/data/eval_dataset.json` 中的问题 |
| `GET` | `/api/reranker/status` | 查询重排模型状态 |
| `POST` | `/api/reranker/load`、`/api/reranker/unload` | 加载或卸载模型 |

文档、问答、评测和重排接口需要登录。两种问答接口均接受可选的 `top_k`（1 至 20），显式传入时优先采用。省略时按问题类型确定上限，概念类问题默认使用 `TOP_K`。实际可用的片段可能更少。

## 快速启动

### 配置

从仓库根目录复制示例并核对 `LLM_API_BASE` 和 `LLM_MODEL`。示例使用 `https://fast.nyro.lol/v1` 上的 `deepseek-v4.1-flash`，请仅在本机填写该网关签发的 `LLM_API_KEY`。开发环境使用 Python 3.11 和 Node 22.18 或更新的版本。

```sh
test -f .env || cp .env.example .env
```

环境变量优先，其次为兼容旧项目的 `backend/.env`，最后读取仓库根目录的 `.env`。`UPLOAD_DIR` 相对于 `backend` 解析，本地默认写入 `backend/data/uploads`。本地 OCR 需要 Tesseract 和简体中文、英文语言包。

示例使用本地多语言 MiniLM，无需向量服务密钥。首次启动前在仓库根目录运行以下命令，下载并校验权重。已经恢复过 [AI 资料库](ai-library/README.md) 的机器可以跳过。已有索引请保持原来的向量模型。

```sh
cd backend
uv run --no-project --python 3.11 -c "from import_ai_library import prepare_model; prepare_model()"
cd ..
```

### 本地重排

示例配置启用 `RERANK_AUTOLOAD=true` 和 `RERANK_MODEL_PATH=bge-reranker-v2-m3-int8`。首次启动时后台获取 [BGE v2 M3 量化权重和分词器](https://huggingface.co/onnx-community/bge-reranker-v2-m3-ONNX/tree/6f5ff65298512715a1e669753bc754d2bc8f367b)，共约 588 MB，保存在 `backend/models/bge-reranker-v2-m3-int8/`。下载中可在“重排模型”面板查看进度，失败后重新加载会尝试续传。校验通过后直接使用本地文件，不需要额外的 API 密钥。

### PDF 图表理解

`PDF_VISION_ENABLED=true` 时，PDF 图表与问答共用同一个模型、地址和密钥。系统将检测到的内嵌图片或矢量图和邻近文字渲染为 PNG，发送给该网关。扫描件可能发送整页。

- 新上传的 PDF 在入库时按页解读图表，描述随原页正文一起分块、检索和引用。图表较多时，上传耗时和模型费用也会增加。
- 问题提及图表时（如“图 1 中的蓝色箭头表示什么”），系统会随问题附上当前账号检索命中的图表，最多两页。这也适用于离线导入的资料，前提是原 PDF 仍在本地，且文字检索命中了相应页面。

设置 `PDF_VISION_ENABLED=false` 可关闭图片发送。没有问答密钥或运行离线资料库恢复工具时，也会跳过图片发送。入库时视觉调用失败仍会保留能提取到的文字。已入库文档不会自动重新解析。修改配置后重启后端。

### 方式一：本地开发

在仓库根目录打开终端。已安装 uv 时可以直接执行以下命令。

```sh
cd backend
test -d .venv || uv venv --python 3.11
uv pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --reload --port 8000
```

在仓库根目录另开一个终端启动前端。

```sh
cd frontend
npm ci
npm run dev
```

### 方式二：Docker Compose

```sh
docker compose up -d --build
docker compose ps
```

Compose 启动前端和后端两个服务。前端通过 `http://backend:8000` 代理 API，Chroma 嵌入后端进程。上传文件、向量和登记表保存在 `backend/data`。同一个数据目录只运行一个嵌入式后端实例，本地开发与 Compose 请分开运行。

| 服务 | 地址 |
|------|------|
| 后端 API 文档 | http://localhost:8000/docs |
| 健康检查 | http://localhost:8000/api/health |
| 前端界面 | http://localhost:5173 |

### 数据与检索行为

- 文件上传先登记为 `uploading`，完成向量、关键词和去重登记后才进入 `ready`。删除时先标为 `deleting`。应用启动时重试清理中断的任务，只有已提交文档参与问答。旧版登记项默认视为已提交。
- 资料变更串行执行，检索读取已提交的快照。历史文件若无法通过向量记录和内容摘要确认归属，将保留原文件并记录警告。
- `chunk_overlap` 可以为 0，显式设置时必须小于 `chunk_size`。按 Token 切分时两者都按 Token 计。仅缩小块长导致默认重叠过大时，重叠调整为新块长的五分之一。
- `SIMILARITY_THRESHOLD` 仅用于语义候选。BM25 只检索原问题，去除中英文常用功能词后，用当前账号的 IDF 计算关键词覆盖率，`SPARSE_MIN_COVERAGE` 默认 0.5。改写和假设答案仅补充语义候选。
- 重排用原问题逐一检查候选片段，`RERANK_MIN_SCORE` 默认 0.25。该值是 BGE 分数的筛选阈值，不代表答案正确的概率。关闭或未加载重排时，只保留原问题直接命中的片段。`HYBRID_ENABLE_SPARSE` 和 `HYBRID_ENABLE_RERANK` 可以分别禁用关键词检索和重排。
- 分数接近时优先选择不同文档，允许同一篇资料中的多段共同支持答案。`top_k` 是上限。问答和流式问答均按正文首次引用的顺序编号，去掉重复和越界引用。未检索到证据或模型明确拒答时返回空的 `sources` 数组。
- 健康检查返回登记文档数 `document_count`、向量片段总数 `chunk_count` 和依赖状态。依赖不可用时返回 `status=degraded`。
- 评测数据采用 JSON 数组，每项包含 `question` 和可选的 `ground_truth`。有参考答案时才计算上下文召回率。执行实际评测会调用配置的模型服务。

## 示例问答

以 NLP 课程讲义为例，上传 `NLP讲义.pdf` 后提问：

**用户**：什么是 Transformer？

**回答**：
> Transformer 是一种基于自注意力机制的深度学习架构，由 Vaswani 等人于 2017 年在论文《Attention Is All You Need》中提出 [1]。
>
> 1. Transformer 完全基于注意力机制，摒弃了传统的循环和卷积结构 [1]
> 2. 核心组件包括多头自注意力和位置编码 [2]
> 3. 在机器翻译、文本生成等任务中取得了突破性成果 [1]
>
> ---
> **参考来源：**
> [1] NLP讲义.pdf 第3页
> [2] NLP讲义.pdf 第5页 - "2.1 自注意力机制"

**用户**：爱因斯坦的相对论是什么？

**回答**：
> 资料中未找到足够依据来回答这个问题。

## LangChain 学习

本项目系统使用了 7 个 LangChain 核心组件，每个组件都有详细的中文注释和学习笔记：

| 组件 | 文件 | 笔记 |
|------|------|------|
| Document Loader | `services/loader.py` | [链接](docs/langchain-notes.md#1-document-loader文档加载器) |
| Text Splitter | `services/splitter.py` | [链接](docs/langchain-notes.md#2-text-splitter文本切分器) |
| Embeddings | `services/embeddings.py` | [链接](docs/langchain-notes.md#3-embeddings文本向量化) |
| Chroma VectorStore | `services/vectorstore.py` | [链接](docs/langchain-notes.md#4-chroma-vectorstore向量存储) |
| Retriever | `services/retriever.py` | [链接](docs/langchain-notes.md#5-retriever检索器) |
| PromptTemplate | `services/prompt.py` | [链接](docs/langchain-notes.md#6-prompttemplateprompt-模板) |
| Runnable / LCEL | `services/chain.py` | [链接](docs/langchain-notes.md#7-runnable--lcellangchain-expression-language) |

每篇笔记包括：组件作用、输入/输出、不用 LangChain 的手写等价代码、最小示例。

## 项目进度

| 步骤 | 内容 | 状态 |
|------|------|------|
| 1 | 项目搭建（工程骨架、Docker Compose、FastAPI 入口） | ✅ |
| 2 | Document Loader（PDF/MD 加载与元数据提取） | ✅ |
| 3 | Text Splitter（文档切分策略） | ✅ |
| 4 | Embeddings + VectorStore（向量化与 Chroma 存储） | ✅ |
| 5 | 文档上传 API（Loader → Splitter → Embeddings → Store） | ✅ |
| 6 | Retriever + PromptTemplate（检索与 Prompt 构建） | ✅ |
| 7 | LCEL Chain + 问答 API | ✅ |
| 8 | 前端基础（上传、列表、问答 UI） | ✅ |
| 9 | 前后端联调 | ✅ |
| 10 | 测试完善 + README 定稿 | ✅ |

## 测试

先安装上述依赖。在仓库根目录运行以下命令。测试使用临时目录和模拟的模型输出，无须配置真实 API 密钥。首次运行 Token 分块测试需要联网缓存 GPT-2 词表。

```sh
(cd backend && .venv/bin/python -m pytest -q)
(cd frontend && npm test && npm run build && npm run lint)
```

## 项目结构

```
StudyRAG/
├── docker-compose.yml              # Docker 编排（后端内嵌 Chroma + 前端）
├── .env.example                    # 环境变量模板
├── .gitignore
├── README.md
├── docs/
│   └── langchain-notes.md          # LangChain 学习笔记（7 篇）
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                 # FastAPI 应用入口 + 生命周期
│   │   ├── config.py               # Pydantic Settings 配置管理
│   │   ├── models/
│   │   │   ├── document.py         # 文档相关数据模型
│   │   │   └── chat.py             # 问答相关数据模型
│   │   ├── routers/
│   │   │   ├── documents.py        # 上传/列表/删除 API
│   │   │   └── chat.py             # 问答 API
│   │   ├── services/
│   │   │   ├── loader.py           # [LangChain] Document Loader
│   │   │   ├── splitter.py         # [LangChain] Text Splitter
│   │   │   ├── embeddings.py       # [LangChain] Embeddings
│   │   │   ├── vectorstore.py      # [LangChain] Chroma VectorStore
│   │   │   ├── retriever.py        # [LangChain] Retriever
│   │   │   ├── prompt.py           # [LangChain] PromptTemplate
│   │   │   └── chain.py            # [LangChain] LCEL Chain
│   │   └── utils/
│   │       ├── file_utils.py       # 文件校验/保存/删除
│   │       └── registry.py         # JSON 文档注册表
│   └── tests/
│       ├── test_health.py          # 健康检查测试
│       ├── test_loader.py          # Loader 测试
│       ├── test_splitter.py        # Splitter 测试
│       ├── test_embeddings.py      # Embeddings 测试
│       ├── test_vectorstore.py     # VectorStore 测试
│       ├── test_retriever.py       # Retriever 测试
│       ├── test_prompt.py          # Prompt 测试
│       ├── test_chain.py           # Chain 测试
│       ├── test_documents_api.py   # 文档 API 集成测试
│       ├── test_chat_api.py        # 问答 API 集成测试
│       ├── test_document_lifecycle.py  # 入库回滚与恢复
│       ├── test_hybrid.py          # 混合检索与重排
│       ├── test_evaluation.py      # RAGAS 单样本指标
│       └── fixtures/               # 测试文档
└── frontend/
    ├── Dockerfile
    ├── vite.config.ts              # Vite 配置（含 API 代理）
    └── src/
        ├── main.tsx
        ├── App.tsx                 # 主应用（布局 + 路由）
        ├── api/
        │   └── client.ts           # API 客户端（错误解析）
        ├── components/
        │   ├── FileUpload.tsx       # 文件上传（拖拽/点击）
        │   ├── DocList.tsx          # 文档列表（含删除）
        │   ├── ChatPanel.tsx        # 问答面板
        │   ├── MessageBubble.tsx    # 消息气泡
        │   └── SourceCard.tsx       # 引用来源卡片
        ├── types/
        │   └── index.ts            # TypeScript 类型定义
        └── styles/
            └── index.css           # 全局样式
```
