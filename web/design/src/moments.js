// What happens on each action in the mockups, built from pencil.js. The app's own is web/src/pencil/moments.ts.

/** Done: tick, strike, dust. Again: rubbed out. */
function toggleDone(item) {
  const check = item.querySelector('.check'), done = item.dataset.state !== 'done';
  if (done) item.dataset.state = 'done'; else delete item.dataset.state;
  check.setAttribute('aria-pressed', done);
  if (!done) return rub(item, item.querySelectorAll('.pencil'));
  item.querySelectorAll('.next').forEach(n => n.remove());
  buzz(9);
  sound(0.14);
  const b = box(item, check);
  animate(check, [{ transform: 'scale(.7) rotate(-8deg)' }, { transform: 'scale(1.22) rotate(4deg)', offset: 0.45 }, { transform: 'none' }], { duration: 380, easing: 'ease-out', fill: 'none' });
  stroke(sheet(item, b.x, b.y - 5, 32, 30), tickShape(), { time: ms('pencil-tick'), width: 3 });
  setTimeout(() => dust(item, b.x + 12, b.y + 18), 120);
  strike(item, item.querySelector('.name'), still ? 0 : 200);
}

/** Choosing: the circle is colored in; the old choice is rubbed out. */
function choose(option) {
  const on = option.getAttribute('aria-pressed') === 'true', pencil = !option.closest('.approval');
  for (const other of option.parentNode.querySelectorAll('[aria-pressed="true"]')) {
    other.setAttribute('aria-pressed', false);
    const ring = other.querySelector('i'), marks = ring.querySelectorAll('.pencil');
    if (marks.length) rub(ring, marks);
  }
  if (on) return;
  option.setAttribute('aria-pressed', true);
  if (!pencil) return;
  buzz(6);
  sound(0.2, 0.08);
  const color = `M2 ${rand(2, 4)}C9-2 13 4 9 9S-1 10 1.500 5 11 3 10 8 3 10 4 6 8 5 7 8`;
  stroke(sheet(option.querySelector('i'), 0.5, 0.5, 12, 12), color, { time: ms('answer-mark'), width: 3.4 });
  animate(option, [{ transform: 'scale(.97)' }, { transform: 'scale(1.012)', offset: 0.5 }, { transform: 'none' }], { duration: ms('answer-mark'), fill: 'none' });
}

/** The beat of every answer, option or button alike: what you pressed is marked, then the question moves on. */
async function answerBeat(pressed, ...leaving) {
  const group = pressed.closest('.opts') || pressed.parentNode;
  group.dataset.answering = '';
  pressed.dataset.chosen = '';
  await wait(ms('answer-mark'));
  await Promise.all(leaving.filter(Boolean).map(e => animate(e, [{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translateY(-8px)' }], { duration: ms('answer-move'), easing: 'ease-in', fill: 'none' }).finished));
  delete group.dataset.answering;
  delete pressed.dataset.chosen;
}

const arrive = element => animate(element, [{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], { duration: ms('answer-move'), easing: 'ease-out', fill: 'none' });

async function fold(element, gap = 12) {
  const height = element.offsetHeight;
  element.style.overflow = 'hidden';
  await animate(element, [
    { height: `${height}px`, minHeight: 0, opacity: 1 },
    { height: `${height}px`, minHeight: 0, opacity: 0, offset: 0.4 },
    { height: 0, minHeight: 0, opacity: 0, paddingBlock: 0, marginBottom: `${-gap}px`, borderWidth: 0 },
  ], { duration: 380, easing: 'ease-in-out' }).finished;
  element.remove();
}

/** Answering: a big tick over each answered card, then they fold away. */
async function submitCards(cards) {
  const jobs = cards.map(async (card, i) => {
    await wait(i * 140);
    card.style.position = 'relative';
    sound(0.2, 0.14);
    buzz(10);
    stroke(sheet(card, card.offsetWidth / 2 - 48, card.offsetHeight / 2 - 44, 96, 90), tickShape(3), { time: 300, width: 6 });
    animate(card, [{ transform: 'none' }, { transform: 'scale(.985)' }, { transform: 'none' }], { duration: 260, delay: 160, fill: 'none' });
    await wait(620);
    await fold(card);
  });
  await Promise.all(jobs);
}

/** Adding: the list makes room and the line is written in. */
function writeIn(item) {
  const height = item.offsetHeight, name = item.querySelector('.name');
  animate(item, [{ height: 0, minHeight: 0, paddingBlock: 0, opacity: 0 }, { height: `${height}px`, minHeight: '40px', opacity: 1 }], { duration: 260, easing: 'ease-out', fill: 'none' });
  animate(name, [{ clipPath: 'inset(-10% 100% -10% 0)' }, { clipPath: 'inset(-10% -2% -10% 0)' }], { duration: Math.min(900, 260 + name.textContent.length * 28) });
  sound(0.4, 0.07);
}

/** Dropping: scribbled out, then gone. */
async function dropItem(item) {
  const b = box(item, item.querySelector('.name'));
  sound(0.5, 0.12);
  stroke(sheet(item, b.x, b.y + 3, b.w, b.h - 6), scribbleShape(b.w, b.h - 6), { time: 480, width: 2.2, color: 'ink' });
  await wait(820);
  await fold(item, 0);
}

/** Moving: the old time is struck and an arrow leads to the new one. */
async function moveTime(host, from, gap, to) {
  to.style.visibility = 'hidden';
  strike(host, from);
  await wait(320);
  const b = box(host, gap), svg = sheet(host, b.x, b.y + b.h / 2 - 2, b.w, 16);
  sound(0.2);
  stroke(svg, arrowShape(b.w), { time: 280, width: 2.2 });
  stroke(svg, `M${b.w - 10} 7L${b.w - 2} 8L${b.w - 3} 0`, { time: 140, delay: 260, width: 2.2 });
  await wait(360);
  to.style.visibility = '';
  animate(to, [{ opacity: 0, transform: 'translateX(-6px)' }, { opacity: 1, transform: 'none' }], { duration: 260, easing: token('ease-spring') });
}

/** Next up: the time of the next open task is circled. */
function circleNext(list) {
  const next = list.querySelector('.item:not([data-state="done"])'), old = list.querySelector('.next');
  if (old && old.parentNode === next) return;
  if (old) rub(old.parentNode, [old]);
  if (next) circle(next, next.querySelector('.time'), 'next');
}

/** The day is finished: the one big moment. */
function finishDay(host, heading) {
  buzz([10, 40, 18]);
  sound(0.5, 0.13);
  underline(host, heading, { name: 'finish', lines: 2, time: 340 });
  setTimeout(() => { burst(host, heading, 'finish'); dust(host, box(host, heading).x + heading.offsetWidth / 2, 4, 14); }, still ? 0 : 420);
}

/** Jess is working: a doodle, for as long as it takes. */
function doodle(svg) {
  const d = 'M4 22C14 2 22 2 24 14S12 30 14 18 34 2 42 12 34 32 34 20 54 0 62 12 52 32 54 20 74 2 82 12 74 30 76 20 96 4 104 14 98 28 110 22 120 10 134 16';
  const path = stroke(svg, d, { time: 0 }), length = path.getTotalLength();
  if (still) return;
  path.animate([{ strokeDashoffset: length }, { strokeDashoffset: 0, offset: 0.55 }, { strokeDashoffset: 0, offset: 0.65 }, { strokeDashoffset: -length }], { duration: 2600, iterations: Infinity, easing: 'ease-in-out' });
}

/** Listening: the pencil draws the voice. `level` gives 0 to 1. */
function drawVoice(svg, level) {
  const path = document.createElementNS(SVG, 'path'), width = svg.clientWidth, heights = Array(Math.floor(width / 5)).fill(0);
  path.setAttribute('stroke-width', 2);
  svg.append(path);
  const timer = setInterval(() => {
    if (!svg.isConnected) return clearInterval(timer);
    heights.shift();
    heights.push(level());
    path.setAttribute('d', heights.map((h, i) => `${i ? 'L' : 'M'}${i * 5} ${18 + (i % 2 ? 1 : -1) * h * 16}`).join(''));
  }, 60);
}
