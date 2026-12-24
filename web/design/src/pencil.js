// The pencil of the mockups: every hand-drawn stroke. The app's own is web/src/pencil/, in TypeScript.
// Paths are built in pixels for the element they mark, then drawn with an animated dash.
const SVG = 'http://www.w3.org/2000/svg';
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const rand = (a, b) => a + Math.random() * (b - a);
const wait = ms => new Promise(done => setTimeout(done, still ? 0 : ms));
const token = name => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
const ms = name => parseFloat(token(name));

function animate(element, frames, options) {
  return element.animate(frames, {
    fill: 'both', ...options,
    duration: still ? 0 : options.duration,
    delay: still ? 0 : options.delay || 0,
  });
}

/** An empty drawing over `host`, at x, y in its box. */
function sheet(host, x, y, width, height, name = '') {
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('class', `pencil ${name}`);
  svg.setAttribute('width', width);
  svg.setAttribute('height', height);
  svg.style.left = `${x}px`;
  svg.style.top = `${y}px`;
  host.append(svg);
  return svg;
}

/** Draws one stroke from its start to its end. */
function stroke(svg, d, { width = 2.4, color, time = 260, delay = 0 } = {}) {
  const path = document.createElementNS(SVG, 'path');
  path.setAttribute('d', d);
  path.setAttribute('stroke-width', width);
  if (color) path.style.stroke = `var(--${color})`;
  svg.append(path);
  const length = path.getTotalLength() + 1;
  path.style.strokeDasharray = length;
  animate(path, [{ strokeDashoffset: length }, { strokeDashoffset: 0 }], { duration: time, delay, easing: token('ease-pencil') });
  return path;
}

/* Shapes: each call wobbles, so no two marks are the same. */
const wobble = amount => rand(-amount, amount);

function tickShape(s = 1) {
  const p = (x, y) => `${(x + wobble(1.2)) * s} ${(y + wobble(1.2)) * s}`;
  const shapes = [
    `M${p(5, 16)}C${p(8, 18)} ${p(10, 21)} ${p(11.5, 25)} ${p(14, 16)} ${p(20, 8)} ${p(29, 2)}`,
    `M${p(4, 15)}L${p(11, 24)}C${p(16, 14)} ${p(21, 8)} ${p(31, 4)}`,
    `M${p(6, 14)}C${p(8, 18)} ${p(9, 22)} ${p(11, 24)} ${p(13, 18)} ${p(18, 7)} ${p(27, 0)}`,
  ];
  return shapes[Math.floor(Math.random() * shapes.length)];
}

function lineShape(width, y, amount = 1.6) {
  const parts = Math.max(2, Math.floor(width / 60));
  const end = width + rand(2, 7);
  let d = `M${rand(-4, 0)} ${y + wobble(amount)}`;
  for (let i = 1; i <= parts; i++) {
    const x = (end * i) / parts;
    d += `Q${x - end / parts / 2} ${y + wobble(amount * 1.8)} ${x} ${y + wobble(amount)}`;
  }
  return d;
}

const loopShape = (w, h) =>
  `M${w * 0.25} ${h * 0.1}C${w * 0.5} ${-h * 0.12} ${w * 0.95} ${-h * 0.02} ${w * 0.98} ${h * 0.42}` +
  `C${w} ${h * 0.95} ${w * 0.6} ${h * 1.02} ${w * 0.42} ${h}C${w * 0.1} ${h * 0.98} ${-w * 0.03} ${h * 0.7} ${w * 0.02} ${h * 0.4}` +
  `C${w * 0.06} ${h * 0.08} ${w * 0.4} ${-h * 0.05} ${w * 0.7} ${h * 0.06}`;

function scribbleShape(width, height, step = 9) {
  let d = `M0 ${height * 0.7}`;
  for (let x = 0, up = true; x <= width; x += step, up = !up) d += `L${x + wobble(2)} ${(up ? 0 : height) + wobble(2)}`;
  return d;
}

const arrowShape = width => `M2 6C${width * 0.3} ${-7 + wobble(2)} ${width * 0.7} ${-6 + wobble(2)} ${width - 2} 8`;

/* Marks */
function box(host, element) {
  const a = host.getBoundingClientRect(), b = element.getBoundingClientRect();
  return { x: b.x - a.x - host.clientLeft, y: b.y - a.y - host.clientTop, w: b.width, h: b.height };
}

/** A few flecks of graphite, thrown up and falling. */
function dust(host, x, y, count = 8, color = 'ink') {
  if (still) return;
  for (let i = 0; i < count; i++) {
    const fleck = document.createElement('i'), angle = rand(-2.8, -0.3), far = rand(12, 30), size = rand(0.5, 1.2);
    const at = (dx, dy, s) => `translate(${x + dx}px, ${y + dy}px) scale(${s})`;
    fleck.className = 'dust';
    fleck.style.background = `var(--${color})`;
    host.append(fleck);
    fleck.animate([
      { transform: at(0, 0, size), opacity: 0.8 },
      { transform: at(Math.cos(angle) * far, Math.sin(angle) * far * 0.7, size), opacity: 0.8, offset: 0.35, easing: 'ease-in' },
      { transform: at(Math.cos(angle) * far * 1.5, rand(18, 36), 0.3), opacity: 0 },
    ], { duration: rand(450, 750), easing: 'ease-out' }).onfinish = () => fleck.remove();
  }
}

/** Rubs drawings out and leaves crumbs. */
function rub(host, drawings) {
  sound(0.22, 0.07);
  for (const svg of drawings) {
    const b = box(host, svg);
    dust(host, b.x + Math.min(b.w / 2, 60), b.y + b.h / 2, 5, 'ink-muted');
    const shake = [0, -5, 5, -4, 4, 0].map((x, i) => ({ transform: `translateX(${x}px)`, opacity: 1 - i / 5 }));
    animate(svg, shake, { duration: ms('pencil-rub') }).onfinish = () => svg.remove();
  }
}

/** Strikes through every line of text in `element`. */
function strike(host, element, delay = 0) {
  const range = document.createRange(), origin = host.getBoundingClientRect();
  range.selectNodeContents(element);
  [...range.getClientRects()].forEach((line, i) => {
    const svg = sheet(host, line.x - origin.x, line.y - origin.y, line.width, line.height, 'strike');
    const time = Math.min(ms('pencil-line'), 120 + line.width);
    stroke(svg, lineShape(line.width, line.height * 0.56), { time, delay: delay + i * 200, width: 1.8, color: 'ink' });
    setTimeout(() => sound(0.2, 0.07), delay + i * 200);
  });
}

function circle(host, element, name = 'loop', time = 420) {
  const b = box(host, element), svg = sheet(host, b.x - 7, b.y - 2, b.w + 14, b.h + 4, name);
  stroke(svg, loopShape(b.w + 14, b.h + 4), { time, width: 2 });
  return svg;
}

function underline(host, element, { name = 'under', lines = 1, time = 320, gap = 0, width = 2.4 } = {}) {
  const b = box(host, element), svg = sheet(host, b.x, b.y + b.h + gap, b.w, 10, name);
  for (let i = 0; i < lines; i++) stroke(svg, lineShape(b.w - i * b.w * 0.18, 3 + i * 6, 1.3), { time, width, delay: i * time * 0.7 });
  return svg;
}

/** Short strokes radiating from the top half of `element`. */
function burst(host, element, name = 'burst', count = 11) {
  const b = box(host, element), svg = sheet(host, b.x + b.w / 2, b.y + b.h / 2, 1, 1, name);
  for (let i = 0; i < count; i++) {
    const angle = -3.3 + (i / (count - 1)) * 3.46 + wobble(0.04), c = Math.cos(angle), s = Math.sin(angle);
    const near = rand(0, 4), far = near + rand(12, 22), rx = b.w / 2 + 14, ry = b.h / 2 + 10;
    const at = out => `${c * (rx + out)} ${s * (ry + out)}`;
    stroke(svg, `M${at(near)}L${at(far)}`, { delay: i * 24, width: 2.6 });
  }
  return svg;
}

/** Tally marks: a faint stroke per task, darkened when done. Every fifth crosses its group. */
function tally(host, done, total) {
  const spot = i => { const g = Math.floor(i / 5), k = i % 5, x = g * 50; return { x, k }; };
  const shape = i => {
    const { x, k } = spot(i);
    return k === 4 ? `M${x - 3 + wobble(1)} ${19 + wobble(1)}L${x + 32 + wobble(1)} ${5 + wobble(1)}` : `M${x + 4 + k * 8 + wobble(1)} ${2 + wobble(1)}L${x + 3 + k * 8 + wobble(1)} ${22 + wobble(1)}`;
  };
  host.style.width = `${Math.ceil(total / 5) * 50 - 12}px`;
  const faint = host.querySelectorAll('.faint').length;
  for (let i = faint; i < total; i++) stroke(sheet(host, 0, 0, 1, 24, 'faint'), shape(i), { width: 2, color: 'line', time: 160 });
  const marks = [...host.querySelectorAll('.mark')];
  if (done < marks.length) rub(host, marks.slice(done));
  for (let i = marks.length; i < done; i++) stroke(sheet(host, 0, 0, 1, 24, 'mark'), shape(i), { width: 2.8, time: 200, delay: 180 });
}

/* Sound: filtered noise shaped like a stroke. Off unless the user turns it on. */
let audio, soundOn = false;
function sound(seconds = 0.16, volume = 0.12) {
  if (!soundOn || still) return;
  audio ??= new AudioContext();
  const size = Math.floor(audio.sampleRate * seconds), buffer = audio.createBuffer(1, size, audio.sampleRate), data = buffer.getChannelData(0);
  for (let i = 0; i < size; i++) data[i] = rand(-1, 1) * Math.sin((Math.PI * i) / size) * (0.6 + 0.4 * Math.sin(i / 90));
  const source = audio.createBufferSource(), filter = audio.createBiquadFilter(), gain = audio.createGain();
  source.buffer = buffer;
  filter.type = 'bandpass';
  filter.frequency.value = rand(2600, 3600);
  filter.Q.value = 0.8;
  gain.gain.value = volume;
  source.connect(filter).connect(gain).connect(audio.destination);
  source.start();
}
// Browsers refuse it, with an error in the console, until the page has been touched: a screen also draws marks as it opens
const buzz = pattern => navigator.userActivation?.hasBeenActive && navigator.vibrate?.(pattern);
