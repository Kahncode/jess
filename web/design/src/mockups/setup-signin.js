// Set up: signing in again. A passkey, or a code from the server when there is no passkey left. There is no password.
(() => {
  const say = (title, text) => `<div class="j-say"><h1>${title}</h1><p>${text}</p></div>`;
  const warn = text => `<div class="j-warn" role="alert">${icon('warn')}<span>${text}</span></div>`;
  const use = text => `<button class="btn primary" data-go="today">${icon('key')}${text}</button>`;
  const other = `<div class="card"><h3>No passkey on this device?</h3>${J.lines([
    J.line('Use your phone, or another device', 'Your browser shows a code to scan', `<button class="btn sm" data-go="today">${icon('right')}Use another</button>`),
    J.line('Start again from the server', 'When no device has a passkey for Jess any more', `<button class="btn sm" data-go="signin:With a code">${icon('right')}Use a code</button>`),
  ])}</div>`;
  const code = note => say('Type the code from your server', 'Run this on the server. It prints a code that works once, for 15 minutes.')
    + `<pre class="j-code">jess setup-code</pre>${note}<div class="card">${J.field('Setup code', '', 'Like 4F7K-29QM')}<p class="small muted">Then this device gets a new passkey. Nothing else in Jess changes.</p></div>
      <div class="j-end">${use('Create a passkey')}<span class="grow"></span>${J.link('Back', 'signin:Sign in')}</div>`;
  const STATES = {
    'Sign in': say('Sign in', 'With your fingerprint, your face or your device code.') + `<div class="j-end">${use('Use your passkey')}</div>${other}`,
    "It didn't work": '<h1>Sign in</h1>' + warn("I couldn't sign you in: no passkey was given. Try again, or use one of the two ways below.") + `<div class="j-end">${use('Use your passkey')}</div>${other}`,
    'With a code': code(''),
    'Too many wrong codes': code(warn('Five wrong codes, so that one no longer works. Run the command again for a new one.')),
  };
  const page = state => `<div class="j-setup j-signin" data-from="fixed"><div class="j-brand"><div class="logo" style="width:120px;height:120px"></div><span class="wordmark">jess</span></div>${STATES[state]}</div>`;
  screen({
    id: 'signin', group: 'Set up', name: 'Sign in', tab: null, bare: true,
    note: 'Once on each device. Jess asks again after 90 days without use.',
    states: Object.keys(STATES), desktop: page, phone: page,
  });
})();
