// Plan: the week beside the block you picked, and one day of it on the phone.
(() => {
  const GRID = { start: 8, end: 20, scale: 45 }, PHONE = { start: 8, end: 20, scale: 54 };
  const g = (from, to, name, calendar, more) => ({ kind: 'google', from, to, name, calendar, ...more });
  const j = (from, to, name, more) => ({ kind: 'jess', from, to, name, ...more });
  const bike = (from, to) => ({ kind: 'travel', from, to, name: 'Bike' });
  const held = { kind: 'held', from: 16.5, to: 17.25, name: 'Dentist?' };
  const MORNING = [[8.5, 12]];

  const thisWeek = () => [
    { day: 'Mon', date: '14', windows: MORNING, past: true, events: [j(8.5, 10.5, 'Workshop notes', { done: true }), g(11.5, 12.5, 'Northwind weekly', 'work'), j(14, 15.5, 'Pricing page', { done: true })] },
    { day: 'Tue', date: '15', today: true, now: 10.67, spare: '1 h 20', events: [j(9, 10.5, 'Draft the workshop outline', { done: true }), j(11, 11.75, 'Review the pricing page'), bike(12.17, 12.5), g(12.5, 13.5, 'Lunch with Tom', 'home'), bike(13.5, 13.83), j(14.5, 14.83, 'Call the bank'), j(17.18, 17.35, 'Pick up the parcel')] },
    { day: 'Wed', date: '16', windows: MORNING, spare: '2 h', events: [j(9, 11.5, 'Slides, first pass'), g(13, 14, 'Design review', 'work'), g(15, 16.5, 'School play', 'family'), j(17, 17.5, 'Water the plants')] },
    { day: 'Thu', date: '17', spare: '40 min', events: [g(9, 10, 'Contoso kickoff', 'client'), j(10.5, 12, 'Contoso quote'), j(13.5, 15.5, 'Slides, second pass'), held] },
    { day: 'Fri', date: '18', off: 'Time off', blocked: [[8, 19]], events: [j(19, 19.5, 'Packing list')] },
    { day: 'Sat', date: '19', weekend: true, events: [j(10, 10.75, 'Compare boiler quotes', { pinned: true }), g(18, 20, 'Party at Tom&#39;s', 'home'), j(15, 16, 'Long run on Saturday')] },
    { day: 'Sun', date: '20', weekend: true, events: [] },
  ];
  const nextWeek = () => [
    { day: 'Mon', date: '21', trip: true, spare: 'Travel day', events: [g(9, 11.75, 'Flight to Lisbon', 'home')] },
    { day: 'Tue', date: '22', trip: true, spare: '3 h', events: [g(9, 10, 'Contoso call', 'client'), j(10.5, 12, 'Contoso quote, changes')] },
    { day: 'Wed', date: '23', trip: true, spare: 'Travel day', events: [g(16, 18.75, 'Flight home', 'home')] },
    { day: 'Thu', date: '24', off: 'Public holiday', blocked: [[8, 20]], events: [] },
    { day: 'Fri', date: '25', off: 'Public holiday', blocked: [[8, 20]], events: [] },
    { day: 'Sat', date: '26', weekend: true, events: [] },
    { day: 'Sun', date: '27', weekend: true, events: [] },
  ];

  // What the filter doesn't find is faded, never hidden: the time it takes isn't free
  const FILTERED = 'With a filter', HOME = ['Compare boiler quotes', 'Water the plants'], SET = { [FILTERED]: { Label: 'home' } };
  function daysFor(state) {
    const days = state === 'Next week' ? nextWeek() : thisWeek();
    if (state === 'Conflict') {
      days[2].events = [{ kind: 'ghost', from: 9, to: 9.5, name: 'Slides, first pass' }, g(9.5, 10.5, 'Call with Marta', 'client'), g(13, 14, 'Design review', 'work'), g(15, 16.5, 'School play', 'family'), j(17, 17.5, 'Water the plants')];
      days[3].events = [g(9, 10, 'Contoso kickoff', 'client'), j(10.5, 13, 'Slides, first pass'), j(13.5, 15, 'Contoso quote'), held];
      days[3].spare = 'No time spare';
      days[5].events.unshift(j(8.5, 9.5, 'Slides, second pass'));
    }
    if (state === 'Overtime') {
      days[3].events = [g(9, 10, 'Contoso kickoff', 'client'), j(10.25, 12.25, 'Contoso quote'), j(13, 15, 'Slides, second pass'), j(15.25, 17.25, 'Contoso quote'), j(17.5, 19, 'Contoso quote')];
      days[3].spare = 'Overtime, 8 h 30';
    }
    if (state === FILTERED) days.forEach(d => d.events.forEach(e => { e.faded = !HOME.includes(e.name); }));
    if (state === 'Nothing planned') days.forEach(d => { d.events = d.events.filter(e => e.kind !== 'jess'); d.spare = ''; });
    if (state === "Can't read a calendar") days.forEach(d => { d.spare = ''; d.muted = !d.past; });
    return days;
  }

  const bar = (text, buttons, kind) => `<div class="p-notice" data-from="fixed">${kind ? `<span class="dot ${kind}"></span>` : ''}<p class="grow">${text}</p><span class="row">${buttons}</span></div>`;
  const NOTICES = {
    Overtime: bar('<b>Thursday is 8 h 30.</b> The Contoso quote is due Friday and takes 5 h 30. The rest of the week stays within your 6 h a day.', `<button class="btn sm">Keep it to 6 h</button>`),
    Conflict: bar('Marta booked Wednesday 09:30, so I moved the first pass of the slides to Thursday 10:30 and the second to Saturday.', `<button class="btn sm">${icon('undo')}Undo</button>`),
    "Can't read a calendar": bar("<b>I can't read your work calendar.</b> I've stopped planning until I can. This is the week as of 08:12 today.", '<button class="btn primary">Reconnect</button>', 'failed'),
  };
  const spare = d => (d.spare ? d.spare + (/^\d/.test(d.spare) ? ' spare' : '') : '&nbsp;');
  const head = d => `<div class="p-head ${d.today ? 'today' : ''}"><b>${d.day} ${d.date}</b><span class="small muted num">${spare(d)}</span></div>`;
  function allDay(days) {
    const cells = days.map((d, i) => (d.off ? `<div class="p-allday" style="grid-column:${i + 2}">${d.off}</div>` : '')).join('');
    const trip = days.some(d => d.trip) ? '<div class="p-allday trip" style="grid-column:2 / span 3">Lisbon trip, in Lisbon time</div>' : '';
    return `<div class="p-grid p-alldays">${trip}${cells}</div>`;
  }

  // Why a block is where it is, and where else it fits. Code fills in the sentence from the plan's own reasons.
  const WHY = {
    'Slides, first pass': ['Northwind workshop', 'Long, quiet work goes in your mornings, and the second pass needs it by Thursday.', ['Thu 10:30', 'Sat 08:30']],
    'Review the pricing page': ['Northwind pricing page', 'It takes 45 min, and this is the last free time before lunch.', ['Today 15:00', 'Wed 14:00']],
    'Call the bank': ['On its own', 'The bank is open 09:00 to 16:00, and you are back from lunch by 14:00.', ['Wed 14:15', 'Thu 12:15']],
    'Compare boiler quotes': ['Home repairs', 'You moved it here. A replan leaves it alone until you unpin it.', ['Sat 11:00', 'Sun 10:00']],
    'Contoso quote': ['Contoso quote', 'It is due on Friday, and the kickoff gives you what you need.', ['Thu 12:00']],
  };
  const LONG = { Mon: 'Monday', Tue: 'Tuesday', Wed: 'Wednesday', Thu: 'Thursday', Fri: 'Friday', Sat: 'Saturday', Sun: 'Sunday' };
  const WHO = { client: 'Marta and 2 others', work: 'Northwind, 4 people' };

  function block(e, d) {
    const top = `<div><h2 class="p-panetitle">${e.name}</h2><p class="muted num">${LONG[d.day]} ${d.date}/12, ${Plan.clock(e.from)} to ${Plan.clock(e.to)}</p></div>`;
    const says = text => `<p class="muted" data-from="fixed">${text}</p>`;
    if (e.name === 'Contoso kickoff') return `${top}<div class="row" data-from="fixed"><button class="btn">Open in Google</button></div>
      <section class="p-section" data-from="jess"><h3>Before you go in</h3><p>First meeting since they asked for two more days in March. Marta moved it from 10:00 to 09:00.</p></section>
      <section class="p-section" data-from="setup"><h3>Open between you</h3>${Plan.facts([['You owe them', 'The new quote, ready'], ['They owe you', 'The November invoice, since 03/12'], ['Undecided', 'Paying in two parts']])}</section>
      <section class="p-section" data-from="setup"><h3>Who</h3>${Plan.facts([['<button class="d-link" data-go="brain:A person">Marta</button>', 'Wrote today 08:52'], ['Paul Berg', 'Last met Thu 10/12'], ['Lena Holm', 'You\'ve never met']])}</section>
      <p class="small muted" data-from="fixed">Only you see this. It is here, not in Google, so the guests never get it.</p>`;
    if (e.kind === 'google') return `${top}<div class="row" data-from="fixed"><button class="btn">Prepare me</button><button class="btn">Open in Google</button></div><div data-from="setup">${Plan.facts([['Who', WHO[e.calendar] || 'You'], ['From', 'Your Google calendar']])}</div>${says('I plan around it and never move it without your yes.')}`;
    if (e.kind === 'travel') return top + Plan.week.travel();
    if (e.kind === 'ghost') return top + says('It was here until Marta booked a call. It is now on Thursday 10:30.');
    if (e.kind === 'held') return `${top}${says('Not decided yet. I keep this time free until you answer.')}<div class="row"><a class="btn" href="#inbox">Open the question</a></div>`;
    const [project, why, fits] = WHY[e.name] || ['Personal', 'It fits here, and nothing else needs this time.', ['Sat 11:00']];
    if (e.done) return `${top}${says('Done.')}<div class="row"><a class="btn" href="#item">Open page</a></div>`;
    return `${top}<div class="row" data-from="fixed"><button class="btn primary">${icon('check')}Done</button><a class="btn" href="#item">Open page</a>${e.pinned ? `<button class="btn" data-unpin>${icon('tack')}Unpin</button>` : ''}</div>
      <section class="p-section" data-from="fixed"><h3>Why here</h3><p>${why}</p></section>
      <section class="p-section" data-from="fixed"><h3>Move it to</h3><div class="row">${fits.map(f => `<button class="btn sm num">${f}</button>`).join('')}<button class="btn sm">Another time</button></div><p class="small muted">Or drag it in the week. Nothing else moves until you replan.</p></section>
      <div data-from="setup">${Plan.facts([['Project', `<a href="#item">${project}</a>`], ['Takes', Plan.length(e.to - e.from)]])}</div>`;
  }
  const firstOf = state => ({ 'A block open': '2.0', 'Notes for a meeting': '3.0', 'A block you moved': '5.0', [FILTERED]: '5.0', Travel: '1.2', Conflict: '2.1', Overtime: '3.1' }[state] || '1.1');
  const at = (days, key) => { const [d, i] = key.split('.').map(Number); return [days[d].events[i], days[d]]; };

  /** What the pane holds in a state that isn't about one block. */
  const PANES = { 'Just replanned': () => Plan.week.replanned(), 'Nothing planned': () => Plan.week.nothing() };
  const paneFor = (days, state) => (PANES[state] ? PANES[state]() : block(...at(days, firstOf(state))));
  /** Replan is stopped while a calendar can't be read: planning fails closed. */
  function tools(state) {
    if (/next week/i.test(state)) return '';
    const fresh = state === 'Nothing planned';
    return `${fresh ? '' : Plan.week.leftButton}${fresh ? '' : `<button class="btn sm" data-replan ${state === "Can't read a calendar" ? 'disabled' : ''}>${icon('cal')}Replan</button>`}`;
  }
  /** The week's two tabs: its calendar and its objectives. */
  const isList = state => state in Plan.objectives.STATES;
  const tabs = state => { const next = /next week/i.test(state); return `<span class="seg"><button aria-pressed="${!isList(state)}" data-tabto="${next ? 'Next week' : 'Plan'}">Calendar</button><button aria-pressed="${isList(state)}" data-tabto="${next ? 'Objectives, next week' : 'Objectives'}">Objectives${next || /^(No|A new)/.test(state) ? '' : ` <span class="muted num">${Plan.objectives.count}</span>`}</button></span>`; };
  const LATER = 'Only appointments and what is due. The rest is planned in your weekly review.';
  function desktop(state) {
    const days = daysFor(state), next = /next week/i.test(state), first = Plan.objectives.STATES[state];
    const title = `<div class="p-titlebar"><h1>${next ? 'Next week' : 'This week'}</h1>${tabs(state)}<span class="grow"></span><span class="row">${tools(state)}<button class="btn sm p-square" aria-label="Week before">${icon('left')}</button><button class="btn sm">Today</button><button class="btn sm p-square" aria-label="Week after">${icon('right')}</button></span></div>`;
    if (isList(state)) return `<div class="body full"><div class="p-split timeline"><div class="p-scroller">${title}${Plan.objectives.body(state)}</div><div class="p-scroller p-pane"><div class="p-main" data-detail>${first ? Plan.objectives.pane(first) : ''}</div></div></div></div>`;
    const calendar = `${Plan.filters(SET[state])}${next ? `<p class="small muted">${LATER}</p>` : ''}<div class="p-calendar"><div class="p-grid p-heads"><div></div>${days.map(head).join('')}</div>${allDay(days)}<div class="p-grid">${Plan.hours(GRID)}${days.map((d, i) => Plan.column(d, GRID, i)).join('')}</div></div>`;
    return `<div class="body full"><div class="p-split calendar"><div class="p-scroller">${title}${calendar}</div><div class="p-scroller p-pane">${NOTICES[state] || ''}<div class="p-main" data-detail>${paneFor(days, state)}</div></div></div></div>`;
  }
  function phone(state) {
    const days = daysFor(state), i = { 'A block open': 2, 'Notes for a meeting': 3, Conflict: 2, Overtime: 3, 'A block you moved': 5, [FILTERED]: 5 }[state] ?? 1, d = days[i], open = ['A block open', 'Notes for a meeting', 'A block you moved', 'Travel'].includes(state);
    const fresh = state === 'Nothing planned';
    if (PANES[state] && !fresh) return `<button class="p-crumb small" data-pane-home>${icon('left')}This week</button><div class="p-main" data-detail>${PANES[state]()}</div>`;
    if (state === 'An objective open') return `<button class="p-crumb small" data-tabto="Objectives">${icon('left')}Objectives</button><div class="p-main" data-detail>${Plan.objectives.pane(Plan.objectives.STATES[state])}</div>`;
    if (isList(state)) return `<div class="p-titlebar"><h1 class="grow">${/next/.test(state) ? 'Next week' : 'This week'}</h1></div>${tabs(state)}<div class="col" data-phonelist>${Plan.objectives.body(state, true)}</div>`;
    const strip = days.map((x, n) => `<button aria-pressed="${n === i}" aria-label="${x.day} ${x.date}"><span>${x.day[0]}</span><b class="num">${x.date}</b><i class="${x.off ? 'off-mark' : x.trip ? 'trip-mark' : ''}"></i></button>`).join('');
    return `${tabs(state)}<div class="p-strip">${strip}</div><div class="row">${Plan.phoneFilter(SET[state])}</div>${NOTICES[state] || ''}<div class="p-titlebar"><div class="grow"><h1>${LONG[d.day]}</h1><p class="small muted">${state === 'Next week' ? 'Lisbon trip, in Lisbon time. ' : ''}${spare(d)}</p></div>${tools(state)}</div>${fresh ? Plan.week.fresh() : ''}<div class="p-day">${Plan.hours(PHONE)}${Plan.column(d, PHONE, i)}</div><div class="p-sheet" data-detail ${open ? '' : 'hidden'}>${open ? paneFor(days, state) : ''}</div>`;
  }

  function ready(root, state) {
    const days = daysFor(state), pick = (frame, key) => frame.querySelectorAll('[data-block]').forEach(e => e.classList.toggle('open', e.dataset.block === key));
    if (!PANES[state] && !isList(state)) root.querySelectorAll('.app, .phone').forEach(frame => { if (frame.matches('.app') || !frame.querySelector('[data-detail]').hidden) pick(frame, firstOf(state)); });
    const mark = name => root.querySelectorAll('.app [data-objective]').forEach(r => r.toggleAttribute('data-current', r.dataset.objective === name));
    if (isList(state)) mark(Plan.objectives.STATES[state]);
    root.onclick = event => {
      const pane = html => { const box = event.target.closest('.app, .phone').querySelector('[data-detail]'); box.hidden = false; box.innerHTML = html; };
      const unpin = event.target.closest('[data-unpin]');
      if (unpin) { root.querySelectorAll('.p-event .icon-tack').forEach(i => i.remove()); unpin.remove(); return; }
      if (Plan.week.click(event, pane)) return;
      const goal = event.target.closest('[data-objective]');
      if (goal && !event.target.closest('.check')) {
        const list = goal.closest('[data-phonelist]'), html = Plan.objectives.pane(goal.dataset.objective);
        if (list) list.innerHTML = `<button class="p-crumb small" data-tabto="${state}">${icon('left')}Objectives</button><div class="p-main">${html}</div>`;
        else { mark(goal.dataset.objective); pane(html); }
      }
      const hit = event.target.closest('[data-block]');
      if (!hit) return;
      const frame = hit.closest('.app, .phone'), detail = frame.querySelector('[data-detail]');
      pick(frame, hit.dataset.block);
      detail.hidden = false;
      detail.innerHTML = block(...at(days, hit.dataset.block));
    };
  }

  screen({
    id: 'week', group: 'Plan', name: 'Week', tab: 'Week',
    note: 'Your calendars and the blocks I placed around them, and beside them what you want done this week. Pick a block to see why it is there. Move what you like, then replan: what you moved stays where you put it.',
    states: ['Plan', FILTERED, 'A block open', 'Notes for a meeting', 'A block you moved', 'Just replanned', 'Overtime', 'Objectives', 'An objective open', 'Adding an objective', 'Objectives, next week', 'No objectives yet', 'A new week', 'Travel', 'Nothing planned', 'Conflict', "Can't read a calendar", 'Next week'], desktop, phone, ready,
  });
})();
