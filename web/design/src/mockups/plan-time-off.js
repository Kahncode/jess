// Plan: confirming time off and trips. Nothing applies until the user says so.
(() => {
  const GRID = { start: 7, end: 22, scale: 40 };
  const j = (from, to, name, more) => ({ kind: 'jess', from, to, name, ...more });
  const SKI = { blocked: [[8, 19, 'Nothing planned']], windows: [[19, 21]], events: [j(19, 19.5, 'Pay the gas bill'), j(19.5, 20, 'Reply to Marta')] };
  const ASK = { blocked: [[8, 15], [15.5, 19]], windows: [[19, 21]], events: [{ kind: 'held', from: 15, to: 16, name: 'Call with Contoso?' }] };
  const LISBON = { windows: [[9, 18]], events: [{ kind: 'fixed', from: 7, to: 7.5, name: 'Morning brief' }, { kind: 'google', from: 9, to: 10, name: 'Contoso call', calendar: 'client' }, j(10.5, 12, 'Contoso quote, changes')] };

  const g = (from, to, name, calendar) => ({ kind: 'google', from, to, name, calendar });
  const fixed = (from, to, name) => ({ kind: 'fixed', from, to, name });
  /** Three days side by side; `main` is the one the phone shows. */
  const preview = (title, days, main = 1) => `<div class="p-preview" data-from="fixed"><h2>${title}</h2><div class="p-days"><div></div>${days.map(([name], i) => `<b class="small ${i === main ? 'is-main' : 'muted'}">${name}</b>`).join('')}${Plan.hours(GRID, 2)}${days.map(([, day], i) => `<div class="${i === main ? 'is-main' : ''}">${Plan.column(day, GRID)}</div>`).join('')}</div></div>`;
  const BEFORE = { windows: [[9, 18]], events: [j(9, 11.5, 'Send Contoso the plan'), g(13, 14, 'Northwind call', 'work'), j(18, 19, 'Pack')] };
  const BACK = { windows: [[9, 18]], events: [fixed(7, 7.5, 'Return briefing'), j(9, 10.5, 'What waited for you'), g(11, 12, 'Northwind call', 'work')] };
  const rules = rows => `<dl class="p-rules" data-from="jess">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`;
  const talk = text => `<label class="field"><input aria-label="Correct me" placeholder="${text}">${icon('mic')}</label>`;

  const skiRules = rules([
    ['Until 19:00', 'Nothing, every day.'],
    ['19:00 to 21:00', 'Up to 3 small tasks, 30 min each at most.'],
    ['Client calls', 'Only urgent ones, and I ask you first.'],
    ['Can reach you', 'Failures, and reminders you asked for.'],
    ['Paused', 'Morning brief, weekly review, session with Jess.'],
    ['Keeps running', 'Backups, and chasing Marta and Mr. Brandt. Anything to send waits for your yes.'],
    ['Invitations', 'I never accept for you. They wait in your brief on Thu 11/02.'],
  ]);
  const ski = `<div><h1>Ski week, 03/02 to 10/02/27</h1><p class="muted">This is what I understood. Nothing changes until you confirm.</p></div>
    <div class="me p-quote">Off skiing 3 to 10 Feb. Nothing during the day, small things in the evening are OK, client calls only if really urgent.</div>${skiRules}${talk('Tell me what to change')}
    <label class="toggle p-save"><input type="checkbox" checked>Save these rules as &quot;Ski trip&quot; for next time</label>
    <div class="row" data-from="fixed"><button class="btn primary" data-answer="Ski week is set. I follow these rules from 03/02.">Use these rules</button><button class="btn" data-answer="You are fully off from 03/02 to 10/02.">Leave it fully off</button></div>`;

  const ask = `<div><h1>This only fits during your time off</h1><p class="muted">Ski week, 03/02 to 10/02/27</p></div>
    ${decision({ q: 'Allow a call with Contoso on Fri 05/02, 15:00?', why: 'One hour with Marta about the March quote. The offer ends on Mon 08/02, before you are back. You said urgent client calls may ask.', options: [option('Allow this one'), option('Keep my time off', 'I draft a reply')], by: 'Decide by Wed 03/02. No answer means I keep your time off.' })}
    ${talk('Or say it another way')}`;

  const lisbonRules = rules([
    ['Moves with you', 'Morning brief at 07:00, work hours and runs, all in Lisbon time.'],
    ['Stays put', 'Calls with other people. Contoso at 10:00 at home is 09:00 in Lisbon.'],
    ['Mon 21 and Wed 23', 'Travel days. I plan 2 h at most.'],
    ['Getting around', 'On foot and by public transport. No bike.'],
    ['Waits for home', 'Fix the kitchen drawer, Tuesday run on your usual route.'],
  ]);
  const lisbon = `<div><h1>You're in Lisbon next week</h1><p class="muted">Your flights put you in Lisbon from Mon 21 to Wed 23/12. It is one hour behind home.</p></div>${lisbonRules}${talk('Tell me what to change')}
    <div class="row" data-from="fixed"><button class="btn primary" data-answer="Planning in Lisbon time, Mon 21 to Wed 23/12.">Plan in Lisbon time</button><button class="btn" data-answer="Keeping home time for the trip.">Keep home time</button></div>`;

  const VIEW = {
    'Ski week': [ski, preview('How it would look', [['Tue 02/02, before', BEFORE], ['A typical day off', SKI], ['Thu 11/02, back', BACK]])],
    'Asking during time off': [ask, preview('Where it falls', [['Thu 04/02', SKI], ['Fri 05/02', ASK], ['Sat 06/02', SKI]])],
    'Lisbon trip': [lisbon, preview('In Lisbon time', [['Mon 21/12', { blocked: [[7, 12]], events: [g(8, 10.75, 'Flight to Lisbon', 'home'), j(14, 15.5, 'Contoso, small fixes')] }], ['Tue 22/12', LISBON], ['Wed 23/12', { blocked: [[14, 18]], events: [fixed(7, 7.5, 'Morning brief'), j(9, 10.5, 'Reply to Northwind'), g(15, 17.75, 'Flight home', 'home')] }]])],
  };
  screen({
    id: 'time-off', group: 'Plan', name: 'Time off and trips', tab: 'Week',
    note: 'You describe it in your own words. I show the rules I understood and a typical day.',
    states: Object.keys(VIEW),
    desktop: state => `<div class="body full"><div class="p-split away"><div class="p-scroller p-main">${VIEW[state][0]}</div><div class="p-scroller">${VIEW[state][1]}</div></div></div>`,
    phone: state => `<div class="p-main">${VIEW[state][0]}</div>${VIEW[state][1]}`,
    // One tap answers: the question gives way to what happened, with Undo.
    ready(root, state) {
      const said = ['Contoso gets Friday 05/02, 15:00.', 'Your time off stays. A reply to Marta is drafted.'];
      root.onclick = event => {
        const b = event.target.closest('[data-answer], .opt'), undo = event.target.closest('[data-undo]');
        if (undo) return show('time-off', state);
        if (!b) return;
        const card = b.closest('.decision'), row = card || b.closest('.row'), text = b.dataset.answer || said[[...card.querySelectorAll('.opt')].indexOf(b)];
        setTimeout(() => { row.outerHTML = `<div class="p-notice" role="status">${icon('check')}<p class="grow">${text}</p><button class="btn sm" data-undo>${icon('undo')}Undo</button></div>`; }, card ? 520 : 0);
      };
    },
  });
})();
