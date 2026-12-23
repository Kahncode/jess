// Helpers shared by the jess-* and setup-* files.
const J = (() => {
  const link = (text, go) => `<button class="j-link" ${go ? `data-go="${go}"` : ''}>${text}</button>`;
  const back = (text, go) => `<button class="j-link j-back" data-go="${go}">${icon('left')}${text}</button>`;
  /* Text to take elsewhere as it is, with Copy in its corner: the app's Command. */
  const code = (text, { wrap = false, attrs = '' } = {}) => `<div class="command-box" ${attrs}><pre class="command ${wrap ? 'wrap' : ''}">${text}</pre><button class="copy" aria-label="Copy" title="Copy">${icon('copy')}</button></div>`;
  /* A page on someone else's site: a link in the sentence that needs it, never a button of its own. */
  const out = text => `<a class="j-link" href="#" onclick="return false">${text}</a>`;
  const note = text => `<br><span class="small muted">${text}</span>`;
  const line = (main, sub = '', right = '', wrap = false) => `<div class="j-line ${wrap ? 'wrap' : ''}"><span>${main}${sub ? note(sub) : ''}</span><span class="row">${right}</span></div>`;
  const lines = rows => `<div class="j-lines">${rows.join('')}</div>`;
  const section = (title, body, sub = '') => `<section class="j-sec"><div><h2>${title}</h2>${sub ? `<p class="muted">${sub}</p>` : ''}</div>${body}</section>`;
  const onOff = (on, label) => `<button class="j-switch" role="switch" aria-checked="${on}" aria-label="${label}"></button>`;
  const seg = (options, on, locked = []) => `<span class="seg">${options.map(o => `<button aria-pressed="${o === on}" ${locked.includes(o) ? 'disabled' : ''}>${o}</button>`).join('')}</span>`;
  const picks = (names, on) => `<div class="row">${names.map(n => `<button class="j-pick" aria-pressed="${on.includes(n)}">${n}</button>`).join('')}</div>`;
  const field = (label, value = '', placeholder = '') => `<label class="j-sec" style="gap:4px"><span class="label">${label}</span><span class="field"><input value="${value}" placeholder="${placeholder}"></span></label>`;
  const summary = (title, body) => `<details><summary>${title}</summary><div style="margin-top:8px">${body}</div></details>`;

  document.addEventListener('click', event => {
    const go = event.target.closest('[data-go]'), toggle = event.target.closest('.j-switch, .j-pick');
    if (toggle) {
      const name = toggle.matches('.j-switch') ? 'aria-checked' : 'aria-pressed';
      toggle.setAttribute(name, toggle.getAttribute(name) !== 'true');
    }
    if (!go) return;
    const [id, state] = go.dataset.go.split(':');
    if (id !== current.id) location.hash = id;
    if (state) setTimeout(() => show(id, state), id === current.id ? 0 : 60);
  });
  /** Colors in the options that are already chosen when a screen opens. */
  const fillChosen = root => root.querySelectorAll('.opt[aria-pressed="true"] i').forEach(ring => {
    if (ring.offsetParent) stroke(sheet(ring, 0.5, 0.5, 12, 12), 'M2 3C9-2 13 4 9 9S-1 10 1.500 5 11 3 10 8 3 10 4 6 8 5 7 8', { time: 0, width: 3.4 });
  });
  /** Says what builds a part: fixed, setup or jess. */
  const from = (kind, html, cls = '') => `<div class="${cls}" data-from="${kind}">${html}</div>`;
  /** One row of a list whose pane is beside it. */
  const row = ({ id, name, sub = '', right = '', ic = '', attrs = '' }, on) => `<button class="j-row ${ic ? 'ic' : ''}" data-show="${id}" ${id === on ? 'aria-current="true"' : ''} ${attrs}>${ic ? icon(ic) : ''}<span>${name}${sub ? note(sub) : ''}</span><span class="small muted num">${right}</span></button>`;
  /** A list beside the pane of its open row. On the phone the pane replaces the list; `on` empty shows the list. */
  const panes = ({ list, items, on = '', cls = '', back: backTo = 'Back' }) => `<div class="j-panes ${cls}" data-panes data-on="${on}"><div class="j-list">${list}</div><div class="j-pane"><button class="j-link j-back j-phone-only" data-close>${icon('left')}${backTo}</button>${Object.entries(items).map(([id, html]) => `<section data-pane="${id}" ${id === on ? '' : 'hidden'}>${html}</section>`).join('')}</div></div>`;

  function open(host, id) {
    host.dataset.on = id;
    host.querySelectorAll('[data-show]').forEach(r => (r.dataset.show === id ? r.setAttribute('aria-current', 'true') : r.removeAttribute('aria-current')));
    host.querySelectorAll('[data-pane]').forEach(p => { p.hidden = p.dataset.pane !== id; });
    host.querySelector('.j-pane').scrollTop = 0;
  }
  /** Filters are pressed buttons with data-filter="name:value"; an empty value means all. */
  function applyFilters(host) {
    const want = [...host.querySelectorAll('[data-filter][aria-pressed="true"]')].map(b => b.dataset.filter.split(':')).filter(f => f[1]);
    host.querySelectorAll('.j-list [data-show]').forEach(r => { r.hidden = !want.every(([name, value]) => [value, 'Both'].includes(r.dataset[name])); });
    host.querySelectorAll('.j-group').forEach(g => { g.hidden = !g.querySelector('[data-show]:not([hidden])'); });
    const none = host.querySelector('.j-none');
    if (none) none.hidden = !!host.querySelector('.j-list .j-group:not([hidden])');
  }
  document.addEventListener('click', event => {
    const pick = event.target.closest('[data-show]'), close = event.target.closest('[data-close]'), face = event.target.closest('[data-face]'), filter = event.target.closest('[data-filter]');
    if (pick) open(pick.closest('[data-panes]'), pick.dataset.show);
    if (close) close.closest('[data-panes]').dataset.on = '';
    if (face) face.closest('[data-pane]').querySelectorAll('[data-side]').forEach(s => { s.hidden = s.dataset.side !== face.dataset.face; });
    if (filter) setTimeout(() => applyFilters(filter.closest('[data-panes]')));
  });
  document.addEventListener('keydown', event => {
    const host = document.querySelector('.app [data-panes]');
    if (!host || !host.offsetParent || !['next', 'previous'].includes(KEYS.action(event)) || event.target.matches('input, textarea')) return;
    const rows = [...host.querySelectorAll('.j-list [data-show]')].filter(r => r.offsetParent), at = rows.findIndex(r => r.hasAttribute('aria-current'));
    const next = rows[at + (KEYS.action(event) === 'next' ? 1 : -1)];
    if (next) { open(host, next.dataset.show); next.scrollIntoView({ block: 'nearest' }); }
  });
  /** Typing in a [data-find] field keeps the rows of its scope that hold the words. */
  document.addEventListener('input', event => {
    if (!event.target.matches('[data-find]')) return;
    const words = event.target.value.trim().toLowerCase();
    event.target.closest('[data-scope]').querySelectorAll('[data-word]').forEach(r => { r.hidden = !r.dataset.word.toLowerCase().includes(words); });
  });
  const pages = {};
  return { code, out, applyFilters, from, row, panes, pages, fillChosen, link, back, note, line, lines, section, onOff, seg, picks, field, summary };
})();
