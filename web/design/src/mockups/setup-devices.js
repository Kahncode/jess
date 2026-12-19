// Set up: Devices, a page of Settings. Where Jess is open, and the passkeys that can open it.
(() => {
  const device = (name, sub, right) => J.line(name, sub, right);
  const out = `<button class="btn sm">${icon('exit')}Sign out</button>`;
  const key = (name, sub, last) => J.line(name, sub, last ? '<span class="small muted">Your only one, so it stays</span>' : '<button class="btn sm">Remove</button>');
  const page = one => `<div class="j-two"><div class="j-page">
    ${J.section('Where you are signed in', J.from('setup', J.lines([device('This computer', 'Chrome on Windows, now', out), device('Your phone', 'The Jess app, today 08:12', out), device('A tablet', 'Safari, 09/11/26', out)])), 'A device is signed out by itself after 90 days without use.')}</div>
    <div class="j-page">${J.section('Passkeys', `${J.from('setup', J.lines(one ? [key('Password manager', 'Added 02/12/26, used today 08:12', true)] : [key('Password manager', 'Added 02/12/26, used today 08:12'), key('Security key', 'Added 02/12/26, never used')]))}<div><button class="btn">Add a passkey</button></div>`, 'What opens Jess. Removing one also signs out the devices that used it.')}
    ${J.section('If you lose them all', '<pre class="j-code">jess setup-code</pre><p class="muted">Run this on your server. It prints a code that creates a new passkey.</p>')}</div></div>`;
  J.pages.Devices = () => page(false);
  J.pages['One passkey left'] = () => page(true);
})();
