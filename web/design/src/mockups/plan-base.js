// Plan: helpers shared by the planning screens. Days are drawn from data, so every screen places time the same way.
const Plan = (() => {
  const pad = n => String(n).padStart(2, '0');
  const clock = h => `${pad(Math.floor(h))}:${pad(Math.round((h % 1) * 60))}`;
  const length = h => { const m = Math.round(h * 60), hours = Math.floor(m / 60); return hours ? `${hours} h${m % 60 ? ` ${m % 60}` : ''}` : `${m} min`; };
  const COLORS = { work: '#039be5', home: '#0b8043', family: '#8e24aa', client: '#f4511e' };

  /** One event: { kind: google | jess | travel | held | ghost | fixed, from, to, name, calendar, done, open, fresh, pinned }. */
  function event(e, { start, scale }, key) {
    const height = Math.max((e.to - e.from) * scale - 2, 18), one = height < 34;
    const classes = ['p-event', e.kind, one ? 'one' : height < 58 ? 'mid' : '', e.done ? 'done' : '', e.open ? 'open' : '', e.faded ? 'faded' : '', e.kind === 'travel' ? 'hatch' : ''].join(' ');
    const time = height < 42 ? '' : `<span class="p-time num">${clock(e.from)} to ${clock(e.to)}</span>`;
    const style = `top:${(e.from - start) * scale}px;height:${height}px;${e.calendar ? `--calendar:${COLORS[e.calendar]}` : ''}`;
    return `<div class="${classes}" ${key ? `data-block="${key}"` : ''} style="${style}" title="${e.name}, ${clock(e.from)} to ${clock(e.to)}"><span class="p-name">${e.done ? icon('check') : ''}${e.pinned ? icon('tack').replace('"icon"', '"icon icon-tack"') : ''}${e.name}</span>${time}</div>`;
  }

  /** One day column: bands behind, events on top, the now line last. */
  function column({ events = [], windows = [], blocked = [], now, off, muted }, grid, day) {
    const { start, end, scale } = grid, height = (end - start) * scale;
    const area = (name, [from, to, label]) => `<div class="${name}" style="top:${(from - start) * scale}px;height:${(to - from) * scale}px">${label ? `<span>${label}</span>` : ''}</div>`;
    const line = now ? `<div class="p-now" style="top:${(now - start) * scale}px"></div>` : '';
    return `<div class="p-col ${off ? 'off-day' : ''} ${muted ? 'muted-day' : ''}" style="height:${height}px;--hour:${scale}px">${blocked.map(b => area('p-blocked', b)).join('')}${windows.map(w => area('p-window', w)).join('')}${events.map((e, i) => event(e, grid, day === undefined ? '' : `${day}.${i}`)).join('')}${line}</div>`;
  }

  function hours({ start, end, scale }, step = 1) {
    const marks = [];
    for (let h = start + step; h < end; h += step) marks.push(`<span class="num" style="top:${(h - start) * scale}px">${clock(h)}</span>`);
    return `<div class="p-hours" style="height:${(end - start) * scale}px">${marks.join('')}</div>`;
  }

  const facts = rows => `<dl class="p-facts">${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>`;
  const viewSwitch = on => `<span class="seg">${[['projects', 'List'], ['timeline', 'Timeline']].map(([id, name]) => `<button aria-pressed="${name === on}" onclick="location.hash='${id}'">${name}</button>`).join('')}</span>`;
  const dot = (kind, text) => `<span class="p-dot"><span class="dot ${kind}"></span>${text}</span>`;
  /** The filters of a view, the same over the list, the week and the timeline. `set`: by name; `kept`: the view is one you keep. */
  const filter = (name, value) => `<button class="btn sm ${value ? 'p-on' : ''}">${value ? `${name}: ${value}` : name}${icon(value ? 'close' : 'down')}</button>`;
  function filters(set = {}, kept = '') {
    const names = ['Space', 'Project', 'Label', 'Who', 'Status', 'Time of day', 'Goal'].filter((n, i) => i < 5 || set[n]);
    const after = kept ? `<button class="btn sm p-square" aria-label="Change the view ${kept}">${icon('more')}</button>` : Object.keys(set).length ? '<button class="btn sm">Keep as a view</button>' : '';
    return `<div class="row p-filters" data-from="fixed">${names.map(n => filter(n, set[n])).join('')}${filter('More')}${after}</div>`;
  }
  /** On a phone they are behind one button, which says what is set. */
  function phoneFilter(set = {}) {
    const [first, ...more] = Object.entries(set);
    return `<button class="btn sm ${first ? 'p-on' : ''}">${icon('filter')}${more.length ? `${more.length + 1} filters` : first ? first.join(': ') : 'Filter'}</button>`;
  }
  return { filters, phoneFilter, event, column, hours, facts, viewSwitch, dot, clock, length };
})();
