// Set up: Backups, a page of Settings. Where the backups are, the bucket and the heartbeat, going back to a time, and
// the recovery kit, which only the server writes (D62). Backups talk S3 and nothing else (D65).
(() => {
  const ok = (text, sub) => `<div class="j-line"><span class="row" style="flex-wrap:nowrap"><span class="dot done"></span><span>${text}${sub ? J.note(sub) : ''}</span></span></div>`;
  const no = (text, sub) => `<div class="j-line"><span class="row" style="flex-wrap:nowrap"><span class="dot failed"></span><span>${text}${J.note(sub)}</span></span></div>`;
  const secret = (label, saved, hint) => `<div class="secret grid gap-1"><span class="label">${label}</span><span class="field secret">${icon('lock')}<span style="flex:1">Saved ${saved}</span><button class="btn sm">Replace</button></span><span class="small muted">${hint}</span></div>`;
  const facts = rows => `<dl class="j-facts" data-from="setup">${rows.map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join('')}</dl>`;
  const command = (cmd, sub) => `${J.code(cmd)}<p class="muted">${sub}</p>`;
  const kit = J.section('Recovery kit', `<p data-from="setup">Version <span class="num">3</span>, from Sat 12/12. You checked its code the same day.</p>${command('sudo jess recovery-kit', 'Run this on your server to see it again. It never comes through this app: it holds the key to your vault.')}`);

  const working = () => `<div class="j-two"><div class="j-page">
    ${J.section('Latest backups', facts([['On this server', '2 min ago. Every change, kept 7 days'], ['In your bucket', 'Today 14:00. Every hour, kept for good'], ['Size', '<span class="num">1.2 GB</span> of your <span class="num">5 GB</span> limit'], ['Last test', 'Tue 01/12: restored and checked']]), 'Nothing is sent when nothing changed.')}
    ${J.section('Where they go', `${facts([['Bucket', 'jess-backups'], ['Address', 'storage.example.com']])}${secret('Bucket key', '12/12/26', 'Kept in your vault, and in your recovery kit.')}<p class="small muted">The bucket refuses to delete a backup for 30 days, whoever asks, me included.</p><div><button class="btn">Change the bucket</button></div>`)}
    ${J.section('Heartbeat', J.from('setup', J.lines([ok('I am running', 'Last sign 3 min ago'), ok('Backups reach the bucket', 'Last sign today 14:00')])), 'If either sign stops, the heartbeat service emails you, even when I am down.')}</div>
    <div class="j-page">
    ${J.section('Go back to an earlier time', `${J.field('When', 'Mon 21/12 18:00')}<div><button class="btn" data-go="settings:Go back">Go back to this time</button></div>`, 'Tasks, settings, your brain and files go back together. You can undo it for 7 days.')}
    ${kit}
    ${J.section('If you lose the server', command('sudo jess restore', 'On a new server, with your recovery kit. You are back in about an hour, with up to an hour of changes lost.'))}</div></div>`;

  const field = (label, value, placeholder) => J.field(label, value, placeholder);
  const { step, secret: typed, help } = J.guide;
  /* One guide per provider, with its own pages. Another S3 bucket gets the same steps, without the links. */
  const guide = refused => `<div class="j-page"><div>${J.seg(['Cloudflare R2', 'Backblaze B2', 'Another'], 'Cloudflare R2')}</div>
    ${step(1, 'Make a private bucket', '', `Make it in ${J.out('Cloudflare, R2')}. Add a lock rule of 30 days, so nobody can delete a recent backup. Leave out any rule that deletes old files.`)}
    ${step(2, 'Make a key for this bucket only', '', `Make it in ${J.out('Cloudflare, R2 API tokens')}. It may read and write there, and nowhere else.`)}
    ${step(3, 'Bring them here', `${field('Address', 'storage.example.com', '')}${field('Bucket', 'jess-backups', '')}${field('Key ID', 'K004a1b2c3', '')}${typed('Key secret', 'xxxxxxxxxxxxxxxx')}${field('Warn me at', '5 GB')}<div><button class="btn ${refused ? 'primary' : ''}">Test the bucket</button></div>`)}
    ${help()}</div>`;
  const setUp = refused => `<div class="j-two"><div class="j-page">
    ${J.section('Where should backups go?', guide(refused), 'A storage bucket you own, at another company than your server.')}</div>
    <div class="j-page">${J.section('The test', J.from('fixed', J.lines([ok('I can write and read it'), refused ? no('Deleting worked', 'So the bucket is not locked. Add the lock rule of step 1, then test again.') : ok('Deleting is refused', 'It is locked'), ok('Nothing deletes old backups', 'No expiry rule')])))}
    ${refused ? '' : J.section('Then save your new kit', `${command('sudo jess recovery-kit', 'It now holds the bucket key too. Run this on your server and keep it in your password manager.')}${J.field('Check code, from the last line', '', '6 letters')}<div><button class="btn primary">Check the code</button></div>`)}</div></div>`;

  const goBack = () => `<div class="j-page" style="max-width:640px">${J.back('Backups', 'settings:Backups')}
    ${J.section('Go back to Mon 21/12 18:00?', J.from('fixed', J.lines([J.line('I stop for about 5 min', 'Then I open as I was at 18:00'), J.line('What changed since stays on this server', 'For 7 days. Come back to it from Backups'), J.line('Your connections and keys stay as they are now')])))}
    <div class="row"><button class="btn primary">${icon('key')}Confirm with your passkey</button><button class="btn" data-go="settings:Backups">Don't go back</button></div></div>`;

  J.pages.Backups = working;
  J.pages['Set up backups'] = () => setUp(false);
  J.pages['Bucket not locked'] = () => setUp(true);
  J.pages['Go back'] = goBack;
})();
