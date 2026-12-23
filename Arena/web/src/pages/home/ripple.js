// The landing page's grid of 32px squares. Two points on it now and then send out rings, which cross as
// waves from two slits do (physlib.io's opening), and moving the pointer over it sends ripples
// too. Ripples bend the lines and briefly show 0s and 1s in their wake. Owns one canvas
// and its pointer and motion handling. It knows nothing about Arena data.
import { createGrid, deformLines, drawDigits, drawLines } from "./grid.js";
import WaveField, { smoothstep } from "./WaveField.js";

const wakeDuration = 2700;
const ringEvery = 15_000;
const ringDuration = 4000;   // then the grid is still until the next
const slits = [[.8, .3], [.8, .62]];   // as parts of the width and height

class Ripple {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
    this.frame = 0;
    this.onScreen = true;
    this.themeChanged = true;
    this.paint = this.paint.bind(this);
    this.schedule = this.schedule.bind(this);
    this.resetWake();
  }

  resetWake() {
    this.field = undefined;
    this.lastImpulse = undefined;
    this.activeUntil = 0;
  }

  visible() {
    const { canvas } = this;
    return this.onScreen && !document.hidden && canvas.clientWidth > 0 && canvas.clientHeight > 0
      && getComputedStyle(canvas).visibility === "visible";
  }

  // The canvas at its present size, and the colours of the present theme.
  updateSurface() {
    const { canvas, ctx, surface } = this;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    const scale = Math.min(2, window.devicePixelRatio || 1);
    if (!surface || width !== surface.width || height !== surface.height || scale !== surface.scale) {
      canvas.width = Math.round(width * scale);
      canvas.height = Math.round(height * scale);
      ctx.setTransform(canvas.width / width, 0, 0, canvas.height / height, 0, 0);
      this.surface = { width, height, scale, grid: createGrid(width, height) };
      this.resetWake();
      this.themeChanged = true;
    }
    if (this.themeChanged) this.readTheme();
  }

  readTheme() {
    const styles = getComputedStyle(this.canvas);
    this.surface.line = styles.getPropertyValue("--grid-line").trim();   // home.css fades the grid out at its sides
    this.surface.accent = styles.color;
    this.surface.font = `12px ${styles.getPropertyValue("--mono").trim() || "monospace"}`;
    this.themeChanged = false;
  }

  paint(time) {
    this.frame = 0;
    if (!this.visible()) {
      this.resetWake();
      return;
    }
    this.updateSurface();
    if (this.reducedMotion.matches || time >= this.activeUntil) this.resetWake();
    const { ctx, surface, field } = this;
    const strength = smoothstep(0, 450, this.activeUntil - time);
    ctx.clearRect(0, 0, surface.width, surface.height);
    if (field) field.advance(time);
    deformLines(surface.grid, field, strength);
    if (field) drawDigits(ctx, surface, field, strength);
    ctx.strokeStyle = surface.line;
    drawLines(ctx, surface.grid);
    if (field) this.schedule();
  }

  schedule() {
    if (!this.frame) this.frame = requestAnimationFrame(this.paint);
  }

  sendRings() {
    if (this.reducedMotion.matches || !this.visible()) return;
    this.updateSurface();
    const { width, height } = this.surface;
    const time = performance.now();
    this.field ??= new WaveField(width, height, time);
    for (const [x, y] of slits) this.field.impulses.push({ x: x * width, y: y * height, strength: 1.1, time });
    this.activeUntil = Math.max(this.activeUntil, time + ringDuration);
    this.schedule();
  }

  onPointerMove(event) {
    if (event.pointerType === "touch" || !event.isPrimary || this.reducedMotion.matches || !this.visible()) return;
    this.updateSurface();
    const bounds = this.canvas.getBoundingClientRect();
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top;
    if (x < 0 || y < 0 || x > bounds.width || y > bounds.height) return;
    const time = performance.now();
    this.field ??= new WaveField(this.surface.width, this.surface.height, time);
    if (!this.excite(x, y, time, event.pointerId)) return;
    this.lastImpulse = { x, y, time, id: event.pointerId };
    this.activeUntil = Math.max(this.activeUntil, time + wakeDuration);
    this.schedule();
  }

  // Ripples along the way the pointer came; none if it has barely moved.
  excite(x, y, time, id) {
    const { impulses } = this.field;
    const last = this.lastImpulse;
    if (!last || id !== last.id || time - last.time > 250) {
      impulses.push({ x, y, strength: .41, time });
      return true;
    }
    const dx = x - last.x;
    const dy = y - last.y;
    const distance = Math.hypot(dx, dy);
    if (distance < 12) return false;
    const speed = distance / Math.max(10, time - last.time);
    const count = Math.min(12, Math.ceil(distance / 18));
    const strength = (.25 + .46 * smoothstep(.03, .5, speed)) / Math.sqrt(count);
    for (let i = 1; i <= count; i++) {
      impulses.push({ x: last.x + dx * i / count, y: last.y + dy * i / count, strength, time });
    }
    return true;
  }

  // Follows the pointer over `area`, and the window's and theme's changes. Returns how to stop.
  start(area) {
    const listeners = new AbortController();
    const { signal } = listeners;
    const clearPointer = () => { this.lastImpulse = undefined; };
    area.addEventListener("pointermove", (event) => this.onPointerMove(event), { passive: true, signal });
    area.addEventListener("pointerleave", clearPointer, { signal });
    area.addEventListener("pointercancel", clearPointer, { signal });
    window.addEventListener("resize", this.schedule, { signal });
    document.addEventListener("visibilitychange", () => (document.hidden ? this.resetWake() : this.schedule()), { signal });
    this.reducedMotion.addEventListener("change", this.schedule, { signal });

    const firstRings = setTimeout(() => this.sendRings(), 1500);
    const rings = setInterval(() => this.sendRings(), ringEvery);
    const screen = new IntersectionObserver(([entry]) => {
      this.onScreen = entry.isIntersecting;
      if (this.onScreen) this.schedule();
    });
    screen.observe(this.canvas);
    const resize = new ResizeObserver(this.schedule);
    resize.observe(this.canvas);
    const theme = new MutationObserver(() => {
      this.themeChanged = true;
      this.schedule();
    });
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    this.schedule();

    return () => {
      listeners.abort();
      clearTimeout(firstRings);
      clearInterval(rings);
      screen.disconnect();
      resize.disconnect();
      theme.disconnect();
      cancelAnimationFrame(this.frame);
    };
  }
}

export function startRipple(canvas) {
  return new Ripple(canvas).start(canvas.parentElement);
}
