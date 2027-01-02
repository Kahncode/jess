// Plan: projects as a list beside the opened task's page.
(() => {
  const ALL = 'All projects', HOME = 'Home stuff', NONE = 'Nothing matches', ADDING = 'Adding', FRESH = 'Nothing yet';
  const progress = p => (p.ongoing ? `<span class="small muted num">${p.ongoing}, ongoing</span>`
    : `<span class="p-progress"><span class="meter"><i style="width:${(p.done / p.total) * 100}%"></i></span><span class="small muted num">${p.done} of ${p.total}</span></span>`);

  const check = name => `<button class="check" aria-pressed="false" aria-label="Done: ${name}"></button>`;
  const row = r => `<div class="item p-row" data-open="${r.name}">${check(r.name)}<span class="name">${r.name}</span><span class="${r.who === 'You' ? 'muted' : ''}">${r.who}</span><span class="num ${r.when === 'No time yet' ? 'muted' : ''}">${r.when}</span><span class="num muted">${r.due}</span><span class="num muted">${r.takes}</span></div>`;
  const smallRow = r => `<div class="item p-small" data-open="${r.name}">${check(r.name)}<span class="grow"><span class="name">${r.name}</span><br><span class="small muted num">${r.who === 'You' ? '' : `${/Chase/.test(r.when) ? 'Waiting on ' : ''}${r.who} · `}${r.when}</span></span></div>`;
  /* The first open task that nothing holds up. Code picks it. */
  const nextStep = p => { const t = p.tasks.find(x => x.who === 'You' && !/Chase|No time/.test(x.when)), held = p.tasks.find(x => /Chase/.test(x.when)); return p.total ? `<p class="small p-nextstep"><span class="muted">Next:</span> ${t ? `${t.name}, <span class="num">${t.when}</span>` : held ? `waiting on ${held.who}` : 'nothing yet'}</p>` : ''; };
  const group = (p, draw) => `<details class="p-group" open><summary>${icon('right')}<span class="p-title">${p.name}</span><span class="small muted p-due num">${p.due || ''}</span><span class="grow"></span>${p.left ? `<span class="small muted p-left num">${p.left}</span>` : ''}${progress(p)}${p.total ? `<button class="btn sm" data-open="${p.name}">Open</button>` : ''}</summary>${nextStep(p)}<div class="items">${p.tasks.map(draw).join('')}</div></details>`;

  const VIEWS = [['All', ALL, ''], ['Today', '', 5], ['Waiting on someone', '', 3], ['Jess is doing', '', 5], ['No time yet', '', 8], ['Due this month', '', 6]];
  const ASKED = [[HOME, HOME, 6], ['Quick, under 15 min', '', 4]];
  function views(state) {
    const link = ([name, opens, count]) => `<button class="p-view" aria-pressed="${opens === state}" ${opens ? `onclick="show('projects','${opens}')"` : ''}><span class="grow">${name}</span><span class="small muted num">${state === FRESH ? '' : count}</span></button>`;
    return `<nav class="p-views p-scroller"><div data-from="fixed"><span class="label">Views</span>${VIEWS.map(link).join('')}</div>${state === FRESH ? '' : `<div data-from="setup"><span class="label">Made by asking</span>${ASKED.map(link).join('')}</div>`}<p class="p-keys small muted">${KEYS.kbd('next')}${KEYS.kbd('previous')}move<br>${KEYS.kbd('done')}done<br>${KEYS.kbd('open')}open page</p></nav>`;
  }

  const filter = (name, value) => `<button class="btn sm ${value ? 'p-on' : ''}">${value ? `${name}: ${value}` : name}${icon(value ? 'close' : 'down')}</button>`;
  function filters(state) {
    const set = { [HOME]: { Label: 'home' }, [NONE]: { Space: 'Work', 'Time of day': 'Evenings' } }[state] || {};
    if (state === FRESH) return '';
    return `<div class="row p-filters" data-from="fixed">${['Space', 'Project', 'Label', 'Who', 'Status', 'Time of day', 'Goal'].filter((n, i) => i < 5 || set[n]).map(n => filter(n, set[n])).join('')}${filter('More')}${Object.keys(set).length && state !== HOME ? '<button class="btn sm">Keep as a view</button>' : ''}</div>`;
  }

  const TITLES = { [HOME]: [HOME, 'You asked for &quot;show me Home stuff&quot; on 02/12/26.'] };
  const FIRST = { [ALL]: 'Find three examples', [ADDING]: 'Find three examples', [HOME]: 'Compare boiler quotes' };
  const projectsFor = state => Plan.projects().filter(p => [ALL, ADDING].includes(state) || ['Home repairs', 'Lisbon trip'].includes(p.name));
  const goal = '<div class="p-goal" data-open="Run 10 km by June"><span class="p-title">Run 10 km by June</span><span class="small muted num grow">Goal. Now 6.5 km</span><span class="p-progress"><span class="meter"><i style="width:65%"></i></span><span class="small muted num">65%</span></span></div>';
  const empty = `<div class="p-empty"><h2>Nothing matches these filters</h2><p class="muted">No work task is planned in your evenings.</p><button class="btn" onclick="show('projects','${ALL}')">Clear the filters</button></div>`;
  const FIELDS = { Task: [['Project', 'On its own'], ['Due', 'No date'], ['Takes', 'Not set']], Project: [['Space', 'Work'], ['Due', 'No date']], Goal: [['Space', 'Personal'], ['By', 'No date'], ['Measure', 'Not set']] };
  const value = ([name, text]) => `<button class="btn sm"><span class="muted">${name}</span> ${text}${icon('down')}</button>`;
  /** Adding by hand: only the name is needed. Enter adds it and leaves the field ready for the next one. */
  const adding = kind => `<form class="card" data-adding data-from="fixed"><div class="row"><span class="seg">${Object.keys(FIELDS).map(k => `<button type="button" data-kind="${k}" aria-pressed="${k === kind}">${k}</button>`).join('')}</span></div><div class="field"><input aria-label="Name" placeholder="${{ Task: 'Call the plumber', Project: 'Paint the hallway', Goal: 'Read 12 books this year' }[kind]}"></div><div class="row">${FIELDS[kind].map(value).join('')}</div><div class="row"><button class="btn primary">Add</button><button class="btn" type="button" data-add="off">Close</button></div></form>`;
  const fresh = `<div class="p-empty"><h2>No projects yet</h2><p class="muted">A task can also stand on its own.</p><button class="btn" data-add="on">${icon('plus')}Add</button></div>`;
  const addButton = `<button class="btn sm" data-add="on">${icon('plus')}Add</button>`;
  const list = (state, draw) => (state === FRESH ? fresh : state === NONE ? empty : `<div data-from="setup">${projectsFor(state).map(p => group(p, draw)).join('')}${[ALL, ADDING].includes(state) ? goal : ''}</div>`);

  function desktop(state) {
    const [title, note] = TITLES[state] || ['Projects', ''];
    const columns = [NONE, FRESH].includes(state) ? '' : '<div class="p-row p-columns small muted"><span></span><span>Task</span><span>Who</span><span>When</span><span>Due</span><span>Takes</span></div>';
    const pane = FIRST[state] ? `<div data-page="${FIRST[state]}" data-mode="pane"></div>` : '';
    return `<div class="body full"><div class="p-split three">${views(state)}<div class="p-scroller p-listpane"><div class="p-titlebar"><div class="grow"><h1>${title}</h1>${note ? `<p class="small muted">${note}</p>` : ''}</div>${addButton}${Plan.viewSwitch('List')}</div><div data-addbox>${state === ADDING ? adding('Task') : ''}</div>${filters(state)}${columns}${list(state, row)}</div><div class="p-scroller p-pane">${pane}</div></div></div>`;
  }
  function phone(state) {
    const [title, note] = TITLES[state] || ['Projects', ''], on = { [ALL]: 'Filter', [HOME]: 'Label: home', [NONE]: '2 filters' }[state] || 'Filter';
    return `<div data-list class="col"><div class="p-titlebar"><h1 class="grow">${title}</h1>${addButton}${Plan.viewSwitch('List')}</div><div data-addbox>${state === ADDING ? adding('Task') : ''}</div>${note ? `<p class="small muted">${note}</p>` : ''}<div class="row"><button class="btn sm">Views${icon('down')}</button><button class="btn sm ${[HOME, NONE].includes(state) ? 'p-on' : ''}">${icon('filter')}${on}</button></div>${list(state, smallRow)}</div><div data-detail class="col" hidden><button class="p-crumb small" data-back>${icon('left')}${title}</button><div data-page="${FIRST[state] || FIRST[ALL]}" data-mode="phone"></div></div>`;
  }

  let keys = null;
  function ready(root) {
    const draw = Plan.pages(root, Plan.items()), onPage = root.onclick, app = root.querySelector('.app');
    const mark = (frame, name) => frame.querySelectorAll('[data-open]:not(button)').forEach(r => r.toggleAttribute('data-current', r.dataset.open === name));
    const flip = (frame, open) => { frame.querySelector('[data-detail]').hidden = !open; frame.querySelector('[data-list]').hidden = open; frame.querySelector('.inside').scrollTop = 0; };
    const open = (frame, name) => {
      const holder = frame.querySelector('[data-page]');
      holder.dataset.page = name;
      draw(holder);
      holder.parentNode.scrollTop = 0;
      if (frame.matches('.phone')) flip(frame, true); else mark(frame, name);
    };
    root.onclick = event => {
      onPage(event);
      const frame = event.target.closest('.app, .phone'), hit = event.target.closest('[data-open]'), add = event.target.closest('[data-add], [data-kind]');
      if (add) {
        const box = frame.querySelector('[data-addbox]');
        box.innerHTML = add.dataset.add === 'off' ? '' : adding(add.dataset.kind || 'Task');
        box.querySelector('input')?.focus({ preventScroll: true });
        return;
      }
      if (event.target.closest('[data-back]')) flip(frame, false);
      if (!hit || event.target.closest('.check')) return;
      if (hit.matches('button')) event.preventDefault();
      open(frame, hit.dataset.open);
    };
    const first = app.querySelector('[data-page]');
    if (first) mark(app, first.dataset.page);
    keys = key => {
      const all = [...app.querySelectorAll('[data-open]:not(button)')].filter(r => r.offsetParent), at = all.findIndex(r => r.hasAttribute('data-current'));
      const next = all[Math.min(Math.max(at + (key === 'next' ? 1 : -1), 0), all.length - 1)];
      if (['next', 'previous'].includes(key) && next) { open(app, next.dataset.open); next.scrollIntoView({ block: 'nearest' }); }
      if (key === 'done' && all[at] && all[at].matches('.item')) toggleDone(all[at]);
      if (key === 'open') location.hash = 'item';
    };
  }
  document.addEventListener('keydown', event => { if (current && current.id === 'projects' && keys && !event.target.closest('input, button, a')) keys(KEYS.action(event)); });

  screen({ id: 'projects', group: 'Plan', name: 'Projects, list', tab: 'Projects', note: 'Everything you and I are working on. Pick a row and its page opens beside it.', states: [ALL, HOME, ADDING, NONE, FRESH], desktop, phone, ready });
})();
