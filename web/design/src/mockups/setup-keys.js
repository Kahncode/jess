// Set up: Keys and formats. The shortcuts here are the ones every screen uses, so changing one works at once.
const KEYS = {
  defaults: { add: 'q', next: 'j', previous: 'k', undo: 'z', one: '1', two: '2', three: '3', yes: 'y', change: 'e', no: 'n', talk: 'c', done: 'd', open: 'Enter' },
  shown: true,
  action(event) { const key = keyName(event); return Object.keys(this.now).find(a => this.now[a] === key); },
  kbd(action) { return this.shown ? `<kbd>${this.now[action]}</kbd>` : ''; },
};
KEYS.now = { ...KEYS.defaults };

(() => {
  const GROUPS = [
    ['Anywhere', { add: 'Add something' }],
    ['In a list', { next: 'Next', previous: 'Previous', undo: 'Undo' }], ['Answering a question', { one: 'First option', two: 'Second option', three: 'Third option' }],
    ['Answering an approval', { yes: 'Yes, send or do it', change: 'Change it', no: 'No, or wait' }], ['On an Inbox card', { talk: 'Talk about it' }], ['On a task', { done: 'Done', open: 'Open its page' }],
  ];
  const NAMES = Object.assign({}, ...GROUPS.map(g => g[1]));
  const REGIONS = { '': 'Same as this browser', FR: 'France', DE: 'Germany', NL: 'Netherlands', GB: 'United Kingdom', SE: 'Sweden', CA: 'Canada', US: 'United States' };
  let region = '';

  function formats() {
    const locale = region ? `en-${region}` : navigator.language, at = new Date(2026, 11, 17, 14, 30), show = options => new Intl.DateTimeFormat(locale, options).format(at);
    const week = new Intl.Locale(locale), first = (week.getWeekInfo ? week.getWeekInfo() : week.weekInfo || { firstDay: 1 }).firstDay;
    return [['Date', show({ day: '2-digit', month: '2-digit', year: '2-digit' })], ['In a list', show({ weekday: 'short', day: '2-digit', month: '2-digit' })], ['Time', show({ hour: '2-digit', minute: '2-digit' })],
      ['Amount', new Intl.NumberFormat(locale, { style: 'currency', currency: 'EUR' }).format(1470.5)], ['Week starts', first === 1 ? 'Monday' : 'Sunday']];
  }
  const example = () => formats().map(([name, value]) => `<dt>${name}</dt><dd class="num">${value}</dd>`).join('');
  const row = action => J.line(NAMES[action], '', `<button class="btn sm k-key" data-key-of="${action}" aria-label="Change the key for ${NAMES[action]}"><span>${KEYS.now[action]}</span></button>`);
  const table = () => GROUPS.map(([title, actions]) => `<div><div class="label">${title}</div>${J.lines(Object.keys(actions).map(row))}</div>`).join('');

  J.pages['Keys and formats'] = () => `<div class="j-cols"><div class="j-page">
    ${J.section('Keyboard', `<div class="k-groups" data-from="setup" data-keys>${table()}</div><p class="small" role="status" data-key-said></p><div class="row"><button class="btn" data-key-reset>Back to the defaults</button></div>`, 'Press a key here, then the one you want instead. Letters follow your own keyboard, and digits need no Shift on any of them.')}
    ${J.lines([J.line('Show keys on buttons', 'On a computer only', J.onOff(KEYS.shown, 'Show keys on buttons'))])}</div>
    <div class="j-page">${J.section('Dates, times and amounts', `<label class="col" style="gap:4px"><span class="label">Written as in</span><select class="field k-region">${Object.entries(REGIONS).map(([code, name]) => `<option value="${code}" ${code === region ? 'selected' : ''}>${name}</option>`).join('')}</select></label><dl class="j-facts" data-from="setup" data-formats>${example()}</dl>`, 'Follows your browser. Change it only if the examples look wrong.')}</div></div>`;

  let waiting;
  const say = text => document.querySelectorAll('[data-key-said]').forEach(p => { p.textContent = text; });
  const redraw = () => { waiting = undefined; document.querySelectorAll('[data-keys]').forEach(k => { k.innerHTML = table(); }); };
  function assign(key) {
    const taken = Object.keys(KEYS.now).find(a => a !== waiting && KEYS.now[a] === key);
    if (key === 'Escape') say('Nothing changed.');
    else if (taken) say(`"${key}" already means "${NAMES[taken]}". Pick another, or change that one first.`);
    else { KEYS.now[waiting] = key; say(`"${NAMES[waiting]}" is now "${key}".`); }
    redraw();
  }
  document.addEventListener('keydown', event => {
    if (!waiting || ['Shift', 'Control', 'Alt', 'Meta'].includes(event.key)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    assign(keyName(event));
  }, true);
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-key-of]');
    if (button) { redraw(); waiting = button.dataset.keyOf; document.querySelectorAll(`[data-key-of="${waiting}"] span`).forEach(s => { s.textContent = 'Press a key'; }); say(''); }
    if (event.target.closest('[data-key-reset]')) { KEYS.now = { ...KEYS.defaults }; redraw(); say('Back to the defaults.'); }
    const shown = event.target.closest('[aria-label="Show keys on buttons"]');
    if (shown) setTimeout(() => { KEYS.shown = shown.getAttribute('aria-checked') === 'true' || shown.getAttribute('aria-pressed') === 'true'; });
  });
  document.addEventListener('change', event => {
    if (!event.target.matches('.k-region')) return;
    region = event.target.value;
    document.querySelectorAll('[data-formats]').forEach(d => { d.innerHTML = example(); });
  });
})();
