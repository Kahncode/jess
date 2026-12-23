// Set up: the reconnect checklist, a state of Connections. After a restore where the vault couldn't be opened, one line
// per secret from the inventory: what it was for and how to get it again. Jess ticks each off with a test call (tech §6.1).
(() => {
  const back = (name, what, how, action) => `<div class="j-line wrap"><span>${name}${J.note(`${what}. ${how}`)}</span><span class="row">${action}</span></div>`;
  const done = (name, what) => `<div class="j-line"><span class="row" style="flex-wrap:nowrap"><span class="dot done"></span><span>${name}${J.note(`${what}. Working again`)}</span></span></div>`;
  const signIn = where => `<button class="btn">${icon('plug')}Sign in at ${where}</button>`;
  const enter = '<button class="btn">Enter the key</button>';

  J.pages['Reconnect after a restore'] = () => `<div class="j-page" style="max-width:720px">
    <div class="j-head"><div><h2>Bring back your keys</h2><p class="muted">I was restored without the key to my vault, so I can't open what it held. Everything else is here. What needs a missing key waits until it is back.</p></div></div>
    ${J.section('4 to bring back', J.from('fixed', J.lines([
      back('Google, work account', 'For everything in Work', 'Sign in again', signIn('Google')),
      back('Slack, Contoso', 'For Work', 'Sign in again', signIn('Slack')),
      back('OpenRouter key', 'For my models', 'OpenRouter, Keys, Create key', enter),
      back('Backup bucket key', 'For your backups', 'Your storage provider, a key for jess-backups only', enter),
    ])))}
    ${J.section('Done', J.from('fixed', J.lines([done('Google, personal account', 'For everything in Personal'), done('Heartbeat addresses', 'So you hear when I am down')])))}
    <div class="j-sec" style="gap:8px"><p class="small muted">After the bucket key, save your new recovery kit. On your server, run</p>${J.code('sudo jess recovery-kit')}</div></div>`;
})();
