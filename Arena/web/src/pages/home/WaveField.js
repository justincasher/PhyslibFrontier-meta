// Ripples on a surface: a damped wave equation on a grid a little larger than what is seen.
const timeStep = 1000 / 120;
const waveSpeed = 248;

export function smoothstep(start, end, value) {
  const t = Math.max(0, Math.min(1, (value - start) / (end - start)));
  return t * t * (3 - 2 * t);
}

export default class WaveField {
  constructor(width, height, time) {
    this.spacing = Math.max(5, width / 330, height / 170);
    this.pad = 12;
    this.cols = Math.ceil(width / this.spacing) + 2 * this.pad + 1;
    this.rows = Math.ceil(height / this.spacing) + 2 * this.pad + 1;
    const size = this.cols * this.rows;
    this.front = new Float32Array(size);
    this.back = new Float32Array(size);
    this.next = new Float32Array(size);
    this.reveal = new Float32Array(size);
    this.damping = new Float32Array(size);
    this.now = time - timeStep;
    this.impulses = [];
    this.courantSquared = (waveSpeed * timeStep / 1000 / this.spacing) ** 2;

    // Damping increases beyond the visible grid to absorb outgoing waves.
    for (let y = 1; y < this.rows - 1; y++) {
      for (let x = 1; x < this.cols - 1; x++) {
        const edge = Math.min(x, y, this.cols - 1 - x, this.rows - 1 - y);
        this.damping[y * this.cols + x] = .005 + .061 * (1 - smoothstep(0, this.pad, edge));
      }
    }
  }

  excite({ x, y, strength }) {
    const centerX = x / this.spacing + this.pad;
    const centerY = y / this.spacing + this.pad;
    const radius = 10;
    for (let iy = Math.max(1, Math.floor(centerY - radius)); iy < Math.min(this.rows - 1, centerY + radius); iy++) {
      for (let ix = Math.max(1, Math.floor(centerX - radius)); ix < Math.min(this.cols - 1, centerX + radius); ix++) {
        const r2 = ((ix - centerX) ** 2 + (iy - centerY) ** 2) / 10;
        if (r2 < 10) this.back[iy * this.cols + ix] -= strength * (1 - r2 * .5) * Math.exp(-r2 * .5);
      }
    }
  }

  advance(time) {
    this.now = Math.max(this.now, time - 100);
    let consumed = 0;
    // Centered damped wave equation. The Courant number is below 1/sqrt(2).
    while (this.now + timeStep <= time + .001) {
      const nextTime = this.now + timeStep;
      while (consumed < this.impulses.length && this.impulses[consumed].time <= nextTime) {
        this.excite(this.impulses[consumed++]);
      }
      const { cols, rows, front, back, next, damping, reveal, courantSquared } = this;
      for (let y = 1; y < rows - 1; y++) {
        const end = (y + 1) * cols - 1;
        for (let i = y * cols + 1; i < end; i++) {
          const height = front[i];
          const laplacian = front[i - 1] + front[i + 1] + front[i - cols] + front[i + cols] - 4 * height;
          const decay = damping[i];
          next[i] = (2 * height - (1 - decay) * back[i] + courantSquared * laplacian) / (1 + decay);
          reveal[i] = Math.max(reveal[i] * .978, Math.abs(next[i]) * .67);
        }
      }
      this.back = front;
      this.front = next;
      this.next = back;
      this.now = nextTime;
    }
    if (consumed) this.impulses.splice(0, consumed);
  }

  sample(buffer, x, y) {
    const sx = Math.max(1, Math.min(this.cols - 2, x / this.spacing + this.pad));
    const sy = Math.max(1, Math.min(this.rows - 2, y / this.spacing + this.pad));
    const ix = Math.floor(sx);
    const iy = Math.floor(sy);
    const i = iy * this.cols + ix;
    const tx = sx - ix;
    const ty = sy - iy;
    return (1 - ty) * ((1 - tx) * buffer[i] + tx * buffer[i + 1]) +
      ty * ((1 - tx) * buffer[i + this.cols] + tx * buffer[i + this.cols + 1]);
  }
}
