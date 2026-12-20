// Every day: what the time engine puts in the Inbox. A reminder, on time or late; what was missed while offline; a
// routine that keeps failing. Each is the first entry of its own state.
(() => {
  const { question, facts, work } = DAILY;
  const { MOMENTS, LINES } = DAILY.INBOX;
  const part = (title, html) => `<section class="d-sec"><h3>${title}</h3>${html}</section>`;
  const list = rows => `<div class="d-list" data-from="setup">${rows.map(([a, b]) => `<div class="d-row d-plain"><span>${a}</span><span class="small muted num">${b}</span></div>`).join('')}</div>`;
  const remind = why => question({ q: 'Call the bank about the rate', why, options: ['Done', 'In an hour', 'Tomorrow'], by: 'You asked for today 14:30' });
  const bank = part('The task', facts([['Number', '+34 900 000 000'], ['Takes', '20 min'], ['Project', 'On its own']]));

  /** A routine that failed twice in a row: one alert per problem, however often it fails (tech §3.1). */
  const failed = `<div class="card"><div class="row"><span class="dot failed"></span><h3>The invoice check failed twice</h3></div><p data-from="fixed">I'll try again at 14:00. Until it works, new invoices aren't saved to Taxes 2026.</p><div class="row"><button class="btn" data-answer="Try it now">Try it now</button><button class="btn" data-answer="Stop reminding me">Stop reminding me</button></div></div>`;
  const missed = question({ q: 'Missed 2 things while I was offline', why: 'From 06:10 to 09:20, during an update.', options: ['Run them now', 'Skip them'], by: 'No answer means I skip them, at 12:00' });

  Object.assign(MOMENTS, {
    'A reminder': { key: 'reminder', group: 'Today', ic: 'bell', title: 'Call the bank about the rate', gist: 'They close at 16:00', right: '14:30', soon: true, main: remind('You asked for 14:30. They close at 16:00.'),
      context: bank + '<p class="small muted" data-from="fixed">You set this reminder on Mon 14/12. <a class="d-link" href="#item">Change it</a></p>' },
    'A late reminder': { key: 'late', group: 'Today', ic: 'bell', title: 'Call the bank about the rate', gist: 'For 14:30. I was offline', right: '14:30', soon: true, main: remind('You asked for 14:30. I was offline until 16:05, during an update.'),
      context: bank + part('Why it is late', facts([['Due', 'Today 14:30'], ['I was offline', '14:10 to 16:05, updating to 0.15.0']])) },
    'Missed while offline': { key: 'missed', group: 'Today', ic: 'history', title: 'Missed 2 things while I was offline', gist: 'Morning brief, invoice check', right: '12:00', main: missed,
      context: part('What was missed', list([['Morning brief', 'Due 07:00'], ['Check for new invoices', 'Due 09:00']])) + part('Not here', '<p class="muted" data-from="fixed">Your reminder for 08:30 came when I was back. Reminders always come, however late.</p>') },
    'A routine failed': { key: 'failed', group: 'Today', ic: 'warn', title: 'The invoice check failed twice', gist: 'Next try at 14:00', right: '14:00', main: failed,
      context: part('What happened', facts([['Failing since', 'Today 09:00'], ['Tried', '2 times, last at 10:05'], ['Next try', '14:00, then at each time it is due']])) + part('What waits', list([['Save new invoices', 'Taxes 2026']])) + work('invoice-check.py exited with 1<br>mail folder "Invoices" not found') },
  });
  Object.assign(LINES, {
    Done: ['Done: call the bank about the rate'], 'In an hour': ["I'll remind you at 15:30"], Tomorrow: ["I'll remind you tomorrow at 09:00"],
    'Run them now': ['Running the morning brief and the invoice check'], 'Skip them': ['Skipped. Both run again at their next time.'],
    'Try it now': ['Trying the invoice check now'], 'Stop reminding me': ["I won't remind you about this until it works, or fails another way."],
  });
})();
