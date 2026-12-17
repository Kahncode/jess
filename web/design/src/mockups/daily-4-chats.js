// Every day: chats. The list, the conversation, and what the chat is making.
(() => {
  const { row, work, quote, facts, mailCard, quoteWarning, count, answers, frames } = DAILY;
  const me = text => `<div class="me">${text}</div>`;
  const says = html => `<div class="d-says" data-from="jess">${html}</div>`;
  const LIST = [
    { state: 'Approval', title: 'The quote for Contoso', word: 'Needs your yes', gist: 'The quote is ready. Check one thing first', dot: 'soon', right: '10:38' },
    { state: 'Working', title: 'Skis for ski week', word: 'Working', gist: 'Comparing 3 rental shops', dot: 'active', right: '10:31' },
    { state: 'Reported back', title: 'Trains for ski week', word: 'Reported back', gist: 'Take the 08:10 going out', dot: 'done', right: '09:52' },
    { state: 'Stopped', title: 'The ski hotel', word: 'Stopped', gist: 'You declined the email. The draft is saved', dot: '', right: '09:48' },
  ];
  const OLDER = [['What did the banker say about rates?', '3.1% for ten years', 'Mon 14/12'], ['Ideas for the workshop', 'Three openings, one kept', 'Fri 11/12']];
  const table = (heads, rows) => `<table><tr>${heads.map(h => `<th>${h}</th>`).join('')}</tr>${rows.map(r => `<tr>${r.map(c => `<td class="num">${c}</td>`).join('')}</tr>`).join('')}</table>`;
  const task = (name, rows) => `<section class="d-sec" data-from="setup"><div class="d-head"><h3>Task</h3><a class="d-link small" href="#item">Open it</a></div><p>${name}</p>${facts(rows)}</section>`;

  const TALK = {
    Approval: { makes: 'The email',
      html: me('Send Contoso the new quote, and mention the discount we gave last time.') + says(`<p>The quote is ready. Check one thing first: the only discount in your notes was for Northwind, not Contoso.</p>${work('read quote-march-v2.pdf<br>searched your notes for "discount": 1 result, Northwind<br>drafted the email<br>14 seconds · €0.02')}`),
      panel: mailCard(quoteWarning) + task('Send Contoso the quote', [['Project', 'Contoso quote'], ['Due', 'Tue 22/12']]) },
    Working: { makes: 'The comparison',
      html: me('Find skis to rent for ski week, for two, near the hotel.') + says("<p>You can close this. I'll report back here.</p><div class=\"row\" style=\"gap:12px\"><svg class=\"pencil d-doodle\" width=\"140\" height=\"34\"></svg><span class=\"muted\">Reading the third shop</span></div><button class=\"btn sm\">Stop</button>"),
      panel: `<section class="d-sec" data-from="jess"><h3>So far</h3>${table(['Shop', 'A week, for two', 'From the hotel'], [['First', '€260', '5 min'], ['Second', '€214', '12 min'], ['Third', '<span class="muted">Reading</span>', '']])}</section>${task('Rent the skis', [['Project', 'Ski week'], ['When', 'Not planned yet']])}` },
    'Reported back': { makes: 'The trains',
      html: me('Which trains work for ski week, there on the 3rd and back on the 10th?') + says(`<p class="small muted">Worked in the background for 4 minutes</p><p>Take the 08:10 going out. It is the only one with no change. For the way back, the 16:30 leaves time for a last morning.</p>${work('checked 2 train sites<br>compared 11 trains with your calendar<br>4 minutes · €0.06')}<p>Want me to prepare the booking?</p>`),
      panel: `<section class="d-sec" data-from="jess"><h3>Going out, Wed 03/02</h3>${table(['Train', 'Changes', 'Price'], [['<b>08:10 to 13:05</b>', '0', '€42'], ['09:40 to 15:50', '1', '€36'], ['12:10 to 18:20', '2', '€31']])}</section><section class="d-sec" data-from="jess"><h3>Coming back, Wed 10/02</h3>${table(['Train', 'Changes', 'Price'], [['<b>16:30 to 21:20</b>', '0', '€38'], ['10:05 to 15:10', '0', '€44']])}</section><div><button class="btn">Prepare the booking</button></div>${task('Book the trains', [['Project', 'Ski week'], ['When', 'Today 16:00, 10 min']])}` },
    Stopped: { makes: 'The draft',
      html: me('Ask the ski hotel if we can check in at noon.') + says(`<p>I wrote a short email and asked for your yes.</p><p class="row small muted">${icon('close')}You said no to sending it, 09:48</p><p>Stopped because you declined the email. The draft is saved. I won't ask again unless you bring it up.</p>`),
      panel: quote('Draft to the ski hotel, not sent', 'Hello, could we check in at noon on 03/02? Our train arrives early.') + task('Arrive early at the hotel', [['Project', 'Ski week'], ['When', 'Not planned yet']]) },
  };
  const chatRow = (c, on) => `<button class="d-chat" data-open="${c.state || ''}" aria-current="${Boolean(c.state) && c.state === on}">${c.word ? `<span class="dot ${c.dot}"></span>` : '<span></span>'}<span class="d-text"><b>${c.title}</b>${c.word ? `<span class="small">${c.word}</span>` : ''}<span class="small muted d-clip">${c.gist}</span></span><span class="small muted num">${c.right}</span></button>`;
  const list = on => `<div class="row"><h1 class="grow">Chats</h1><button class="btn sm">${icon('plus')}New chat</button></div><div data-from="jess">${LIST.map(c => chatRow(c, on)).join('')}</div><div><div class="label">Earlier</div>${OLDER.map(([title, gist, right]) => chatRow({ title, gist, right }, on)).join('')}</div>`;
  const title = state => LIST.find(c => c.state === state).title;
  const start = '<div class="d-empty" style="align-content:center;height:100%"><h2>What do you need?</h2><p class="muted">Pick a chat, or start one. Long work carries on when you close it.</p></div>';
  const composer = talk => `<div class="d-composer"><div class="field"><input aria-label="Reply" placeholder="${talk ? 'Reply' : 'Ask or add anything'}">${icon('mic')}</div></div>`;

  function desktop(state) {
    const talk = TALK[state];
    const middle = `<div class="d-talk"><div class="d-scroll">${talk ? `<div class="d-read"><h2>${title(state)}</h2>${talk.html}</div>` : start}</div>${composer(talk)}</div>`;
    return `<div class="body full"><div class="d-chats ${talk ? '' : 'd-no-panel'}"><div class="d-side">${list(state)}</div>${middle}${talk ? `<aside class="d-panel" aria-label="${talk.makes}">${talk.panel}</aside>` : ''}</div></div>`;
  }
  function phoneView(state) {
    const talk = TALK[state];
    if (!talk) return list();
    return `<div class="col" style="gap:8px"><button class="d-link d-back" data-open="List">${icon('left')}Chats</button><h1>${title(state)}</h1><span class="seg" data-side><button value="chat" aria-pressed="true">Chat</button><button value="panel" aria-pressed="false">${talk.makes}</button></span></div><div class="col" style="gap:16px" data-view="chat">${talk.html}</div><div class="col" style="gap:20px" data-view="panel" hidden>${talk.panel}</div>`;
  }

  screen({
    id: 'chats', group: 'Every day', name: 'Chats', tab: null, desktop, phone: phoneView,
    note: 'The conversation in the middle, what it is making on the right. What comes out lives in its task, so a chat can be closed and forgotten.',
    states: ['Approval', 'Working', 'Reported back', 'Stopped', 'List'],
    ready(root, state) {
      count(root, DAILY.INBOX.ITEMS.length);
      root.querySelectorAll('.d-doodle').forEach(doodle);
      frames(root).forEach(frame => answers(frame));
      if (TALK[state]) root.querySelectorAll('.phone > div input').forEach(input => { input.placeholder = 'Reply'; });
      root.querySelectorAll('[data-open]').forEach(b => b.addEventListener('click', () => { if (b.dataset.open) show('chats', b.dataset.open); }));
      root.querySelectorAll('[data-side] button').forEach(b => b.addEventListener('click', () => b.closest('.inside').querySelectorAll('[data-view]').forEach(v => { v.hidden = v.dataset.view !== b.value; })));
    },
  });
})();
