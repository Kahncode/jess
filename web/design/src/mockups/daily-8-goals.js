// Every day: the goals review, every three months. The yearly goals, then the quarter's objectives that serve them.
(() => {
  const { question, empty, answers, frames } = DAILY;
  const list = html => `<div class="d-list" data-from="setup">${html}</div>`;
  const part = (title, sub, html) => `<div class="d-head"><div><h2>${title}</h2><p class="muted">${sub}</p></div></div>${html}`;
  const KIND = { 'On track': 'done', Reached: 'done', Behind: 'soon', 'Partly reached': 'soon', 'Not reached': '' };
  /** A goal: how far it is, where it should be by now, and the word for it. */
  const goal = ([name, far, now, should, state]) => `<div class="d-row d-plain"><span>${name}<br><span class="small muted num">${now}. ${should}</span></span><span class="row small"><span class="p-progress"><span class="meter"><i style="width:${far}%"></i></span></span><span class="dot ${KIND[state]}"></span>${state}</span></div>`;
  const ended = ([name, state, why]) => `<div class="d-row d-plain"><span>${name}<br><span class="small muted num">${why}</span></span><span class="row small"><span class="dot ${KIND[state]}"></span>${state}<button class="btn sm" aria-label="Change what I say about ${name}">${icon('edit')}Change</button></span></div>`;

  const year = part('One of 3 is behind', 'Your goals for 2027, a quarter in.', list([
    ['Read 12 books', 25, '3 of 12', '3 by now', 'On track'],
    ['Sell the workshop to 5 clients', 20, '1 of 5', '1 by now', 'On track'],
    ['Save €6,000', 15, '€900', '€1,500 by now', 'Behind'],
  ].map(goal).join('')));

  const quarter = part('2 of 3 reached', 'Your objectives from January to March.', list([
    ['Workshop ready to sell', 'Reached', 'All 11 tasks done, 24 h. Finished on 12/03'],
    ['First client signed', 'Reached', 'Northwind signed on 19/03'],
    ['€1,500 saved', 'Not reached', '€900. You told me €300 each month'],
  ].map(ended).join('')));

  const saving = question({ q: 'What about Save €6,000?', why: 'At €300 a month you reach €3,600 in December. €6,000 now needs about €570 a month.', options: ['Keep it at €6,000', 'Make it €3,600', 'Stop this goal'], by: 'You set it on 04/01/27' });
  const stuck = question({ q: 'What moves "Sell the workshop to 5 clients" next?', why: 'Nothing in your projects works towards it since Northwind signed.', options: [['Find the next 3 clients', 'Suggested'], 'Add something else', 'Leave it for now'], by: 'One objective for next quarter comes from your answer' });
  const stalled = part('What stalled', 'One goal that is behind, and one that nothing works towards.', `<div class="d-stack">${saving}${stuck}</div>`);

  const tick = ([name, note, right], on = true) => `<div class="item p-small"><button class="btn sm p-square ${on ? 'p-on' : ''}" aria-pressed="${on}" aria-label="Keep ${name}" onclick="const on = this.classList.toggle('p-on'); this.innerHTML = on ? icon('check') : ''; this.setAttribute('aria-pressed', on)">${on ? icon('check') : ''}</button><span class="grow"><span class="name">${name}</span><br><span class="small muted">${note}</span></span><span class="small muted num">${right}</span></div>`;
  const group = (title, rows) => `<section><h3 class="label">${title}</h3><div class="items" data-from="setup">${rows.map(r => tick(r)).join('')}</div></section>`;
  const add = placeholder => `<form class="d-add"><div class="field"><input aria-label="Add one" placeholder="${placeholder}">${icon('mic')}</div><button class="btn">${icon('plus')}Add</button></form>`;
  const next = part('Objectives for April to June', "Untick what you don't want. Each one works towards a goal of your year.", `${group('Not reached last quarter', [['€1,700 saved', 'For Save €6,000', 'Asked each month']])}
    ${group('What I suggest', [['3 new clients talked to', 'For Sell the workshop to 5 clients', 'Counted from tasks'], ['6 books read', 'For Read 12 books', 'Asked each month']])}${add('What else for these three months?')}`);

  const closing = part('3 of 4 reached in 2026', 'Your year, before we set the next one.', `${list([
    ['Move to a bigger flat', 'Reached', 'Keys on 30/06'], ['10 workshops given', 'Reached', '11 given'], ['Run a half marathon', 'Not reached', 'Longest run 14 km. Stopped in September'], ['Two weeks off in summer', 'Reached', '01/08 to 16/08'],
  ].map(ended).join(''))}
    <section><h3>Your goals for 2027</h3><div class="items" data-from="setup">${[['Sell the workshop to 5 clients', 'Counted from your project', '5 by 31/12/27'], ['Read 12 books', 'You tell me each month', '12 by 31/12/27']].map(r => tick(r)).join('')}</div></section>
    ${question({ q: 'How do I know "Save more" is going well?', why: 'Every goal needs a number, so I can tell you when it falls behind.', options: [['Ask me each month how much I saved', 'Suggested'], 'Read it from an app', 'Count it from my tasks'], by: 'You added it just now' })}${add('What else for 2027?')}`);

  const PARTS = [['Your year', year, '1 of 3 behind'], ['Last quarter', quarter, '2 of 3 reached'], ['What stalled', stalled, '2 questions'], ['Next quarter', next, '3 so far']];
  const END = 'Finished', CLOSING = 'The year ends';
  const finished = empty('Three objectives for April to June. The next goals review is Monday 28/06 at 10:00.', "That's the quarter.");
  const at = state => (state === END ? PARTS.length : Math.max(PARTS.findIndex(p => p[0] === state), 0));
  const forward = i => `<div class="row d-forward"><button class="btn primary" onclick="show('goals', '${i === 3 ? END : PARTS[i + 1][0]}')">${icon(i === 3 ? 'check' : 'right')}${i === 3 ? 'Finish the review' : `Go on to ${PARTS[i + 1][0].replace(/^./, c => c.toLowerCase())}`}</button></div>`;
  const steps = state => `<nav class="d-steps" aria-label="Parts of the review">${PARTS.map(([name, , sub], n) => `<button class="j-row ic" ${n === at(state) ? 'aria-current="true"' : ''} onclick="show('goals', '${name}')">${n < at(state) ? icon('check') : '<span class="dot"></span>'}<span>${name}${n <= at(state) && state !== CLOSING ? `<br><span class="small muted">${sub}</span>` : ''}</span></button>`).join('')}</nav>`;
  const when = state => (state === CLOSING ? 'Monday 28/12/26, 10:00' : 'Tuesday 30/03/27, 10:00');
  const top = state => `<div class="d-head"><div><h1>Your goals review</h1><p class="muted">${when(state)}. I kept 2 h. Leave when you like, I keep your place.</p></div><div class="row"><button class="btn sm" data-go="automations:A routine">${icon('sliders')}Change the parts</button></div></div>`;
  const main = state => (state === END ? finished : state === CLOSING ? `<div class="col" style="gap:20px">${closing}${forward(0)}</div>` : `<div class="col" style="gap:20px">${PARTS[at(state)][1]}${forward(at(state))}</div>`);

  screen({
    id: 'goals', group: 'Every day', name: 'Goals review', tab: null,
    note: 'Every three months, for the goals of your year. Your other goals come in the weekly review. It only comes when you have a goal for the year.',
    states: [...PARTS.map(p => p[0]), END, CLOSING],
    desktop: state => `<div class="body">${top(state)}<div class="d-review">${steps(state)}<div>${main(state)}</div></div></div>`,
    phone: state => (state === END ? finished : `<div class="row"><h1 class="grow">Goals review</h1><span class="small muted num">${at(state) + 1} of ${PARTS.length}</span></div>${main(state)}`),
    ready(root) { frames(root).forEach(frame => answers(frame, { lines: { 'Make it €3,600': ['The goal is now €3,600'], 'Stop this goal': ['Save €6,000 is dropped'], 'Find the next 3 clients': ['Added to next quarter'], 'Ask me each month how much I saved': ["I'll ask each month"] } })); },
  });
})();
