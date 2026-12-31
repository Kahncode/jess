// Every day: notifications on the lock screen and in the browser.
(() => {
  const push = ({ title, text, at }) => `<div class="d-push"><i class="app-icon s48"></i><b data-from="jess">${title}</b><span class="small muted num">${at}</span><span>${text}</span></div>`;
  const KINDS = [
    { kind: "A decision that can't wait", when: 'Its time would pass before your next check-in.', title: 'Dentist: Thursday or Tuesday?', text: 'They hold both until 18:00.', at: '16:30' },
    { kind: 'A failure of something you depend on', when: 'Once per problem, not once per try.', title: "I can't read your work calendar", text: "Tomorrow isn't planned yet. Reconnect it?", at: '15:10' },
    { kind: 'A reminder you asked for', when: 'At the time you said. Always comes, also in quiet hours.', title: 'Call the bank about the rate', text: 'You asked me to remind you. They close at 16:00.', at: '14:30', less: false },
    { kind: 'A check-in', when: 'At the times you chose.', title: 'Your evening wrap is ready', text: 'Two done, three slipped. One question.', at: '18:00', less: false },
    { kind: 'A task we do together', when: 'When its time comes. It opens the chat, with what I prepared.', title: 'Time for the workshop exercises', text: 'I drafted three. One needs you.', at: '14:00' },
  ];
  const GROUPED = { kind: 'Several at once', when: 'What falls within a few minutes of each other arrives as one.', title: '2 things for you', text: "Dentist: Thursday or Tuesday?<br>I can't read your work calendar", at: '16:30' };
  const lock = list => `<div class="d-lock"><div><div class="d-time">16:31</div><p class="muted" style="text-align:center">Tuesday 15/12/26</p></div><div class="col">${list.map(push).join('')}</div></div>`;
  const today = [...KINDS.slice(0, 3), { title: 'Your morning brief is ready', text: 'One question, and 1 h 20 to spare.', at: '07:00' }];
  const explained = k => `<div><div data-from="fixed"><h3>${k.kind}</h3><p class="muted">${k.when}</p></div><div class="col" style="gap:6px">${push(k)}<div class="row"><button class="btn sm">${icon('eye')}Open</button>${k.less === false ? '' : `<button class="btn sm">${icon('down')}Less of this</button>`}</div></div></div>`;
  const HIDDEN = { kind: 'With the details hidden', when: 'For each device, in Settings. Opening it shows the rest.', title: 'Jess', text: 'Something needs you.', at: '16:30' };
  const LESS = { kind: 'After "Less of this"', when: 'That sort of thing waits for your next check-in from now on. Settings lists it.', title: "I can't read your Drive", text: "From now on this waits for your check-in, today at 18:00.", at: '15:10', less: false };
  const ONLY = { Grouped: GROUPED, 'Details hidden': HIDDEN, 'Less of this': LESS };

  screen({
    id: 'notification', group: 'Every day', name: 'Notifications', tab: null, bare: true,
    note: 'The five reasons to interrupt are fixed in code. What each one says is written from what happened, so there is no end to the content. Everything else waits in the inbox.',
    states: ['The five kinds', 'Grouped', 'Details hidden', 'Less of this'],
    desktop: state => `<div class="body"><div class="d-kinds">${(ONLY[state] ? [ONLY[state]] : KINDS).map(explained).join('')}</div></div>`,
    phone: state => lock(ONLY[state] ? [ONLY[state]] : today),
  });
})();
