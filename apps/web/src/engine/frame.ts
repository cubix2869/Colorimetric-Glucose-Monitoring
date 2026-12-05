// Live camera-frame analysis in the browser (no upload).
// Measures optical capture quality inside the alignment guide and locates the
// reactive pad by colour segmentation. This is LIVE OPTICAL ANALYSIS; it does not
// imply the assay reaction is complete (the reaction timer governs that).

import { deltaE2000, rgb8ToLab, labToLch, type Vec3 } from "./colour";

export interface FrameQuality {
  brightness: number; // mean luma 0..255
  clippedFrac: number;
  darkFrac: number;
  sharpness: number; // variance of Laplacian on downsampled luma
  padFound: boolean;
  padFracOfGuide: number;
  glareFrac: number;
  uniformity: number; // p90 dE00 within pad
  messages: { code: string; text: string; level: "ok" | "warn" | "block" }[];
  acceptable: boolean;
}

export interface PadMeasurement {
  rgb: Vec3;
  lab: Vec3;
  lch: Vec3;
  nPixels: number;
  bbox: [number, number, number, number]; // in guide-region pixel coords
  uniformity: number;
}

function median(arr: number[]): number {
  const s = [...arr].sort((a, b) => a - b);
  return s.length ? s[Math.floor(s.length / 2)] : NaN;
}

/** Locate the pad in an RGBA region: pixels far from the strip white and chromatic, largest blob. */
export function locatePad(data: Uint8ClampedArray, w: number, h: number): PadMeasurement | null {
  const n = w * h;
  const lab = new Float32Array(n * 3);
  const L: number[] = [];
  for (let i = 0; i < n; i++) {
    const l = rgb8ToLab([data[i * 4], data[i * 4 + 1], data[i * 4 + 2]]);
    lab[i * 3] = l[0];
    lab[i * 3 + 1] = l[1];
    lab[i * 3 + 2] = l[2];
    L.push(l[0]);
  }
  const sortedL = [...L].sort((a, b) => a - b);
  const p90 = sortedL[Math.floor(0.9 * (n - 1))];
  let wl = 0, wa = 0, wb = 0, wc = 0;
  for (let i = 0; i < n; i++) if (L[i] >= p90) { wl += lab[i * 3]; wa += lab[i * 3 + 1]; wb += lab[i * 3 + 2]; wc++; }
  const white: Vec3 = [wl / wc, wa / wc, wb / wc];
  const mask = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    const p: Vec3 = [lab[i * 3], lab[i * 3 + 1], lab[i * 3 + 2]];
    const chroma = Math.hypot(p[1], p[2]);
    if (chroma > 6 && deltaE2000(p, white) > 8) mask[i] = 1;
  }
  // connected components (4-neighbour), keep largest
  const label = new Int32Array(n);
  let best = 0, bestSize = 0, cur = 0;
  const stack: number[] = [];
  for (let i = 0; i < n; i++) {
    if (!mask[i] || label[i]) continue;
    cur++;
    let size = 0;
    stack.push(i);
    label[i] = cur;
    while (stack.length) {
      const j = stack.pop()!;
      size++;
      const x = j % w, y = (j / w) | 0;
      const nb = [x > 0 ? j - 1 : -1, x < w - 1 ? j + 1 : -1, y > 0 ? j - w : -1, y < h - 1 ? j + w : -1];
      for (const k of nb) if (k >= 0 && mask[k] && !label[k]) { label[k] = cur; stack.push(k); }
    }
    if (size > bestSize) { bestSize = size; best = cur; }
  }
  if (bestSize < 150) return null;
  let x0 = w, y0 = h, x1 = 0, y1 = 0;
  for (let i = 0; i < n; i++) if (label[i] === best) {
    const x = i % w, y = (i / w) | 0;
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
  }
  const bw = x1 - x0 + 1, bh = y1 - y0 + 1;
  const aspect = bw / bh;
  if (aspect < 0.4 || aspect > 2.5 || bestSize / (bw * bh) < 0.6) return null;
  // erode: keep the inner 70 % of the bounding box
  const ix0 = x0 + 0.15 * bw, ix1 = x1 - 0.15 * bw, iy0 = y0 + 0.15 * bh, iy1 = y1 - 0.15 * bh;
  const R: number[] = [], G: number[] = [], B: number[] = [];
  for (let y = Math.ceil(iy0); y <= iy1; y++) for (let x = Math.ceil(ix0); x <= ix1; x++) {
    const i = y * w + x;
    if (label[i] !== best) continue;
    R.push(data[i * 4]); G.push(data[i * 4 + 1]); B.push(data[i * 4 + 2]);
  }
  if (R.length < 40) return null;
  const rgb: Vec3 = [median(R), median(G), median(B)];
  const labMed = rgb8ToLab(rgb);
  const des = R.map((_, i) => deltaE2000(rgb8ToLab([R[i], G[i], B[i]]), labMed)).sort((a, b) => a - b);
  return { rgb, lab: labMed, lch: labToLch(labMed), nPixels: R.length, bbox: [x0, y0, bw, bh], uniformity: des[Math.floor(0.9 * (des.length - 1))] };
}

export function frameQuality(data: Uint8ClampedArray, w: number, h: number, pad: PadMeasurement | null): FrameQuality {
  const n = w * h;
  const luma = new Float32Array(n);
  let sum = 0, clipped = 0, dark = 0;
  for (let i = 0; i < n; i++) {
    const r = data[i * 4], g = data[i * 4 + 1], b = data[i * 4 + 2];
    const y = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    luma[i] = y; sum += y;
    if (r >= 254 || g >= 254 || b >= 254) clipped++;
    if (y <= 8) dark++;
  }
  let lap = 0, lapSq = 0, cnt = 0;
  for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) {
    const i = y * w + x;
    const v = 4 * luma[i] - luma[i - 1] - luma[i + 1] - luma[i - w] - luma[i + w];
    lap += v; lapSq += v * v; cnt++;
  }
  const sharpness = cnt ? lapSq / cnt - (lap / cnt) ** 2 : 0;
  const brightness = sum / n;
  const clippedFrac = clipped / n;
  const darkFrac = dark / n;
  let glareFrac = 0;
  if (pad) {
    const [bx, by, bw, bh] = pad.bbox;
    let g = 0, t = 0;
    for (let y = by; y < by + bh; y++) for (let x = bx; x < bx + bw; x++) {
      const i = y * w + x;
      t++;
      if (data[i * 4] >= 250 && data[i * 4 + 1] >= 250 && data[i * 4 + 2] >= 250) g++;
    }
    glareFrac = t ? g / t : 0;
  }
  const messages: FrameQuality["messages"] = [];
  if (brightness < 45 || darkFrac > 0.3) messages.push({ code: "dark", text: "Too dark. Turn on more light", level: "block" });
  if (clippedFrac > 0.08) messages.push({ code: "bright", text: "Too bright. Move away from direct light", level: "block" });
  if (sharpness < 12) messages.push({ code: "blur", text: "Blurry. Hold the phone still", level: "block" });
  if (!pad) messages.push({ code: "nostrip", text: "Can't see the strip. Put it inside the frame", level: "block" });
  const padFracOfGuide = pad ? (pad.bbox[2] * pad.bbox[3]) / n : 0;
  if (pad && padFracOfGuide < 0.015) messages.push({ code: "far", text: "Move closer", level: "warn" });
  if (glareFrac > 0.03) messages.push({ code: "glare", text: "Shiny reflection. Tilt the strip slightly", level: "block" });
  if (pad && pad.uniformity > 6) messages.push({ code: "uneven", text: "Uneven colour. Check for shadows", level: "warn" });
  const acceptable = !messages.some((m) => m.level === "block");
  if (acceptable) messages.push({ code: "ok", text: "Looks good. Take the photo", level: "ok" });
  return { brightness, clippedFrac, darkFrac, sharpness, padFound: !!pad, padFracOfGuide, glareFrac, uniformity: pad?.uniformity ?? NaN, messages, acceptable };
}

/** Stability tracker for auto-capture: pad colour must stay within dE00 < 1.5 for N frames. */
export class StabilityTracker {
  private recent: Vec3[] = [];
  constructor(private frames = 6, private tol = 1.5) {}
  push(lab: Vec3 | null): boolean {
    if (!lab) { this.recent = []; return false; }
    this.recent.push(lab);
    if (this.recent.length > this.frames) this.recent.shift();
    if (this.recent.length < this.frames) return false;
    return this.recent.every((l) => deltaE2000(l, this.recent[0]) < this.tol);
  }
}
