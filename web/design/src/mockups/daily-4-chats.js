// Every day: chats. The list, the conversation, and what the chat is making.
(() => {
  const { row, work, quote, facts, mailCard, approvalCard, quoteWarning, question, count, answers, frames } = DAILY;
  const me = text => `<div class="me">${text}</div>`;
  const says = html => `<div class="d-says" data-from="jess">${html}</div>`;
  const LIST = [
    { state: 'Question', title: 'The dentist', word: 'Needs an answer', gist: 'Which time for the dentist?', dot: 'soon', right: '10:44' },
    { state: 'Replying', title: 'This week', word: 'Replying', gist: 'Moving Thursday around the new call', dot: 'active', right: '10:42' },
    { state: 'Approval', title: 'The quote for Contoso', word: 'Needs your yes', gist: 'The quote is ready. Check one thing first', dot: 'soon', right: '10:38' },
    { state: 'Working', title: 'Skis for ski week', word: 'Working', gist: 'Comparing 3 rental shops', dot: 'active', right: '10:31' },
    { state: 'Reported back', title: 'Trains for ski week', word: 'Reported back', gist: 'Take the 08:10 going out', dot: 'done', right: '09:52' },
    { state: 'Stopped', title: 'The ski hotel', word: 'Stopped', gist: 'You declined the email. The draft is saved', dot: '', right: '09:48' },
    { state: 'Over the cap', title: 'Friday', word: '', gist: 'Friday afternoon is free now', dot: '', right: '09:30' },
    { state: 'Key caught', title: 'Ledgerly', word: '', gist: 'I removed a key from your message', dot: '', right: '09:15' },
  ];
  LIST.push({ state: 'Voice interview', title: 'How you write', word: 'Needs an answer', gist: 'Which of these would you send?', dot: 'soon', right: '09:05' });
  LIST.push({ state: 'Make this a script?', title: 'Invoices', word: 'Needs an answer', gist: 'Make this a script?', dot: 'soon', right: '08:58' });
  LIST.push({ state: 'Bringing things over', title: 'Things from my old assistant', word: 'Working', gist: '3 parts wait in your Inbox', dot: 'active', right: '08:40' });
  LIST.push({ state: 'Connect an app', title: 'Connect Linear', word: 'Needs an answer', gist: 'I found how it connects', dot: 'soon', right: '08:31' });
  LIST.push({ state: 'Another agent', title: 'Claude Code', word: 'Needs your yes', gist: 'It asked me to write to Northwind', dot: 'soon', right: '08:20' });
  LIST.unshift(...DAILY.TALKS.LIST);
  const OLDER = [['What did the banker say about rates?', '3.1% for ten years', 'Mon 14/12'], ['Ideas for the workshop', 'Three openings, one kept', 'Fri 11/12']];
  const table = (heads, rows) => `<table><tr>${heads.map(h => `<th>${h}</th>`).join('')}</tr>${rows.map(r => `<tr>${r.map(c => `<td class="num">${c}</td>`).join('')}</tr>`).join('')}</table>`;
  const task = (name, rows) => `<section class="d-sec" data-from="setup"><div class="d-head"><h3>Task</h3><a class="d-link small" href="#item">Open it</a></div><p>${name}</p>${facts(rows)}</section>`;

  const card = (title, text, buttons) => `<div class="card" data-from="fixed"><div><h3>${title}</h3><p class="muted">${text}</p></div><div class="row">${buttons.map(b => `<button class="btn">${b}</button>`).join('')}</div></div>`;
  const plan = rows => `<section class="d-sec" data-from="jess"><h3>Changed tasks</h3>${facts(rows)}</section>`;

  const TALK = {
    Question: { makes: 'About',
      html: me('Book me a dentist slot next week or so.') + says(`<p>Two times are held for you.</p>${work('read the dentist\'s message<br>checked your week<br>6 seconds · $0.01')}`) + question({ q: 'Which time for the dentist?', why: 'Thursday needs no travel: you work from home.', options: [['Thursday <span class="num">17/12, 16:30</span>', 'Suggested'], 'Tuesday <span class="num">29/12, 09:00</span>'], by: 'Also in your Inbox. Or just type: I read that instead.' }),
      panel: task('Go to the dentist', [['Space', 'Personal'], ['When', 'Not planned yet']]) },
    Replying: { makes: 'The changes',
      html: me('A client call landed Thursday at 10. Replan around it.') + says(`<p>Done for the morning: the pricing page moves to Thursday 14:00.</p><p class="muted">Looking at Friday</p>`),
      busy: true, queued: 'And keep Friday afternoon free.',
      panel: plan([['Pricing page', 'Thu 11:00 to Thu 14:00']]) },
    Approval: { makes: 'For your yes',
      html: me('Send Contoso the new quote, and mention the discount we gave last time.') + says(`<p>The quote is ready. Check one thing first: the only discount in your notes was for Northwind, not Contoso.</p>${work('read quote-march-v2.pdf<br>searched your notes for "discount": 1 result, Northwind<br>drafted the email<br>14 seconds · $0.02')}`),
      panel: mailCard(quoteWarning) + task('Send Contoso the quote', [['Project', 'Contoso quote'], ['Due', 'Tue 22/12']]) },
    Working: { makes: 'The comparison',
      html: me('Find skis to rent for ski week, for two, near the hotel.') + says("<p>You can close this. I'll report back here.</p><div class=\"row\" style=\"gap:12px\"><svg class=\"pencil d-doodle\" width=\"140\" height=\"34\"></svg><span class=\"muted\">Reading the third shop</span></div>"), busy: true,
      panel: `<section class="d-sec" data-from="jess"><h3>So far</h3>${table(['Shop', 'A week, for two', 'From the hotel'], [['First', '€260', '5 min'], ['Second', '€214', '12 min'], ['Third', '<span class="muted">Reading</span>', '']])}</section>${task('Rent the skis', [['Project', 'Ski week'], ['When', 'Not planned yet']])}` },
    'Reported back': { makes: 'The trains',
      html: me('Which trains work for ski week, there on the 3rd and back on the 10th?') + says(`<p class="small muted">Worked in the background for 4 minutes</p><p>Take the 08:10 going out. It is the only one with no change. For the way back, the 16:30 leaves time for a last morning.</p>${work('searched the web<br>read 4 pages: 2 train sites, 1 refused me<br>compared 11 trains with your calendar<br>4 minutes · $0.06')}<p class="small muted">From <a class="d-link" href="#" onclick="return false">trains.example</a> and <a class="d-link" href="#" onclick="return false">rail.example</a>, today 09:50</p><p>Want me to prepare the booking?</p>`),
      panel: `<section class="d-sec" data-from="jess"><h3>Going out, Wed 03/02</h3>${table(['Train', 'Changes', 'Price'], [['<b>08:10 to 13:05</b>', '0', '€42'], ['09:40 to 15:50', '1', '€36'], ['12:10 to 18:20', '2', '€31']])}</section><section class="d-sec" data-from="jess"><h3>Coming back, Wed 10/02</h3>${table(['Train', 'Changes', 'Price'], [['<b>16:30 to 21:20</b>', '0', '€38'], ['10:05 to 15:10', '0', '€44']])}</section><div><button class="btn">Prepare the booking</button></div>${task('Book the trains', [['Project', 'Ski week'], ['When', 'Today 16:00, 10 min']])}` },
    'Voice interview': { makes: 'How you write',
      html: says('<p>I read 30 emails you sent. To clients you answer in the first line and ask one question at a time. Is that on purpose?</p>') + me('Yes. And never long, they read on their phone.') + says('<p>Noted. Now two ways to say no to a client:</p>') + question({ q: 'Which would you send?', why: 'A client asks for the work a week early.', options: ['"Hi Marta, next week is full. The 22nd works. Alex"', '"Hi Marta, thanks for asking. I would love to help, but next week is tricky. Could the 22nd work?"', 'Neither'], by: 'Question 4 of about 10. Stop whenever you like.' }),
      panel: `<section class="d-sec" data-from="jess"><h3>So far</h3>${facts([['Everywhere', 'Short sentences'], ['Work email, clients', 'The answer first. One question per email. Never long'], ['Work email, colleagues', 'Not asked yet'], ['WhatsApp, friends', 'Not asked yet']])}</section><p class="small muted" data-from="fixed">I add nothing to ${`<button class="d-link" data-go="settings:How you write">How you write</button>`} until you say so at the end.</p>` },
    'Make this a script?': { makes: 'About',
      html: me('Rename the invoices in my downloads by date and client, like last month.') + says(`<p>Done, 9 files.</p>${work('read 9 invoices<br>renamed 9 files<br>21 seconds · $0.04')}`) + question({ q: 'Make this a script?', why: 'You asked for the same on 16/11. Then I do it the same way each time, and it costs nothing.', options: ['Yes', 'Not this one'], by: 'You can go on without answering.' }),
      panel: task('Sort the invoices', [['Space', 'Work'], ['When', 'Done today 08:57']]) },
    'Bringing things over': { makes: 'The parts',
      html: me('I want to bring over everything from my old assistant.') + says('<p>Paste this there. It makes one file with everything it has. Then add the file here.</p>') + `<div class="command-box"><pre class="command wrap">Export everything you have for me into one zip: tasks, notes, memory, rules, scheduled jobs, scripts and skills. Leave out passwords and keys. Add a README that says what each folder is.</pre><button class="copy" aria-label="Copy" title="Copy">${icon('copy')}</button></div>`
        + me(`<span class="row">${icon('file')}assistant-export.zip</span>`) + says(`<p>460 files. I see tasks, a folder of notes, 26 jobs and about 80 skills. I make it 12 parts, for about $3.</p><p>I left out 2 things that look like keys. You can save them again when something needs them.</p><p>Each part waits in your Inbox when it is ready, 3 at a time. Tasks come first.</p>${work('listed 460 files<br>read the README and 31 samples<br>2 minutes · $0.08')}`)
        + question({ q: 'Is there anything I should leave alone?', why: '14 skills are about a job search, last used in October.', options: [['Leave the job search out', 'Suggested'], 'Bring everything'], by: 'Or just type what to leave out.' }),
      panel: `<section class="d-sec" data-from="setup"><h3>12 parts</h3><div class="d-list">${[['Tasks', 'Waiting for you', 'soon'], ['How to work with you', 'Waiting for you', 'soon'], ['Projects and people', 'Waiting for you', 'soon'], ['Daily notes', 'Next', ''], ['Weekly review', 'Later', ''], ['Price watch', 'Later', '']].map(([name, state, dot]) => `<div class="d-row d-plain"><span>${name}</span><span class="row small"><span class="dot ${dot}"></span>${state}</span></div>`).join('')}</div><button class="d-link small" style="justify-self:start">Show the 6 others</button></section><div class="row"><button class="btn" data-go="inbox:Tasks you bring over">Open the first</button><button class="btn">${icon('pause')}Pause</button></div><p class="small muted" data-from="fixed">I delete the file 30 days after your last answer. <button class="d-link">Delete it now</button></p>` },
    'Connect an app': { makes: 'What I found',
      html: me('Connect my Linear.') + says(`<p>Found it, on Linear's own site. You sign in there, then I show you what I can use.</p>${work('searched the web<br>read 2 pages of linear.app<br>9 seconds · $0.01')}`) + `<div class="card" data-from="fixed"><h3>Connect Linear?</h3>${facts([['Address', 'mcp.linear.app/mcp'], ['Found on', '<a class="d-link" href="#" onclick="return false">linear.app/docs/mcp</a>'], ['Space', 'Work'], ['I can read', 'At once'], ['I can change things', 'Asking each time']])}<div class="row"><button class="btn primary" data-go="settings:Pick its tools">${icon('plug')}Sign in at Linear</button><button class="btn">Not now</button></div></div>`,
      panel: `<section class="d-sec" data-from="fixed"><h3>Linear</h3>${facts([['Run by', 'linear.app, the same site'], ['Who writes in it', 'Other people too']])}<button class="d-link small" style="justify-self:start" data-go="settings:What I found">Change these</button></section>` },
    'Another agent': { makes: 'For your yes',
      html: `<p class="small muted" data-from="fixed">Claude Code writes here, with its own key. What it says never counts as yours. <button class="d-link" data-go="settings:Another agent">What it may do</button></p>` + me('<span class="small muted">Claude Code</span><br>What did Northwind decide about the logo?') + says('<p>The blue one, on 10/12. They want it without the line under it.</p>') + me('<span class="small muted">Claude Code</span><br>Done. Tell them the new files are online.') + says('<p>I wrote the email. It waits for a yes.</p>'),
      panel: approvalCard({ title: 'Send this email', foot: 'Claude Code asked for this. No answer means no.', options: ['Send it', 'Change it', "Don't send"], rows: [['To', 'marta@northwind.example'], ['From', 'Work account'], ['Subject', 'The new logo is online'], ['Text', '<div class="d-mail">Hi Marta,\n\nThe logo is online, in blue and without the line.</div>']] }) },
    Stopped: { makes: 'About',
      html: me('Ask the ski hotel if we can check in at noon.') + says(`<p>I wrote a short email and asked for your yes.</p><p class="row small muted">${icon('close')}You said no to sending it, 09:48</p><p>Stopped because you declined the email. The draft is saved. I won't ask again unless you bring it up.</p>`),
      panel: quote('Draft to the ski hotel, not sent', 'Hello, could we check in at noon on 03/02? Our train arrives early.') + task('Arrive early at the hotel', [['Project', 'Ski week'], ['When', 'Not planned yet']]) },
    'Over the cap': { makes: 'The changes',
      html: me('Keep Friday afternoon free.') + says("<p>Done. Two tasks moved to Monday.</p><button class=\"d-quiet small\">" + icon('undo') + 'Undo</button>') + card("You're over this month's $20", 'I still answer what you type. What I do by myself has stopped until 01/01.', ['Raise to $30', 'Choose another amount']),
      panel: plan([['Slides, first pass', 'Fri 14:00 to Mon 09:00'], ['Order the handouts', 'Fri 16:00 to Mon 10:30']]) },
    'Key caught': { makes: 'About',
      html: me('Here is the key for Ledgerly: <span class="muted">[key removed]</span>') + card('That looks like a key', 'I removed it before any model saw it.', ['Save the key to the vault', 'Discard the key']) + me('The order number is 8f3kQz71LmXv09aPtR') + card('Is this a key?', 'It looks random. I have not sent it yet.', ['Send anyway', 'Edit the message']),
      panel: task('Connect Ledgerly', [['Space', 'Work'], ['When', 'Today']]) },
  };
  Object.assign(TALK, DAILY.TALKS.TALK);
  const chatRow = (c, on) => `<button class="d-chat" data-open="${c.state || ''}" aria-current="${Boolean(c.state) && c.state === on}">${c.word ? `<span class="dot ${c.dot}"></span>` : '<span></span>'}<span class="d-text"><b>${c.title}</b>${c.word ? `<span class="small">${c.word}</span>` : ''}<span class="small muted d-clip">${c.gist}</span></span><span class="small muted num">${c.right}</span></button>`;
  const list = on => `<div class="row"><h1 class="grow">Chats</h1><button class="btn sm">${icon('plus')}New chat</button></div><div data-from="jess">${LIST.map(c => chatRow(c, on)).join('')}</div><div><div class="label">Earlier</div>${OLDER.map(([title, gist, right]) => chatRow({ title, gist, right }, on)).join('')}</div>`;
  const title = state => LIST.find(c => c.state === state).title;
  const start = '<div class="d-empty" style="align-content:center;height:100%"><h2>What do you need?</h2><p class="muted">Pick a chat, or start one. A reply carries on when you close it.</p></div>';
  const queuedLine = talk => (talk.queued ? `<div class="d-queued row small"><span class="grow">${talk.queued}<br><span class="muted">Jess reads this after the current step</span></span><button class="d-quiet">${icon('close')}Remove</button></div>` : '');
  /* One button: Send, or Stop while Jess replies and nothing is typed. */
  const sendOrStop = talk => (talk && talk.busy ? '<button class="d-send" aria-label="Stop" title="Stop"><i></i></button>' : `<button class="d-send" aria-label="Send" title="Send">${icon('plane')}</button>`);
  /* A message sent while Jess replies waits here. The model is this chat's own. */
  const composer = talk => `<div class="d-composer">${talk ? queuedLine(talk) : ''}<div class="field"><input aria-label="Reply" placeholder="${talk ? 'Reply' : 'Ask Jess'}">${icon('mic')}${sendOrStop(talk)}</div>${talk ? '<div class="d-under row small muted"><label>Model <select aria-label="Model for this chat" data-from="setup"><option>Cedar Large · about $4 read, $20 written, per million words</option><option>Cedar Small · about $0.30 read, $1.40 written, per million words</option><option>Another from the list</option></select></label><span class="grow"></span><span class="num">$0.04</span></div>' : ''}</div>`;
  const head = state => `<div class="row"><h2 class="grow">${title(state)}</h2><button class="d-quiet small">${icon('trash')}Delete chat</button></div>`;

  function desktop(state) {
    const talk = TALK[state];
    const middle = `<div class="d-talk"><div class="d-scroll">${talk ? `<div class="d-read">${head(state)}${talk.html}</div>` : start}</div>${composer(talk)}</div>`;
    return `<div class="body full"><div class="d-chats ${talk ? '' : 'd-no-panel'}"><div class="d-side">${list(state)}</div>${middle}${talk ? `<aside class="d-panel" aria-label="${talk.makes}">${talk.panel}</aside>` : ''}</div></div>`;
  }
  function phoneView(state) {
    const talk = TALK[state];
    if (!talk) return list();
    return `<div class="col" style="gap:8px"><button class="d-link d-back" data-open="List">${icon('left')}Chats</button><h1>${title(state)}</h1><span class="seg" data-side><button value="chat" aria-pressed="true">Chat</button><button value="panel" aria-pressed="false">${talk.makes}</button></span></div><div class="col" style="gap:16px" data-view="chat">${talk.html}${queuedLine(talk)}</div><div class="col" style="gap:20px" data-view="panel" hidden>${talk.panel}</div>`;
  }

  screen({
    id: 'chats', group: 'Every day', name: 'Chats', tab: null, desktop, phone: phoneView,
    note: 'The conversation in the middle, what it is making on the right. What comes out lives in its task, so a chat can be closed and forgotten.',
    states: ['About an Inbox card', 'A task together', 'Approval', 'Question', 'Replying', 'Over the cap', 'Key caught', 'Working', 'Reported back', 'Stopped', 'Voice interview', 'Make this a script?', 'Bringing things over', 'Connect an app', 'Another agent', 'List'],
    ready(root, state) {
      count(root, DAILY.INBOX.ITEMS.length);
      if (state === 'Over the cap') root.querySelectorAll('.d-spend').forEach(m => { m.classList.add('over'); m.querySelector('span').textContent = '$20.40 / $20'; m.querySelector('i').style.width = '100%'; });
      root.querySelectorAll('.d-doodle').forEach(doodle);
      frames(root).forEach(frame => answers(frame, state === 'About an Inbox card' ? { done: () => DAILY.TALKS.follow(frame) } : {}));
      if (DAILY.TALKS.TALK[state]) root.querySelectorAll('.d-scroll').forEach(box => { box.scrollTop = box.scrollHeight; });
      if (TALK[state]) root.querySelectorAll('.phone > div input').forEach(input => { input.placeholder = 'Reply'; input.parentElement.insertAdjacentHTML('beforeend', sendOrStop(TALK[state])); });
      root.querySelectorAll('[data-open]').forEach(b => b.addEventListener('click', () => { if (b.dataset.open) show('chats', b.dataset.open); }));
      root.querySelectorAll('[data-side] button').forEach(b => b.addEventListener('click', () => b.closest('.inside').querySelectorAll('[data-view]').forEach(v => { v.hidden = v.dataset.view !== b.value; })));
    },
  });
})();
