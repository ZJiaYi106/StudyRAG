import { useState, useRef, useEffect, type FormEvent } from "react";
import { askQuestionStream, type ProgressEvent } from "../api/client";
import type { ChatResponse } from "../types";
import MessageBubble from "./MessageBubble";
import Icon from "./Icon";
import GlassStack from "./GlassStack";
import "../styles/chat.css";

interface Props { hasDocuments: boolean; onLibrary: () => void; }

const prompts = [
  ["整理要点", "请按主题梳理资料的核心知识点，并列出对应的原文依据。"],
  ["解释概念", "请找出资料中最重要的三个概念，分别用通俗的语言解释。"],
  ["生成练习题", "请根据资料出五道复习题，最后附上答案和出处。"],
];

const STEPS = ["route","rewrite","search","rerank","done","generate"];
const STEP_LABELS: Record<string, string> = {
  route: "分析", rewrite: "改写", search: "召回",
  rerank: "精排", done: "完成", generate: "生成",
};

export default function ChatPanel({ hasDocuments, onLibrary }: Props) {
  const [messages, setMessages] = useState<ChatResponse[]>([]);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState("");
  const loading = !!pending;
  const field = useRef<HTMLTextAreaElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [progress, setProgress] = useState<ProgressEvent | null>(null);
  const [streamText, setStreamText] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const inputEl = field.current!;
    inputEl.style.height = "auto";
    inputEl.style.height = inputEl.scrollHeight + "px";
  }, [input]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    // 仅当用户本来就在底部附近时才自动滚动，避免打断回看历史消息
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 140;
    if (nearBottom) el.scrollTop = el.scrollHeight;
  }, [messages, progress, streamText]);

  const handleSend = async (e?: FormEvent) => {
    e?.preventDefault();
    const question = input.trim();
    if (!question || loading || !hasDocuments) return;
    setInput(""); setError(null); setPending(question);
    requestAnimationFrame(() => {
      const el = containerRef.current;
      if (el) el.scrollTop = el.scrollHeight;
    });
    setProgress({ step: "start", message: "正在处理…" });
    setStreamText("");

    try {
      await askQuestionStream(
        { question },
        setProgress,
        (delta) => setStreamText((prev) => prev + delta),
        (answer, sources) => setMessages(prev => [...prev, { question, answer, sources }]),
        (err) => { setError(err); setInput(question); },
      );
    } finally {
      setPending("");
      setProgress(null);
      setStreamText("");
    }
  };

  return (
    <div className="chat-panel-inner">
      <div className="messages-container" ref={containerRef}>
        {messages.length > 0 && (
          <div className="chat-toolbar">
            <span>{messages.length} 轮对话</span>
            <button type="button" className="liquid btn-clear" onClick={() => { if (confirm("清空对话？")) setMessages([]); }}>
              <Icon name="trash" size={15} />清空
            </button>
          </div>
        )}
        {messages.length === 0 && !loading && (
          <div className="chat-empty">
            <GlassStack />
            <h3>{hasDocuments ? "想从资料中了解什么？" : "从第一份资料开始"}</h3>
            <p>{hasDocuments ? "有依据的回答会标注出处，方便你对照原文。" : "上传讲义、论文或笔记后，就可以在这里提问。"}</p>
            {hasDocuments ? <div className="suggestions">
              {prompts.map(([label, text]) =>
                <button type="button" key={label} className="liquid" onClick={() => {
                  setInput(text);
                  field.current?.focus();
                }}>{label}</button>)}
            </div> : <button type="button" className="liquid open-library" onClick={onLibrary}>
              <Icon name="library" size={17} />打开资料库
            </button>}
          </div>
        )}
        {messages.map((msg, i) => (<MessageBubble key={i} message={msg} />))}

        {loading && <div className="message user-message">
          <div className="message-bubble user-bubble">{pending}</div>
        </div>}
        {loading && (streamText ? (
          <div className="message ai-message">
            <div className="message-bubble ai-bubble streaming-bubble">
              <p className="streaming-text">{streamText}<span className="streaming-caret">▋</span></p>
            </div>
          </div>
        ) : progress && (
          <div className="message ai-message">
            <div className="message-bubble ai-bubble">
              <div className="progress-bar-container">
                <div className="progress-steps">
                  {STEPS.map((step) => {
                    const idx = STEPS.indexOf(step);
                    const curIdx = STEPS.indexOf(progress.step);
                    let cls = "progress-step";
                    if (idx < curIdx) cls += " done";
                    else if (idx === curIdx) cls += " active";
                    return (
                      <div key={step} className={cls}>
                        <div className="progress-dot" />
                      </div>
                    );
                  })}
                </div>
                <div className="progress-labels">
                  {STEPS.map(step => {
                    const curIdx = STEPS.indexOf(progress.step);
                    const idx = STEPS.indexOf(step);
                    let labelCls = "progress-label";
                    if (idx <= curIdx) labelCls += " active";
                    return <span key={step} className={labelCls}>{STEP_LABELS[step]}</span>;
                  })}
                </div>
                <p role="status" className="progress-msg">{progress.message}</p>
              </div>
            </div>
          </div>
        ))}
        {error && <p className="upload-error" role="alert">{error}</p>}
      </div>

      <form className="chat-input-area" onSubmit={handleSend}>
        <div className="composer">
          <textarea rows={1} maxLength={2000} ref={field} className="chat-input" aria-label="提问"
            placeholder={hasDocuments ? "向资料库提问…" : "上传资料后即可提问"}
            onKeyDown={e => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                e.preventDefault();
                void handleSend();
              }
            }}
            value={input} onChange={e => setInput(e.target.value)} disabled={loading || !hasDocuments} />
          <button type="submit" className="liquid primary icon-button btn-send"
            aria-label={loading ? "正在回答" : "发送"} disabled={!input.trim() || loading || !hasDocuments}>
            {loading ? <span className="spinner" /> : <Icon name="up" size={21} />}
          </button>
        </div>
        <p className="composer-hint">{hasDocuments ? "回答基于已收录的资料，请对照引用核实。" : "支持 PDF、Markdown、Word、PPT、Excel 和 TXT"}</p>
      </form>
    </div>
  );
}
