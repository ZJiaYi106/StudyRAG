import { useRef, useState } from "react";
import { strategies, strategyKeys } from "../chunkStrategies";
import type { ChunkStrategy } from "../types";
import GlassTabs from "./GlassTabs";
import SlideGuide from "./SlideGuide";
import Icon from "./Icon";
import "../styles/chunk-guide.css";

const paths: Record<ChunkStrategy, string> = {
  recursive: "M4 4h16M4 9h6v10h4M10 14h10M15 19h5",
  structure: "M4 4v6m6-6v6M4 7h6m5-2h5m-5 4h5M4 15h16M4 20h11",
  parent_child: "M8 3h8v5H8zM12 8v4m-7 4v-4h14v4M2 16h6v5H2zM16 16h6v5h-6z",
  semantic: "M8 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M8 7l8 4M8 17l8-4M8 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M21 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0",
  sliding_window: "M3 4h12v11H3zM9 9h12v11H9z",
  token: "M7 4H4v16h3M17 4h3v16h-3M8 9h8m-4 0v7",
  character: "M3 5h18v14H3zM9 5v14m6-14v14",
};

function StrategyIcon({ name }: { name: ChunkStrategy }) {
  return <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name]} />
  </svg>;
}

const details = [
  ["benefit", "优势", "M5 12h14m-7-7v14"],
  ["drawback", "局限", "M5 12h14"],
  ["fits", "适用场景", "m5 12 4 4 10-10"],
  ["avoid", "不适用场景", "m6 6 12 12M18 6 6 18"],
] as const;

function StrategyDetails({ name }: { name: ChunkStrategy }) {
  const entry = strategies[name];
  return <article className="strategy-article">
    <h3>{entry.label}</h3>
    <p className="strategy-method">{entry.method}</p>
    <div className="strategy-example"><strong>切分示例</strong><p>{entry.example}</p></div>
    <dl className="strategy-facts">
      {details.map(([key, title, path]) => (
        <div key={key}>
          <dt>
            <svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true" fill="none"
              stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <path d={path} />
            </svg>
            {title}
          </dt>
          <dd>{entry[key]}</dd>
        </div>
      ))}
    </dl>
    <div className="strategy-advice"><strong>参数建议</strong><p>{entry.tip}</p></div>
  </article>;
}

interface Props {
  selected?: ChunkStrategy;
  onSelect?: (name: ChunkStrategy) => void;
  disabled?: boolean;
  slide?: boolean;
}

export default function ChunkGuide({ selected = "recursive", onSelect, disabled, slide }: Props) {
  const modal = useRef<HTMLDialogElement>(null);
  const [active, setActive] = useState<ChunkStrategy>(selected);
  const [compare, setCompare] = useState(false);

  const open = () => {
    setActive(selected);
    setCompare(false);
    modal.current?.showModal();
    modal.current?.querySelector(".strategy-article")?.scrollTo(0, 0);
  };
  const choose = (name: ChunkStrategy) => {
    setActive(name);
    setCompare(false);
  };
  const close = () => modal.current?.close();

  return (
    <>
      {slide ? <SlideGuide onOpen={open} /> : (
        <button type="button" className="guide-launch" onClick={open} disabled={disabled} aria-haspopup="dialog">
          <Icon name="book" size={16} />分块指南
        </button>
      )}
      <dialog className="chunk-guide" ref={modal} aria-labelledby="guide-title"
        onClick={e => { if (e.target === e.currentTarget) close(); }}>
        <header className="guide-top">
          <h2 id="guide-title">分块策略指南</h2>
          <GlassTabs className="guide-mode" label="阅读方式"
            options={[{ value: "details", label: "逐项了解" }, { value: "compare", label: "横向对比" }]}
            value={compare ? "compare" : "details"} onChange={value => setCompare(value === "compare")} />
          <button type="button" className="liquid icon-button guide-close" aria-label="关闭指南" onClick={close}>
            <Icon name="close" />
          </button>
        </header>
        {compare ? (
          <div className="strategy-compare">
            <table>
              <caption>根据你最常问的问题选择。点击策略名称，查看切分示例和参数建议。</caption>
              <thead><tr><th>分块策略</th>{details.map(([key, title]) => <th key={key}>{title}</th>)}</tr></thead>
              <tbody>{strategyKeys.map(name => (
                <tr key={name}>
                  <th scope="row">
                    <button type="button" onClick={() => choose(name)}>{strategies[name].label}</button>
                  </th>
                  {details.map(([key, title], i) => (
                    <td key={key} data-title={title}>{strategies[name].overview[i]}</td>
                  ))}
                </tr>
              ))}</tbody>
            </table>
          </div>
        ) : (
          <div className="guide-layout">
            <nav className="guide-nav" aria-label="浏览分块策略">
              {strategyKeys.map(name => (
                <button key={name} type="button" onClick={() => choose(name)} aria-pressed={active === name}>
                  <StrategyIcon name={name} />
                  <span>{strategies[name].label}<small>{strategies[name].scene}</small></span>
                </button>
              ))}
            </nav>
            <select className="guide-mobile-picker chunk-select" aria-label="查看策略" value={active}
              onChange={e => choose(e.target.value as ChunkStrategy)}>
              {strategyKeys.map(name => <option key={name} value={name}>
                {strategies[name].label} · {strategies[name].scene}
              </option>)}
            </select>
            <StrategyDetails key={active} name={active} />
          </div>
        )}
        <footer className="guide-footer">
          <p>{onSelect ? "选择仅用于后续上传，已入库的资料保持原分块。" : "登录后，可在「添加新资料」中选择分块策略。"}</p>
          {onSelect && !compare ?
            <button className="liquid primary" type="button" onClick={() => { onSelect(active); close(); }}>使用{strategies[active].label}</button> :
            <button className="liquid primary" type="button" onClick={close}>完成</button>}
        </footer>
      </dialog>
    </>
  );
}
