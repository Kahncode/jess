// The shapes of the strokes, as SVG paths in pixels. Each call wobbles, so no two marks are the same.

export const rand = (low: number, high: number) => low + Math.random() * (high - low);
const wobble = (amount: number) => rand(-amount, amount);

/** A tick about 32 by 26 at `scale` 1, in one of three hands. */
export function tickShape(scale = 1): string {
  const p = (x: number, y: number) => `${(x + wobble(1.2)) * scale} ${(y + wobble(1.2)) * scale}`;
  const shapes = [
    `M${p(5, 16)}C${p(8, 18)} ${p(10, 21)} ${p(11.5, 25)} ${p(14, 16)} ${p(20, 8)} ${p(29, 2)}`,
    `M${p(4, 15)}L${p(11, 24)}C${p(16, 14)} ${p(21, 8)} ${p(31, 4)}`,
    `M${p(6, 14)}C${p(8, 18)} ${p(9, 22)} ${p(11, 24)} ${p(13, 18)} ${p(18, 7)} ${p(27, 0)}`,
  ];
  return shapes[Math.floor(Math.random() * shapes.length)] ?? "";
}

/** A slightly wavy line across `width`, at height `y`. */
export function lineShape(width: number, y: number, amount = 1.6): string {
  const parts = Math.max(2, Math.floor(width / 60));
  const end = width + rand(2, 7);
  let d = `M${rand(-4, 0)} ${y + wobble(amount)}`;
  for (let i = 1; i <= parts; i++) {
    const x = (end * i) / parts;
    d += `Q${x - end / parts / 2} ${y + wobble(amount * 1.8)} ${x} ${y + wobble(amount)}`;
  }
  return d;
}

/** A loop around a box `w` by `h`, overlapping where it closes. */
export const loopShape = (w: number, h: number) =>
  `M${w * 0.25} ${h * 0.1}C${w * 0.5} ${-h * 0.12} ${w * 0.95} ${-h * 0.02} ${w * 0.98} ${h * 0.42}` +
  `C${w} ${h * 0.95} ${w * 0.6} ${h * 1.02} ${w * 0.42} ${h}C${w * 0.1} ${h * 0.98} ${-w * 0.03} ${h * 0.7} ${w * 0.02} ${h * 0.4}` +
  `C${w * 0.06} ${h * 0.08} ${w * 0.4} ${-h * 0.05} ${w * 0.7} ${h * 0.06}`;

/** A zigzag over a box: scribbled out. */
export function scribbleShape(width: number, height: number, step = 9): string {
  let d = `M0 ${height * 0.7}`;
  for (let x = 0, up = true; x <= width; x += step, up = !up) {
    d += `L${x + wobble(2)} ${(up ? 0 : height) + wobble(2)}`;
  }
  return d;
}

/** An arc across `width`, and its head. */
export const arrowShape = (width: number) =>
  `M2 6C${width * 0.3} ${-7 + wobble(2)} ${width * 0.7} ${-6 + wobble(2)} ${width - 2} 8`;
export const arrowHeadShape = (width: number) => `M${width - 10} 7L${width - 2} 8L${width - 3} 0`;

/** Coloring in an option's circle. */
export const colorInShape = () =>
  `M2 ${rand(2, 4)}C9-2 13 4 9 9S-1 10 1.5 5 11 3 10 8 3 10 4 6 8 5 7 8`;

/** The doodle that stands for "Jess is working". */
export const DOODLE =
  "M4 22C14 2 22 2 24 14S12 30 14 18 34 2 42 12 34 32 34 20 54 0 62 12 52 32 54 20 74 2 82 12 74 30 76 20 96 4 104 14 98 28 110 22 120 10 134 16";

/** The `index`th tally mark: four down strokes, and every fifth crosses its group. */
export function tallyShape(index: number): string {
  const x = Math.floor(index / 5) * 50;
  const k = index % 5;
  if (k === 4) {
    return `M${x - 3 + wobble(1)} ${19 + wobble(1)}L${x + 32 + wobble(1)} ${5 + wobble(1)}`;
  }
  return `M${x + 4 + k * 8 + wobble(1)} ${2 + wobble(1)}L${x + 3 + k * 8 + wobble(1)} ${22 + wobble(1)}`;
}

/** The width tally marks for `total` take. */
export const tallyWidth = (total: number) => Math.max(0, Math.ceil(total / 5) * 50 - 12);

/** A voice's line: one point per level, 0 to 1, above and below the middle in turn. */
export const voiceShape = (levels: number[]) =>
  levels.map((h, i) => `${i ? "L" : "M"}${i * 5} ${18 + (i % 2 ? 1 : -1) * h * 16}`).join("");
