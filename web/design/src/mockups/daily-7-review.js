// Every day: the weekly review. One part after the other: Jess's, and those the user wrote.
(() => {
  const { row, question, empty, answers, frames, facts } = DAILY;
  const list = html => `<div class="d-list" data-from="setup">${html}</div>`;
  const listen = `<button class="btn sm">${icon('speaker')}Listen</button>`;
  const part = (title, sub, html) => `<div class="d-head"><div><h2>${title}</h2><p class="muted">${sub}</p></div></div>${html}`;

  /* 1. What came of the week's objectives, each with what shows it */
  const RESULT = { Done: 'done', 'Partly done': 'soon', 'Not touched': '' };
  const scored = ([name, state, why]) => `<div class="d-row d-plain"><span>${name}<br><span class="small muted">${why}</span></span><span class="row small"><span class="dot ${RESULT[state]}"></span>${state}<button class="btn sm" aria-label="Change what I say about ${name}">${icon('edit')}Change</button></span></div>`;
  const SCORES = [
    ['Write the quote', 'Done', 'Sent to Marta on Thursday'], ['Call the bank about the rate', 'Done', 'You ticked it on Wednesday'], ['Workshop slides ready to show', 'Partly done', '3 of 4 tasks. The second pass is left'],
    ['Compare boiler quotes', 'Not touched', 'Planned on Saturday, not started. Third week'], ['Renew the passport', 'Not touched', 'It has no length, so I never planned it'],
  ];
  const last = part('9 of 12 done', 'What was left out: 2 not started, 1 partly done. A client call took Thursday morning.', `${list(SCORES.map(scored).join(''))}<button class="d-link small" style="justify-self:start">Show the 7 others, all done</button>`);

  /* 2. What nobody would bring up */
  const stuck = question({ q: 'What comes next for Home repairs?', why: 'It has 3 open tasks, all waiting on the installer. Nothing is left for you to do.', options: ["I'll wait for the installer", 'Add a next step', 'The project is done'], by: 'Waiting on Mr. Brandt since 08/12' });
  const never = question({ q: 'Fix the garden gate next week?', why: 'You added it on 02/10 and it never had a time. It takes about 1 h 30, and Saturday 26/12 at 11:00 is free.', options: [['Do it next week', 'Suggested'], 'Not next week', 'Leave it alone for good'], by: '6 more things have waited over 4 weeks' });
  const loose = part('Loose ends', 'One project without a next step, and one thing you never get to.', `<div class="d-stack">${stuck}${never}</div>`);

  /* 3. A part the user wrote: a short chat, at that point of the review */
  const feel = part('Emotional check-in', 'Your own part. I ask, you answer, and I keep it in your journal.', `<div class="col" style="gap:16px" data-from="jess"><p>How did the week feel, in a few words?</p><div class="me">Busy but good. Thursday was too much, I skipped lunch.</div><p>What would have made Thursday lighter?</p></div>
    <div class="row d-answer"><div class="field grow"><input aria-label="Your answer" placeholder="Say it or type it">${icon('mic')}</div></div><p class="small muted">Kept in <button class="d-link">Journal, week 51</button>, on your template. Only you see it.</p>`);

  /* 4. The objectives of the week to come */
  const tick = ([name, note, right], on) => `<div class="item p-small"><button class="btn sm p-square ${on ? 'p-on' : ''}" aria-pressed="${!!on}" aria-label="Keep ${name}" onclick="const on = this.classList.toggle('p-on'); this.innerHTML = on ? icon('check') : ''; this.setAttribute('aria-pressed', on)">${on ? icon('check') : ''}</button><span class="grow"><span class="name">${name}</span><br><span class="small muted">${note}</span></span><span class="small muted num">${right}</span></div>`;
  const group = (title, rows) => `<section><h3 class="label">${title}</h3><div class="items" data-from="setup">${rows.map(r => tick(r, r[3] !== 0)).join('')}</div></section>`;
  const next = part("Next week's objectives", 'Untick what you don\'t want. I plan these before the rest. They take about 6 h of the 18 h free.', `${group('Not done this week', [['Workshop slides ready to show', 'Second pass left', '2 h'], ['Compare boiler quotes', '4th week', '45 min', 0], ['Renew the passport', 'Say how long it takes, and I plan it', 'No length']])}
    ${group('What I suggest', [['Contoso quote accepted', 'Due Tue 22/12', '2 h'], ['Pack for Lisbon', 'You leave Monday', '20 min'], ['Fix the garden gate', 'You just said so', '1 h 30']])}
    <form class="d-add"><div class="field"><input aria-label="Add an objective" placeholder="What else for next week?"></div><button class="btn">${icon('plus')}Add</button></form>`);

  /* 5. Coaching: what the numbers say, then what to try. A part like any other, so it can be moved, reworded or turned off */
  const numbers = `<div data-from="fixed">${facts([['Planned', '26 h'], ['Done', '21 h'], ['Pushed out by meetings', '2 h'], ['Overtime', '1 h 30, for the quote']])}</div>`;
  const coaching = part('Coaching', 'From your last 4 weeks.', `${numbers}<div class="col" style="gap:12px" data-from="jess"><p>Writing took you about half as long again as you said, three weeks in a row. I now plan it that way, so next week holds less than you may expect.</p><p>Thursdays slip the most: 5 of 8 tasks moved. All five came after the client call.</p></div>
    ${question({ q: 'Keep Thursday afternoons light next week?', why: 'Only small tasks after the client call, and the slides in the morning.', options: [['Try it next week', 'Suggested'], 'No, leave Thursdays as they are'], by: 'You can change it in the week' })}
    <div class="row"><button class="btn">${icon('chat')}Talk it over</button></div>`);

  /* 6. The plan, as it was written */
  const planned = part('Next week is planned', '4 of 5 fit. It is in your Jess calendar.', `${list([['Mon 21/12', 'Lisbon. Pack 08:00, Contoso call 09:00'], ['Tue 22/12', 'Lisbon. Contoso quote, 14:00'], ['Wed 23/12', 'Back at 17:00. Nothing planned after'], ['Thu 24/12', 'Slides, second pass, 09:00'], ['Sat 26/12', 'Garden gate, 11:00']].map(([title, note]) => row({ title, note })).join(''))}
    ${question({ q: 'Renew the passport has no length. How long does it take?', why: "I can't plan it without one.", options: ['1 h', '2 h', 'Not next week'], by: 'Due 28/02/27', across: true })}<div class="row"><button class="btn">${icon('undo')}Undo the plan</button><a class="btn" href="#week">${icon('cal')}See the week</a></div>`);
  const finished = empty('Next week is planned. The next review is Thursday 24/12 at 16:00.', "That's the week.");

  const PARTS = [['Last week', last, '9 of 12 done'], ['Loose ends', loose, '2 questions'], ['Emotional check-in', feel, 'Yours'], ["Next week's objectives", next, '5 so far'], ['Coaching', coaching, '1 idea'], ['Plan my week', planned, '']];
  const at = state => (state === 'Finished' ? PARTS.length : PARTS.findIndex(p => p[0] === state));
  const NEXT = ['Loose ends', 'Emotional check-in', "Next week's objectives", 'Coaching', 'Plan my week', 'Finished'];
  const forward = i => `<div class="row d-forward"><button class="btn primary" onclick="show('review', &quot;${NEXT[i]}&quot;)">${icon(i === 4 ? 'cal' : i === 5 ? 'check' : 'right')}${i === 4 ? 'Plan my week' : i === 5 ? 'Finish the review' : `Go on to ${NEXT[i].replace('Emotional', 'emotional').replace('Loose', 'loose').replace('Next', 'next').replace('Coaching', 'coaching')}`}</button>${i === 2 ? `<button class="btn">${icon('skip')}Skip it this week</button>` : ''}</div>`;
  const steps = i => `<nav class="d-steps" aria-label="Parts of the review">${PARTS.map(([name, , sub], n) => `<button class="j-row ic" ${n === i ? 'aria-current="true"' : ''} onclick="show('review', &quot;${name}&quot;)">${n < i ? icon('check') : '<span class="dot"></span>'}<span>${name}${sub && n <= i ? `<br><span class="small muted">${sub}</span>` : ''}</span></button>`).join('')}</nav>`;
  const top = `<div class="d-head"><div><h1>Your weekly review</h1><p class="muted">Friday 18/12/26, 16:00. About 25 min. Leave when you like, I keep your place.</p></div><div class="row">${listen}<button class="btn sm" data-go="automations:A routine">${icon('sliders')}Change the parts</button></div></div>`;
  const main = i => (i === PARTS.length ? finished : `<div class="col" style="gap:20px">${PARTS[i][1]}${forward(i)}</div>`);

  screen({
    id: 'review', group: 'Every day', name: 'Weekly review', tab: null,
    note: "Opened from its card in the Inbox, which stays until it is done or skipped. Jess's parts and yours follow each other, in the order you chose.",
    states: [...PARTS.map(p => p[0]), 'Finished'],
    desktop: state => `<div class="body">${top}<div class="d-review">${steps(at(state))}<div>${main(at(state))}</div></div></div>`,
    phone: state => { const i = at(state); return i === PARTS.length ? finished : `<div class="row"><h1 class="grow">Weekly review</h1><span class="small muted num">${i + 1} of ${PARTS.length}</span></div>${main(i)}`; },
    ready(root) { frames(root).forEach(frame => answers(frame, { lines: { 'Try it next week': ['Thursday afternoon is for small tasks, next week only'], 'No, leave Thursdays as they are': ['Thursdays stay as they are'], 'Do it next week': ['Fix the garden gate, for next week'], 'Leave it alone for good': ["I won't bring it up again"], 'Not next week': ['Not next week. I may ask another time.'], "I'll wait for the installer": ['Waiting on Mr. Brandt'], '1 h': ['1 h. Planned for Thursday 24/12, 11:00.'] } })); },
  });
})();
