// Plan: the week's objectives, a tab beside the calendar. An objective is anything you want done this week: often one plain
// task, sometimes a result with several tasks. It is the task itself, chosen for the week; its due date stays its own.
Plan.objectives = (() => {
  const task = (name, when, more) => ({ name, when, ...more });
  const LEFT = 'left', DONE = 'done';
  const THIS = [
    task('Check the numbers together', "Didn't fit", { group: LEFT, parent: 'Contoso quote', due: 'Mon 21/12', soon: true, takes: '1 h' }),
    task('Renew the passport', 'Needs a length', { group: LEFT, due: '28/02/27' }),
    task('Call the bank about the rate', 'Today 14:30', { takes: '20 min' }),
    task('Pick up the parcel', 'Today 17:11', { takes: '10 min', due: 'Fri 18/12' }),
    task('Workshop slides ready to show', 'Wed 09:00', { parent: 'Northwind workshop', takes: '4 h of 8 h', due: '05/01/27', steps: [['Workshop notes', 'Mon 14/12', true], ['Draft the workshop outline', 'Today 09:00', true], ['Slides, first pass', 'Wed 09:00'], ['Slides, second pass', 'Thu 13:30']] }),
    task('Write the quote', 'Thu 10:30', { parent: 'Contoso quote', takes: '1 h 30', due: 'Fri 18/12' }),
    task('Packing list', 'Fri 19:00', { parent: 'Lisbon trip', takes: '20 min', due: 'Sun 20/12' }),
    task('Compare boiler quotes', 'Sat 10:00', { parent: 'Home repairs', takes: '45 min' }),
    task('Run 7 km once', 'Sat 15:00', { parent: 'Run 10 km by June', takes: '1 h' }),
    task('Send the November invoice', 'Mon 14/12', { group: DONE, parent: 'Contoso quote', takes: '15 min' }),
    task('Pricing page', 'Mon 14/12', { group: DONE, parent: 'Northwind pricing page', takes: '1 h 30' }),
    task('Book the dentist', 'Today 09:10', { group: DONE, takes: '5 min' }),
  ];
  const NEXT = [
    task('Contoso quote accepted', 'Not planned yet', { parent: 'Contoso quote', due: 'Tue 22/12', takes: '2 h' }), task('Ask Tom to water the plants', 'Not planned yet', { parent: 'Lisbon trip', takes: '5 min' }),
    task('Book the installer', 'Not planned yet', { parent: 'Home repairs', takes: '15 min' }),
  ];
  const steps = o => (o.steps ? `${o.steps.filter(s => s[2]).length} of ${o.steps.length} tasks` : '');
  const sub = o => [o.parent, steps(o)].filter(Boolean).join(', ');
  const check = o => `<button class="check" aria-pressed="false" aria-label="Done: ${o.name}"></button>`;
  const due = o => (o.due ? `${o.soon ? '<span class="dot soon"></span> ' : ''}${o.due}` : '');

  const row = o => `<div class="item p-goalrow" data-objective="${o.name}">${o.group === DONE ? icon('check') : check(o)}<span><span class="name">${o.name}</span>${sub(o) ? `<br><span class="small muted">${sub(o)}</span>` : ''}</span><span class="num">${o.when}</span><span class="num muted">${due(o)}</span><span class="num muted">${o.takes || ''}</span></div>`;
  const small = o => `<div class="item p-small" data-objective="${o.name}">${o.group === DONE ? icon('check') : check(o)}<span class="grow"><span class="name">${o.name}</span><br><span class="small muted num">${[o.when, steps(o), o.due && `due ${o.due}`].filter(Boolean).join(' · ')}</span></span></div>`;
  const columns = '<div class="p-goalrow p-columns small muted"><span></span><span>Objective</span><span>Planned</span><span>Due</span><span>Takes</span></div>';
  function groups(list, draw) {
    const part = (title, on) => { const rows = list.filter(o => o.group === on); return rows.length ? `<section data-from="setup"><h2 class="label">${title}</h2><div class="items">${rows.map(draw).join('')}</div></section>` : ''; };
    return part('Not planned yet', LEFT) + part(list === NEXT ? 'For next week' : 'To do', undefined) + part('Done', DONE);
  }

  /* Adding: what you type is searched in your open tasks first, so nothing is written twice. */
  const FOUND = [['List what changed this year', 'Taxes 2026, due 31/05/27'], ['Ask the bank for the yearly statement', 'Taxes 2026, Jess does it']];
  const matches = `<div class="popover p-matches">${FOUND.map(([n, s]) => `<a role="button" tabindex="0" data-tabto="Objectives">${icon('list')}<span>${n}<br><span class="small muted">${s}</span></span></a>`).join('')}<hr><a role="button" tabindex="0" data-tabto="Objectives">${icon('plus')}New task: "taxes"</a></div>`;
  const add = (open, next) => `<form class="d-add p-addgoal" data-from="fixed"><div class="field"><input aria-label="Add an objective" placeholder="${next ? 'What for next week?' : 'What for this week?'}" value="${open ? 'taxes' : ''}"></div><button class="btn">${icon('plus')}Add</button>${open ? matches : ''}</form>`;
  const empty = '<div class="p-empty"><h2>No objectives yet</h2><p class="muted">Pick what you want done by Sunday. I plan it before the rest. It can be one task or a whole project.</p></div>';

  /* A new week: what wasn't done last week comes first, already ticked. Nothing is copied until you keep it. */
  const CARRIED = [['Write the quote', 'Contoso quote, due Tue 22/12', '2nd week'], ['Compare boiler quotes', 'Home repairs', '4th week'], ['Renew the passport', 'Due 28/02/27', '2nd week']];
  const tick = ([name, note, weeks]) => `<div class="item p-small"><button class="btn sm p-square p-on" aria-pressed="true" aria-label="Keep ${name}" onclick="this.classList.toggle('p-on'); this.innerHTML = this.matches('.p-on') ? icon('check') : ''; this.setAttribute('aria-pressed', this.matches('.p-on'))">${icon('check')}</button><span class="grow"><span class="name">${name}</span><br><span class="small muted">${note}</span></span><span class="small muted num">${weeks}</span></div>`;
  const carried = `<div class="card" data-from="setup"><div><h2>Not done last week</h2><p class="muted">Still want these this week? I plan them first.</p></div><div class="items">${CARRIED.map(tick).join('')}</div><div class="row"><button class="btn primary" data-tabto="Objectives">Keep the ticked ones</button></div></div>`;

  const listFor = state => (state === 'Objectives, next week' ? NEXT : ['No objectives yet', 'A new week'].includes(state) ? [] : THIS);
  function body(state, phone) {
    const list = listFor(state), next = list === NEXT;
    const note = next ? 'I plan these on Friday at 16:00, when we do your weekly review.' : '';
    return `${add(state === 'Adding an objective', next)}${note ? `<p class="small muted" data-from="fixed">${note}</p>` : ''}${state === 'A new week' ? carried : list.length ? (phone ? '' : columns) + groups(list, phone ? small : row) : empty}`;
  }

  const stepRow = ([name, right, done]) => `<div class="item p-small">${done ? icon('check') : check({ name })}<span class="grow"><span class="name">${name}</span></span><span class="small muted num">${right}</span></div>`;
  /** One objective beside the list. A plain task and one with several tasks differ only in the list of tasks. */
  function pane(name) {
    const o = [...THIS, ...NEXT].find(x => x.name === name), link = o.parent && `<a href="#item">${o.parent}</a>`;
    const facts = [['Planned', o.when], o.due && ['Due', o.due], o.takes && ['Takes', o.takes], link && ['Part of', link]].filter(Boolean);
    const buttons = o.group === DONE ? '<a class="btn" href="#item">Open page</a>' : `<button class="btn primary">${icon('check')}Done</button><a class="btn" href="#item">Open page</a><button class="btn" data-tabto="Objectives">${icon('clock')}${NEXT.includes(o) ? 'Not next week' : 'Not this week'}</button>`;
    const parts = o.steps ? `<div>${o.steps.map(stepRow).join('')}</div>` : '<p class="small muted">Only this one. Add tasks if it takes several steps.</p>';
    const left = o.group === LEFT ? Plan.week.leftOne(o.name) : '';
    return `<div><h2 class="p-panetitle">${o.name}</h2><p class="small muted">${NEXT.includes(o) ? 'Objective for next week' : 'Objective for this week'}</p></div><div class="row" data-from="fixed">${buttons}</div>${left}<div data-from="setup">${Plan.facts(facts)}</div>
      ${o.group === DONE ? '' : `<section class="p-section" data-from="setup"><div class="row"><h3 class="grow">Tasks</h3><button class="btn sm">${icon('plus')}Add</button></div>${parts}</section>`}`;
  }
  const STATES = { Objectives: 'Workshop slides ready to show', 'An objective open': 'Call the bank about the rate', 'Adding an objective': 'Workshop slides ready to show', 'Objectives, next week': 'Contoso quote accepted', 'No objectives yet': '', 'A new week': '' };
  const open = THIS.filter(o => o.group !== DONE).length;
  return { STATES, body, pane, count: `${THIS.length - open} of ${THIS.length}` };
})();
