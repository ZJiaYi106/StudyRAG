import { useEffect, useRef, type PointerEvent } from "react";
import "../styles/slide-guide.css";

const label = "滑动查看分块指南";
type Press = {
  id: number;
  origin: number;
  travel: number;
  last: number;
  time: number;
};

export default function SlideGuide({ onOpen }: { onOpen: () => void }) {
  const press = useRef<Press | null>(null);
  const dragged = useRef(false);
  const settle = useRef(0);
  useEffect(() => () => window.clearTimeout(settle.current), []);

  function start(e: PointerEvent<HTMLButtonElement>) {
    if (!e.isPrimary || e.button !== 0 || press.current) return;
    const button = e.currentTarget;
    button.setPointerCapture(e.pointerId);
    dragged.current = false;
    press.current = {
      id: e.pointerId, origin: e.clientX, last: e.clientX, time: e.timeStamp,
      travel: button.clientWidth - button.clientHeight,
    };
    button.dataset.held = "";
  }

  function move(e: PointerEvent<HTMLButtonElement>) {
    const p = press.current;
    if (!p || p.id !== e.pointerId) return;
    const button = e.currentTarget;
    const distance = e.clientX - p.origin;
    if (!dragged.current && Math.abs(distance) < 5) return;
    dragged.current = true;
    const speed = Math.abs(e.clientX - p.last) / Math.max(8, e.timeStamp - p.time);
    p.last = e.clientX;
    p.time = e.timeStamp;
    button.style.setProperty("--slide-x", Math.max(0, Math.min(distance, p.travel)) + "px");
    button.style.setProperty("--slide-stretch", String(Math.min(0.15, speed * 0.09)));
    window.clearTimeout(settle.current);
    settle.current = window.setTimeout(() => button.style.removeProperty("--slide-stretch"), 60);
  }

  function release(e: PointerEvent<HTMLButtonElement>) {
    const p = press.current;
    if (!p || p.id !== e.pointerId) return;
    press.current = null;
    const button = e.currentTarget;
    window.clearTimeout(settle.current);
    delete button.dataset.held;
    button.style.removeProperty("--slide-stretch");
    button.style.removeProperty("--slide-x");
    const distance = e.clientX - p.origin;
    dragged.current ||= Math.abs(distance) >= 5 || e.type !== "pointerup";
    if (e.type === "pointerup" && distance >= p.travel * 0.88 && p.travel > 0) onOpen();
  }

  return (
    <button className="slide-guide" type="button" aria-label="分块指南" aria-haspopup="dialog"
      onPointerDown={start} onPointerMove={move} onPointerUp={release}
      onPointerCancel={release} onLostPointerCapture={release}
      onClick={e => { if (!dragged.current || e.detail === 0) onOpen(); }}>
      <span className="slide-guide-label" aria-hidden="true">{label}</span>
      <span className="slide-guide-thumb" aria-hidden="true">
        <span className="slide-guide-lens">
          {/* 两个放大倍率在镜片边缘渐变。反向平移保持镜下的字与轨道对齐。 */}
          <span className="slide-guide-rim"><span className="slide-guide-label">{label}</span></span>
          <span className="slide-guide-core"><span className="slide-guide-label">{label}</span></span>
        </span>
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
          strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
          <path d="m9 6 6 6-6 6" />
        </svg>
      </span>
    </button>
  );
}
