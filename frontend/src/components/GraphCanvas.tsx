import { useEffectEvent, useLayoutEffect, useRef, type RefObject } from "react";
import { mountLayout, type Layout } from "../graph/layout";
import { kindLabels, type Forces, type Network } from "../graph/model";
import type { Display } from "../graph/paint";

interface Props {
  network: Network;
  forces: Forces;
  layout: RefObject<Layout | null>;
  display: Display;
  onSelect: (id: string | null) => void;
}

export default function GraphCanvas({ network, forces, layout, display, onSelect }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const positions = useRef(new Map<string, { x: number; y: number }>());
  const start = useEffectEvent((data: Network) =>
    mountLayout(canvas.current!, data, positions.current, forces, display));
  useLayoutEffect(() => {
    const scene = start(network);
    layout.current = scene;
    return () => { scene.destroy(); layout.current = null; };
  }, [network, layout]);
  useLayoutEffect(() => { layout.current?.update(display, forces); }, [layout, display, forces]);

  return (
    <>
      <canvas ref={canvas} className="atlas-canvas" aria-label="知识图谱。拖拽节点或平移画布，滚轮或双指缩放"
        onMouseMove={e => {
          if (e.buttons) return;
          const scene = layout.current;
          scene?.hover(scene.pick(e.nativeEvent.offsetX, e.nativeEvent.offsetY));
        }}
        onMouseLeave={() => layout.current?.hover()}
        onClick={e => {
          const p = layout.current?.pick(e.nativeEvent.offsetX, e.nativeEvent.offsetY);
          onSelect(p && p.id !== display.selected ? p.id : null);
        }} />
      <div className="atlas-access" role="group" aria-label="图谱节点">
        {network.points.map(p => <button key={p.id} aria-pressed={display.selected === p.id}
          onFocus={() => layout.current?.hover(p)} onBlur={() => layout.current?.hover()}
          onClick={() => onSelect(p.id)}>{kindLabels[p.kind]} · {p.title}，{p.neighbors.size} 条关联</button>)}
      </div>
    </>
  );
}
