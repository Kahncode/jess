// The frame of the mockup page. Each group file calls screen({...}); start.js runs the page.
//
// screen({ id, group, name, note, tab, desktop, phone, states, ready })
//   tab      the highlighted tab: Today, Inbox, Week, Projects, or null for a screen under Jess's menu
//   desktop  state => the HTML under the header, usually one <div class="body">
//   phone    state => the HTML inside the phone, between its top bar and the Jess bar
//   states   optional names; the first is shown first, and desktop and phone receive the current one
//   ready    optional (root, state) => runs after each render, root being the stage
//   Mark parts with data-from="fixed", "setup" or "jess" to say what builds them: the page has a switch that shows it.
//   bare     true for a screen with no header, tabs or Jess bar (onboarding, the lock screen)
const SCREENS = [];
const screen = definition => SCREENS.push(definition);
const GROUPS = ['Every day', 'Plan', 'Jess', 'Set up'];

/** Adds icons for one group: pass `<symbol id="..." viewBox="0 0 24 24">...</symbol>`. */
const addIcons = symbols => document.querySelector('svg defs').insertAdjacentHTML('beforeend', symbols);

const MENU = [['chats', 'chat', 'Chats'], ['automations', 'repeat', 'Automations'], ['brain', 'book', 'Brain'], ['activity', 'history', 'Activity'], null, ['settings', 'sliders', 'Settings']];
const jessMenu = size => `<button class="jess-menu" aria-label="Jess's menu" aria-expanded="false"><div class="logo" style="width:${size}px;height:${size}px"></div></button>`;

/* The month's model spend, always in sight. It opens the costs. */
const spendMeter = '<a class="d-spend num small" href="#activity" data-go="activity:Model and search costs" data-from="fixed" title="Model and search costs this month"><span>$13 / $20</span><span class="meter"><i style="width:65%"></i></span></a>';

const appHeader = on => `<div class="header"><div class="rows"><div class="top"><span class="wordmark">jess</span>${jessBar}${spendMeter}</div>${tabs(on)}</div><div style="padding:8px 20px 0 0">${jessMenu(72)}</div></div>`;
const desktopFrame = (s, state) => `<div class="app">${s.bare ? '' : appHeader(s.tab)}${s.desktop(state)}</div>`;
const phoneFrame = (s, state) => {
  if (s.bare) return `<div class="phone"><div class="inside">${s.phone(state)}</div></div>`;
  const bar = `<div class="row" style="padding:8px 16px;background:var(--paper-raised);border-bottom:1px solid var(--line)"><span class="wordmark grow">jess</span>${spendMeter}${jessMenu(48)}</div>`;
  return `<div class="phone">${bar}<div class="inside">${s.phone(state)}</div><div style="padding:8px 12px;background:var(--paper-raised);border-top:1px solid var(--line)">${jessBar}</div>${phoneNav(s.tab)}</div>`;
};

let current, currentState;
const stage = () => $('#mock-stage');

function show(id, state) {
  current = SCREENS.find(s => s.id === id) || SCREENS[0];
  currentState = state || (current.states && current.states[0]);
  $('#mock-nav').innerHTML = GROUPS.map(g => `<div><span class="label">${g}</span>${SCREENS.filter(s => s.group === g).map(s => `<a href="#${s.id}" ${s === current ? 'aria-current="page"' : ''}>${s.name}</a>`).join('')}</div>`).join('');
  $('#mock-name').textContent = current.name;
  $('#mock-note').textContent = current.note || '';
  $('#mock-states').innerHTML = (current.states || []).map(s => `<button value="${s}" aria-pressed="${s === currentState}">${s}</button>`).join('');
  $('#mock-states').style.display = current.states ? '' : 'none';
  stage().innerHTML = desktopFrame(current, currentState) + phoneFrame(current, currentState);
  stage().querySelectorAll('.tabs a[aria-current="page"]').forEach(tab => { if (tab.offsetWidth) underline(tab, tab.querySelector('span'), { gap: -1, width: 3 }); });
  stage().querySelectorAll('.tabs .count').forEach(c => { c.textContent = DAILY.INBOX.ITEMS.length; });
  if (current.ready) current.ready(stage(), currentState);
}

function toggleMenu(button) {
  const frame = button.closest('.app, .phone'), open = frame.querySelector('.popover.jess');
  if (open) return open.remove();
  const items = MENU.map(m => (m ? `<a ${SCREENS.some(s => s.id === m[0]) ? `href="#${m[0]}"` : ''}>${icon(m[1])}${m[2]}</a>` : '<hr>')).join('');
  frame.insertAdjacentHTML('beforeend', `<div class="popover jess" style="top:${frame.matches('.app') ? 84 : 68}px;right:16px">${items}</div>`);
}
