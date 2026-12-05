// Colour science mirrored from vision/color_correction/colorspace.py.
// Parity with the Python implementation is checked in colour.test.ts.

export type Vec3 = [number, number, number];

export const WHITE_D65: Vec3 = [0.95047, 1.0, 1.08883];

const M_SRGB_TO_XYZ = [
  [0.4124564, 0.3575761, 0.1804375],
  [0.2126729, 0.7151522, 0.072175],
  [0.0193339, 0.119192, 0.9503041],
];

export class ColourInputError extends Error {}

export function srgbDecode(v: number): number {
  return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
}

export function srgbEncode(v: number): number {
  const c = Math.max(0, v);
  return c <= 0.0031308 ? c * 12.92 : 1.055 * Math.pow(c, 1 / 2.4) - 0.055;
}

export function parseHex(hex: string): Vec3 {
  const m = /^#?([0-9a-fA-F]{6})$/.exec((hex ?? "").trim());
  if (!m) throw new ColourInputError(`Invalid HEX colour "${hex}"; expected #RRGGBB`);
  const h = m[1];
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)) as Vec3;
}

export function rgbToHex(rgb: Vec3): string {
  return (
    "#" +
    rgb
      .map((v) => {
        const c = Math.round(Math.min(255, Math.max(0, v)));
        return c.toString(16).padStart(2, "0");
      })
      .join("")
  );
}

export function rgb8ToXyz(rgb: Vec3): Vec3 {
  const lin = rgb.map((v) => srgbDecode(v / 255));
  return M_SRGB_TO_XYZ.map((row) => row[0] * lin[0] + row[1] * lin[1] + row[2] * lin[2]) as Vec3;
}

const EPS = 216 / 24389;
const KAPPA = 24389 / 27;

export function xyzToLab(xyz: Vec3, white: Vec3 = WHITE_D65): Vec3 {
  const f = xyz.map((v, i) => {
    const t = v / white[i];
    return t > EPS ? Math.cbrt(t) : (KAPPA * t + 16) / 116;
  });
  return [116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])];
}

export function labToXyz(lab: Vec3, white: Vec3 = WHITE_D65): Vec3 {
  const fy = (lab[0] + 16) / 116;
  const fx = fy + lab[1] / 500;
  const fz = fy - lab[2] / 200;
  const inv = (f: number) => (f ** 3 > EPS ? f ** 3 : (116 * f - 16) / KAPPA);
  return [inv(fx) * white[0], inv(fy) * white[1], inv(fz) * white[2]];
}

const M_XYZ_TO_SRGB = [
  [3.2404542, -1.5371385, -0.4985314],
  [-0.969266, 1.8760108, 0.041556],
  [0.0556434, -0.2040259, 1.0572252],
];

/** CIELAB -> 8-bit sRGB (clipped) for display. */
export function labToRgb8(lab: Vec3): Vec3 {
  const xyz = labToXyz(lab);
  return M_XYZ_TO_SRGB.map((r) => {
    const lin = r[0] * xyz[0] + r[1] * xyz[1] + r[2] * xyz[2];
    return Math.round(Math.min(1, Math.max(0, srgbEncode(lin))) * 255);
  }) as Vec3;
}

export function rgb8ToLab(rgb: Vec3): Vec3 {
  for (const v of rgb) if (!(v >= 0 && v <= 255)) throw new ColourInputError("RGB channels must be within 0..255");
  return xyzToLab(rgb8ToXyz(rgb));
}

export function labToLch(lab: Vec3): Vec3 {
  const c = Math.hypot(lab[1], lab[2]);
  let h = (Math.atan2(lab[2], lab[1]) * 180) / Math.PI;
  if (h < 0) h += 360;
  return [lab[0], c, h];
}

const rad = (d: number) => (d * Math.PI) / 180;
const deg = (r: number) => (r * 180) / Math.PI;

/** CIEDE2000 (Sharma, Wu & Dalal 2005). */
export function deltaE2000(lab1: Vec3, lab2: Vec3): number {
  const [L1, a1, b1] = lab1;
  const [L2, a2, b2] = lab2;
  const C1 = Math.hypot(a1, b1);
  const C2 = Math.hypot(a2, b2);
  const Cbar = (C1 + C2) / 2;
  const G = 0.5 * (1 - Math.sqrt(Cbar ** 7 / (Cbar ** 7 + 25 ** 7)));
  const a1p = (1 + G) * a1;
  const a2p = (1 + G) * a2;
  const C1p = Math.hypot(a1p, b1);
  const C2p = Math.hypot(a2p, b2);
  const h1p = (deg(Math.atan2(b1, a1p)) + 360) % 360;
  const h2p = (deg(Math.atan2(b2, a2p)) + 360) % 360;
  const dLp = L2 - L1;
  const dCp = C2p - C1p;
  let dhp = h2p - h1p;
  if (dhp > 180) dhp -= 360;
  if (dhp < -180) dhp += 360;
  if (C1p * C2p === 0) dhp = 0;
  const dHp = 2 * Math.sqrt(C1p * C2p) * Math.sin(rad(dhp) / 2);
  const Lbarp = (L1 + L2) / 2;
  const Cbarp = (C1p + C2p) / 2;
  let hbarp: number;
  if (C1p * C2p === 0) hbarp = h1p + h2p;
  else if (Math.abs(h1p - h2p) <= 180) hbarp = (h1p + h2p) / 2;
  else if (h1p + h2p < 360) hbarp = (h1p + h2p + 360) / 2;
  else hbarp = (h1p + h2p - 360) / 2;
  const T =
    1 -
    0.17 * Math.cos(rad(hbarp - 30)) +
    0.24 * Math.cos(rad(2 * hbarp)) +
    0.32 * Math.cos(rad(3 * hbarp + 6)) -
    0.2 * Math.cos(rad(4 * hbarp - 63));
  const dTheta = 30 * Math.exp(-(((hbarp - 275) / 25) ** 2));
  const Rc = 2 * Math.sqrt(Cbarp ** 7 / (Cbarp ** 7 + 25 ** 7));
  const Sl = 1 + (0.015 * (Lbarp - 50) ** 2) / Math.sqrt(20 + (Lbarp - 50) ** 2);
  const Sc = 1 + 0.045 * Cbarp;
  const Sh = 1 + 0.015 * Cbarp * T;
  const Rt = -Math.sin(rad(2 * dTheta)) * Rc;
  return Math.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh));
}

export const MGDL_PER_MMOL = 18.0156;
export type GlucoseUnit = "mg/dL" | "mmol/L";
export function formatGlucose(mgdl: number, unit: GlucoseUnit): string {
  return unit === "mg/dL" ? `${Math.round(mgdl)}` : (mgdl / MGDL_PER_MMOL).toFixed(1);
}
