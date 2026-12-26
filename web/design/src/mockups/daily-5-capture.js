// Every day: adding things by typing or talking, and what Jess made of them.
(() => {
  const { section, question, quote, dentist, count, answers, frames, skip } = DAILY;
  const NOTE = 'Book the train for ski week. Boiler: Mr. Brandt says the cellar is open on Thursdays. Ask Marta about the invoice again. The garden, new fence, find someone and get prices. And the thing for Saturday.';

  /* What was just added: the newest first. `ic` says where it stands. */
  const LINES = {
    Adding: [['Ask the school about the trip', 'Sorting', 'clock'], ['Renew my passport', 'Personal · 30 min · at your weekly review', 'check'], ['Pay the plumber by Friday', 'Home repairs · 5 min · Thu 17/12, 17:10', 'check']],
    'Adding, offline': [['Ask the school about the trip', 'Saved here', 'clock'], ['Renew my passport', 'Saved here', 'clock'], ['Pay the plumber by Friday', 'Saved here', 'clock']],
  };
  const line = ([name, note, ic]) => `<div class="d-row d-new">${icon(ic)}<span class="d-text"><span class="name">${name}</span><span class="small muted">${note}</span></span>${ic === 'check' ? `<button class="btn sm" aria-label="Change">${icon('edit')}<span class="d-wide">Change</span></button>` : ''}</div>`;
  const PICKS = { '#': ['Home repairs', 'Northwind workshop', 'Ski week', 'Taxes 2026'], '@': ['Health', 'Home', 'School'] };
  const picks = (sign, start) => PICKS[sign].filter(name => name.toLowerCase().startsWith(start.toLowerCase())).map((name, i) => `<button type="button" class="d-pick" data-pick="${name}" aria-selected="${!i}">${icon(sign === '#' ? 'folder' : 'pin')}${name}</button>`).join('');
  const hint = '<span class="grow small muted"># project, @ label, p1 to p4 priority</span>';
  const micButton = `<button type="button" class="btn square" data-go="capture:Recording" aria-label="Record" title="Record">${icon('mic')}</button>`;

  const adding = state => `<form class="d-adding" data-adding><div class="d-add"><div class="field"><input aria-label="Add something" placeholder="Add something" value="${state === 'Adding' ? 'Fix the gate #ho' : ''}" autocomplete="off"></div>${micButton}<button class="btn primary" aria-label="Add">${icon('plus')}<span class="d-wide">Add</span></button></div>
    <div class="d-picks" role="listbox">${state === 'Adding' ? picks('#', 'ho') : ''}</div>
    <div class="row">${hint}<button type="button" class="btn sm">${icon('file')}Attach</button></div></form>
    ${state === 'Adding, offline' ? `<p class="row small">${icon('warn')}<span class="grow">No network. I send these when it's back.</span></p>` : ''}
    <div class="d-list" data-new>${LINES[state].map(line).join('')}</div>`;

  const wave = time => `<div class="d-wave"><svg class="pencil"></svg><span class="num">${time}</span></div>`;
  const recording = `<h3>Listening</h3>${wave('0:14')}<div class="row"><button class="btn" data-go="capture:Adding">Discard</button><span class="grow"></span><button class="btn" data-go="capture:Read first">${icon('eye')}Read first</button><button class="btn primary" data-go="capture:After a note">Send</button></div>`;
  const holding = `<div class="d-hold"><div class="d-lockup">${icon('lock')}<span class="small muted">Slide up to go hands-free</span></div>${wave('0:06')}<div class="row"><span class="grow small muted">${icon('left')} Slide to cancel</span><span class="d-held">${icon('mic')}</span></div><p class="small muted">Let go to send.</p></div>`;
  const reading = `<h3>Your note</h3><textarea class="d-write" rows="7" aria-label="Your note">${NOTE}</textarea><div class="row"><button class="btn" data-go="capture:Adding">Discard</button><span class="grow"></span><button class="btn primary" data-go="capture:After a note">Send</button></div>`;
  const waiting = `<h3>1 recording is waiting</h3><div class="d-list"><div class="d-row">${icon('mic')}<span class="d-text"><span>Today 09:40, 3 min 12</span><span class="small muted">Saved on this device. I couldn't reach the speech model, and I try again by myself.</span></span></div></div><div class="row"><button class="btn">Delete</button><span class="grow"></span><button class="btn">Try now</button></div>`;

  const cut = `<h3>1 recording is waiting</h3><div class="d-list"><div class="d-row">${icon('mic')}<span class="d-text"><span>Today 09:40, 3 min 12</span><span class="small muted">It was cut when the app closed. What you said is saved.</span></span></div></div><div class="row"><button class="btn">${icon('trash')}Delete</button><span class="grow"></span><button class="btn" data-go="capture:Read first">${icon('eye')}Read first</button><button class="btn" data-go="capture:After a note">Send</button></div>`;
  const blocked = `<h3>I'm not allowed to use the microphone</h3><p class="muted">Click the icon at the left of the address, set Microphone to Allow, then try again.</p><div class="row"><button class="btn" data-go="capture:Adding">${icon('edit')}Type it</button><span class="grow"></span><button class="btn" data-go="capture:Recording">Try again</button></div>`;

  /* After a note: what was unclear first, then what is done already */
  const SORTED = [
    ['Book the train for ski week', 'Ski week · 10 min · today 16:00'],
    ['Boiler: the cellar is open on Thursdays', 'Added to the boiler quotes in Home repairs'],
    ['Ask Marta about the invoice', "You're already waiting on Marta. I chase Thursday, as planned"],
  ];
  const later = by => `<span>${by} <button class="d-link" data-answer="Later">Later</button></span>`;
  const saturday = question({ q: 'Is "the thing for Saturday" the party or the market?', why: 'Both are on Saturday 19/12.', options: ['The party', 'The market', 'Something else'], by: later('Decide by Friday.'), across: true });
  const fence = question({ q: 'Is the new fence a project?', why: 'You said two things about it: find someone, and get prices.', options: [['Yes, start a project', 'Suggested'], 'No, just one task'], by: later('No rush.') });
  /* The first note has nothing to be matched with yet */
  const FIRST = [['Book the train for ski week', 'Task · 10 min'], ['The cellar for the boiler is open on Thursdays', 'A note for the boiler'], ['Ask Marta about the invoice', 'Task · 5 min']];
  const sorted = rows => section('Added', `<div class="d-list" data-from="jess">${rows.map(([name, note]) => `<div class="d-row d-plain"><span class="d-text"><span>${name}</span><span class="small muted">${note}</span></span><button class="btn sm">Change</button></div>`).join('')}</div>`, `<button class="btn sm">Undo all</button>`);
  const review = rows => `<div><h1>5 things from your note</h1><p class="muted">Today, 09:40. Three are added, two need you. <button class="d-link">Read the note</button></p></div><div class="col" style="gap:16px">${saturday}${fence}</div>${sorted(rows)}`;
  DAILY.firstReview = review(FIRST);

  /* From another app: outside material, so nothing is added before a yes */
  const FOUND = [['Pay for the school trip', 'Task · 5 min · due Fri 18/12'], ['Sign the form', 'Task · 5 min · due Fri 18/12'], ['School trip to the museum', 'Tue 12/01, 08:30 to 16:00, in your calendar']];
  const shared = `<div><h1>3 things in what you shared</h1><p class="muted">Nothing is added until you say so.</p></div><div class="card" data-found><div data-from="jess">${FOUND.map(([name, note]) => `<div class="d-row d-plain d-found"><span class="d-text"><span><span class="name">${name}</span></span><span class="small muted">${note}</span></span><button class="btn sm" data-skip>Skip</button></div>`).join('')}</div><div class="row"><button class="btn primary" data-keep>Keep 3</button><button class="btn">Discard</button></div></div>${quote('A picture from Messages, today 09:52', 'Museum trip on Tuesday 12/01, back at 16:00. Please pay €14 and return the signed form by Friday 18/12.')}`;

  const day = [item('09:00', 'Draft the workshop outline', 'Northwind', '90 min'), item('11:00', 'Review the pricing page', 'Northwind', '45 min'), item('14:30', 'Call the bank about the rate', 'Open 09:00 to 16:00', '20 min'), item('17:11', 'Pick up the parcel', 'On your way home', '10 min')].join('');
  const head = '<div><h1>Two answers before 18:00</h1><p class="muted">Tuesday 15/12/26. Your day is planned, with 1 h 20 to spare.</p></div>';
  const behind = `${head}<div class="two"><div>${dentist}</div><div class="items">${day}</div></div>`;
  const BOX = { Adding: () => adding('Adding'), 'Adding, offline': () => adding('Adding, offline'), Recording: () => recording, 'Holding the mic': () => holding, 'Read first': () => reading, 'Waiting to go': () => waiting, 'Cut by closing': () => cut, 'Microphone refused': () => blocked };
  const PAGE = { 'After a note': review(SORTED), 'Shared from Android': shared };

  /** The suggestions follow the word being typed, when it starts with # or @. */
  function suggest(form) {
    const word = /(?:^|\s)([#@])(\S*)$/.exec(form.querySelector('input').value);
    form.querySelector('.d-picks').innerHTML = word ? picks(word[1], word[2]) : '';
  }
  function add(form, offline) {
    const input = form.querySelector('input'), text = input.value.trim(), list = form.parentElement.querySelector('[data-new]');
    if (!text) return;
    input.value = '';
    suggest(form);
    list.insertAdjacentHTML('afterbegin', line([text, offline ? 'Saved here' : 'Sorting', 'clock']));
    writeIn(list.firstElementChild);
  }
  function pick(form, button) {
    const input = form.querySelector('input');
    input.value = `${input.value.replace(/([#@])\S*$/, `$1${button.dataset.pick}`)} `;
    suggest(form);
    input.focus();
  }
  function wire(frame, state) {
    const form = frame.querySelector('[data-adding]'), found = frame.querySelector('[data-found]');
    answers(frame, { lines: { Later: ['It waits in your Inbox, unplanned'] } });
    if (found) found.addEventListener('click', ({ target }) => { const button = target.closest('[data-skip]'); if (button) skip(found, button); });
    if (!form) return;
    form.addEventListener('input', () => suggest(form));
    form.addEventListener('submit', () => add(form, state === 'Adding, offline'));
    form.addEventListener('click', ({ target }) => { const button = target.closest('[data-pick]'); if (button) pick(form, button); });
  }

  screen({
    id: 'capture', group: 'Every day', name: 'Adding things', tab: 'Today',
    note: 'The + beside the Jess bar, or q. Type a line, press Enter, type the next: each is saved at once and Jess sorts them afterwards. Or tap the mic and talk. Jess adds what is clear and asks about the rest.',
    states: ['Adding', 'Adding, offline', 'Recording', 'Holding the mic', 'Read first', 'Waiting to go', 'Cut by closing', 'Microphone refused', 'After a note', 'Shared from Android'],
    desktop: state => (BOX[state] ? `<div class="body">${behind}</div><div class="popover d-sheet">${BOX[state]()}</div>` : `<div class="body narrow">${PAGE[state]}</div>`),
    phone: state => (BOX[state] ? `${head}<div class="items">${day}</div>` : PAGE[state]),
    ready(root, state) {
      count(root, DAILY.INBOX.ITEMS.length);
      const keys = /^(Adding|Read)/.test(state) ? '<div class="d-keyboard small muted">Keyboard</div>' : '';
      if (BOX[state]) root.querySelector('.phone').insertAdjacentHTML('beforeend', `<div class="d-bottom"><div class="d-sheet">${BOX[state]()}</div>${keys}</div>`);
      let t = 0;
      const level = () => Math.max(0.04, Math.abs(Math.sin(t++ / 5) * Math.sin(t / 17)) * rand(0.4, 1));
      root.querySelectorAll('.d-wave svg').forEach(svg => { if (svg.clientWidth) drawVoice(svg, level); });
      frames(root).forEach(frame => wire(frame, state));
    },
  });

  document.addEventListener('keydown', event => {
    if (KEYS.action(event) !== 'add' || event.ctrlKey || event.metaKey || event.altKey || event.target.matches('input, textarea, select')) return;
    event.preventDefault();
    location.hash = 'capture';
  });
})();
