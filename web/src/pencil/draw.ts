// The pencil: every hand-drawn stroke in Jess. A stroke is an SVG path over the element it marks, drawn with an animated
// dash. Everything drawn is kept by the component's `Marks`, which removes it when the component goes.
import type { Marks } from "@/pencil/motion";
import { lineShape, loopShape, rand, tallyShape, tallyWidth } from "@/pencil/shapes";

const SVG = "http://www.w3.org/2000/svg";

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Where `element` is in `host`'s box, in pixels. */
export function box(host: Element, element: Element): Box {
  const a = host.getBoundingClientRect();
  const b = element.getBoundingClientRect();
  return { x: b.x - a.x - host.clientLeft, y: b.y - a.y - host.clientTop, w: b.width, h: b.height };
}

/** An empty drawing over `host`, at x, y in its box. `name` is its class beside `pencil`. */
export function sheet(marks: Marks, host: Element, at: Box, name = ""): SVGSVGElement {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("class", name ? `pencil ${name}` : "pencil");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("width", String(at.w));
  svg.setAttribute("height", String(at.h));
  svg.style.left = `${at.x}px`;
  svg.style.top = `${at.y}px`;
  host.append(svg);
  return marks.keep(svg);
}

export interface StrokeOptions {
  width?: number;
  /** A color token; the accent when left out. */
  color?: "ink" | "ink-muted" | "line";
  time?: number;
  delay?: number;
}

/** Draws one stroke from its start to its end. */
export function stroke(marks: Marks, svg: SVGSVGElement, d: string, options: StrokeOptions = {}) {
  const { width = 2.4, color, time = 0, delay = 0 } = options;
  const path = document.createElementNS(SVG, "path");
  path.setAttribute("d", d);
  path.setAttribute("stroke-width", String(width));
  if (color) path.style.stroke = `var(--${color})`;
  svg.append(path);
  const length = typeof path.getTotalLength === "function" ? path.getTotalLength() + 1 : 0;
  path.style.strokeDasharray = String(length);
  const frames = [{ strokeDashoffset: length }, { strokeDashoffset: 0 }];
  const easing = marks.easing("ease-pencil");
  void marks.animate(path, frames, { duration: time, delay, easing, fill: "both" });
  return path;
}

/** A few flecks of graphite, thrown up and falling. */
export function dust(marks: Marks, host: Element, x: number, y: number, count = 8, color = "ink") {
  const time = marks.ms("pencil-dust");
  if (!time) return;
  for (let i = 0; i < count; i++) {
    const fleck = marks.keep(document.createElement("i"));
    const angle = rand(-2.8, -0.3);
    const far = rand(12, 30);
    const size = rand(0.5, 1.2);
    const at = (dx: number, dy: number, s: number) =>
      `translate(${x + dx}px, ${y + dy}px) scale(${s})`;
    fleck.className = "dust";
    fleck.style.background = `var(--${color})`;
    host.append(fleck);
    const frames = [
      { transform: at(0, 0, size), opacity: 0.8 },
      {
        transform: at(Math.cos(angle) * far, Math.sin(angle) * far * 0.7, size),
        opacity: 0.8,
        offset: 0.35,
        easing: marks.easing("ease-leave"),
      },
      { transform: at(Math.cos(angle) * far * 1.5, rand(18, 36), 0.3), opacity: 0 },
    ];
    const options = { duration: time * rand(0.75, 1.25), easing: marks.easing("ease-arrive") };
    void marks.animate(fleck, frames, options).then(() => {
      fleck.remove();
    });
  }
}

/** Rubs drawings out and leaves crumbs. */
export function rub(marks: Marks, host: Element, drawings: Iterable<Element>) {
  for (const svg of [...drawings]) {
    const time = marks.ms("pencil-rub");
    if (!time) {
      svg.remove();
      continue;
    }
    svg.setAttribute("data-rubbed", "");
    const b = box(host, svg);
    dust(marks, host, b.x + Math.min(b.w / 2, 60), b.y + b.h / 2, 5, "ink-muted");
    const shake = [0, -5, 5, -4, 4, 0].map((x, i) => ({
      transform: `translateX(${x}px)`,
      opacity: 1 - i / 5,
    }));
    void marks.animate(svg, shake, { duration: time, fill: "both" }).then(() => {
      svg.remove();
    });
  }
}

/** The pencil marks drawn directly in `host`, or those of one name, leaving out those being rubbed out. */
export const drawn = (host: Element, name = "") =>
  [...host.children].filter((child) =>
    child.matches(`${name ? `.pencil.${name}` : ".pencil"}:not([data-rubbed])`),
  );

function lineBoxes(element: Element): DOMRect[] {
  const range = document.createRange();
  range.selectNodeContents(element);
  return typeof range.getClientRects === "function" ? [...range.getClientRects()] : [];
}

/** Strikes through every line of text in `element`. */
export function strike(marks: Marks, host: Element, element: Element, delay = 0) {
  const origin = host.getBoundingClientRect();
  const step = marks.ms("pencil-stagger");
  lineBoxes(element).forEach((line, i) => {
    const at = { x: line.x - origin.x, y: line.y - origin.y, w: line.width, h: line.height };
    const svg = sheet(marks, host, at, "strike");
    const time = Math.min(marks.ms("pencil-line"), marks.ms("pencil-pause") + line.width);
    const d = lineShape(line.width, line.height * 0.56);
    stroke(marks, svg, d, { time, delay: delay + i * step, width: 1.8, color: "ink" });
  });
}

/** A loop around `element`. */
export function circle(marks: Marks, host: Element, element: Element, name = "loop") {
  const b = box(host, element);
  const at = { x: b.x - 7, y: b.y - 2, w: b.w + 14, h: b.h + 4 };
  const svg = sheet(marks, host, at, name);
  stroke(marks, svg, loopShape(at.w, at.h), { time: marks.ms("pencil-loop"), width: 2 });
  return svg;
}

export interface UnderlineOptions {
  name?: string;
  lines?: number;
  gap?: number;
  width?: number;
}

/** One line or more under `element`. */
export function underline(
  marks: Marks,
  host: Element,
  element: Element,
  options: UnderlineOptions = {},
) {
  const { name = "under", lines = 1, gap = 0, width = 2.4 } = options;
  const b = box(host, element);
  const svg = sheet(marks, host, { x: b.x, y: b.y + b.h + gap, w: b.w, h: 10 }, name);
  const time = marks.ms("pencil-under");
  for (let i = 0; i < lines; i++) {
    const d = lineShape(b.w - i * b.w * 0.18, 3 + i * 6, 1.3);
    stroke(marks, svg, d, { time, width, delay: i * time * 0.7 });
  }
  return svg;
}

/** Short strokes radiating from the top half of `element`. */
export function burst(marks: Marks, host: Element, element: Element, name = "burst", count = 11) {
  const b = box(host, element);
  const svg = sheet(marks, host, { x: b.x + b.w / 2, y: b.y + b.h / 2, w: 1, h: 1 }, name);
  const step = marks.ms("pencil-ray");
  const time = marks.ms("pencil-tick");
  for (let i = 0; i < count; i++) {
    const angle = -3.3 + (i / (count - 1)) * 3.46 + rand(-0.04, 0.04);
    const [c, s] = [Math.cos(angle), Math.sin(angle)];
    const near = rand(0, 4);
    const far = near + rand(12, 22);
    const [rx, ry] = [b.w / 2 + 14, b.h / 2 + 10];
    const at = (out: number) => `${c * (rx + out)} ${s * (ry + out)}`;
    stroke(marks, svg, `M${at(near)}L${at(far)}`, { time, delay: i * step, width: 2.6 });
  }
  return svg;
}

/** Tally marks in `host`: a faint stroke per task, darkened when done. Fewer done rubs the last ones out. */
export function tally(marks: Marks, host: HTMLElement, done: number, total: number) {
  host.style.width = `${tallyWidth(total)}px`;
  const time = marks.ms("pencil-tally");
  const faint = drawn(host, "faint");
  for (const mark of faint.slice(total)) mark.remove();
  for (let i = faint.length; i < total; i++) {
    const svg = sheet(marks, host, { x: 0, y: 0, w: 1, h: 24 }, "faint");
    stroke(marks, svg, tallyShape(i), { width: 2, color: "line", time });
  }
  const dark = drawn(host, "mark");
  if (done < dark.length) rub(marks, host, dark.slice(done));
  for (let i = dark.length; i < done; i++) {
    const svg = sheet(marks, host, { x: 0, y: 0, w: 1, h: 24 }, "mark");
    stroke(marks, svg, tallyShape(i), { width: 2.8, time, delay: marks.ms("pencil-stagger") });
  }
}
