import { useEffect, useRef } from "react";
import fragment from "./stack.frag?raw";
import "../styles/stack.css";

const vertex = `#version 300 es
void main() {
  vec2 point = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  gl_Position = vec4(point * 2. - 1., 0., 1.);
}`;

function programFor(gl: WebGL2RenderingContext) {
  const program = gl.createProgram();
  if (!program) return null;
  for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]] as const) {
    const shader = gl.createShader(type);
    if (!shader) {
      gl.deleteProgram(program);
      return null;
    }
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    console.warn("GlassStack", gl.getProgramInfoLog(program));
    gl.deleteProgram(program);
    return null;
  }
  return program;
}

function drawStack(canvas: HTMLCanvasElement) {
  const context = canvas.getContext("webgl2", { alpha: false, antialias: false, depth: false });
  if (!context) return;
  const gl = context;
  const program = programFor(gl);
  if (!program) return;
  const location = (name: string) => gl.getUniformLocation(program, name);
  const size = location("uSize"), tilt = location("uTilt"), dark = location("uDark"), spread = location("uSpread");
  const root = document.documentElement;
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  let x = 0, y = 0, z = motion.matches ? 0 : -1.45;
  let targetX = 0, targetY = 0, targetZ = 0;
  let frame = 0, last = 0, visible = true;

  // No render loop at rest. The pointer only sets targets, never React state.
  function schedule() {
    if (visible && !frame && !document.hidden) frame = requestAnimationFrame(render);
  }

  function render(now: number) {
    frame = 0;
    const amount = motion.matches ? 1 : 1 - Math.exp(-Math.min(now - last, 36) / 100);
    last = now;
    x += (targetX - x) * amount;
    y += (targetY - y) * amount;
    z += (targetZ - z) * amount;
    gl.useProgram(program);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform2f(size, canvas.width, canvas.height);
    gl.uniform2f(tilt, x, y);
    gl.uniform1f(dark, root.dataset.theme === "dark" ? 1 : 0);
    gl.uniform1f(spread, z);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    if (!canvas.dataset.drawn) canvas.dataset.drawn = "true";
    if (Math.abs(x-targetX) + Math.abs(y-targetY) + Math.abs(z-targetZ) > .002) schedule();
  }

  function move(event: PointerEvent) {
    if (motion.matches || !visible) return;
    const box = canvas.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const px = (event.clientX - box.left) / box.width - .5;
    const py = (event.clientY - box.top) / box.height - .5;
    const distance = Math.hypot(px, py);
    const intensity = Math.max(0, 1 - distance / 1.6);
    if (!intensity && !targetX && !targetY && !targetZ) return;
    targetX = px * 2.2 * intensity;
    targetY = py * 2.2 * intensity;
    targetZ = Math.max(0, 1 - distance * 1.9);
    schedule();
  }
  function reset() {
    targetX = targetY = targetZ = 0;
    schedule();
  }
  const resize = new ResizeObserver(([entry]) => {
    const ratio = Math.min(devicePixelRatio || 1, 2);
    canvas.width = Math.max(1, Math.round(entry.contentRect.width * ratio));
    canvas.height = Math.max(1, Math.round(entry.contentRect.height * ratio));
    schedule();
  });
  const intersection = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible) schedule();
  });
  const theme = new MutationObserver(schedule);
  theme.observe(root, { attributes: true, attributeFilter: ["data-theme"] });
  resize.observe(canvas);
  intersection.observe(canvas);
  motion.addEventListener("change", reset);
  document.addEventListener("visibilitychange", reset);
  document.addEventListener("pointerdown", move, { passive: true });
  document.addEventListener("pointermove", move, { passive: true });
  document.addEventListener("pointercancel", reset);
  document.addEventListener("pointerleave", reset);
  document.addEventListener("touchend", reset, { passive: true });
  return () => {
    cancelAnimationFrame(frame);
    theme.disconnect();
    resize.disconnect();
    intersection.disconnect();
    motion.removeEventListener("change", reset);
    document.removeEventListener("visibilitychange", reset);
    document.removeEventListener("pointerdown", move);
    document.removeEventListener("pointermove", move);
    document.removeEventListener("pointercancel", reset);
    document.removeEventListener("pointerleave", reset);
    document.removeEventListener("touchend", reset);
    gl.deleteProgram(program);
    delete canvas.dataset.drawn;
  };
}

export default function GlassStack() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!;
    let stop = drawStack(canvas);
    function lost(e: Event) {
      e.preventDefault();
      stop?.();
      stop = undefined;
    }
    function restore() { stop = drawStack(canvas); }
    canvas.addEventListener("webglcontextlost", lost);
    canvas.addEventListener("webglcontextrestored", restore);
    return () => {
      stop?.();
      canvas.removeEventListener("webglcontextlost", lost);
      canvas.removeEventListener("webglcontextrestored", restore);
    };
  }, []);
  return <div className="glass-art" aria-hidden="true">
    <canvas ref={ref} />
    <div className="paper-fallback"><span /><span /><span><i /><i /><i /><i /><i /></span></div>
  </div>;
}
