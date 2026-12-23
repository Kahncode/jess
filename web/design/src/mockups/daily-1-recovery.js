// Every day: what backups put in the Inbox. The recovery kit not saved yet, backups to the bucket failing, and the bucket near
// the limit you set (tech §2.8). Each is the first entry of its own state.
(() => {
  const { facts, work, approvalCard } = DAILY;
  const { MOMENTS, LINES } = DAILY.INBOX;
  const part = (title, html) => `<section class="d-sec"><h3>${title}</h3>${html}</section>`;

  /** The kit is written on the server only (D62): the card shows the command and takes the check code. */
  const kit = `<div class="card decision"><div data-from="fixed"><h3>Save your recovery kit</h3><p class="muted">Without it, your saved connections and keys can't be restored if the server is lost.</p></div>
    <pre class="j-code">sudo jess recovery-kit</pre><p class="small muted">Run it on your server, keep the kit in your password manager, then type the code from its last line.</p>
    <label class="d-change" style="gap:4px"><span class="label">Check code</span><div class="d-add"><div class="field"><input placeholder="6 letters" aria-label="Check code"></div><button class="btn primary" data-answer="Check the code">Check the code</button></div></label></div>`;
  const failed = `<div class="card"><div class="row"><span class="dot failed"></span><h3>Backups to your bucket failed twice</h3></div><p data-from="fixed">The bucket refuses my key since 11:00. Backups on this server go on. If the server were lost now, you'd lose what changed since 10:00.</p><div class="row"><button class="btn" data-answer="Try it now">Try it now</button><button class="btn" data-go="settings:Backups">Replace the key</button></div></div>`;
  const prune = approvalCard({
    title: 'Delete old backups', options: ['Delete them', 'Change it', "Don't delete"], foot: 'No answer means I keep everything and ask again at 5 GB.',
    rows: [['Bucket', 'jess-backups'], ['Deletes', 'Backups before 23/11/26, <span class="num">318</span> of them'], ['Frees', '<span class="num">3.9 GB</span>'], ['Keeps', 'The last month. Change it to keep more if something looked wrong lately'], ['Uses now', '<span class="num">4.6 GB</span> of your <span class="num">5 GB</span> limit']],
  });

  Object.assign(MOMENTS, {
    'Kit not saved': { key: 'kit', group: 'This week', ic: 'key', title: 'Save your recovery kit', gist: 'Not saved yet', right: '', main: kit,
      context: part('Why it matters', '<p data-from="fixed">The kit holds the key to your vault. It only ever shows on your server, never in this app.</p>') + part('Until then', '<p class="muted" data-from="fixed">This stays here, and I bring it up in our session on Wednesday.</p>') },
    'A backup failed': { key: 'backup', group: 'Today', ic: 'warn', title: 'Backups to your bucket failed twice', gist: 'Last one today 10:00', right: '15:00', main: failed,
      context: part('What happened', facts([['Failing since', 'Today 11:00'], ['Tried', '2 times, last at 12:00'], ['Last one there', 'Today 10:00'], ['Next try', '15:00, then every hour']])) + part('Also', '<p class="muted" data-from="fixed">The heartbeat service has emailed you too.</p>') + work('PUT jess-backups/db/0000000100000002 403 AccessDenied') },
    'Backups near the limit': { key: 'prune', group: 'This week', ic: 'trash', title: 'Delete old backups', gist: '4.6 GB of 5 GB', right: '', main: prune,
      context: part('Why', facts([['Limit you set', '<span class="num">5 GB</span>'], ['Grows by', 'About <span class="num">90 MB</span> a week']])) + part('Not deleted', '<p class="muted" data-from="fixed">Backups from the last 30 days: the bucket refuses to delete them, whoever asks.</p>') },
  });
  Object.assign(LINES, {
    'Check the code': ['Kit version 3 is saved'], 'Delete them': ['Deleting 318 old backups'], "Don't delete": ['Kept. I ask again at 5 GB.'],
  });
})();
