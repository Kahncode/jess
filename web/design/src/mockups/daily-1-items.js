// Every day: what is in the inbox. Each entry holds the question and what is needed to answer it.
DAILY.INBOX = (() => {
  const { followUp, work, from, quote, facts, question, approvalCard, mailCard, quoteWarning, dentist } = DAILY;
  const part = (title, html) => `<section class="d-sec"><h3>${title}</h3>${html}</section>`;
  const list = rows => `<div class="d-list" data-from="setup">${rows.map(([a, b]) => `<div class="d-row d-plain"><span>${a}</span><span class="small muted num">${b}</span></div>`).join('')}</div>`;
  const dayFit = (title, note, rows) => `<div class="d-fit"><b>${title}</b><span class="small muted">${note}</span><div class="d-fit-day">${rows.map(([t, n, on]) => `<div class="${on ? 'on' : ''}"><span class="num muted">${t}</span><span>${n}</span></div>`).join('')}</div></div>`;
  const rule = what => `<p class="small muted" data-from="fixed">I ask before ${what}. <a class="d-link" href="#settings">Change that</a></p>`;
  const table = (heads, rows) => `<table data-from="jess"><tr>${heads.map(h => `<th>${h}</th>`).join('')}</tr>${rows.map(r => `<tr>${r.map(c => `<td class="num">${c}</td>`).join('')}</tr>`).join('')}</table>`;

  /* The review of one meeting */
  const FOUND = [
    ['Northwind workshop', 'They want two breaks, not one', 'Changes the outline', '04:10'], ['', 'You send the agenda by Thursday 07/01', 'You promised', '11:32'], ['', 'They send the list of guests', 'They promised. I chase Monday 04/01', '12:05'],
    ['Northwind pricing page', 'Add a yearly price', 'New task · 30 min', '23:48'], ['About Northwind', 'They move to a new office in February', 'A fact to remember', '31:20'],
  ];
  const found = ([project, name, kind, at]) => `${project ? `<div class="label">${project}</div>` : ''}<div class="d-row d-plain d-found"><span class="d-text"><span><span class="name">${name}</span></span><span class="small muted">${kind} · <button class="d-link num" aria-label="Open the transcript at ${at}">${at}</button></span></span><button class="btn sm" data-skip>Skip</button></div>`;
  const keep = `<div class="row"><button class="btn primary" data-answer="Keep them">${icon('check')}<span data-keep>Keep 5</span></button><button class="btn" data-answer="Skip all">Skip all</button></div>`;
  const meeting = `<div class="card"><div data-from="fixed"><h3>Keep these 5 from the Northwind weekly?</h3><p class="muted">Monday 14/12, 52 min. Nothing is added until you say so.</p></div><div data-from="jess">${FOUND.map(found).join('')}</div>${keep}</div>`;
  const passage = (at, text) => `<p><span class="num muted">${at}</span>&ensp;${text}</p>`;

  const moved = approvalCard({
    title: 'Move this event', warn: 'You approved this at 09:15, then the event changed. Nothing was moved.', foot: 'Expires today at 18:00. No answer means no.', options: ['Move it', 'Leave it'],
    rows: [['Event', 'Northwind weekly'], ['From', 'Mon 21/12, 11:30'], ['To', 'Thu 17/12, 14:00'], ['Length', '<span class="was">60 min</span> 90 min'], ['Guests', '3 people. They get an update']],
  });
  const drive = `<div class="card"><div class="row"><span class="dot failed"></span><h3>I can't read your Drive</h3></div><p data-from="fixed">Google asks you to sign in again. It takes a minute, on their page.</p><div class="row"><button class="btn primary" data-answer="Reconnect">${icon('plug')}Reconnect Drive</button><button class="btn" data-answer="Remind me tomorrow">Remind me tomorrow</button></div></div>`;
  const expired = '<div class="card"><div data-from="fixed"><h3>The note to the ski hotel wasn\'t sent</h3><p class="muted">You had until today 08:00, and no answer means no. The draft is saved.</p></div><div class="row"><button class="btn" data-answer="Ask me again">Ask me again</button><button class="btn" data-answer="Let it go">Let it go</button></div></div>';

  const ITEMS = [
    { key: 'dentist', group: 'Today', ic: 'cal', title: 'Which time for the dentist?', gist: 'Thu 16:30 needs no travel. Or Tue 29/12', right: '18:00', soon: true, main: dentist,
      context: part('How each one fits', `<div class="d-fits" data-from="setup">${dayFit('Thu 17/12', 'No travel, 40 min left to spare', [['10:30', 'Contoso quote'], ['13:30', 'Slides, second pass'], ['16:30', 'Dentist', 1]])}${dayFit('Tue 29/12', 'Bike, 20 min each way', [['09:00', 'Dentist', 1], ['11:00', 'Nothing yet'], ['14:00', 'Nothing yet']])}</div>`) + part('Where it comes from', quote('Email from the dentist, today 08:20', 'We can offer Thursday 17/12 at 16:30 or Tuesday 29/12 at 09:00. We keep both free until 18:00 today.')) },
    { key: 'event', group: 'Today', ic: 'lock', title: 'Move the Northwind weekly', gist: 'It changed after your yes: now 90 min', right: '18:00', soon: true, main: moved,
      context: part('What changed', facts([['You approved', 'A 60 min call, today 09:15'], ['Now', '90 min, changed by Northwind at 10:02']])) + part('Why move it', from('jess', '<p>You fly to Lisbon on Monday 21/12 at 09:00, so the 11:30 call falls in the air. Thursday 14:00 is free for all four of you.</p>')) + rule('changing an event with guests') },
    { key: 'quote', group: 'This week', ic: 'lock', title: 'Send the quote to Contoso', gist: 'Uses notes from another client', right: 'Thu 09:00', main: mailCard(quoteWarning),
      context: part('Where the discount comes from', quote('Your note "Northwind, discount", 03/12/26', 'Gave them 10% because they paid early. Not for other clients.')) + part('In the attachment', table(['quote-march-v2.pdf', 'Days', 'Price'], [['Setup', '4', '€3,200'], ['Training', '2', '€1,600'], ['Total', '6', '€4,800']])) + rule('every email') },
    { key: 'accountant', group: 'This week', ic: 'lock', title: 'Follow up with your accountant?', gist: 'No answer in 14 days', right: 'Fri', main: followUp(),
      lines: { 'Send it': ['Sending to office@accountant.example', 'Sent to office@accountant.example at 10:41'], 'Wait a week': ["I'll ask you again on Tue 22/12"] },
      revised: () => ['I made it shorter.', followUp('Hello,\n\nCould you send me the tax form for 2026 by 31/01?')], change: 'Shorter, please.',
      context: part('What you asked', quote('Your email, 01/12/26', 'Could you send me the tax form for 2026 when it is ready?')) + part('Why now', facts([['Waiting', '14 days. They usually answer in 4'], ['Holds up', 'Taxes 2026, due 31/05/27']])) + rule('every email') },
    { key: 'drive', group: 'This week', ic: 'warn', title: "I can't read your Drive", gist: 'Holds up Taxes 2026, nothing else', right: 'Thu', main: drive,
      context: part('What waits', list([['Collect the receipts', 'Taxes 2026'], ['Check the rent statement', 'Taxes 2026']])) + part('What happened', facts([['Last read', 'Yesterday 22:10'], ['Tried again', '3 times, last at 10:10'], ['Next try', '14:10']])) },
    { key: 'meeting', group: 'This week', ic: 'chat', title: '5 things from the Northwind weekly', gist: 'Three for the workshop, a task, a fact', right: 'Fri', main: meeting,
      context: part('From the transcript', `<div class="card outside" data-from="setup">${passage('04:10', '"One break is short for a whole morning. Could we do two?"')}${passage('11:32', '"I\'ll send you the agenda a week before."')}${passage('12:05', '"You\'ll have the guest list right after the holidays."')}</div>`) + '<details><summary>4 topics with nothing to do</summary><p class="muted" style="margin-top:6px">The holidays, a bug they already fixed, parking at their office, the weather.</p></details>' },
    { key: 'saturday', group: 'This week', ic: 'mic', title: 'The party or the market?', gist: 'From your voice note, 09:40', right: 'Fri', main: question({ q: 'Is "the thing for Saturday" the party or the market?', why: 'Both are on Saturday 19/12.', options: ['The party', 'The market', 'Something else'], by: `<span>Decide by Friday. <button class="d-link" data-answer="Later">Later</button></span>` }),
      context: part('What you said', quote('Your voice note, today 09:40', 'Book the train for ski week. Boiler: Mr. Brandt says the cellar is open on Thursdays. Ask Marta about the invoice again. And <b>the thing for Saturday</b>.')) + part('Already sorted', list([['Book the train for ski week', 'Today 16:00'], ['Boiler: the cellar is open on Thursdays', 'Home repairs'], ['Ask Marta about the invoice', 'I chase Thursday']])) + '<a class="d-link" href="#capture" data-go="capture:After a note">See all of it</a>' },
    { key: 'lisbon', group: 'This week', ic: 'pin', title: 'Which time zone for Lisbon?', gist: 'Mon 21 to Wed 23/12, one hour behind', right: 'Fri', main: question({ q: "You're in Lisbon next week. Which time zone?", why: 'Your 07:00 brief moves with you. Calls with other people stay where they are.', options: [['Plan in Lisbon time', 'Suggested'], 'Keep home time'], by: 'Decide by Friday' }),
      context: part('What it changes', facts([['Moves with you', 'Morning brief, work hours, runs'], ['Stays put', 'Contoso call, 09:00 in Lisbon'], ['Travel days', 'Mon and Wed. I plan 2 h at most']])) + '<a class="d-link" href="#time-off">See a day in Lisbon</a>' },
    { key: 'boiler', group: 'No rush', ic: 'clock', title: 'What is in the way of the boiler quotes?', gist: 'Moved three times', main: question({ q: 'What is in the way of the boiler quotes?', why: "They have moved three times, so I don't think the date is the problem.", options: ['The first step is unclear', "I'm avoiding it", 'Something else takes over'], by: 'No rush' }),
      context: part('What happened', list([['Planned, then a client call came in', 'Sat 28/11'], ['Planned, not started', 'Sat 05/12'], ['Planned, not started', 'Sat 12/12'], ['Planned now', 'Sat 19/12, 10:00']])) + part('Where it stands', table(['', 'First quote', 'Second quote'], [['Boiler and work', '€4,850', '€5,300'], ['Takes out the old one', '€280 more', 'Yes'], ['Guarantee', '2 years', '5 years']])) },
    { key: 'expired', group: 'No rush', ic: 'history', title: "The note to the ski hotel wasn't sent", gist: 'The approval expired at 08:00', main: expired,
      context: part('The draft', quote('To the ski hotel', 'Hello, could we check in at noon on 03/02? Our train arrives early.')) + rule('every email') + work('asked yesterday 21:40<br>no answer by 08:00<br>draft kept in Ski week') },
  ];
  /* Cards that come only at some moments: each is the first entry of its own state. */
  const update = approvalCard({
    title: 'Install this update', foot: 'No answer means it waits. The next version asks again.', options: ['Install it tonight', 'Skip this version'],
    rows: [['Version', '0.15.0. You have 0.14.0'], ['From', "Jess's own releases, signature checked"], ['When', 'Tonight, 03:00. About 2 min away'], ['If it fails', 'Back to 0.14.0, nothing lost']],
  });
  const refused = question({ q: 'Let me browse from your home?', why: '3 of 5 sites refused me today, because I come from a server. A computer at home can pass my searches and pages on. I get no access to your home network.', options: ['Set it up', 'No, stay on the server'], by: 'About 5 minutes. No rush' });
  const feature = question({ q: 'Bring your things from another assistant?', why: 'New in 0.15.0. Tasks, notes and routines come over one part at a time, and you say yes to each.', options: ['Set it up', 'Skip for now'], by: 'No rush' });
  const MOMENTS = {
    'Weekly review': { key: 'review', group: 'Today', ic: 'cal', title: 'Your weekly review is ready', gist: '9 of 12 done. About 25 min', right: '16:00', main: from('fixed', `<div class="card"><h3>Your weekly review is ready</h3><p class="muted">I scored the week and drafted the next one. You answer the questions, then I plan.</p><div class="row"><a class="btn primary" href="#review">${icon('run')}Start the review</a><button class="btn" data-answer="Skip this week">${icon('skip')}Skip this week</button></div><p class="small muted">It stays here until you do it or skip it.</p></div>`),
      context: part('What is in it', list([['Last week', '9 of 12 done'], ['Loose ends', '2 questions'], ['Emotional check-in', 'Yours'], ["Next week's objectives", '5 so far'], ['Plan my week', '']])) },
    'A better model': { key: 'model', group: 'No rush', ic: 'sliders', title: 'Change your main model?', gist: 'Better, and $3 less a month', right: '', main: question({ q: 'Use Cedar Large 2 as your main model?', why: 'It scores higher than yours in public tests and costs less.', options: ['Use Cedar Large 2', 'Keep Cedar Large'], by: 'No rush. I look once a month' }),
      context: part('Side by side', table(['', 'Cedar Large, yours', 'Cedar Large 2'], [['Public test score', '52', '58'], ['A million words read', '$4', '$3'], ['Written', '$20', '$15'], ['Your last month', '$9.20', 'About $6.70']])) + '<p class="small muted" data-from="fixed">The scores are public ones, from OpenRouter. I didn\'t test it on your tasks. You can change back in one tap.</p>' },
    'An update': { key: 'update', group: 'Today', ic: 'install', title: 'Install this update', gist: 'Version 0.15.0', right: 'Tonight', main: update,
      context: part('What changed', '<ul class="d-news"><li>Bring things from another assistant</li><li>The week opens faster</li><li>Fixed: a moved routine could show twice</li></ul>') + '<p class="small muted" data-from="fixed">You asked me to ask first. <button class="d-link" data-go="settings:Updates">Change that</button></p>' },
    'Sites refuse me': { key: 'refused', group: 'No rush', ic: 'plug', title: 'Let me browse from your home?', gist: '3 of 5 sites refused me today', right: '', main: refused,
      context: part('What changes', facts([['Goes through home', 'My web searches and the pages I read'], ['Your computer is off', 'I go out from the server, as now'], ['Your home network', 'I see nothing of it'], ['If you say no', "I won't ask again. It stays in Tools and models"]])) },
    'Something new': { key: 'feature', group: 'No rush', ic: 'plus', title: 'Bring your things from another assistant?', gist: 'New in 0.15.0', right: '', main: feature,
      context: part('What happens', facts([['You need', 'A file with what you have there. I tell you how'], ['If you skip', 'Ask me in a chat, any day']])) },
    'A new label': { key: 'label', group: 'No rush', ic: 'plus', title: 'A label for the garden?', gist: '4 tasks would get it', right: '', main: question({ q: 'Do you want a Garden label?', why: "4 of your tasks are about the garden, and none of your labels fit.", options: ['Add the label', 'No label for this'], by: 'No rush' }),
      context: part('What would get it', list([['Order seeds for spring', 'Personal'], ['Fix the garden gate', 'Home repairs'], ['Ask about the hedge', 'Home repairs'], ['Prune the apple tree', 'Personal']])) },
  };
  const LINES = {
    'Skip this week': ['Skipped. The next review is Thursday 24/12 at 16:00.'], 'Use Cedar Large 2': ['Cedar Large 2 is your main model now'], 'Keep Cedar Large': ["Kept. I won't suggest this one again."],
    'Install it tonight': ['0.15.0 tonight at 03:00'], 'Skip this version': ["Skipped 0.15.0. I'll ask about the next one."], 'Set it up': ['Opening the first step'], 'Skip for now': ["Skipped. It's in Settings when you want it."],
    'Add the label': ['Garden added, on 4 tasks'], 'No label for this': ["No label. I won't suggest Garden again."],
    'Thursday 17/12, 16:30': ['Dentist on Thursday at 16:30. The reply to them is ready.'], 'Tuesday 29/12, 09:00': ['Dentist on Tuesday 29/12 at 09:00. The reply to them is ready.'],
    Reconnect: ['Drive is back. Taxes 2026 goes on.'], 'Remind me tomorrow': ["I'll remind you tomorrow at 09:00"], 'Keep them': ['Added to 3 projects'], 'Skip all': ['Nothing added. The transcript stays.'],
    'Ask me again': ['Ready to send. Open it when you like.'], 'Let it go': ['Let go. The draft stays in Ski week.'],
  };
  return { ITEMS, LINES, MOMENTS };
})();
