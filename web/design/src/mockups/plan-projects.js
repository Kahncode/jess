// Plan: projects as a list beside the opened task's page.
(() => {
  const ALL = 'All projects', HOME = 'Home stuff', NONE = 'Nothing matches';
  const progress = p => (p.ongoing ? `<span class="small muted num">${p.ongoing}, ongoing</span>`
    : `<span class="p-progress"><span class="meter"><i style="width:${(p.done / p.total) * 100}%"></i></span><span class="small muted num">${p.done} of ${p.total}</span></span>`);

  const check = name => `<button class="check" aria-pressed="false" aria-label="Done: ${name}"></button>`;
  const row = r => `<div class="item p-row" data-open="${r.name}">${check(r.name)}<span class="name">${r.name}</span><span class="${r.who === 'You' ? 'muted' : ''}">${r.who}</span><span class="num ${r.when === 'No time yet' ? 'muted' : ''}">${r.when}</span><span class="num muted">${r.due}</span><span class="num muted">${r.takes}</span></div>`;
  const smallRow = r => `<div class="item p-small" data-open="${r.name}">${check(r.name)}<span class="grow"><span class="name">${r.name}</span><br><span class="small muted num">${r.who === 'You' ? '' : `${/Chase/.test(r.when) ? 'Waiting on ' : ''}${r.who} · `}${r.when}</span></span></div>`;
  const group = (p, draw) => `<details class="p-group" open><summary>${icon('right')}<span class="p-title">${p.name}</span><span class="small muted p-due num">${p.due || ''}</span><span class="grow"></span>${p.left ? `<span class="small muted p-left num">${p.left}</span>` : ''}${progress(p)}${p.total ? `<button class="btn sm" data-open="${p.name}">Open</button>` : ''}</summary><div class="items">${p.tasks.map(draw).join('')}</div></details>`;

  const VIEWS = [['All', ALL, ''], ['Today', '', 5], ['Waiting on someone', '', 3], ['Jess is doing', '', 5], ['No time yet', '', 8], ['Due this month', '', 6]];
  const ASKED = [[HOME, HOME, 6], ['Quick, under 15 min', '', 4]];
  function views(state) {
    const link = ([name, opens, count]) => `<button class="p-view" aria-pressed="${opens === state}" ${opens ? `onclick="show('projects','${opens}')"` : ''}><span class="grow">${name}</span><span class="small muted num">${count}</span></button>`;
    return `<nav class="p-views p-scroller"><div data-from="fixed"><span class="label">Views</span>${VIEWS.map(link).join('')}</div><div data-from="setup"><span class="label">Made by asking</span>${ASKED.map(link).join('')}</div><p class="p-keys small muted">${KEYS.kbd('next')}${KEYS.kbd('previous')}move<br>${KEYS.kbd('done')}done<br>${KEYS.kbd('open')}open page</p></nav>`;
  }

  const filter = (name, value) => `<button class="btn sm ${value ? 'p-on' : ''}">${value ? `${name}: ${value}` : name}${icon(value ? 'close' : 'down')}</button>`;
  function filters(state) {
    const set = { [HOME]: { Label: 'home' }, [NONE]: { Space: 'Work', 'Time of day': 'Evenings' } }[state] || {};
    return `<div class="row p-filters" data-from="fixed">${['Space', 'Project', 'Label', 'Who', 'Status', 'Time of day', 'Goal'].filter((n, i) => i < 5 || set[n]).map(n => filter(n, set[n])).join('')}${filter('More')}</div>`;
  }

  const TITLES = { [HOME]: [HOME, 'You asked for &quot;show me Home stuff&quot; on 02/12/26.'] };
  const FIRST = { [ALL]: 'Find three examples', [HOME]: 'Compare boiler quotes' };
  const projectsFor = state => Plan.projects().filter(p => state === ALL || ['Home repairs', 'Lisbon trip'].includes(p.name));
  const goal = '<div class="p-goal" data-open="Run 10 km by June"><span class="p-title">Run 10 km by June</span><span class="small muted num grow">Goal. Now 6.5 km</span><span class="p-progress"><span class="meter"><i style="width:65%"></i></span><span class="small muted num">65%</span></span></div>';
  const empty = `<div class="p-empty"><h2>Nothing matches these filters</h2><p class="muted">No work task is planned in your evenings.</p><button class="btn" onclick="show('projects','${ALL}')">Clear the filters</button></div>`;
  const list = (state, draw) => (state === NONE ? empty : `<div data-from="setup">${projectsFor(state).map(p => group(p, draw)).join('')}${state === ALL ? goal : ''}</div>`);

  function desktop(state) {
    const [title, note] = TITLES[state] || ['Projects', ''];
    const columns = state === NONE ? '' : '<div class="p-row p-columns small muted"><span></span><span>Task</span><span>Who</span><span>When</span><span>Due</span><span>Takes</span></div>';
    const pane = FIRST[state] ? `<div data-page="${FIRST[state]}" data-mode="pane"></div>` : '';
    return `<div class="body full"><div class="p-split three">${views(state)}<div class="p-scroller p-listpane"><div class="p-titlebar"><div class="grow"><h1>${title}</h1>${note ? `<p class="small muted">${note}</p>` : ''}</div>${Plan.viewSwitch('List')}</div>${filters(state)}${columns}${list(state, row)}</div><div class="p-scroller p-pane">${pane}</div></div></div>`;
  }
  function phone(state) {
    const [title, note] = TITLES[state] || ['Projects', ''], on = { [ALL]: 'Filter', [HOME]: 'Label: home', [NONE]: '2 filters' }[state];
    return `<div data-list class="col"><div class="p-titlebar"><h1 class="grow">${title}</h1>${Plan.viewSwitch('List')}</div>${note ? `<p class="small muted">${note}</p>` : ''}<div class="row"><button class="btn sm">Views${icon('down')}</button><button class="btn sm ${state === ALL ? '' : 'p-on'}">${icon('filter')}${on}</button></div>${list(state, smallRow)}</div><div data-detail class="col" hidden><button class="p-crumb small" data-back>${icon('left')}${title}</button><div data-page="${FIRST[state] || FIRST[ALL]}" data-mode="phone"></div></div>`;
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
      const frame = event.target.closest('.app, .phone'), hit = event.target.closest('[data-open]');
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

  screen({ id: 'projects', group: 'Plan', name: 'Projects, list', tab: 'Projects', note: 'Everything you and I are working on. Pick a row and its page opens beside it.', states: [ALL, HOME, NONE], desktop, phone, ready });
})();
