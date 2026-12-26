// Jess: Automations. Everything Jess does by itself: running now, scheduled, waiting for something, or paused.
(() => {
  const KIND = { Routine: 'repeat', Condition: 'eye', 'Follow-up': 'clock', Reminder: 'bell', Task: 'check', Import: 'mail' };
  const link = (text, state) => J.link(text, `brain:${state}`);
  const A = [
    { g: 'Running now', id: 'skis', name: 'Compare 3 ski rentals', kind: 'Task', space: 'Personal', right: '10:31', sub: 'You asked in a chat', what: 'Finds skis to rent for ski week, for two, near the hotel, and puts the comparison in the task.', when: 'Now, then it ends', uses: 'Web search', cost: '$0.04 so far', runs: [['10:31', 'Started. 2 of 3 shops read', '$0.04']], live: true },
    { g: 'Running now', id: 'mail', name: 'Sort new mail', kind: 'Routine', space: 'Work', right: '10:40', sub: 'Every 15 minutes', what: 'Reads new mail but Spam. Writes a reply when someone expects one, and suggests a task when someone asks you for something.', when: 'Every 15 minutes, 07:00 to 21:30', uses: link('Sort mail, a script', 'A script'), cost: '$1.20 this month', runs: [['10:40', 'Reading 2 new emails', ''], ['10:25', 'Nothing new', '$0'], ['10:10', '1 needs nothing', '$0.01'], ['09:55', '1 draft for Marta', '$0.02']], live: true },
    { g: 'Failed', id: 'slack', name: 'Read Contoso on Slack', kind: 'Import', space: 'Work', failed: true, right: '', sub: 'The sign-in has expired', what: "Reads Contoso's channels, so your brief knows what they said.", when: 'Every hour. Next try 14:10', uses: 'Slack, Contoso', cost: '$0.30 this month', runs: [['10:10', 'Sign-in refused', ''], ['07:10', 'Sign-in refused', ''], ['06:25', 'Sign-in refused', ''], ['06:10', 'Sign-in refused. One alert sent', ''], ['Yesterday 18:00', '4 messages read', '$0.01']] },
    { g: 'Today', id: 'invoices', name: 'Check for new invoices', kind: 'Routine', space: 'Work', right: '14:00', sub: 'Weekdays', what: 'Looks for invoices in your mail, saves them to Taxes 2026, and tells you about one that is due within a week.', when: 'Weekdays 14:00', uses: link('Invoice check, a script', 'A script'), cost: '$0', runs: [['Yesterday', '1 saved', '$0'], ['Fri 11/12', 'Nothing new', '$0'], ['Thu 10/12', 'Nothing new', '$0']] },
    { g: 'Today', id: 'bank', name: 'Call the bank about the rate', kind: 'Reminder', space: 'Personal', right: '14:30', sub: 'You asked on Mon 14/12', what: "Puts the call in your Inbox at 14:30, with the bank's number.", when: 'Today 14:30. It comes even if I was offline then', uses: 'Built in', cost: '$0', runs: [], reminder: true },
    { g: 'Today', id: 'examples', name: 'Find three workshop examples', kind: 'Task', space: 'Work', right: '16:00', sub: 'Northwind workshop, my part', what: 'One example is still missing. I look again this afternoon, and put it in the workshop plan.', when: 'Today 16:00, then it ends', uses: 'Web search', cost: '$0.11', runs: [['10:31', 'Found 2 of 3', '$0.11']], task: true },
    { g: 'Today', id: 'wrap', name: 'Evening wrap', kind: 'Routine', space: 'Both', right: '18:00', sub: 'Every day', what: 'Says what got done, what slipped with new times, and what is first tomorrow.', when: 'Every day 18:00', uses: link('Wrap up the day, a skill', 'A skill'), cost: '$0.70 this month', runs: [['Yesterday', '5 done, 1 moved', '$0.05'], ['Sun 13/12', '2 done', '$0.04']] },
    { g: 'Later', id: 'backup', name: 'Back up everything', kind: 'Routine', space: 'Both', right: 'Tonight 03:00', sub: 'Every night', what: 'Copies your tasks, brain and vault to your storage, still encrypted.', when: 'Every night 03:00', uses: 'Built in', cost: '$0', runs: [['Today', 'Done and checked', '$0'], ['Yesterday', 'Done and checked', '$0']], fixed: true },
    { g: 'Later', id: 'brief', name: 'Morning brief', kind: 'Routine', space: 'Both', right: 'Tomorrow 07:00', sub: 'Every day', what: 'Today, what changed overnight, what needs you, and who owes you something.', when: 'Every day 07:00, where you are', uses: link('Morning brief, a script', 'A script'), cost: '$0.90 this month', runs: [['Today', 'Ready at 07:00', '$0.06'], ['Yesterday', 'Ready at 07:00', '$0.06']] },
    { g: 'Later', id: 'session', name: 'Session with you', kind: 'Routine', space: 'Both', right: 'Wed 17:00', sub: 'Weekly, 5 suggestions so far', what: 'My questions and ideas that can wait, all at once.', when: 'Wednesdays 17:00, about 20 min', uses: link('Prepare a session, a skill', 'A skill'), cost: '$0.10 a week', runs: [['Wed 09/12', '6 decided in 18 min', '$0.09']] },
    { g: 'Later', id: 'marta', name: 'Chase Marta for the invoice', kind: 'Follow-up', space: 'Work', right: 'Thu 17/12', sub: 'Only without a reply', what: 'Drafts a short reminder if the November invoice is not here by then. Sending it asks you.', when: 'Thu 17/12 09:30. Ends at once if a reply comes', uses: link('Write a short email, a skill', 'A skill'), cost: '$0', runs: [['Thu 10/12', 'Reminder sent. You approved it', '$0.01']] },
    { g: 'Later', id: 'guests', name: 'Invite the last guests', kind: 'Reminder', space: 'Work', right: 'Fri 18/12', sub: 'When Book the room is done', what: 'Puts the task in your Inbox once the room is booked.', when: 'When Book the room is done, or Fri 18/12 at the latest', uses: 'Built in', cost: '$0', runs: [], reminder: true },
    { g: 'Later', id: 'review', name: 'Weekly review', kind: 'Routine', space: 'Both', right: 'Mon 21/12', sub: 'Moved from Friday, your day off', what: 'I prepare the numbers and the list. You answer the questions, then I plan the week.', when: 'Fridays 16:00. The next one moved to Mon 21/12 09:00', uses: link('Weekly review, a skill', 'A skill'), cost: '$0.40 a week', runs: [['Fri 11/12', 'Done in 25 min', '$0.38']] },
    { g: 'When something happens', id: 'parcel', name: 'When the parcel ships', kind: 'Condition', space: 'Personal', sub: 'Last seen: being packed', what: 'Tells you when the desk lamp leaves the shop, and adds the pickup to your day.', when: 'Looks every hour, until it ships', uses: link('Parcel tracker, a script', 'A script'), cost: '$0', runs: [['10:00', 'No change', '$0'], ['09:00', 'No change', '$0']] },
    { g: 'When something happens', id: 'notes', name: 'After every Northwind call', kind: 'Import', space: 'Work', sub: 'Last on Mon 14/12', what: 'Reads the transcript and puts what came out of it in your inbox.', when: 'When a transcript appears', uses: link('Read a meeting, a skill', 'A skill'), cost: '$0.12 a call', runs: [['Mon 14/12', '5 things found', '$0.12'], ['Mon 07/12', '3 things found', '$0.10']] },
    { g: 'When something happens', id: 'flight', name: 'If a Lisbon flight changes', kind: 'Condition', space: 'Personal', sub: 'Both on time', what: 'Tells you at once, and moves what is planned around the flight.', when: 'Looks twice a day, every 15 min on the day', uses: link('Flight watch, a script', 'A script'), cost: '$0', runs: [['08:00', 'No change', '$0']] },
    { g: 'Not on yet', id: 'newsletter', name: "Read the building's newsletter", kind: 'Routine', space: 'Personal', sub: 'Try it once to turn it on', what: 'Reads the newsletter when it arrives, and adds what concerns you to Home repairs.', when: 'Every month, when it arrives', uses: link('Read a newsletter, a script', 'A script'), cost: '$0', runs: [], fresh: true },
    { g: 'Paused', id: 'prices', name: 'Watch the price of a ski jacket', kind: 'Condition', space: 'Personal', sub: 'Until Mon 04/01', what: 'Tells you when it goes under $180.', when: 'Every morning. Paused until Mon 04/01, and nothing is caught up', uses: link('Price watch, a script', 'A script'), cost: '$0', runs: [['Wed 02/12', '$219', '$0']], paused: true },
  ];
  const GROUPS = ['Running now', 'Failed', 'Today', 'Later', 'When something happens', 'Not on yet', 'Paused'];
  const FAILED = '<span class="row small"><span class="dot failed"></span>Failed</span>';
  const AWAY = 'A space paused';

  const filters = state => `<div class="j-filters" data-from="fixed"><span class="seg">${['All', 'Work', 'Personal'].map((s, i) => `<button data-filter="space:${i ? s : ''}" aria-pressed="${state === AWAY ? s === 'Personal' : !i}">${s}</button>`).join('')}</span>
    <span class="seg">${[['Any', ''], ['Routines', 'Routine'], ['Conditions', 'Condition'], ['Follow-ups', 'Follow-up'], ['Reminders', 'Reminder'], ['Tasks', 'Task']].map(([n, k], i) => `<button data-filter="kind:${k}" aria-pressed="${!i}">${n}</button>`).join('')}</span></div>`;
  const awayRight = a => (a.space === 'Personal' && !a.reminder && !a.fixed && !a.failed && !a.live ? 'Paused' : a.right);
  const right = (a, state) => (a.failed ? FAILED : state === AWAY ? awayRight(a) : a.right);
  const rowOf = (a, on, state) => J.row({ ...a, ic: KIND[a.kind], right: right(a, state), attrs: `data-space="${a.space}" data-kind="${a.kind}"` }, on);
  const shown = (state, g) => A.filter(a => a.g === g && (state !== AWAY || ['Personal', 'Both'].includes(a.space)));
  const list = (on, state) => `${filters(state)}${GROUPS.map(g => [g, shown(state, g)]).filter(([, rows]) => rows.length).map(([g, rows]) => `<div class="j-group" data-from="setup"><span class="label">${g}</span>${rows.map(a => rowOf(a, on, state)).join('')}</div>`).join('')}<p class="muted j-none" style="padding:0 10px" hidden>Nothing matches.</p>`;

  const pauseBtn = `<button class="btn" data-go="automations:Pausing">${icon('pause')}Pause</button>`;
  const routineActs = a => `<button class="btn">Run now</button>${a.fixed ? '' : `<button class="btn">Skip next</button><button class="btn" data-go="automations:Moving one">Move the next one</button>${pauseBtn}`}`;
  function acts(a) {
    if (a.live) return `<button class="btn">${icon('close')}Stop this</button>${a.kind === 'Routine' ? pauseBtn : ''}`;
    if (a.paused) return '<button class="btn primary">Resume</button><button class="btn delete">Delete</button>';
    if (a.fresh) return '<button class="btn primary">Try it now</button><button class="btn delete">Delete</button>';
    if (a.reminder) return '<button class="btn">Open the task</button><button class="btn delete">Remove the reminder</button>';
    if (a.failed) return `<button class="btn primary" data-go="settings:Connections">Reconnect Slack</button>${pauseBtn}`;
    if (a.task) return `<button class="btn">Run now</button><button class="btn">I'll do it myself</button>${pauseBtn}`;
    return a.kind === 'Routine' ? routineActs(a) : `<button class="btn">Run now</button>${pauseBtn}`;
  }
  const field = (label, value) => `<label class="p-field short"><span class="label">${label}</span><span class="field"><input value="${value}"></span></label>`;
  const leave = '<button class="btn" data-go="automations:One open">Leave it</button>';
  /** What opens under the buttons: pausing one, or moving its next time. The others keep their times. */
  const OPENS = {
    Pausing: `<div class="card" data-from="fixed"><h3>Pause the invoice check</h3><div class="row"><button class="btn">Skip the next one</button><button class="btn">Until I resume</button></div><div class="row">${field('Or until', '04/01/27')}<button class="btn" style="align-self:end">${icon('pause')}Pause until then</button></div><p class="small muted">What it would have done meanwhile is skipped, not caught up.</p><div class="row">${leave}</div></div>`,
    'Moving one': `<div class="card" data-from="fixed"><h3>Move the next one</h3><p class="muted">Fri 18/12, 16:00. The others stay on Fridays.</p><div class="row">${field('Day', '21/12/26')}${field('Time', '09:00')}</div><div class="row"><button class="btn">${icon('cal')}Move it</button>${leave}</div></div>`,
  };
  const runs = a => (a.runs.length ? `<div class="j-runs num">${a.runs.map(([t, r, c]) => `<span class="muted">${t}</span><span>${r}</span><span class="muted">${c}</span>`).join('')}</div>` : `<p class="muted">${a.fresh ? "Not yet. It stays off until it has run once and you've seen what it does." : 'Not yet. This is the first time.'}</p>`);
  const trouble = '<p class="j-read">The sign-in has expired. Contoso\'s messages since yesterday 18:00 are missing from your brief. Nothing else is affected.</p>';
  const facts = a => [['When', a.when], ['Uses', a.uses], ['May do alone', a.fixed || a.reminder ? 'Always on' : J.link('See what asks', 'settings:What I can do alone')], ['Cost', a.cost], ...(a.kind === 'Routine' ? [['Most a month, in dollars', `<span class="field j-short"><input placeholder="No limit" aria-label="Most a month for ${a.name}, in dollars"></span>`]] : [])];
  /* Each email and what came of it. It matters, or it doesn't: that is how the sorting learns. */
  const MAIL = [['Marta, Contoso', 'Can we start at 09:00?', 'A reply is in your Inbox', 1], ['The school', 'Museum trip, €14 by Friday', 'A task is in your Inbox', 1], ['LinkedIn', 'A recruiter wrote to you', 'Needs you, as you taught me', 1], ['The parcel company', 'Your parcel is on its way', 'Needs nothing', 0], ['Northwind', 'The invoice is paid', 'Noted in Northwind', 0], ['A newsletter', 'Ten ideas for the garden', 'Needs nothing', 0]];
  const sorted = J.section('Your mail', `${J.from('jess', J.lines(MAIL.map(([who, what, did, on]) => J.line(who, `${what} · ${did}`, `<button class="btn sm">${on ? "It doesn't matter" : 'It matters'}</button>`))))}<div>${J.link('Show 28 more from today')}</div>`, 'What I made of each email. Correct one, and I sort the next ones like it.');
  const pane = (a, state) => `<div><h2>${a.name}</h2><p class="muted">${a.kind} · ${a.space === 'Both' ? 'Work and Personal' : a.space}</p></div>
    ${a.failed ? trouble : ''}<div class="row" data-from="fixed">${acts(a)}</div>${OPENS[state] || ''}
    <div class="j-aside"><div class="j-page">${J.from('jess', `<p class="j-read">${a.what}</p>`)}
      ${a.fixed ? '' : `<div class="field"><input aria-label="Change it" placeholder="Change it: say what should be different">${icon('mic')}</div>`}
      ${a.id === 'mail' ? sorted : ''}${J.section('What happened', J.from('setup', runs(a)))}</div>
    <dl class="j-facts one" data-from="setup">${facts(a).map(([k, v]) => `<dt class="small">${k}</dt><dd>${v}</dd>`).join('')}</dl></div>`;
  const items = state => Object.fromEntries(A.map(a => [a.id, pane(a, state)]));

  const top_ = `<div class="j-top"><div class="grow"><h1>Automations</h1><p class="small muted" data-from="setup">2 running, 14 waiting, 1 failed. $3.90 this month.</p></div><div class="row" data-from="fixed"><button class="btn" data-go="automations:Pausing a space">${icon('pause')}Pause a space</button></div></div>`;
  const away = `<div class="j-top"><div class="grow"><h1>Personal is paused</h1><p class="muted">Until Mon 04/01. Its routines skip their times and catch nothing up. Your reminders still come.</p></div><button class="btn primary" data-go="automations:All">Resume Personal</button></div>`;
  const spaces = `<div class="j-top" data-from="fixed"><div class="card grow"><h3>Pause everything in a space</h3><div class="row"><span class="seg"><button aria-pressed="false">Work</button><button aria-pressed="true">Personal</button></span><button class="btn">Until I resume</button>${field('Or until', '04/01/27')}</div><p class="small muted">Your reminders still come. Work goes on as usual.</p><div class="row"><button class="btn" data-go="automations:${AWAY}">${icon('pause')}Pause Personal</button><button class="btn" data-go="automations:All">Leave it</button></div></div></div>`;
  const HEAD = { [AWAY]: away, 'Pausing a space': top_ + spaces };
  const OPEN = { All: 'skis', 'One open': 'invoices', 'Sort new mail': 'mail', 'A failed one': 'slack', 'A reminder': 'bank', 'Not on yet': 'newsletter', Pausing: 'invoices', 'Moving one': 'review', [AWAY]: 'prices', 'Pausing a space': 'skis' };
  function whole(state, on) {
    return `<div class="j-screen"><div>${HEAD[state] || top_}</div>${J.panes({ list: list(on, state), items: items(state), on, back: 'Automations' })}</div>`;
  }
  screen({
    id: 'automations', group: 'Jess', name: 'Automations', tab: null,
    note: 'Everything Jess does by itself, from one task to every morning, and what stops it: stop the one running, pause one or pause a space. Reminders you set always come.',
    states: ['All', 'One open', 'Sort new mail', 'Moving one', 'Pausing', 'A reminder', 'Not on yet', 'Pausing a space', AWAY, 'A failed one'],
    desktop: state => `<div class="body full">${whole(state, OPEN[state])}</div>`,
    phone: state => whole(state, ['All', 'Pausing a space'].includes(state) ? '' : OPEN[state]),
  });
})();
