import { describe, expect, it } from "vitest";
import { deltaE2000, parseHex, rgb8ToLab, labToRgb8, ColourInputError } from "./colour";

describe("colour engine", () => {
  it("matches Python sRGB->LAB reference values", () => {
    const lab = rgb8ToLab([255, 0, 0]);
    expect(lab[0]).toBeCloseTo(53.2408, 3);
    expect(lab[1]).toBeCloseTo(80.0925, 3);
    expect(lab[2]).toBeCloseTo(67.2032, 3);
    const w = rgb8ToLab([255, 255, 255]);
    expect(w[0]).toBeCloseTo(100, 2);
  });
  it("CIEDE2000 Sharma test pairs", () => {
    const pairs: [number[], number[], number][] = [
      [[50, 2.6772, -79.7751], [50, 0, -82.7485], 2.0425],
      [[50, 0, 0], [50, -1, 2], 2.3669],
      [[50, 2.5, 0], [73, 25, -18], 27.1492],
      [[50, 2.5, 0], [56, -27, -3], 31.903],
      [[60.2574, -34.0099, 36.2677], [60.4626, -34.1751, 39.4387], 1.2644],
    ];
    for (const [a, b, e] of pairs) expect(deltaE2000(a as never, b as never)).toBeCloseTo(e, 4);
  });
  it("rejects bad hex", () => {
    for (const h of ["#123", "zzzzzz", "", "#1234567"]) expect(() => parseHex(h)).toThrow(ColourInputError);
    expect(parseHex("#A59F5B")).toEqual([165, 159, 91]);
  });
  it("lab->rgb roundtrip", () => {
    expect(labToRgb8(rgb8ToLab([120, 146, 86]))).toEqual([120, 146, 86]);
  });
});
