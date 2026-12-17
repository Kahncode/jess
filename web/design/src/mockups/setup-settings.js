// Set up: Settings, the frame around its pages. Each page registers itself in J.pages.
(() => {
  const NAV = ['Schedule rules', 'What I can do alone', 'Connections', 'Notifications', 'Keys and formats', 'Tools and models'];
  const ABOUT = ['When I plan what', 'What asks, what doesn\'t', 'Accounts, keys and logins', 'When I may interrupt you', 'Shortcuts, dates, times and amounts', 'What I run on, and what it costs'];
  const pageOf = state => (NAV.includes(state) ? state : 'Connections');
  const nav = on => `<nav class="j-nav" aria-label="Settings" data-from="fixed"><h1>Settings</h1>${NAV.map(p => `<button data-go="settings:${p}" ${p === on ? 'aria-current="page"' : ''}>${p}</button>`).join('')}</nav>`;
  const list = `<h1>Settings</h1><div class="j-lines">${NAV.map((p, i) => `<a class="j-line" data-go="settings:${p}"><span>${p}${J.note(ABOUT[i])}</span>${icon('right')}</a>`).join('')}</div>`;
  screen({
    id: 'settings', group: 'Set up', name: 'Settings', tab: null,
    note: 'How Jess plans, what it may do alone, what it is connected to and when it may interrupt. The defaults work without a visit.',
    states: ['Schedule rules', 'What I can do alone', 'Connections', 'Google open', 'Add a connection', 'Notifications', 'Keys and formats', 'Tools and models', 'Phone list'],
    desktop: state => { const s = state === 'Phone list' ? NAV[0] : state; return `<div class="body full"><div class="j-set">${nav(pageOf(s))}<div class="j-body">${J.pages[s](false)}</div></div></div>`; },
    phone: state => (state === 'Phone list' ? list : `<div class="j-phone-head">${J.back('Settings', 'settings:Phone list')}<h1>${pageOf(state)}</h1></div>${J.pages[state](true)}`),
    ready: J.fillChosen,
  });
})();
