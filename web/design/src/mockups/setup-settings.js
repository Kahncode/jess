// Set up: Settings, the frame around its pages. Each page registers itself in J.pages.
(() => {
  const NAV = ['You', 'How to work with me', 'How you write', 'Spaces', 'Schedule rules', 'What I can do alone', 'Connections', 'Notifications', 'Keys and formats', 'Theme', 'Tools and models', 'Skills and scripts', 'Devices', 'Updates', 'Backups'];
  /* States that show a page at another moment */
  const OF = { 'How you write, empty': 'How you write', 'A rule you wrote': 'How to work with me', 'Remove a space': 'Spaces', 'Theme with files': 'Theme', 'Theme preview': 'Theme', 'Add a passkey': 'Devices', 'One passkey left': 'Devices', 'Asks first': 'Updates', 'Set up backups': 'Backups', 'Go back': 'Backups', 'Reconnect after a restore': 'Connections', 'Connect Google': 'Connections', 'Connect Google, work': 'Connections', 'Connect Google, with help': 'Connections', 'Google connected': 'Connections', 'Google reconnected': 'Connections', 'Google, a part missing': 'Connections', 'Google blocked': 'Connections', 'Remove Google': 'Connections', 'Google Maps key': 'Connections' };
  const ABOUT = ['Your name, home and time zone', 'What I should know, and my character', 'For what I write in your name', 'Work, personal, and your labels', 'When I plan what', 'What asks, what doesn\'t', 'Accounts, keys and logins', 'When I may interrupt you', 'Shortcuts, dates, times and amounts', 'Light, dark, or your own look', 'What I run on, and what it costs', 'What I learned to do, and how it is kept in order', 'Where you are signed in', 'New versions, and when they come', 'Copies of everything, and going back'];
  const pageOf = state => (NAV.includes(state) ? state : OF[state] || 'Connections');
  const nav = on => `<nav class="j-nav" aria-label="Settings" data-from="fixed"><h1>Settings</h1>${NAV.map(p => `<button data-go="settings:${p}" ${p === on ? 'aria-current="page"' : ''}>${p}</button>`).join('')}</nav>`;
  const list = `<h1>Settings</h1><div class="j-lines">${NAV.map((p, i) => `<a class="j-line" data-go="settings:${p}"><span>${p}${J.note(ABOUT[i])}</span>${icon('right')}</a>`).join('')}</div>`;
  screen({
    id: 'settings', group: 'Set up', name: 'Settings', tab: null,
    note: 'How Jess plans, what it may do alone, what it is connected to and when it may interrupt. The defaults work without a visit.',
    states: ['Schedule rules', 'What I can do alone', 'Connections', 'Google open', 'Connect Google', 'Connect Google, work', 'Connect Google, with help', 'Google connected', 'Google reconnected', 'Google, a part missing', 'Google blocked', 'Remove Google', 'Google Maps key', 'Add a connection', 'Notifications', 'Keys and formats', 'Tools and models', 'Skills and scripts', 'How to work with me', 'A rule you wrote', 'How you write', 'How you write, empty', 'You', 'Spaces', 'Remove a space', 'Theme', 'Theme with files', 'Theme preview', 'Devices', 'Add a passkey', 'One passkey left', 'Updates', 'Asks first', 'Backups', 'Set up backups', 'Go back', 'Reconnect after a restore', 'Phone list'],
    desktop: state => { const s = state === 'Phone list' ? NAV[0] : state; return `<div class="body full"><div class="j-set">${nav(pageOf(s))}<div class="j-body">${J.pages[s](false)}</div></div></div>`; },
    phone: state => (state === 'Phone list' ? list : `<div class="j-phone-head">${J.back('Settings', 'settings:Phone list')}<h1>${pageOf(state)}</h1></div>${J.pages[state](true)}`),
    ready(root, state) { J.fillChosen(root); J.themePreview(state); },
  });
})();
