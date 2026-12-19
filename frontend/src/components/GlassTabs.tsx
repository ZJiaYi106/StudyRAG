import { useCallback, useLayoutEffect, useRef, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import "../styles/glass-tabs.css";

interface Props<T extends string> {
  value: T;
  options: readonly { value: T; label: ReactNode }[];
  onChange: (value: T) => void;
  label: string;
  className?: string;
  disabled?: boolean;
}

interface Grip {
  id: number;
  start: number;
  left: number;
  width: number;
  moving: boolean;
}

export default function GlassTabs<T extends string>({
  value, options, onChange, label, className = "", disabled = false,
}: Props<T>) {
  const index = Math.max(0, options.findIndex(item => item.value === value));
  const lens = useRef<HTMLSpanElement>(null);
  const grip = useRef<Grip | null>(null);
  const dragged = useRef(false);
  const motion = useRef({ x: index, goal: index, velocity: 0, frame: 0 });

  // 用单项宽度作为位移单位。拖动直接跟手，松手后沿当前速度回弹。
  const move = useCallback((goal: number) => {
    const state = motion.current;
    state.goal = goal;
    if (state.frame) return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    let last = performance.now();
    function tick(now: number) {
      const dt = Math.min(1 / 60, Math.max(1 / 240, (now - last) / 1000));
      last = now;
      const delta = state.goal - state.x;
      if (grip.current?.moving) {
        const velocity = Math.max(-9, Math.min(9, delta / dt));
        state.velocity += (velocity - state.velocity) * (1 - Math.exp(-32 * dt));
        state.x = state.goal;
      } else {
        state.velocity += (570 * delta - 29 * state.velocity) * dt;
        state.x += state.velocity * dt;
      }
      const settled = Math.abs(state.goal - state.x) < 0.0005 && Math.abs(state.velocity) < 0.01;
      if (settled || reduced.matches) {
        state.x = state.goal;
        state.velocity = 0;
        state.frame = 0;
      } else {
        state.frame = requestAnimationFrame(tick);
      }
      const stretch = Math.min(0.09, Math.abs(state.velocity) * 0.01);
      lens.current!.parentElement!.style.setProperty("--tabs-position", String(state.x));
      lens.current!.style.transform = `translate3d(${state.x * 100}%,0,0) scale(${1 + stretch},${1 - stretch * 0.42})`;
    }
    if (reduced.matches || state.x === goal) tick(last);
    else state.frame = requestAnimationFrame(tick);
  }, []);

  useLayoutEffect(() => {
    const state = motion.current;
    return () => {
      cancelAnimationFrame(state.frame);
      state.frame = 0;
    };
  }, []);

  useLayoutEffect(() => {
    grip.current = null;
    lens.current!.removeAttribute("data-held");
    move(index);
  }, [disabled, index, move, options.length]);

  function choose(button: HTMLButtonElement, next: number) {
    const buttons = button.parentElement!.querySelectorAll("button");
    buttons[next]?.focus({ preventScroll: true });
    if (next !== index) onChange(options[next].value);
  }

  function press(e: PointerEvent<HTMLButtonElement>, i: number) {
    if (disabled || !e.isPrimary || e.button !== 0 || grip.current) return;
    const { left, width } = e.currentTarget.getBoundingClientRect();
    if (!width) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    grip.current = { id: e.pointerId, start: e.clientX, left, width, moving: false };
    dragged.current = false;
    lens.current!.setAttribute("data-held", "");
    slide(e, i);
    move(i);
  }

  function slide(e: PointerEvent<HTMLButtonElement>, i: number) {
    const g = grip.current;
    if (!g || e.pointerId !== g.id) return;
    const dx = e.clientX - g.start;
    if (Math.abs(dx) > 4) g.moving = true;
    const x = g.moving ? Math.max(0, Math.min(options.length - 1, i + dx / g.width)) : i;
    const light = (e.clientX - g.left) / g.width - (x - i);
    lens.current!.style.setProperty("--tabs-light", `${Math.max(0, Math.min(1, light)) * 100}%`);
    if (g.moving) move(x);
  }

  function release(e: PointerEvent<HTMLButtonElement>) {
    const g = grip.current;
    if (!g || e.pointerId !== g.id) return;
    const next = Math.round(motion.current.goal);
    grip.current = null;
    lens.current!.removeAttribute("data-held");
    move(index);
    if (g.moving && e.type === "pointerup" && !disabled) {
      dragged.current = true;
      choose(e.currentTarget, next);
    }
  }

  return (
    <div role="group" aria-label={label} className={`glass-tabs ${className}`}>
      <div className="glass-tabs__track">
        <span ref={lens} aria-hidden="true" className="glass-tabs__lens"
          style={{ width: `${100 / options.length}%` }} />
        {options.map((item, i) => (
          <button key={item.value} type="button" className="glass-tabs__option"
            aria-pressed={i === index} tabIndex={i === index ? 0 : -1} disabled={disabled}
            onPointerDown={e => press(e, i)} onPointerMove={e => slide(e, i)}
            onPointerUp={release} onPointerCancel={release} onLostPointerCapture={release}
            onClick={e => {
              // 拖动后的原生 click 仍指向按下的按钮。保留键盘和辅助技术触发的点击。
              if ((!dragged.current || !e.detail) && i !== index) onChange(item.value);
              dragged.current = false;
            }}
            onKeyDown={e => {
              const n = options.length;
              const keys: Record<string, number> = {
                ArrowLeft: (i + n - 1) % n, ArrowRight: (i + 1) % n, Home: 0, End: n - 1,
              };
              if (e.key in keys) {
                e.preventDefault();
                choose(e.currentTarget, keys[e.key]);
              }
            }}
          ><span style={{ "--tab-index": i } as CSSProperties}>{item.label}</span></button>
        ))}
      </div>
    </div>
  );
}
