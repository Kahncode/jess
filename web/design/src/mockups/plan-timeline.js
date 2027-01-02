// Plan: projects over time. Bars, links and slack are drawn from the same list of tasks.
(() => {
  // Days count from Mon 14/12/26. `late` is the last day a task can end without moving what follows.
  const DAYS = 35, TODAY = 1.44, ROW = 33;
  // `due` is the day something is due: a hollow diamond at its end. A filled one is planned on that day, at no time.
  const PROJECTS = [
    { name: 'Northwind workshop', due: 31, rows: [
      { id: 'o', name: 'Outline', from: 1, to: 1.44, done: true },
      { id: 's', name: 'Slides', from: 2, to: 4, late: 17, after: ['o'] },
      { id: 'e', name: 'Examples, by Jess', from: 1, to: 3, late: 9, active: true },
      { id: 'r', name: 'Run-through', from: 22, to: 23, late: 28, after: ['s', 'e'], when: 'Tue 05/01' },
      { id: 'h', name: 'Handouts', from: 23, to: 25, late: 30, after: ['r'], when: 'Wed 06/01' },
      { id: 'w', name: 'The workshop', at: 31, after: ['h'], when: 'Thu 14/01' }] },
    { name: 'Contoso quote', rows: [
      { id: 'k', name: 'Kickoff', at: 3, when: 'Thu 17/12' },
      { id: 'q', name: 'Write the quote', from: 3.9, to: 4.6, late: 5.6, after: ['k'], tight: true, when: 'Thu 17/12' },
      { id: 'c', name: 'Changes', from: 7.4, to: 8, late: 8.6, after: ['q'], when: 'Mon 21/12' },
      { id: 'x', name: 'Send it', from: 8.4, to: 8.8, due: 8, after: ['c'], when: 'Tue 22/12' }] },
    { name: 'Home repairs', rows: [
      { id: 'b', name: 'Boiler access', from: 1, to: 5, waiting: true, when: 'Waiting on Mr. Brandt' },
      { id: 'p', name: 'Compare the quotes', from: 5, to: 5.6, late: 20, after: ['b'], when: 'Sat 19/12' },
      { id: 'i', name: 'Book the installer', from: 21, to: 22, late: 34, after: ['p'], when: 'Mon 04/01' }] },
  ];
  const UNPLANNED = [['Check the numbers with me', 'Contoso quote', 'After &quot;Write the quote&quot;'], ['Fix the kitchen drawer', 'Home repairs', ''], ['Invite the last guests', 'Northwind workshop', 'Before &quot;Handouts&quot;'], ['Collect receipts', 'Taxes 2026', '']];
  const BANDS = [[4, 5, 'Time off'], [7, 10, 'Lisbon'], [10, 12, 'Holiday']];
  const pct = day => `${(day / DAYS) * 100}%`;

  const due = t => t.due === undefined ? '' : `<i class="p-mile due" style="left:${pct(t.due + 1)}"></i>`;

  function bar(t) {
    if (t.at !== undefined) return `<i class="p-mile" style="left:${pct(t.at + 0.5)}"></i>`;
    const kind = t.done ? 'done' : t.active ? 'active' : t.waiting ? 'waiting' : '';
    const slack = t.late > t.to ? `<i class="p-slack ${t.tight ? 'tight' : ''}" style="left:${pct(t.to)};width:${pct(t.late - t.to)}"></i>` : '';
    return `${slack}<i class="p-bar ${kind}" style="left:${pct(t.from)};width:${pct(Math.max(t.to - t.from, 0.8))}"></i>${due(t)}`;
  }

  /** Links: from the end of a task, down its row, into the start of the next. Drawn in day units and stretched. */
  function links(project) {
    const at = id => { const i = project.rows.findIndex(r => r.id === id); return { i, t: project.rows[i] }; };
    const paths = project.rows.flatMap((t, i) => (t.after || []).map(id => {
      const a = at(id), x = a.t.at !== undefined ? a.t.at + 0.5 : Math.max(a.t.to, a.t.from + 0.8), y = (a.i + 0.5) * ROW;
      const start = t.at !== undefined ? t.at + 0.25 : t.from, down = Math.min(x + 0.2, start);
      const into = start - x < 0.3 ? `H${start + 0.3}V${i * ROW + 8}` : `H${down}V${(i + 0.5) * ROW}H${start}`;
      return `<path vector-effect="non-scaling-stroke" d="M${x} ${y}${into}" />`;
    }));
    return `<svg class="p-links" viewBox="0 0 ${DAYS} ${project.rows.length * ROW}" preserveAspectRatio="none">${paths.join('')}</svg>`;
  }

  const bands = () => BANDS.map(([from, to]) => `<i class="p-span" style="left:${pct(from)};width:${pct(to - from)}"></i>`).join('');
  const chart = p => `<div class="p-names"><b>${p.name}</b>${p.rows.map(t => `<button data-open="${t.name}" class="${t.done ? 'muted' : ''}">${t.name}</button>`).join('')}</div><div class="p-lanes"><div class="p-gap">${due(p)}</div><div class="rel">${links(p)}${p.rows.map(t => `<div class="p-lane" data-open="${t.name}">${bar(t)}</div>`).join('')}</div></div>`;

  function scale() {
    const weeks = ['14/12', '21/12', '28/12', '04/01', '11/01'].map((d, i) => `<span class="num" style="left:${pct(i * 7)}">${d}</span>`).join('');
    return `<div></div><div class="p-scale">${weeks}${BANDS.map(([a, , name]) => `<em style="left:${pct(a)}">${name}</em>`).join('')}</div>`;
  }

  const legend = `<div class="row small muted p-legend"><span><i class="p-key bar"></i>Planned</span><span><i class="p-key slack"></i>Can slip this far</span><span><i class="p-key tight"></i>Nearly no room</span><span><i class="p-key waiting"></i>Waiting on someone</span><span><i class="p-mile due"></i>Due</span></div>`;
  const side = `<div class="p-unplanned" data-from="setup">${UNPLANNED.map(([n, p, note]) => `<button data-open="${n}"><span>${n}</span><span class="small muted">${p}${note ? `. ${note}` : ''}</span></button>`).join('')}</div>`;
  const pick = names => `<span class="row p-filters" data-from="fixed">${names.map(n => `<button class="btn sm">${n}${icon('down')}</button>`).join('')}</span>`;
  const OPEN = 'Write the quote';

  const desktop = () => `<div class="body full"><div class="p-split timeline"><div class="p-scroller"><div class="p-titlebar"><h1>Projects</h1>${pick(['Space', 'Project'])}<span class="grow"></span><span class="seg"><button>2 weeks</button><button aria-pressed="true">5 weeks</button><button>3 months</button></span>${Plan.viewSwitch('Timeline')}</div>
    <div class="p-chart"><div class="p-under"><div></div><div class="rel">${bands()}<i class="p-today" style="left:${pct(TODAY)}"><span>Today</span></i></div></div>${scale()}${PROJECTS.map(chart).join('')}</div>${legend}</div>
    <div class="p-scroller p-pane"><div class="p-tabs"><button aria-pressed="true" data-tab="page">Opened</button><button aria-pressed="false" data-tab="list">No time yet, ${UNPLANNED.length}</button></div><div data-panel="page"><div class="row small p-alert" data-from="fixed"><span class="dot soon"></span><span>1 day of room before &quot;Send it&quot; is due, Tue 22/12</span></div><div data-page="${OPEN}" data-mode="pane"></div></div><div data-panel="list" hidden>${side}</div></div></div></div>`;

  const DATES = { o: 'Done today', s: 'Wed 16 to Thu 17/12', e: 'Today to Wed 16/12' };
  const step = (t, p) => {
    const after = (t.after || []).map(id => p.rows.find(r => r.id === id).name).join(' and ');
    const room = t.late > t.to ? Math.floor(t.late - t.to) : 0;
    const note = t.tight ? '<span class="row small"><span class="dot soon"></span>1 day of room</span>' : room ? `<span class="small muted">${room} days of room</span>` : '';
    const mark = t.done ? 'done' : t.active ? 'active' : t.waiting ? 'waiting' : t.at !== undefined ? 'mile' : '';
    return `<div class="p-step"><i class="p-node ${mark}"></i><div><a href="#item" class="${t.done ? 'muted' : ''}">${t.name}</a><br><span class="small muted num">${t.when || DATES[t.id]}${after && t.at === undefined ? `. After ${after.toLowerCase().replace(', by jess', '')}` : ''}</span>${note ? `<br>${note}` : ''}</div></div>`;
  };
  const phone = () => `<div class="p-titlebar"><h1 class="grow">Projects</h1>${Plan.viewSwitch('Timeline')}</div><div class="row">${pick(['Space', 'Project'])}<button class="btn sm">No time yet, ${UNPLANNED.length}</button></div>${PROJECTS.map(p => `<div><h2>${p.name}</h2><div class="p-steps">${p.rows.map(t => step(t, p)).join('')}</div></div>`).join('')}`;

  function ready(root) {
    const draw = Plan.pages(root, Plan.items()), onPage = root.onclick, app = root.querySelector('.app');
    const tab = name => { app.querySelectorAll('[data-panel]').forEach(p => { p.hidden = p.dataset.panel !== name; }); app.querySelectorAll('[data-tab]').forEach(b => b.setAttribute('aria-pressed', b.dataset.tab === name)); };
    const mark = name => app.querySelectorAll('.p-chart [data-open]').forEach(r => r.toggleAttribute('data-current', r.dataset.open === name));
    mark(OPEN);
    root.onclick = event => {
      onPage(event);
      const hit = event.target.closest('[data-open]'), to = event.target.closest('[data-tab]');
      if (to) tab(to.dataset.tab);
      if (!hit) return;
      const holder = app.querySelector('[data-page]');
      holder.dataset.page = { Slides: 'Slides, first pass', 'Examples, by Jess': 'Find three examples', 'Compare the quotes': 'Compare boiler quotes' }[hit.dataset.open] || hit.dataset.open;
      app.querySelector('.p-alert').hidden = hit.dataset.open !== OPEN;
      draw(holder);
      mark(hit.dataset.open);
      tab('page');
    };
  }

  screen({ id: 'timeline', group: 'Plan', name: 'Projects, timeline', tab: 'Projects', note: 'What depends on what, and how much room is left. On the phone, the order without the scale.', desktop, phone, ready });
})();
