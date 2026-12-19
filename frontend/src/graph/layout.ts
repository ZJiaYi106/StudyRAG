import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from "d3-force";
import { drag } from "d3-drag";
import { select } from "d3-selection";
import { zoom, zoomIdentity, type D3ZoomEvent } from "d3-zoom";
import { createPainter, type Display } from "./paint";
import type { Connection, Forces, Network, Point, Relation } from "./model";

type Position = { x: number; y: number };
export type Layout = ReturnType<typeof mountLayout>;

const springs: Record<Relation, [number, number]> = {
  belongs: [114, .33], mentions: [142, .109], shared: [126, .055], semantic: [135, .095],
  reference: [113, .19], section: [63, .46],
};

export function mountLayout(canvas: HTMLCanvasElement, network: Network, previous: Map<string, Position>,
                           initialForces: Forces, initialDisplay: Display) {
  const { points, links, hubs } = network;
  const ctx = canvas.getContext("2d")!;
  const root = select(canvas);
  const painter = createPainter(ctx, network);
  let display = initialDisplay, settings = initialForces;
  let width = 0, height = 0, frame = 0, last = 0;
  let view = zoomIdentity, goal = zoomIdentity;
  let hover: Point | undefined;
  let disposed = false, grab = false, moving = false;
  const angles = new Map(hubs.map((p, i) => [p.id, (i / hubs.length) * Math.PI * 2 - 1.18]));
  const homes = new Map<Point, Position>();
  const linksForce = forceLink<Point, Connection>(links);
  const charge = forceManyBody<Point>().distanceMax(850);
  const pullX = forceX<Point>(), pullY = forceY<Point>();
  const sim = forceSimulation(points).stop().alphaDecay(.033).velocityDecay(.37)
    .force("springs", linksForce).force("repel", charge)
    .force("x", pullX).force("y", pullY)
    .force("center", forceCenter(0, 0).strength(.075))
    .force("space", forceCollide<Point>(p => p.radius + (p.kind === "topic" ? 25 : 14)).iterations(2))
    .on("tick", schedule).on("end", () => { moving = false; recover(); });

  function configure() {
    const aspect = Math.max(.6, Math.min(1.85, width / Math.max(1, height)));
    const spread = Math.min(1.8, Math.sqrt(points.length / 48));
    for (const p of points) {
      const a = angles.get([...p.groups][0]);
      const weight = network.local || hubs.length < 2 || a == null || p.groups.size !== 1 ? 0
        : p.kind === "topic" ? 1.16 : p.kind === "concept" ? .74 : 1;
      homes.set(p, { x: Math.cos(a ?? 0) * 280 * Math.sqrt(aspect) * weight * spread,
        y: Math.sin(a ?? 0) * 248 / Math.sqrt(aspect) * weight * spread });
    }
    const gravity = (p: Point) => settings.center / 650 * (p.kind === "topic" ? 2.8 : p.kind === "concept" ? .8 : 1.25);
    pullX.x(p => homes.get(p)!.x).strength(p => gravity(p) / Math.sqrt(aspect));
    pullY.y(p => homes.get(p)!.y).strength(p => gravity(p) * Math.sqrt(aspect));
    charge.strength(p => -settings.repel * (p.kind === "topic" ? 14 : p.kind === "concept" ? 4.6 : 7));
    linksForce.distance(l => springs[l.edge.kind][0] * settings.distance / 125)
      .strength(l => springs[l.edge.kind][1] * settings.link / 45 * (l.edge.score ?? 1));
  }

  function render(now: number) {
    frame = 0;
    if (disposed || !width || !height || document.hidden) return;
    const dt = Math.min(80, now - last || 16);
    last = now;
    const offset = Math.abs(view.x - goal.x) + Math.abs(view.y - goal.y) + Math.abs(view.k - goal.k) * 300;
    if (offset > .2 && display.animate) {
      const blend = 1 - Math.exp(-dt / 92);
      view = zoomIdentity.translate(view.x + (goal.x - view.x) * blend, view.y + (goal.y - view.y) * blend)
        .scale(view.k + (goal.k - view.k) * blend);
    } else view = goal;
    painter.paint(width, height, view, display, hover, now / 1000, dt);
    if (display.animate && (points.length < 260 || offset > .2 || hover || moving || now < animateUntil)) schedule();
  }

  let animateUntil = 0;
  function schedule() {
    if (!frame && !disposed && !document.hidden) frame = requestAnimationFrame(render);
  }
  function refresh() { animateUntil = performance.now() + 520; schedule(); }

  const camera = zoom<HTMLCanvasElement, unknown>().scaleExtent([.045, 5]).clickDistance(4)
    .extent((): [[number, number], [number, number]] => [[0, 0], [width, height]])
    .on("zoom", (e: D3ZoomEvent<HTMLCanvasElement, unknown>) => {
      goal = e.transform;
      if (e.sourceEvent) { view = goal; hover = undefined; }
      refresh();
    }).on("end", (e: D3ZoomEvent<HTMLCanvasElement, unknown>) => { if (e.sourceEvent) recover(); });

  function recover() {
    if (!disposed && width && height && !points.some(p =>
      goal.applyX(p.x!) > 8 && goal.applyX(p.x!) < width - 8 &&
      goal.applyY(p.y!) > 8 && goal.applyY(p.y!) < height - 8)) fit();
  }

  function fit() {
    if (!width || !height || !points.length) return;
    let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
    for (const p of points) {
      left = Math.min(left, p.x!); right = Math.max(right, p.x!);
      top = Math.min(top, p.y!); bottom = Math.max(bottom, p.y!);
    }
    const narrow = width < 680;
    const w = width - (network.local && !narrow ? 350 : 0);
    const h = height - (network.local && narrow ? height * .42 : 0);
    const maxW = w - Math.min(w * .22, 142);
    const maxH = h - Math.min(h * .38, width <= 510 ? 197 : 158);
    const k = Math.max(.045, Math.min(1.52, maxW / Math.max(1, right - left), maxH / Math.max(1, bottom - top)));
    root.call(camera.transform, zoomIdentity.translate(w / 2, h / 2 + (width <= 510 && !network.local ? -19 : 0)).scale(k)
      .translate(-(left + right) / 2, -(top + bottom) / 2));
  }

  function center(id: string | null) {
    const p = id && network.byId.get(id);
    if (!p || network.local) { fit(); return; }
    const narrow = width < 680;
    const k = Math.max(goal.k, .88);
    root.call(camera.transform, zoomIdentity.translate(narrow ? width / 2 : (width - 315) / 2,
      height * (narrow ? .31 : .49)).scale(k).translate(-p.x!, -p.y!));
  }

  function start(alpha: number) {
    if (disposed) return;
    sim.alpha(alpha);
    if (display.animate || grab) { moving = true; sim.restart(); }
    else { sim.stop().tick(110); moving = false; }
    refresh();
  }

  root.call(drag<HTMLCanvasElement, unknown, (Position & { node: Point }) | null>().container(canvas)
    .subject(e => {
      const node = painter.pick(e.x, e.y);
      return node ? { x: view.applyX(node.x!), y: view.applyY(node.y!), node } : null;
    })
    .clickDistance(4)
    .on("start", e => {
      grab = true;
      const p: Point = e.subject.node;
      hover = p;
      p.fx = p.x; p.fy = p.y;
      sim.alphaTarget(.18);
      start(.25);
    })
    .on("drag", e => {
      const p: Point = e.subject.node;
      p.fx = view.invertX(e.x); p.fy = view.invertY(e.y);
    })
    .on("end", e => {
      grab = false; hover = undefined;
      const p: Point = e.subject.node;
      p.fx = p.fy = null;
      sim.alphaTarget(0);
      start(.32);
    }));
  root.call(camera).on("dblclick.zoom", null);

  function arrange(reset: boolean) {
    width = canvas.clientWidth; height = canvas.clientHeight;
    if (!width || !height) return;
    const dpr = Math.min(2.5, window.devicePixelRatio || 1);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    configure();
    if (reset) points.forEach((p, i) => {
      const old = previous.get(p.id), home = homes.get(p)!;
      const a = i * 2.39996, r = p.kind === "topic" ? 0 : 45 + i % 5 * 28;
      p.x = old?.x ?? home.x + Math.cos(a) * r;
      p.y = old?.y ?? home.y + Math.sin(a) * r;
      p.vx = p.vy = 0;
    });
    sim.stop().alpha(.85).tick(display.animate ? 56 : 125);
    fit();
    view = goal;
    if (reset && display.animate && !previous.size) {
      for (const p of points) { p.x! *= .74; p.y! *= .74; }
    }
    if (display.selected) center(display.selected);
    start(.32);
  }
  const observer = new ResizeObserver(() => {
    if (width !== canvas.clientWidth || height !== canvas.clientHeight) arrange(false);
  });
  observer.observe(canvas);
  document.addEventListener("visibilitychange", refresh);
  arrange(true);

  return {
    pick: painter.pick, center, fit,
    scale(factor: number) { root.call(camera.scaleBy, factor); },
    hover(p?: Point) {
      if (grab || p === hover) return;
      hover = p; canvas.style.cursor = p ? "pointer" : "grab"; refresh();
    },
    update(next: Display, forces: Forces) {
      const focusChanged = next.selected !== display.selected;
      display = next;
      if (forces !== settings) { settings = forces; configure(); start(.58); }
      if (focusChanged) { hover = undefined; center(display.selected); }
      refresh();
    },
    destroy() {
      disposed = true;
      observer.disconnect(); sim.stop();
      document.removeEventListener("visibilitychange", refresh);
      root.on(".zoom", null).on(".drag", null);
      cancelAnimationFrame(frame);
      previous.clear();
      for (const p of points) previous.set(p.id, { x: p.x!, y: p.y! });
    },
  };
}
