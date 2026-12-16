// The preview page: fills the sections, runs the live Today screen and replays each moment.
const TOKENS = JSON.parse($('#tokens').textContent);
let dayFinished = false;

/* The live Today screen */
function buildToday() {
  dayFinished = false;
  $('#today').innerHTML = todayScreen();
  const tab = $('#today .tabs a.on');
  underline(tab, tab.querySelector('span'), { gap: -1, width: 3 });
  updateDay();
}

function updateDay() {
  const items = document.querySelectorAll('#day .item'), done = document.querySelectorAll('#day .item.done').length, host = $('#day'), heading = host.querySelector('h2');
  $('#done-count').textContent = `${done} of ${items.length} done`;
  tally(host.querySelector('.tally'), done, items.length);
  circleNext(host);
  if (done === items.length && !dayFinished) {
    dayFinished = true;
    setTimeout(() => {
      if (!dayFinished) return;
      heading.textContent = "That's everything. Good job.";
      finishDay(host, heading);
    }, still ? 0 : 620);
  } else if (done < items.length && dayFinished) {
    dayFinished = false;
    heading.textContent = 'Your day';
    rub(host, host.querySelectorAll(':scope > .finish'));
  }
}

const answered = () => [...document.querySelectorAll('#questions .decision')].filter(card => card.querySelector('[aria-pressed="true"]'));

function updateAnswers() {
  const bar = $('#questions .answers'), count = answered().length, hidden = bar.style.display === 'none';
  const left = document.querySelectorAll('#questions .decision').length - count;
  bar.style.display = count ? '' : 'none';
  bar.querySelector('.grow').textContent = left ? `${left} question left` : 'All answered';
  bar.querySelector('.btn span').textContent = `Submit ${count} ${count === 1 ? 'answer' : 'answers'}`;
  if (count && hidden) animate(bar, [{ transform: 'translateY(24px) scale(.97)', opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 360, easing: token('ease-spring'), fill: 'none' });
}

async function submitAnswers() {
  const bar = $('#questions .answers'), cards = answered(), left = document.querySelectorAll('#questions .decision').length - cards.length;
  bar.style.visibility = 'hidden';
  await submitCards(cards);
  const count = $('#today .count');
  if (left) {
    bar.style.visibility = '';
    count.textContent = left;
    $('#headline').textContent = 'One question left';
    return updateAnswers();
  }
  count.remove();
  $('#headline').textContent = 'Nothing needs you.';
  $('#questions').innerHTML = `<div class="clear"><div class="logo" style="width:190px;height:190px"></div><h2>You're clear until 18:00.</h2></div>`;
}

function addItem(text) {
  const holder = document.createElement('div');
  holder.innerHTML = item('Later', '', 'Not planned yet');
  const added = holder.firstChild;
  added.querySelector('.name').textContent = text;
  added.querySelector('.check').setAttribute('aria-label', `Done: ${text}`);
  $('#day .items').append(added);
  writeIn(added);
  updateDay();
}

/* Moments: [name, what it says, stage, play] */
const bank = () => `<div class="items">${item('14:30', 'Call the bank', '', '20 min')}</div>`;
const MOMENTS = [
  ['Done', 'The tick is drawn, the line goes through, a little graphite falls.', bank, async s => { await wait(250); toggleDone(s.querySelector('.item')); }],
  ['Undo', 'Rubbed out, with crumbs. The list never moves under your finger.', bank, async s => { const i = s.querySelector('.item'); toggleDone(i); await wait(1100); toggleDone(i); }],
  ['Choosing', 'You color in the circle. Changing your mind rubs out the first one.', () => `<div class="opts" style="width:260px">${option('Thursday') + option('Tuesday')}</div>`, async s => { const [a, b] = s.querySelectorAll('.opt'); await wait(200); choose(a); await wait(900); choose(b); }],
  ['Adding', 'The line is written in as the list makes room.', () => `<div class="items">${item('09:00', 'Draft the outline', '', '90 min')}${item('Later', 'Buy a lamp for the desk')}</div>`, s => writeIn(s.querySelector('.item:last-child'))],
  ['Jess is working', 'A doodle while it thinks. Replaces the spinner.', () => '<div class="row" style="gap:12px"><svg class="pencil" style="position:static" width="140" height="34"></svg><span class="muted">Looking for a slot</span></div>', s => doodle(s.querySelector('svg'))],
  ['Progress', 'Tally marks: one per task, and every fifth crosses its group. The faint ones are still to do.', () => '<div class="row" style="gap:16px"><div class="tally"></div><span class="small muted num"></span></div>', async s => { const t = s.querySelector('.tally'); for (let i = 0; i <= 6; i++) { tally(t, i, 8); s.querySelector('.small').textContent = `${i} of 8 done`; sound(0.1); await wait(480); } }],
  ['Next up', 'A loop around the next time. Finish a task and it moves down.', () => `<div class="items">${item('11:00', 'Review the page')}${item('14:30', 'Call the bank')}</div>`, async s => { circleNext(s); await wait(1100); toggleDone(s.querySelector('.item')); await wait(300); circleNext(s); }],
  ['Submitting', 'One big tick over each answered card, then they fold away.', () => `<div class="card" style="width:260px"><h3>Which dentist slot?</h3>${option('Thursday')}</div>`, async s => { choose(s.querySelector('.opt')); await wait(700); submitCards([s.firstChild]); }],
  ['Moving', 'The old time is struck and an arrow leads to the new one.', () => '<div class="rel row" style="gap:0"><span class="old muted num">Thu 14:00</span><span class="gap" style="width:52px;height:24px;margin:0 8px"></span><b class="new num">Sat 10:00</b></div>', async s => { await wait(300); moveTime(s.firstChild, s.querySelector('.old'), s.querySelector('.gap'), s.querySelector('.new')); }],
  ['Dropping', 'Scribbled out, then the gap closes.', () => `<div class="items">${item('09:00', 'Draft the outline')}${item('Later', 'Sort old bookmarks')}</div>`, async s => { await wait(400); dropItem(s.querySelector('.item:last-child')); }],
  ['Listening', 'While you talk, the pencil draws your voice.', () => `<div class="field" style="width:280px"><svg class="pencil" style="position:static;flex:1;width:0;min-width:0;height:36px"></svg>${icon('mic')}</div>`, s => { let t = 0; if (!still) drawVoice(s.querySelector('svg'), () => Math.max(0.04, Math.abs(Math.sin(t++ / 5) * Math.sin(t / 17)) * rand(0.4, 1))); }],
  ['The day is finished', 'The one big moment: two lines under it and a burst over it. Once a day at most.', () => '<div class="rel" style="margin-top:24px"><h2>That\'s everything. Good job.</h2></div>', async s => { await wait(250); finishDay(s.firstChild, s.querySelector('h2')); }],
];

function playMoment(index) {
  const stage = $(`[data-stage="${index}"]`);
  stage.innerHTML = MOMENTS[index][2]();
  stage.querySelectorAll('button, input').forEach(e => { e.tabIndex = -1; });
  MOMENTS[index][3](stage);
}

/* Static sections */
function buildTokens() {
  $('#colors').innerHTML = Object.entries(TOKENS.color).map(([name, c]) => `<div><i style="background:var(--${name})"></i><b>${name}</b><br><span class="code muted" data-light="${c.light}" data-dark="${c.dark}"></span><br><span class="small muted">${c.role}</span></div>`).join('');
  $('#type').innerHTML = [['h1', 'Title', 'text-title', 'Besley 600'], ['h2', 'Section', 'text-section', 'Besley 600'], ['h3', 'Question', 'text-question', 'Besley 600'], ['p', 'Body', 'text-body', 'Source Sans 3'], ['p class="small"', 'Small', 'text-small', 'Source Sans 3']].map(([tag, name, size, font]) => `<div><span class="small muted">${name} · ${TOKENS.shared[size]} · ${font}</span><${tag}>Nothing needs you before 18:00.</${tag.split(' ')[0]}></div>`).join('');
}

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  document.querySelectorAll('#theme button').forEach(b => b.setAttribute('aria-pressed', b.value === theme));
  document.querySelectorAll('[data-light]').forEach(e => { e.textContent = e.dataset[theme]; });
  const light = hex => { const [r, g, b] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(c => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const rows = TOKENS.contrast.map(p => { const [a, b] = [p.front, p.back].map(n => light(TOKENS.color[n][theme])).sort((x, y) => y - x); return `<tr><td>${p.what}</td><td class="num">${((a + 0.05) / (b + 0.05)).toFixed(2)}</td><td class="num muted">${p.min}</td></tr>`; });
  $('#contrast').innerHTML = `<tr><th>Contrast, this theme</th><th>Measured</th><th>Needs</th></tr>${rows.join('')}`;
}

function onClick(event) {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.closest('#theme')) setTheme(button.value);
  else if (button.id === 'reset') buildToday();
  else if (button.dataset.play) playMoment(Number(button.dataset.play));
  else if (button.closest('.seg')) button.parentNode.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b === button));
  else if (button.classList.contains('check')) { toggleDone(button.closest('.item')); if (button.closest('#day')) updateDay(); }
  else if (button.classList.contains('opt')) { choose(button); if (button.closest('#questions')) updateAnswers(); }
  else if (button.closest('#questions .answers')) submitAnswers();
}

function start() {
  $('#phones').innerHTML = phones();
  $('#chat').innerHTML = chat();
  $('#week').innerHTML = weekScreen();
  $('#parts').innerHTML = PARTS.map(([name, html]) => `<div class="col" style="gap:8px"><span class="label">${name}</span>${html}</div>`).join('');
  $('#moments').innerHTML = MOMENTS.map(([name, text, stage], i) => `<div class="card"><div class="stage" data-stage="${i}">${stage()}</div><div><h3>${name}</h3><p class="muted">${text}</p></div><div class="row"><button class="btn sm" data-play="${i}">${icon('play')}Play</button></div></div>`).join('');
  buildTokens();
  setTheme('light');
  buildToday();
  const seen = new IntersectionObserver(entries => entries.filter(e => e.isIntersecting).forEach(e => { seen.unobserve(e.target); setTimeout(() => playMoment(Number(e.target.dataset.stage)), still ? 0 : 300); }), { threshold: 0.9 });
  document.querySelectorAll('[data-stage]').forEach(stage => seen.observe(stage));
  document.addEventListener('click', onClick);
  document.addEventListener('submit', event => { event.preventDefault(); const input = event.target.querySelector('input'), text = input.value.trim(); input.value = ''; if (text) addItem(text); });
  $('#sound').onchange = event => { soundOn = event.target.checked; sound(0.25); };
}
document.fonts.ready.then(start);
