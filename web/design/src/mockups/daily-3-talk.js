// Every day: two chats Jess opens without a model. One is about an Inbox card, the other is for a task you do together.
DAILY.TALKS = (() => {
  const { work, facts } = DAILY, { insurance, lunch, trust, OFFERS } = DAILY.WORK;
  const me = text => `<div class="me">${text}</div>`;
  const says = html => `<div class="d-says" data-from="jess">${html}</div>`;
  const NEXT = [['Car insurance', insurance], ['School lunch', lunch], ['Compare offers alone?', trust]];

  /* The card stays while you talk about it. Answered, the next one of the Inbox follows. */
  const steps = NEXT.map(([name, card], i) => `<div class="d-stack" style="gap:16px${i ? ';display:none' : ''}" data-step>${i ? `<p class="small muted" data-from="fixed">Next in your Inbox: ${name}</p>` : ''}${card}</div>`).join('');
  const waiting = `<section class="d-sec" data-from="fixed"><h3>In your Inbox</h3><div class="d-list">${NEXT.map(([name], i) => `<div class="d-row d-plain" data-topic><span>${name}</span><span class="row small"><span class="dot ${i ? '' : 'active'}"></span><span data-word>${i ? 'Next' : 'Now'}</span></span></div>`).join('')}</div></section>`;
  const about = me('Is the second one known for bad service?')
    + says(`<p>A little. 5 of its 40 reviews this year mention waiting over a week for an answer. The first has one like that.</p>${work('read 2 review pages<br>9 seconds · $0.02')}`)
    + steps + '<p class="muted" data-end hidden data-from="fixed">Nothing else waits in your Inbox.</p>';

  const together = says(`<p class="small muted">Prepared this morning</p><p>I drafted three exercises from your notes on the last workshop. The second one is weak: it needs an hour, and you have 40 minutes. Shall we shorten it or replace it?</p>${work('read your notes: 2 pages<br>read the workshop plan<br>drafted 3 exercises<br>38 seconds · $0.05')}`)
    + me('Replace it. Something in pairs, they were too quiet last time.')
    + says("<p>Replaced. In pairs, each explains the other's project in two minutes, then they swap. It takes 25 minutes and needs no material.</p><p>The first exercise still has no example from Northwind. Do you have one?</p>");
  const draft = `<section class="d-sec" data-from="jess"><h3>The exercises</h3><div class="card"><p><b>1. The one-line pitch</b>, 10 min<br><span class="small muted">Example missing</span></p><p><b>2. Explain my project</b>, 25 min<br><span class="small muted">In pairs. Changed just now</span></p><p><b>3. What would stop you?</b>, 5 min</p></div></section>
    <section class="d-sec" data-from="setup"><div class="d-head"><h3>Task</h3><a class="d-link small" href="#item">Open it</a></div><p>Write the workshop exercises</p>${facts([['Who', 'Together'], ['When', 'Today 14:00 to 15:00'], ['Project', 'Northwind workshop']])}</section>
    <div class="row"><button class="btn">${icon('check')}It's done</button><button class="btn">${icon('cal')}Find another time</button></div>`;

  /** An answered card brings the next one, by code: no model is called until something is typed. */
  function follow(frame) {
    const cards = [...frame.querySelectorAll('[data-step]')], end = frame.querySelector('[data-end]');
    const at = cards.findIndex(c => !c.querySelector('.d-said')), left = at < 0 ? cards.length : at;
    cards.forEach((c, i) => { c.style.display = i > left ? 'none' : ''; });
    end.hidden = at >= 0;
    frame.querySelectorAll('.d-scroll').forEach(box => { box.scrollTop = box.scrollHeight; });
    frame.querySelectorAll('[data-topic]').forEach((line, i) => {
      line.querySelector('.dot').className = `dot ${i < left ? 'done' : i === left ? 'active' : ''}`;
      line.querySelector('[data-word]').textContent = i < left ? 'Answered' : i === left ? 'Now' : 'Next';
    });
  }
  return {
    follow,
    LIST: [
      { state: 'About an Inbox card', title: 'Which car insurance do you want?', word: 'Needs an answer', gist: 'The first has fewer complaints', dot: 'soon', right: '10:46' },
      { state: 'A task together', title: 'Write the workshop exercises', word: 'Together, until 15:00', gist: 'Exercise 2 replaced', dot: 'active', right: '14:06' },
    ],
    TALK: { 'About an Inbox card': { makes: 'In your Inbox', html: about, panel: `${waiting}<section class="d-sec"><h3>Side by side</h3>${OFFERS}</section>` }, 'A task together': { makes: 'The exercises', html: together, panel: draft } },
  };
})();
