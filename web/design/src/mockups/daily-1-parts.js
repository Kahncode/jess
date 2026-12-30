// Every day: what you bring from elsewhere, one part at a time, each a card in the Inbox (D177, D178).
(() => {
  const { facts, question } = DAILY;
  const { MOMENTS, LINES } = DAILY.INBOX;
  const section = (title, html) => `<section class="d-sec"><h3>${title}</h3>${html}</section>`;
  const thing = ([name, note, does = 'Skip']) => `<div class="d-row d-plain d-found"><span class="d-text"><span><span class="name">${name}</span></span><span class="small muted">${note}</span></span><button class="btn sm" ${does === 'Skip' ? 'data-skip' : ''} aria-label="${does}: ${name}">${does}</button></div>`;
  const group = ([label, rows]) => `<div><div class="label">${label}</div>${rows.map(thing).join('')}</div>`;
  const more = text => `<div><button class="d-link">${text}</button></div>`;
  const left = (title, rows) => `<details><summary>${title}</summary><div class="d-list" style="margin-top:6px">${rows.map(([name, why]) => thing([name, why, 'Keep'])).join('')}</div></details>`;
  const card = ({ title, why, body, keep }) => `<div class="card"><div data-from="fixed"><h3>${title}</h3><p class="muted">${why}</p></div><div class="col" style="gap:16px" data-from="jess">${body}</div><div class="row"><button class="btn primary" data-answer="Keep this part">${icon('check')}${keep}</button><button class="btn" data-answer="Skip this part">${icon('skip')}Skip this part</button></div><p class="small muted">Nothing is added until you say so.</p></div>`;
  const about = rows => section('This part', facts(rows)) + '<p class="small muted" data-from="fixed">3 parts wait for you, 9 come after. <button class="d-link" data-go="chats:Bringing things over">Open the chat</button></p>';

  /* Tasks: rows read by code, the odd ones asked about on the same card */
  const paused = question({ q: 'What about the 6 tasks marked "Paused"?', why: 'None of them has a date.', options: [['Keep them for someday', 'Suggested'], 'Leave them out', 'Plan them like the others'], by: 'For this part only' });
  MOMENTS['Tasks you bring over'] = {
    key: 'parttasks', stays: true, group: 'No rush', ic: 'check', title: '41 tasks from Notion', gist: '1 question. Part 1 of 12', right: '',
    main: paused + card({ title: 'Add these 41 tasks?', why: 'The open ones, with their dates and steps.', keep: 'Add 41',
      body: [['Home repairs', [['Compare boiler quotes', '45 min · due Fri 08/01'], ['Fix the garden gate', '30 min']]], ['Northwind workshop', [['Print the handouts', '20 min · due Mon 11/01'], ['Send the monthly report', 'Repeats on the 1st']]]].map(group).join('') + more('Show the 37 others')
        + left('9 left out', [['Buy the train tickets', 'You have it already, in Ski week'], ['Test task', 'It looks like a test']]) }),
    context: about([['From', 'notion-export.zip, Tasks'], ['Was open', '50 of 312'], ['Its "Slot"', 'I read it as the planned day'], ['Its "Context"', 'Became labels: Call, Errand']]),
  };

  /* Notes: who wrote them decides how sure Jess is of them */
  const whose = question({ q: 'Did you write the notes in Projects and People?', why: 'What you wrote, I take as your word. The rest I treat as something I was told.', options: [['Yes, I did', 'Suggested'], 'My old assistant did', 'Some of each'], by: 'For this part only' });
  MOMENTS['Notes you bring over'] = {
    key: 'partnotes', stays: true, group: 'No rush', ic: 'book', title: '64 notes, now 38 pages', gist: '1 question. Part 3 of 12', right: '',
    main: whose + card({ title: 'Add these 38 pages to the Brain?', why: "Your words stay as you wrote them. I only moved, merged and linked.", keep: 'Add 38',
      body: [['Merged', [['Marta', '4 notes, now on one page'], ['Boiler', '3 notes, the same quote twice']]], ['As they are', [['Workshop, what worked last time', 'In Notes, linked to Northwind workshop'], ['House, measurements', 'In Notes, linked to Home repairs']]]].map(group).join('') + more('Show the 34 others')
        + left('11 left out', [['Untitled 3', 'Empty'], ['Moving to the new flat', 'Over since 2024'], ['Ten tips for better sleep', 'Copied from a website']]) }),
    context: about([['From', 'vault.zip, Projects and People'], ['Notes', '64'], ['Pictures', '12, kept with their notes']]),
  };

  /* A routine with what it needs: nothing is copied, and it stays off */
  MOMENTS['A routine you bring over'] = {
    key: 'partroutine', stays: true, group: 'No rush', ic: 'repeat', title: 'Your price watch', gist: '1 job, 2 scripts, 1 skill. Part 6 of 12', right: '',
    main: card({ title: 'Bring your price watch over?', why: 'A job, 2 scripts and a skill in your old assistant.', keep: 'Bring it over',
      body: [['What it becomes', [['Watch 2 prices, every day at 09:00', 'A routine. Off until you saw it run once'], ['Read the price on a page', 'A script. I write my own from your 2, and test it']]]].map(group).join('')
        + left('1 left out', [['How to compare products', 'A skill. I do this already']]) }),
    context: about([['From', 'assistant-export.zip'], ['It would reach', '2 shops, and I ask first'], ['Until it is ready', 'Your old one can go on']]),
  };
  Object.assign(LINES, { 'Keep this part': ['Added. I start on the next part.'], 'Skip this part': ["Skipped. I won't bring it up again."] });
})();
