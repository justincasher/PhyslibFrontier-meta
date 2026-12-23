import { smoothstep } from "./WaveField.js";

const gridStep = 32;

// One line, cut into short segments so that a ripple can bend it.
function createLine(width, height, x1, y1, x2, y2) {
  const segments = Math.max(1, Math.ceil(Math.hypot(x2 - x1, y2 - y1) / 5));
  const vertices = new Float64Array((segments + 1) * 4);
  const points = new Float64Array((segments + 1) * 2);
  for (let segment = 0; segment <= segments; segment++) {
    const p = segment / segments;
    const u = x1 + (x2 - x1) * p;
    const v = y1 + (y2 - y1) * p;
    // How far a ripple may move this point: more to the right, and never out of the frame.
    // Kept well under one cell (32px): against straight lines a small bend already reads clearly.
    const amount = 20 * (.39 + .61 * smoothstep(width * .25, width * .57, u));
    const i = segment * 4;
    vertices[i] = u;
    vertices[i + 1] = v;
    vertices[i + 2] = Math.max(0, Math.min(amount, Math.min(u, width - u) - 2));
    vertices[i + 3] = Math.max(0, Math.min(amount, Math.min(v, height - v) - 2));
  }
  return { vertices, points };
}

// Straight lines every 32px, both ways.
export function createGrid(width, height) {
  const lines = [];
  for (let x = .5; x < width; x += gridStep) lines.push(createLine(width, height, x, 0, x, height));
  for (let y = .5; y < height; y += gridStep) lines.push(createLine(width, height, 0, y, width, y));
  return lines;
}

// Moves the lines' points to where the ripples in `field` push them; without one they are straight.
export function deformLines(lines, field, strength) {
  for (const { vertices, points } of lines) {
    for (let i = 0; i < vertices.length; i += 4) {
      const u = vertices[i];
      const v = vertices[i + 1];
      let x = u;
      let y = v;
      if (field) {
        const { front } = field;
        const dx = field.sample(front, u + 5, v) - field.sample(front, u - 5, v);
        const dy = field.sample(front, u, v + 5) - field.sample(front, u, v - 5);
        x += Math.tanh(dx) * vertices[i + 2] * strength;
        y += Math.tanh(dy) * vertices[i + 3] * strength;
      }
      points[i / 2] = x;
      points[i / 2 + 1] = y;
    }
  }
}

export function drawLines(ctx, lines) {
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (const { points } of lines) {
    ctx.moveTo(points[0], points[1]);
    for (let i = 2; i < points.length; i += 2) ctx.lineTo(points[i], points[i + 1]);
  }
  ctx.stroke();
}

// 0s and 1s in the wake of a ripple.
export function drawDigits(ctx, { width, height, accent, font }, field, strength) {
  ctx.font = font;
  ctx.textBaseline = "middle";
  ctx.fillStyle = accent;
  for (let x = 14; x <= width - 8; x += 19) {
    const emphasis = .24 + .76 * smoothstep(width * .25, width * .57, x);
    for (let y = 16; y <= height - 10; y += 21) {
      const visibility = smoothstep(.012, .47, field.sample(field.reveal, x, y)) * emphasis * strength;
      if (visibility < .018) continue;
      const hash = Math.imul(x + 97, 0x45d9f3b) ^ Math.imul(y + 41, 0x119de1f3);
      ctx.globalAlpha = .86 * visibility;
      ctx.fillText((hash >>> 15) & 1 ? "1" : "0", x, y);
    }
  }
  ctx.globalAlpha = 1;
}
