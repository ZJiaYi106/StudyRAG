import type { ChunkStrategy, UploadOptions } from "./types";

interface StrategyGuide {
  label: string;
  scene: string;
  summary: string;
  method: string;
  overview: [benefit: string, drawback: string, fits: string, avoid: string];
  example: string;
  benefit: string;
  drawback: string;
  fits: string;
  avoid: string;
  tip: string;
  size: number;
  overlap: number;
}

export const strategies: Record<ChunkStrategy, StrategyGuide> = {
  recursive: {
    label: "递归分块", scene: "通用笔记与讲义",
    summary: "优先保留段落和句子。普通讲义和笔记可以从这里开始。",
    overview: ["优先保留完整句子", "可能混入多个话题", "通用笔记、课程讲义", "跨页推导、严格的 Token 预算"],
    method: "先找段落和换行。遇到过长的段落，再按句号、逗号等更细的分隔符往下切，最后才按字符截断。",
    example: "一节讲义包含定义、条件和例题。三段放不下时，先在段落之间切开，过长的例题再按句子拆分。",
    benefit: "通常能保留完整句子。切分只看文本，不需要额外调用模型。",
    drawback: "标点无法判断话题。实际重叠可能少于设定值，跨页的条件和结论也会分开。",
    fits: "段落清楚、长短不一的课程讲义、论文正文和个人笔记。",
    avoid: "严格限制 Token 数的任务，或必须把跨页推导连起来读的教材。",
    tip: "先试 1,000 字符、重叠 200。若一次检索带回太多无关段落，先减小块长。",
    size: 1000, overlap: 200,
  },
  structure: {
    label: "结构分块", scene: "章节、课件与表格",
    summary: "按章节、幻灯片或工作表分开，长节再递归切分。",
    overview: ["保留章节和表头线索", "依赖标题和排版质量", "手册、PPT、Excel", "无标题访谈、排版混乱的扫描件"],
    method: "识别 Markdown 和 Word 标题、常见编号章节，保留幻灯片和工作表边界。没有标题的 PDF 页和 TXT 会按空行分段。",
    example: "“第一章 概念”和“第二章 练习”即使都很短也各自成块。长表格拆开时，尽量为每块重复表名和首行。",
    benefit: "不同章节不易混在一起。长节有空间时会重复标题，便于理解片段所属的主题。",
    drawback: "依赖标题格式和解析质量。短小节可能过碎，超长表格行和代码仍可能被切开。",
    fits: "有标题的手册、按章节检索的笔记、每页一个主题的 PPT、带表头的 Excel。",
    avoid: "没有明显标题的连续访谈、标题识别混乱的扫描件，或常常跨节回答的问题。",
    tip: "先试 1,000 字符、重叠 100。只在同一节过长时重叠，调大块长也不会合并不同章节。",
    size: 1000, overlap: 100,
  },
  parent_child: {
    label: "父子分块", scene: "教材与长篇推导",
    summary: "用小块找答案，用大块补上下文。适合教材和长推导。",
    overview: ["命中细节后补齐上下文", "索引和回答开销较高", "教材证明、跨页案例", "独立问答、单字段查询"],
    method: "先按结构划分，再递归切出父块和子块。向量和关键词检索只匹配子块，排序后合并重复的父块，把完整父块送给模型。",
    example: "提问“死锁有哪些必要条件？”时，子块命中“互斥”，模型还能读到同一父块里的其他条件。引用摘要指向命中处。",
    benefit: "小块聚焦具体知识点，父块补足定义、前提和例子。同一 PDF 的连续页可以组成一个父块。",
    drawback: "子块较多，需要保存父块。父块越长，每次回答消耗的上下文越多，也可能带入无关内容。",
    fits: "定义与证明分开、需要结合上下文解释的教材、研究报告和跨页案例。",
    avoid: "每条记录独立的问答库、只需查一个字段的清单，以及生成预算很紧的场景。",
    tip: "父块先用 1,500 字符、重叠 150，子块用 400、重叠 80。查得准但解释不完整时，优先增大父块。",
    size: 400, overlap: 80,
  },
  semantic: {
    label: "语义分块", scene: "访谈与多主题长文",
    summary: "按话题变化切分。上传会额外调用 Embedding 服务。",
    overview: ["无标题也能识别话题变化", "需要额外计算句向量", "访谈、会议记录", "代码、数字表、低成本批量导入"],
    method: "按句末标点和换行拆句，计算相邻两句向量的余弦相似度。低于阈值时开始新块，同一话题过长时再递归切分。",
    example: "“今天讲进程调度。先看时间片。下节讨论数据库索引。”若最后两句的相似度为 0.42，设为 0.65 就会在“下节”前切开。",
    benefit: "无需预先标注标题。词汇不同但意思相近的相邻句子有机会留在一起。",
    drawback: "上传时还要为句子计算向量，耗时和费用可能增加。句子过短或换行过多会影响边界判断。",
    fits: "标点清楚、话题多次转换但缺少小标题的访谈稿、讨论记录和长篇随笔。",
    avoid: "代码、数字表格、断行严重的 OCR 文本，或需要低成本批量导入的资料。",
    tip: "相似度阈值先用 0.65。调高会切得更细，调低会保留更多相邻句子。重叠只发生在同一话题内。",
    size: 1000, overlap: 100,
  },
  sliding_window: {
    label: "滑动窗口", scene: "连续文本与跨页内容",
    summary: "按固定步长向前移动，重读交界处，支持连续 PDF 页。",
    overview: ["覆盖窗口交界和跨页内容", "相邻结果可能重复", "连续叙事、对话转写", "独立记录、高度重复的日志"],
    method: "窗口每次向前移动“窗口大小减重叠”。同一 PDF 的连续页会先拼接，其他格式保留解析出的章节、幻灯片和工作表边界。",
    example: "窗口 600 字符、重叠 200。第一块覆盖第 1–600 个字符，第二块覆盖 401–1,000，交界处的 200 个字符出现两次。",
    benefit: "能保留分界附近的线索。出现跨页引用时，来源卡会标出起止页。",
    drawback: "重复文本会增加向量数量，相邻窗口可能同时挤进检索结果。仍可能从半句开始。",
    fits: "对话转写、跨页定义、连续叙事，或答案常在两个片段交界处的资料。",
    avoid: "相互独立的表格行、重复度高的日志，或希望尽量减少索引体积的资料库。",
    tip: "先试窗口 600 字符、重叠 200。若多条引用几乎相同，减少重叠。重叠为 0 时窗口首尾相接。",
    size: 600, overlap: 200,
  },
  token: {
    label: "Token 分块", scene: "上下文长度控制",
    summary: "按 GPT-2 词表计数，适合用 Token 估算片段预算。",
    overview: ["可按 Token 估算用量", "词表可能与目标模型不同", "英文资料、长度对照实验", "需要完整保留的段落和公式"],
    method: "先把文本编码成 Token，再按数量切片。一个汉字可能对应多个 Token，边界会向内调整，避免切坏中文字符。",
    example: "每块上限 512 Token，召回 4 块时，按这套词表估算正文约占 2,048 Token 的预算。提示词、问题和回答还要另留空间。",
    benefit: "用同一词表衡量中英文混排内容，比单看字符数更容易估算每块的 Token 用量。",
    drawback: "GPT-2 词表可能与实际模型不同。切分时不参考句意，中文块可能比预期短。",
    fits: "需要按统一词表控制片段长度的实验、英文资料和上下文预算评估。",
    avoid: "需要精确匹配另一套模型词表，或需要保留完整公式、段落和表格行的任务。",
    tip: "先试 512 Token、重叠 64。正式设定上下文上限前，使用目标模型的词表复核总长度。",
    size: 512, overlap: 64,
  },
  character: {
    label: "固定字符", scene: "等长记录与快速基线",
    summary: "按字符数直接切开，便于快速建立可对照的基线。",
    overview: ["切分快、块长可预测", "可能从句中切开", "等长记录、基线实验", "长条件句、连续论证"],
    method: "在每个解析单元里按字符计数，达到长度就切开。默认预设不重叠，最后一块可以更短。PDF 会逐页重新计数。",
    example: "一份 1,800 字符的纯文本，按 800 字符切且不重叠，会得到 800、800 和 200 字符的三块。",
    benefit: "规则简单，切分开销低。对同一段文本容易预测块数和定位边界。",
    drawback: "不区分句子、标题或公式。相同字符数也可能对应很不一样的 Token 数。",
    fits: "格式均匀、记录长度固定的文本，或先建立基线来比较其他分块策略。",
    avoid: "依赖上下文的教材、长条件句、复杂公式和跨页论证。",
    tip: "先试 800 字符、重叠 0。若每条记录有固定宽度，可把块长设为记录宽度的整数倍。",
    size: 800, overlap: 0,
  },
};

export const strategyKeys = Object.keys(strategies) as ChunkStrategy[];

type FieldKey = Exclude<keyof UploadOptions, "chunkStrategy">;
export type Draft = Partial<Record<FieldKey, string>>;

interface Field {
  key: FieldKey;
  label: string;
  initial: number;
  min: number;
  max: number;
  unit: string;
}

export function fieldsFor(key: ChunkStrategy): Field[] {
  const { size, overlap } = strategies[key];
  const unit = key === "token" ? "Token" : "字符";
  const prefix = key === "parent_child" ? "子块" : key === "sliding_window" ? "窗口" : "";
  const fields: Field[] = [
    { key: "chunkSize", label: prefix + "大小", initial: size, min: 50, max: 8000, unit },
    { key: "chunkOverlap", label: prefix + "重叠", initial: overlap, min: 0, max: 2000, unit },
  ];
  if (key === "parent_child") {
    fields.push(
      { key: "parentSize", label: "父块大小", initial: 1500, min: 51, max: 8000, unit },
      { key: "parentOverlap", label: "父块重叠", initial: 150, min: 0, max: 2000, unit },
    );
  }
  if (key === "semantic") {
    fields.push({ key: "semanticThreshold", label: "切分阈值", initial: 0.65, min: 0, max: 1, unit: "0–1" });
  }
  return fields;
}

export function uploadSettings(strategy: ChunkStrategy, draft: Draft) {
  const options: UploadOptions = { chunkStrategy: strategy };
  for (const field of fieldsFor(strategy)) {
    const value = Number(draft[field.key] || field.initial);
    if (!Number.isFinite(value) || value < field.min || value > field.max ||
        (field.key !== "semanticThreshold" && !Number.isInteger(value))) {
      const range = field.key === "semanticThreshold" ? "数值" : "整数";
      return { error: `${field.label}请填 ${field.min} 到 ${field.max} 之间的${range}` };
    }
    options[field.key] = value;
  }
  if (options.chunkOverlap! >= options.chunkSize!) return { error: "重叠须小于分块大小" };
  if (options.parentSize !== undefined) {
    if (options.parentSize <= options.chunkSize!) return { error: "父块大小须大于子块大小" };
    if (options.parentOverlap! >= options.parentSize) return { error: "父块重叠须小于父块大小" };
  }
  return { options };
}
