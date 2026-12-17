// Jess: Automations. Everything Jess does by itself: running now, scheduled, waiting for something, or paused.
(() => {
  const KIND = { Routine: 'repeat', Condition: 'bell', 'Follow-up': 'clock', Task: 'check', Import: 'mail' };
  const link = (text, state) => J.link(text, `brain:${state}`);
  const A = [
    { g: 'Running now', id: 'skis', name: 'Compare 3 ski rentals', kind: 'Task', space: 'Personal', right: '10:31', sub: 'You asked in a chat', what: 'Finds skis to rent for ski week, for two, near the hotel, and puts the comparison in the task.', when: 'Now, then it ends', uses: 'Web search', cost: '€0.04 so far', runs: [['10:31', 'Started. 2 of 3 shops read', '€0.04']], live: true },
    { g: 'Running now', id: 'mail', name: 'Sort new mail', kind: 'Routine', space: 'Work', right: '10:40', sub: 'Every 15 minutes', what: 'Files what needs no reply, drafts what does, and adds a task when someone asks you for something.', when: 'Every 15 minutes, 07:00 to 21:30', uses: link('Sort mail, a script', 'A script'), cost: '€1.20 this month', runs: [['10:40', 'Reading 2 new emails', ''], ['10:25', 'Nothing new', '€0'], ['10:10', '1 filed', '€0.01'], ['09:55', '1 draft for Marta', '€0.02']], live: true },
    { g: 'Failed', id: 'slack', name: 'Read Contoso on Slack', kind: 'Import', space: 'Work', failed: true, right: '', sub: 'The sign-in has expired', what: "Reads Contoso's channels, so your brief knows what they said.", when: 'Every hour. Next try 14:10', uses: 'Slack, Contoso', cost: '€0.30 this month', runs: [['10:10', 'Sign-in refused', ''], ['07:10', 'Sign-in refused', ''], ['06:25', 'Sign-in refused', ''], ['06:10', 'Sign-in refused. One alert sent', ''], ['Yesterday 18:00', '4 messages read', '€0.01']] },
    { g: 'Today', id: 'invoices', name: 'Check for new invoices', kind: 'Routine', space: 'Work', right: '14:00', sub: 'Weekdays', what: 'Looks for invoices in your mail, saves them to Taxes 2026, and tells you about one that is due within a week.', when: 'Weekdays 14:00', uses: link('Invoice check, a script', 'A script'), cost: '€0', runs: [['Yesterday', '1 saved', '€0'], ['Fri 11/12', 'Nothing new', '€0'], ['Thu 10/12', 'Nothing new', '€0']] },
    { g: 'Today', id: 'examples', name: 'Find three workshop examples', kind: 'Task', space: 'Work', right: '16:00', sub: 'Northwind workshop, my part', what: 'One example is still missing. I look again this afternoon, and put it in the workshop plan.', when: 'Today 16:00, then it ends', uses: 'Web search', cost: '€0.11', runs: [['10:31', 'Found 2 of 3', '€0.11']], task: true },
    { g: 'Today', id: 'wrap', name: 'Evening wrap', kind: 'Routine', space: 'Both', right: '18:00', sub: 'Every day', what: 'Says what got done, what slipped with new times, and what is first tomorrow.', when: 'Every day 18:00', uses: link('Wrap up the day, a skill', 'A skill'), cost: '€0.70 this month', runs: [['Yesterday', '5 done, 1 moved', '€0.05'], ['Sun 13/12', '2 done', '€0.04']] },
    { g: 'Later', id: 'backup', name: 'Back up everything', kind: 'Routine', space: 'Both', right: 'Tonight 03:00', sub: 'Every night', what: 'Copies your tasks, brain and vault to your storage, still encrypted.', when: 'Every night 03:00', uses: 'Built in', cost: '€0', runs: [['Today', 'Done and checked', '€0'], ['Yesterday', 'Done and checked', '€0']], fixed: true },
    { g: 'Later', id: 'brief', name: 'Morning brief', kind: 'Routine', space: 'Both', right: 'Tomorrow 07:00', sub: 'Every day', what: 'Today, what changed overnight, what needs you, and who owes you something.', when: 'Every day 07:00, where you are', uses: link('Morning brief, a script', 'A script'), cost: '€0.90 this month', runs: [['Today', 'Ready at 07:00', '€0.06'], ['Yesterday', 'Ready at 07:00', '€0.06']] },
    { g: 'Later', id: 'session', name: 'Session with you', kind: 'Routine', space: 'Both', right: 'Wed 17:00', sub: 'Weekly, 5 suggestions so far', what: 'My questions and ideas that can wait, all at once.', when: 'Wednesdays 17:00, about 20 min', uses: link('Prepare a session, a skill', 'A skill'), cost: '€0.10 a week', runs: [['Wed 09/12', '6 decided in 18 min', '€0.09']] },
    { g: 'Later', id: 'marta', name: 'Chase Marta for the invoice', kind: 'Follow-up', space: 'Work', right: 'Thu 17/12', sub: 'Only without a reply', what: 'Drafts a short reminder if the November invoice is not here by then. Sending it asks you.', when: 'Thu 17/12 09:30. Ends at once if a reply comes', uses: link('Write a short email, a skill', 'A skill'), cost: '€0', runs: [['Thu 10/12', 'Reminder sent. You approved it', '€0.01']] },
    { g: 'Later', id: 'brandt', name: 'Chase Mr. Brandt for boiler access', kind: 'Follow-up', space: 'Personal', right: 'Fri 18/12', sub: 'Only without a reply', what: 'Writes a message for you to send.', when: 'Fri 18/12 19:00. Ends at once if a reply comes', uses: link('Write a short message, a skill', 'A skill'), cost: '€0', runs: [] },
    { g: 'Later', id: 'review', name: 'Weekly review', kind: 'Routine', space: 'Both', right: 'Mon 21/12', sub: 'Moved from Friday, your day off', what: 'I prepare the numbers and the list. You answer the questions, then I plan the week.', when: 'Fridays 16:00', uses: link('Weekly review, a skill', 'A skill'), cost: '€0.40 a week', runs: [['Fri 11/12', 'Done in 25 min', '€0.38']] },
    { g: 'When something happens', id: 'parcel', name: 'When the parcel ships', kind: 'Condition', space: 'Personal', sub: 'Last seen: being packed', what: 'Tells you when the desk lamp leaves the shop, and adds the pickup to your day.', when: 'Looks every hour, until it ships', uses: link('Parcel tracker, a script', 'A script'), cost: '€0', runs: [['10:00', 'No change', '€0'], ['09:00', 'No change', '€0']] },
    { g: 'When something happens', id: 'notes', name: 'After every Northwind call', kind: 'Import', space: 'Work', sub: 'Last on Mon 14/12', what: 'Reads the transcript and puts what came out of it in your inbox.', when: 'When a transcript appears', uses: link('Read a meeting, a skill', 'A skill'), cost: '€0.12 a call', runs: [['Mon 14/12', '5 things found', '€0.12'], ['Mon 07/12', '3 things found', '€0.10']] },
    { g: 'When something happens', id: 'flight', name: 'If a Lisbon flight changes', kind: 'Condition', space: 'Personal', sub: 'Both on time', what: 'Tells you at once, and moves what is planned around the flight.', when: 'Looks twice a day, every 15 min on the day', uses: link('Flight watch, a script', 'A script'), cost: '€0', runs: [['08:00', 'No change', '€0']] },
    { g: 'Paused', id: 'prices', name: 'Watch the price of a ski jacket', kind: 'Condition', space: 'Personal', sub: 'You paused it on 02/12', what: 'Tells you when it goes under €180.', when: 'Every morning', uses: link('Price watch, a script', 'A script'), cost: '€0', runs: [['Wed 02/12', '€219', '€0']], paused: true },
  ];
  const GROUPS = ['Running now', 'Failed', 'Today', 'Later', 'When something happens', 'Paused'];
  const FAILED = '<span class="row small"><span class="dot failed"></span>Failed</span>';

  const filters = `<div class="j-filters" data-from="fixed"><span class="seg">${['All', 'Work', 'Personal'].map((s, i) => `<button data-filter="space:${i ? s : ''}" aria-pressed="${!i}">${s}</button>`).join('')}</span>
    <span class="seg">${[['Any', ''], ['Routines', 'Routine'], ['Conditions', 'Condition'], ['Follow-ups', 'Follow-up'], ['Tasks', 'Task']].map(([n, k], i) => `<button data-filter="kind:${k}" aria-pressed="${!i}">${n}</button>`).join('')}</span></div>`;
  const right = (a, frozen) => (a.failed ? FAILED : frozen && a.right ? 'Held' : a.right);
  const rowOf = (a, on, frozen) => J.row({ ...a, ic: KIND[a.kind], right: right(a, frozen), attrs: `data-space="${a.space}" data-kind="${a.kind}"` }, on);
  const list = (on, frozen) => `${filters}${GROUPS.map(g => `<div class="j-group" data-from="setup"><span class="label">${frozen && g === 'Running now' ? 'Stopped at 10:41' : g}</span>${A.filter(a => a.g === g).map(a => rowOf(a, on, frozen)).join('')}</div>`).join('')}<p class="muted j-none" style="padding:0 10px" hidden>Nothing matches.</p>`;

  const acts = a => {
    if (a.live) return `<button class="btn">${icon('close')}Stop this</button>${a.kind === 'Routine' ? `<button class="btn">${icon('pause')}Pause</button>` : ''}`;
    if (a.paused) return '<button class="btn primary">Resume</button><button class="btn delete">Delete</button>';
    const first = a.failed ? '<button class="btn primary" data-go="settings:Connections">Reconnect Slack</button>' : '<button class="btn">Run now</button>';
    const second = a.task ? '<button class="btn">I\'ll do it myself</button>' : a.kind === 'Routine' && !a.fixed ? '<button class="btn">Skip next</button>' : '';
    return `${first}${second}${a.fixed ? '' : `<button class="btn">${icon('pause')}Pause</button>`}`;
  };
  const runs = a => (a.runs.length ? `<div class="j-runs num">${a.runs.map(([t, r, c]) => `<span class="muted">${t}</span><span>${r}</span><span class="muted">${c}</span>`).join('')}</div>` : '<p class="muted">Not yet. This is the first time.</p>');
  const trouble = '<p class="j-read">The sign-in has expired. Contoso\'s messages since yesterday 18:00 are missing from your brief. Nothing else is affected.</p>';
  const facts = a => [['When', a.when], ['Uses', a.uses], ['May do alone', a.fixed ? 'Always on' : J.link('See what asks', 'settings:What I can do alone')], ['Cost', a.cost]];
  const pane = a => `<div><h2>${a.name}</h2><p class="muted">${a.kind} · ${a.space === 'Both' ? 'Work and Personal' : a.space}</p></div>
    ${a.failed ? trouble : ''}<div class="row" data-from="fixed">${acts(a)}</div>
    <div class="j-aside"><div class="j-page">${J.from('jess', `<p class="j-read">${a.what}</p>`)}
      ${a.fixed ? '' : `<div class="field"><input aria-label="Change it" placeholder="Change it: say what should be different">${icon('mic')}</div>`}
      ${J.section('What happened', J.from('setup', runs(a)))}</div>
    <dl class="j-facts one" data-from="setup">${facts(a).map(([k, v]) => `<dt class="small">${k}</dt><dd>${v}</dd>`).join('')}</dl></div>`;
  const items = Object.fromEntries(A.map(a => [a.id, pane(a)]));

  const top_ = `<div class="j-top"><div class="grow"><h1>Automations</h1><p class="small muted" data-from="setup">2 running, 12 waiting, 1 failed. €3.90 this month.</p></div><div class="row" data-from="fixed"><button class="btn">${icon('close')}Stop current work</button><button class="btn delete" data-go="automations:Frozen">${icon('lock')}Freeze Jess</button></div></div>`;
  const frozen = '<div class="j-top"><div class="grow"><h1>Jess is frozen</h1><p class="muted">Since 10:41. Nothing is sent, booked or changed, and nothing starts. Reminders you set still arrive.</p></div><button class="btn primary" data-go="automations:All">Unfreeze Jess</button></div>';
  const OPEN = { All: 'skis', 'One open': 'mail', 'A failed one': 'slack', Frozen: 'skis' };
  function whole(state, on) {
    const held = state === 'Frozen';
    return `<div class="j-screen">${held ? frozen : top_}${J.panes({ list: list(on, held), items, on, cls: held ? 'j-held' : '', back: 'Automations' })}</div>`;
  }
  screen({
    id: 'automations', group: 'Jess', name: 'Automations', tab: null,
    note: 'Everything Jess does by itself, from one task to every morning, and the two buttons that stop it.',
    states: ['All', 'One open', 'Frozen', 'A failed one'],
    desktop: state => `<div class="body full">${whole(state, OPEN[state])}</div>`,
    phone: state => whole(state, ['All', 'Frozen'].includes(state) ? '' : OPEN[state]),
  });
})();
