// Set up: Devices, a page of Settings. Where Jess is open, and the passkeys that can open it.
(() => {
  const device = (name, sub, right) => J.line(name, sub, right);
  const out = `<button class="btn sm">${icon('exit')}Sign out</button>`;
  const key = (name, sub, last) => J.line(name, sub, last ? '<span class="small muted">Your only one, so it stays</span>' : '<button class="btn sm">Remove</button>');
  const first = '<div class="grid gap-2"><div><button class="btn" data-go="settings:Add a passkey">Add a passkey</button></div><p class="small muted">I ask for one you have first.</p></div>';
  const then = `<div class="grid gap-2"><p>Confirmed. Now create the new one, on this device or another.</p><div class="row"><button class="btn primary">${icon('key')}Create a passkey</button><button class="btn" data-go="settings:Devices">Don't add one</button></div></div>`;
  const page = (one, add = first) => `<div class="j-two"><div class="j-page">
    ${J.section('Where you are signed in', J.from('setup', J.lines([device('Chrome on Windows', 'This device, now', out), device('Jess app on Pixel 8', 'Today 08:12', out), device('Safari on iPad', '09/11/26', out)])), 'A device is signed out by itself after 90 days without use.')}</div>
    <div class="j-page">${J.section('Passkeys', `${J.from('setup', J.lines(one ? [key('Password manager', 'Added 02/12/26, used today 08:12', true)] : [key('Password manager', 'Added 02/12/26, used today 08:12'), key('Security key', 'Added 02/12/26, never used')]))}${add}`, 'What opens Jess. Removing one also signs out the devices that used it.')}
    ${J.section('If you lose them all', `${J.code('jess setup-code')}<p class="muted">Run this on your server. It prints a code that creates a new passkey.</p>`)}</div></div>`;
  J.pages.Devices = () => page(false);
  J.pages['Add a passkey'] = () => page(false, then);
  J.pages['One passkey left'] = () => page(true);
})();
