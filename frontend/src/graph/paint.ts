import type { ZoomTransform } from "d3-zoom";
import { pigments, type Point, type Network } from "./model";

export interface Display {
  selected: string | null;
  cluster: string | null;
  matches: Set<string> | null;
  labels: boolean;
  animate: boolean;
  dark: boolean;
}

interface Sprite {
  p: Point;
  x: number;
  y: number;
  r: number;
  phase: number;
  alpha: number;
  lift: number;
}
type Box = [number, number, number, number];
const font = '-apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", system-ui, sans-serif';

function circle(ctx: CanvasRenderingContext2D, x: number, y: number, r: number, color: string) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fillStyle = color;
  ctx.fill();
}

export function createPainter(ctx: CanvasRenderingContext2D, network: Network) {
  const sprites: Sprite[] = network.points.map((p, i) => ({
    p, x: 0, y: 0, r: 0, phase: i * 2.39996, alpha: 1, lift: 0,
  }));
  const index = new Map(sprites.map(s => [s.p, s]));
  const lines = network.links.map(({ source, target, edge }, i) => ({
    a: index.get(source)!, b: index.get(target)!, kind: edge.kind, index: i, boost: 0,
  }));
  const priority = { topic: 300, document: 180, concept: 80, section: 20 };
  const order = [...sprites].sort((a, b) =>
    priority[b.p.kind] - priority[a.p.kind] || b.p.neighbors.size - a.p.neighbors.size);
  function pick(x: number, y: number) {
    let hit: Point | undefined;
    let nearest = Infinity;
    for (const s of sprites) {
      const d = Math.hypot(x - s.x, y - s.y);
      if (d < Math.max(12, s.r + 6) && d < nearest) { nearest = d; hit = s.p; }
    }
    return hit;
  }
  function paint(width: number, height: number, view: ZoomTransform, display: Display,
                 hover: Point | undefined, t: number, dt: number) {
    const { dark, labels, cluster, matches, animate } = display;
    const selected = network.byId.get(display.selected ?? "");
    const ink = dark ? "#f6f8fd" : "#1a1c25";
    const paper = dark ? "#14161d" : "#ffffff";
    const violet = dark ? "#aca7ff" : "#574fe0";
    const color = (p: Point) => p.tint < 0 ? (dark ? "#9cb0ce" : "#597398") : pigments[p.tint][+dark];
    const ease = animate ? 1 - Math.exp(-dt / 85) : 1;
    const scale = Math.max(.67, Math.min(1.65, Math.sqrt(view.k)));
    const dim = !!(selected || cluster || matches);
    const drift = animate && sprites.length < 260;
    ctx.clearRect(0, 0, width, height);

    // 点阵随视口平移。缩得很小时降低密度，避免摩尔纹。
    let step = 43 * view.k;
    while (step < 27) step *= 2;
    ctx.fillStyle = dark ? "#d0dcfb20" : "#637aa21a";
    for (let x = view.x % step; x < width; x += step) {
      for (let y = view.y % step; y < height; y += step) ctx.fillRect(x, y, 1.05, 1.05);
    }
    for (const s of sprites) {
      const { p } = s;
      const here = selected === p || hover === p;
      const near = hover?.neighbors.has(p.id) || selected?.neighbors.has(p.id);
      const active = !dim || here || near || (cluster && p.groups.has(cluster)) || matches?.has(p.id);
      s.lift += ((here ? 1 : near || matches?.has(p.id) ? .44 : 0) - s.lift) * ease;
      s.alpha += ((active ? 1 : .22) - s.alpha) * ease;
      const amplitude = drift && p.fx == null ? 1.35 : 0;
      s.x = view.applyX(p.x!) + Math.sin(t * .68 + s.phase) * amplitude;
      s.y = view.applyY(p.y!) + Math.cos(t * .57 + s.phase) * amplitude;
      s.r = p.radius * scale * (1 + s.lift * .22);
    }

    const sparks = animate && lines.length < 480;
    for (const line of lines) {
      const { a, b, kind, index: i } = line;
      const hot = hover === a.p || hover === b.p || selected === a.p || selected === b.p;
      line.boost += (Number(hot) - line.boost) * ease;
      const dotted = kind === "mentions" || kind === "shared";
      const main = kind === "belongs" || kind === "reference";
      const accent = dotted || kind === "reference" ? violet : color(a.p);
      const opacity = kind === "reference" ? .74 : main ? .39 : dotted ? .25 : .24;
      ctx.globalAlpha = Math.min(1, opacity * Math.min(a.alpha, b.alpha) + .55 * line.boost);
      ctx.strokeStyle = dotted || main || line.boost > .15 ? accent : dark ? "#c4d3ef" : "#555d71";
      ctx.lineWidth = (main ? 1.2 : .85) + line.boost;
      if (dotted || kind === "reference") ctx.setLineDash(kind === "shared" ? [2, 4] : [5, 4]);
      ctx.beginPath();
      ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
      if (dotted || kind === "reference") ctx.setLineDash([]);
      if (sparks && (hot || (!dim && !hover && i % 5 === 0))) {
        const f = (t * (hot ? .36 : .14) + i * .618) % 1;
        ctx.globalAlpha = hot ? .88 : .5;
        circle(ctx, a.x + (b.x - a.x) * f, a.y + (b.y - a.y) * f, hot ? 2.1 : 1.45, accent);
      }
    }
    for (const { p, x, y, r, lift, alpha } of sprites) {
      const hub = p.kind === "topic";
      const ring = p.kind === "concept";
      const tint = ring ? violet : color(p);
      ctx.globalAlpha = alpha;
      if (hub || lift > .08) {
        const spread = r * (2.1 + lift * .9);
        const glow = ctx.createRadialGradient(x, y, r * .45, x, y, spread);
        glow.addColorStop(0, tint + (dark ? "70" : "48"));
        glow.addColorStop(1, tint + "00");
        ctx.fillStyle = glow;
        ctx.fillRect(x - spread, y - spread, spread * 2, spread * 2);
        ctx.strokeStyle = tint + "7c";
        ctx.lineWidth = 1.1;
        ctx.beginPath(); ctx.arc(x, y, r + 3.4, 0, Math.PI * 2); ctx.stroke();
      }
      circle(ctx, x, y, r, ring ? paper : tint);
      ctx.strokeStyle = ring ? tint : paper;
      ctx.lineWidth = ring || hub ? 1.8 : 1.15;
      ctx.stroke();
      if (ring || hub) circle(ctx, x, y, r * .33, ring ? tint : "#fff");
    }

    // 分层安排文字位置。优先显示主题、聚焦项和资料，避开邻近圆点与已显示的文字。
    const boxes: Box[] = [];
    for (const s of sprites) {
      if (s.x > -15 && s.x < width + 15 && s.y > -15 && s.y < height + 15)
        boxes.push([s.x, s.y, s.r + 1, s.r + 1]);
    }
    const focused = hover || selected;
    const first = focused && index.get(focused);
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    let drawn = 0;
    for (const s of first ? [first, ...order.filter(item => item !== first)] : order) {
      const { p, x, y, r, lift, alpha } = s;
      if (x < -12 || y < -12 || x > width + 12 || y > height + 12) continue;
      const hub = p.kind === "topic", doc = p.kind === "document", focus = lift > .55;
      const small = width < 600;
      if (!hub && s !== first && lift < .15 && (!labels || drawn > 180 ||
          view.k < (doc ? .35 : p.kind === "section" ? .87 : .57))) continue;
      const size = (hub ? 14.5 : doc ? 11.8 : 10.8) + (small ? -1 : 0) + (focus ? .9 : 0);
      ctx.font = (hub || focus ? "650 " : "450 ") + size + "px " + font;
      let text = focus ? p.title : p.label;
      const max = Math.min(focus ? 300 : hub ? 155 : 144, width * .65);
      if (ctx.measureText(text).width > max) {
        text = text.slice(0, 55);
        while (text.length && ctx.measureText(text + "…").width > max) text = text.slice(0, -1);
        text += "…";
      }
      const w = ctx.measureText(text).width / 2 + 3, h = size / 2 + 2;
      const distance = r + h + (hub ? 7 : 4);
      const dx = Math.max(w + 3, Math.min(width - w - 3, x));
      const choices = [[dx, y + distance], [dx, y - distance], [x + r + w + 4, y], [x - r - w - 4, y]];
      const position = choices.find(([cx, cy]) => {
        if (cx < w || cx > width - w || cy < h || cy > height - h) return false;
        return !boxes.some(b => Math.abs(cx - b[0]) < w + b[2] && Math.abs(cy - b[1]) < h + b[3]);
      });
      if (!position && !hub && s !== first) continue;
      const [cx, cy] = position ?? choices[0];
      boxes.push([cx, cy, w, h]);
      ctx.globalAlpha = alpha;
      ctx.strokeStyle = paper; ctx.lineWidth = hub ? 5 : 3;
      ctx.strokeText(text, cx, cy);
      ctx.fillStyle = hub || focus ? ink : dark ? "#d2d5e1" : doc ? "#414653" : "#666c7d";
      ctx.fillText(text, cx, cy);
      drawn++;
    }
    ctx.globalAlpha = 1;
  }
  return { paint, pick };
}
