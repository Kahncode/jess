// What happens on each action: the moments of DESIGN.md's Motion table, built from the pencil. Each draws after the
// state has changed and blocks nothing; a component's `Marks` stops it when the component goes.
import {
  box,
  burst,
  circle,
  drawn,
  dust,
  rub,
  sheet,
  stroke,
  strike,
  underline,
} from "@/pencil/draw";
import type { Marks } from "@/pencil/motion";
import {
  arrowHeadShape,
  arrowShape,
  colorInShape,
  DOODLE,
  scribbleShape,
  tickShape,
  voiceShape,
} from "@/pencil/shapes";

function part(host: Element, selector: string): Element {
  const found = host.querySelector(selector);
  if (!found) throw new Error(`no ${selector} to mark`);
  return found;
}

/** Done: the tick is drawn, the name is struck, graphite falls. */
export function drawDone(marks: Marks, item: Element) {
  const check = part(item, ".check");
  const b = box(item, check);
  marks.vibrate("haptic-tap");
  const bounce = [
    { transform: "scale(.7) rotate(-8deg)" },
    { transform: "scale(1.22) rotate(4deg)", offset: 0.45 },
    { transform: "none" },
  ];
  const easing = marks.easing("ease-arrive");
  void marks.animate(check, bounce, { duration: marks.ms("pencil-bounce"), easing });
  const svg = sheet(marks, item, { x: b.x, y: b.y - 5, w: 32, h: 30 }, "tick");
  stroke(marks, svg, tickShape(), { time: marks.ms("pencil-tick"), width: 3 });
  marks.later(() => {
    dust(marks, item, b.x + 12, b.y + 18);
  }, marks.ms("pencil-pause"));
  strike(marks, item, part(item, ".name"), marks.ms("pencil-stagger"));
}

/** Left out: the name is struck, and nothing else happens. */
export function strikeOut(marks: Marks, host: Element) {
  strike(marks, host, part(host, ".name"));
}

/** Undo: the marks are rubbed out, with crumbs. */
export function rubOut(marks: Marks, host: Element) {
  rub(marks, host, drawn(host));
}

/** A repeating one done: its tick and strike go, and its next time arrives in its place. */
export function nextTakesPlace(marks: Marks, item: Element) {
  for (const svg of drawn(item)) svg.remove();
  return arrive(marks, item);
}

/** Choosing: the circle is colored in. */
export function colorIn(marks: Marks, option: Element) {
  const ring = part(option, "i");
  marks.vibrate("haptic-tap");
  const time = marks.ms("answer-mark");
  stroke(marks, sheet(marks, ring, { x: 0.5, y: 0.5, w: 12, h: 12 }), colorInShape(), {
    time,
    width: 3.4,
  });
  const press = [
    { transform: "scale(.97)" },
    { transform: "scale(1.012)", offset: 0.5 },
    { transform: "none" },
  ];
  void marks.animate(option, press, { duration: time });
}

/** The old choice is rubbed out. */
export function uncolor(marks: Marks, option: Element) {
  rubOut(marks, part(option, "i"));
}

/** The question in front steps out of the way: up and out. */
export function leave(marks: Marks, element: Element) {
  const frames = [
    { opacity: 1, transform: "none" },
    { opacity: 0, transform: "translateY(-8px)" },
  ];
  const easing = marks.easing("ease-leave");
  return marks.animate(element, frames, { duration: marks.ms("answer-move"), easing });
}

/** The next question takes its place. */
export function arrive(marks: Marks, element: Element) {
  const frames = [
    { opacity: 0, transform: "translateY(8px)" },
    { opacity: 1, transform: "none" },
  ];
  const easing = marks.easing("ease-arrive");
  return marks.animate(element, frames, { duration: marks.ms("answer-move"), easing });
}

/** The element folds away, closing its gap. Resolves when it has. */
export function fold(marks: Marks, element: HTMLElement, gap = 12) {
  const height = `${element.offsetHeight}px`;
  element.style.overflow = "hidden";
  const frames = [
    { height, minHeight: 0, opacity: 1 },
    { height, minHeight: 0, opacity: 0, offset: 0.4 },
    {
      height: 0,
      minHeight: 0,
      opacity: 0,
      paddingBlock: 0,
      marginBottom: `${-gap}px`,
      borderWidth: 0,
    },
  ];
  const options = {
    duration: marks.ms("motion-fold"),
    easing: marks.easing("ease-fold"),
    fill: "forwards" as const,
  };
  return marks.animate(element, frames, options);
}

/** Answering: a big tick on the card, then it folds away. Resolves once it has. */
export async function tickAndFold(marks: Marks, card: HTMLElement) {
  marks.vibrate("haptic-tap");
  const at = { x: card.offsetWidth / 2 - 48, y: card.offsetHeight / 2 - 44, w: 96, h: 90 };
  stroke(marks, sheet(marks, card, at, "answered"), tickShape(3), {
    time: marks.ms("pencil-answer"),
    width: 6,
  });
  const squeeze = [{ transform: "none" }, { transform: "scale(.985)" }, { transform: "none" }];
  const delay = marks.ms("pencil-pause");
  void marks.animate(card, squeeze, { duration: marks.ms("motion-room"), delay });
  await marks.wait(marks.ms("pencil-hold"));
  await fold(marks, card);
}

/** Adding: the list makes room and the line is written in. */
export function writeIn(marks: Marks, item: HTMLElement) {
  const name = part(item, ".name");
  const height = `${item.offsetHeight}px`;
  const room = [
    { height: 0, minHeight: 0, paddingBlock: 0, opacity: 0 },
    { height, opacity: 1 },
  ];
  void marks.animate(item, room, {
    duration: marks.ms("motion-room"),
    easing: marks.easing("ease-arrive"),
  });
  const letters = name.textContent.length * marks.ms("pencil-letter");
  const time = Math.min(marks.ms("pencil-write"), marks.ms("motion-room") + letters);
  const write = [{ clipPath: "inset(-10% 100% -10% 0)" }, { clipPath: "inset(-10% -2% -10% 0)" }];
  void marks.animate(name, write, { duration: time });
}

/** Dropping: the name is scribbled out, then the gap closes. Resolves once it has. */
export async function scribbleOut(marks: Marks, item: HTMLElement) {
  const b = box(item, part(item, ".name"));
  const svg = sheet(marks, item, { x: b.x, y: b.y + 3, w: b.w, h: b.h - 6 }, "scribble");
  const time = marks.ms("pencil-scribble");
  stroke(marks, svg, scribbleShape(b.w, b.h - 6), { time, width: 2.2, color: "ink" });
  await marks.wait(time + marks.ms("pencil-under"));
  await fold(marks, item, 0);
}

/** Moving: the old time is struck and an arrow leads to the new one. */
export async function moveTime(
  marks: Marks,
  host: Element,
  from: Element,
  gap: Element,
  to: HTMLElement,
) {
  to.style.visibility = "hidden";
  strike(marks, host, from);
  await marks.wait(marks.ms("pencil-under"));
  const b = box(host, gap);
  const svg = sheet(marks, host, { x: b.x, y: b.y + b.h / 2 - 2, w: b.w, h: 16 }, "arrow");
  const time = marks.ms("pencil-arrow");
  stroke(marks, svg, arrowShape(b.w), { time, width: 2.2 });
  stroke(marks, svg, arrowHeadShape(b.w), {
    time: marks.ms("answer-move"),
    delay: time,
    width: 2.2,
  });
  await marks.wait(time + marks.ms("answer-move"));
  to.style.visibility = "";
  const frames = [
    { opacity: 0, transform: "translateX(-6px)" },
    { opacity: 1, transform: "none" },
  ];
  const easing = marks.easing("ease-spring");
  await marks.animate(to, frames, { duration: marks.ms("motion-room"), easing });
}

/** Next up: a loop around the time of the first open item in `list`; the old loop is rubbed out. */
export function circleNext(marks: Marks, list: Element) {
  const next = list.querySelector('.item[data-state="open"]');
  const old = list.querySelector(".pencil.next:not([data-rubbed])");
  if (old?.parentElement === next && next) return;
  if (old?.parentElement) rub(marks, old.parentElement, [old]);
  const time = next?.querySelector(".time");
  if (next && time) circle(marks, next, time, "next");
}

/** The day is finished: two lines under the heading and a burst over it. */
export function finishDay(marks: Marks, host: HTMLElement, heading: HTMLElement) {
  marks.vibrate("haptic-finish");
  underline(marks, host, heading, { name: "finish", lines: 2 });
  marks.later(() => {
    burst(marks, host, heading, "finish");
    dust(marks, host, box(host, heading).x + heading.offsetWidth / 2, 4, 14);
  }, marks.ms("pencil-line"));
}

/** Jess is working: a doodle drawn and rubbed out again, for as long as it takes. */
export function doodle(marks: Marks, svg: SVGSVGElement) {
  const path = stroke(marks, svg, DOODLE, { time: 0 });
  const time = marks.ms("pencil-doodle");
  if (!time) return;
  const length = typeof path.getTotalLength === "function" ? path.getTotalLength() : 0;
  const frames = [
    { strokeDashoffset: length },
    { strokeDashoffset: 0, offset: 0.55 },
    { strokeDashoffset: 0, offset: 0.65 },
    { strokeDashoffset: -length },
  ];
  const easing = marks.easing("ease-fold");
  void marks.animate(path, frames, { duration: time, iterations: Infinity, easing });
}

/** Listening: the pencil draws the voice, `level()` giving 0 to 1 at each step. */
export function drawVoice(marks: Marks, svg: SVGSVGElement, level: () => number) {
  const path = stroke(marks, svg, "M0 18", { width: 2 });
  path.style.strokeDasharray = "none";
  const heights: number[] = Array<number>(Math.floor(svg.clientWidth / 5)).fill(0);
  const step = marks.ms("pencil-voice");
  const next = () => {
    heights.shift();
    heights.push(level());
    path.setAttribute("d", voiceShape(heights));
    if (step) marks.later(next, step);
  };
  next();
}
