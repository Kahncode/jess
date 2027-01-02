// Plan: the page of one task, project or goal. One template for all; a part with no data is not drawn.
(() => {
  const section = (title, from, html, extra = '') => `<section class="p-section" data-from="${from}"><div class="row"><h2 class="grow">${title}</h2>${extra}</div>${html}</section>`;
  const button = (act, text, ic) => `<button class="btn" data-jess="${act}">${icon(ic)}${text}</button>`;

  /** What Jess does here next, and the controls for all of it. */
  function jessPart(it) {
    const { next = [], working, paused, skipped = [] } = it.jess, title = `Jess on this ${it.kind}`;
    if (paused) {
      const held = next.length ? `<p class="small muted">On hold: ${next.map(n => n[1].replace(/^./, c => c.toLowerCase())).join('; ')}.</p>` : '';
      return section(title, 'fixed', `<div class="p-paused"><b class="row">${icon('pause')}Paused since 10:41</b><p>I don't work, chase or remind here. Its time in your week stays.</p>${held}</div><div class="row">${button('pause', 'Resume Jess here', 'run')}</div>`);
    }
    const now = working ? `<div class="p-next now"><svg class="pencil" width="140" height="34"></svg><span>${working}</span></div>` : '';
    const rows = next.map(([when, what], i) => {
      const off = skipped.includes(i);
      return `<div class="p-next ${off ? 'skipped' : ''}"><span><span class="small muted num">${when}</span><br>${what}</span><button class="btn sm" data-jess="skip" data-at="${i}">${off ? `${icon('undo')}Undo` : 'Skip'}</button></div>`;
    }).join('');
    const idle = !working && !next.length, yours = it.kind === 'task' && ['You', 'Together'].includes(it.owner);
    const owner = it.owner === 'Jess' ? button('take', "I'll do it", 'user') : yours ? button('give', 'Give it to Jess', 'right') : '';
    return section(title, 'fixed', `${now}${rows ? `<div>${rows}</div>` : ''}${idle ? '<p class="muted">Nothing planned here.</p>' : ''}<div class="row">${idle ? '' : button('pause', 'Pause Jess here', 'pause')}${owner}</div>`);
  }

  const source = ([ic, name, note]) => `<a class="p-source" href="#item">${icon(ic)}<span class="grow">${name}<br><span class="small muted">${note}</span></span></a>`;
  const taskRow = ([name, right]) => `<div class="item p-small"><button class="check" aria-pressed="false" aria-label="Done: ${name}"></button><span class="grow"><span class="name">${name}</span></span><span class="small muted num">${right}</span></div>`;

  /** A measure over time: past readings, and the pace needed to reach the target. */
  function chart({ points, target, now, goal }) {
    const x = w => 34 + w * 14.6, y = v => 176 - v * 15, [lw, lv] = points.at(-1);
    const path = points.map(([w, v], i) => `${i ? 'L' : 'M'}${x(w)} ${y(v)}`).join('');
    const rule = v => `<path d="M34 ${y(v)}H626" stroke="var(--line)"/><text x="26" y="${y(v) + 5}" text-anchor="end">${v}</text>`;
    const months = [['Oct', 0], ['Dec', 8.7], ['Feb', 17.4], ['Apr', 26], ['Jun', 34.8]].map(([m, w]) => `<text x="${x(w)}" y="198">${m}</text>`).join('');
    const dots = points.map(([w, v]) => `<circle cx="${x(w)}" cy="${y(v)}" r="4" fill="var(--accent)"/>`).join('');
    return `<svg class="p-chartline" viewBox="0 0 640 204" role="img" aria-label="${now}, ${goal}">${[0, 5, 10].map(rule).join('')}${months}<path d="M${x(lw)} ${y(lv)}L${x(39)} ${y(target)}" stroke="var(--ink-muted)" stroke-width="2" stroke-dasharray="5 6"/><path d="${path}" stroke="var(--accent)" stroke-width="2.5"/>${dots}<circle cx="${x(39)}" cy="${y(target)}" r="5" fill="var(--paper)" stroke="var(--ink)" stroke-width="2"/><text class="strong" x="${x(lw) + 10}" y="${y(lv) + 18}">${now}</text><text class="strong" x="${x(39) - 12}" y="${y(target) - 10}" text-anchor="end">${goal}</text></svg>`;
  }

  const edit = '<button class="btn sm">Edit</button>';
  const rows = list => `<div class="p-sources">${list.map(source).join('')}</div>`;
  const PARTS = {
    times: it => Plan.times(it),
    doc: it => (it.conflict ? Plan.conflict() : it.writing ? Plan.writing(it.writing) : it.doc ? section('Notes', 'jess', Md.shown(it.doc), `<span class="small muted">${it.docBy}</span>${edit}`) : '<button class="p-adddoc" data-from="fixed">Write a note, or ask me to</button>'),
    progress: ({ progress: p }) => (p ? `<section class="p-section" data-from="fixed"><div class="p-big"><span class="meter"><i style="width:${p.part}%"></i></span><span class="num">${p.text}</span></div><p class="small muted">${p.note}</p></section>` : ''),
    measure: it => (it.measure ? `<div data-from="jess">${decision({ q: 'How do I know "Learn Portuguese" is going well?', why: 'Every goal needs a number, so I can tell you when it falls behind.', options: [option('50 lessons done by December', 'Suggested. Read from your language app'), option('The hours you spend on it', 'Counted from your tasks'), option('Ask me each month', 'You give me a number')], by: 'Until then, I count the work done on its tasks' })}</div>` : ''),
    chart: it => (it.chart ? section('Progress', 'fixed', chart(it.chart)) : ''),
    tasks: it => (it.tasks ? section('Next tasks', 'setup', `<div>${it.tasks.map(taskRow).join('')}</div>`, '<a class="small" href="#projects">All tasks</a><a class="small" href="#timeline">Timeline</a>') : ''),
    habits: it => (it.habits ? section('What gets you there', 'setup', `<div>${it.habits.map(([n, a, b]) => `<div class="p-line"><span class="grow">${n}<br><span class="small muted">${a}</span></span><span class="small muted">${b}</span></div>`).join('')}</div>`) : ''),
    files: it => (it.files ? section('Files', 'setup', rows(it.files), `<span class="small muted">In Jess</span><button class="btn sm">${icon('plus')}Add</button>`) : ''),
    sources: it => (it.sources ? section('Where this comes from', 'setup', rows(it.sources)) : ''),
    blocked: it => Plan.blocked(it),
  };
  const factsPart = it => section('Facts', 'setup', Plan.facts([...it.facts, ...(it.facts.some(f => f[0] === 'Who') ? [] : [['Who', it.owner]])]), edit);
  const logPart = it => section('Log', 'setup', `<label class="field"><input aria-label="Write in the log" placeholder="Add a note, or tell me something">${icon('mic')}</label><div>${(it.log || []).map(([who, when, text]) => `<div class="p-entry"><span class="small muted num">${who}, ${when}</span><p>${text}</p></div>`).join('')}</div>`);

  const ACT = { task: ['check', 'Done', 'Move'], project: ['plus', 'Add a task'], goal: ['plus', 'Add a task'] };
  function actions(it) {
    const [ic, first, second] = it.act || ACT[it.kind], hers = it.owner === 'Jess';
    const main = hers ? '' : `<button class="btn ${it.kind === 'task' ? 'primary' : ''}">${icon(ic)}${first}</button>${second ? `<button class="btn">${second}</button>` : ''}`;
    return `<div class="row" data-from="fixed">${main}<button class="btn">${icon('chat')}Talk</button><button class="btn p-square" aria-label="More" data-more="menu" aria-expanded="${it.more === 'menu'}">${icon('more')}</button></div>${Plan.more(it)}`;
  }
  const head = (it, name, mode) => `<div class="p-itemhead"><div class="row"><a class="small p-crumb" href="#projects">${mode === 'pane' ? '' : icon('left')}${it.parent}</a>${mode === 'pane' ? '<span class="grow"></span><a class="small p-open" href="#item">Open page</a>' : ''}</div>${mode === 'pane' ? `<h2 class="p-panetitle">${name}</h2>` : `<h1>${name}</h1>`}<div class="small">${Plan.dot(...it.state)}</div></div>`;

  /** mode: full (three columns), pane (beside a list) or phone. */
  function page(name, it, mode) {
    const top = head(it, name, mode) + actions(it), middle = Object.values(PARTS).map(part => part(it)).join('');
    if (mode === 'full') return `<div class="p-full"><div class="p-scroller p-main">${top}${middle}</div><div class="p-scroller">${logPart(it)}</div><div class="p-scroller">${jessPart(it)}${factsPart(it)}</div></div>`;
    return `<div class="p-main">${top}${jessPart(it)}${factsPart(it)}${middle}${logPart(it)}</div>`;
  }

  const DO = {
    pause: it => { it.jess.paused = !it.jess.paused; },
    skip: (it, at) => { const s = it.jess.skipped || []; it.jess.skipped = s.includes(at) ? s.filter(i => i !== at) : [...s, at]; },
    take: it => { it.owner = 'You'; it.state = ['', 'Not planned']; it.jess = { next: [] }; it.facts = it.facts.filter(f => f[0] !== 'Who'); },
    give: it => { it.owner = 'Jess'; it.facts = it.facts.filter(f => f[0] !== 'Who'); it.jess = { next: [['Today, 11:00', 'Start on it'], ['Before anything is sent', 'Ask you'], ...(it.jess.next || []).filter(n => /Chase/.test(n[1]))] }; },
  };

  /** Fills every [data-page] holder in `root` and keeps Jess's controls working. Returns the drawing function. */
  Plan.pages = (root, store) => {
    const draw = holder => {
      holder.innerHTML = page(holder.dataset.page, Plan.find(holder.dataset.page, store), holder.dataset.mode);
      holder.querySelectorAll('.p-next .pencil').forEach(doodle);
    };
    root.querySelectorAll('[data-page]').forEach(draw);
    root.onclick = event => {
      const b = event.target.closest('[data-jess]'), more = event.target.closest('[data-more]'), label = event.target.closest('[data-label]'), holder = event.target.closest('[data-page]');
      if (!holder || (!b && !more && !label)) return;
      const it = Plan.find(holder.dataset.page, store);
      if (b) DO[b.dataset.jess](it, Number(b.dataset.at));
      else if (label) Plan.label(it, label.dataset.label || holder.querySelector('[data-new-label]').value.trim());
      else if (more.dataset.more === 'kept') it.conflict = false;
      else {
        it.more = more.dataset.more === it.more ? '' : more.dataset.more;
        if (it.more === 'waiting') it.state = ['', 'Waiting on Mr. Brandt, for access to the cellar'];
      }
      root.querySelectorAll(`[data-page="${CSS.escape(holder.dataset.page)}"]`).forEach(draw);
    };
    return draw;
  };

  const PAGES = { Task: 'Compare boiler quotes', 'Simple task': 'Call the bank about the rate', "Jess's task": 'Find three examples', 'Jess paused': 'Compare boiler quotes', Project: 'Northwind workshop', Goal: 'Run 10 km by June', 'Goal, behind': 'Save €6,000 in 2027', 'Goal, no number yet': 'Learn Portuguese', 'More menu': 'Compare boiler quotes', 'Wait for someone': 'Compare boiler quotes', Labels: 'Compare boiler quotes', 'Writing notes': 'Compare boiler quotes', 'Notes, preview': 'Compare boiler quotes', 'Notes changed elsewhere': 'Compare boiler quotes', 'Finish a project': 'Northwind workshop', 'Blocked by': 'Compare boiler quotes', 'Would go in a circle': 'Compare boiler quotes', 'Its project is blocked': 'Call the bank about the rate', Repeat: 'Car inspection', 'Repeat on weekdays': 'Water the plants', 'Repeat, then end': 'Water the plants', 'Repeat at several times': 'Water the plants', 'Repeat every few hours': 'Water the plants', 'Repeat in a month': 'Water the plants', 'Repeat in chosen months': 'Water the plants', 'Repeat, after': 'Oil change', 'On a schedule, late': 'Car inspection', 'After it\'s done': 'Oil change', 'Skip if missed': 'Water the plants', 'Move one time': 'Water the plants', 'Remind me': 'Call the bank about the rate', 'Remind me, when': 'Invite the last guests', 'Choose a place': 'Oil change', 'Choose a place, no map': 'Oil change', 'When it can happen': 'Call the bank about the rate', 'When a project can happen': 'Contoso quote', 'Who it is with': 'Check the numbers together', 'No time in common': 'Check the numbers together' };
  const MORE = { 'More menu': 'menu', 'Wait for someone': 'wait', Labels: 'labels', 'Finish a project': 'finish', 'Blocked by': 'blocked', 'Would go in a circle': 'blocked-loop', Repeat: 'repeat', 'Repeat on weekdays': 'repeat-week', 'Repeat, then end': 'repeat-ends', 'Repeat at several times': 'repeat-times', 'Repeat every few hours': 'repeat-hours', 'Repeat in a month': 'repeat-month', 'Repeat in chosen months': 'repeat-year', 'Repeat, after': 'repeat-after', 'Move one time': 'move-one', 'Remind me': 'remind', 'Remind me, when': 'remind-when', 'Choose a place': 'place', 'Choose a place, no map': 'place-typed', 'When it can happen': 'can-happen', 'When a project can happen': 'can-happen', 'Who it is with': 'people', 'No time in common': 'people-never' };
  screen({
    id: 'item', group: 'Plan', name: 'Task, project or goal', tab: 'Projects',
    note: 'One page for everything. The frame never changes; a part shows only when there is something in it, and the notes are plain text you or I write.',
    states: Object.keys(PAGES),
    desktop: state => `<div class="body full"><div data-page="${PAGES[state]}" data-mode="full"></div></div>`,
    phone: state => `<div data-page="${PAGES[state]}" data-mode="phone"></div>`,
    ready(root, state) {
      const store = Plan.items();
      if (state === 'Jess paused') store[PAGES[state]].jess.paused = true;
      const it = Plan.find(PAGES[state], store);
      it.more = MORE[state];
      if (state === 'Its project is blocked') it.blocked = { above: [['Buy the apartment', 'Get the survey']] };
      if (state === 'No time in common') it.facts = it.facts.map(f => (f[0] === 'Can happen' ? ['Can happen', 'Never: no time in common'] : f));
      it.writing = { 'Writing notes': 'Write', 'Notes, preview': 'Preview' }[state];
      it.conflict = state === 'Notes changed elsewhere';
      Plan.pages(root, store);
    },
  });
})();
