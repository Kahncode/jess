// Jess: Activity. What Jess did, newest first, beside the open entry: why it was allowed, what it cost, how to undo it.
(() => {
  const alone = J.link('Change that', 'settings:What I can do alone');
  const E = [
    { day: 'Today', id: 'dropped', who: 'You', t: '10:20', name: 'You dropped "Compare phone plans"', sub: 'Personal', space: 'Personal', acts: ['Undo'], made: [['Compare phone plans', 'With its 2 subtasks']], work: [] },
    { day: 'Yesterday', id: 'regrouped', who: 'You', t: '17:40', name: 'You moved 8 tasks to Home repairs', sub: 'Personal', space: 'Personal', changed: 'You changed 2 of these later, so this can\'t be undone as a whole.', acts: [], made: [['Fix the kitchen drawer', 'Changed today 09:15'], ['Book the installer', 'Changed yesterday 18:20'], ['6 more', 'As you left them']], work: [] },
    { day: 'Today', id: 'tasks', t: '10:32', name: 'Added 4 tasks from your Northwind notes', sub: 'Work', space: 'Work', why: `You let me add tasks from your own notes. ${alone}`, cost: '$0.02', acts: ['Undo all 4', 'Open the note'],
      made: [['Book the room for the workshop', 'Northwind workshop'], ['Ask for the list of attendees', 'Northwind workshop'], ['Order the printed handouts', 'Northwind workshop'], ['Check the second price tier', 'Northwind pricing page']],
      work: [['Read your note', '10:31 · 1 page'], ['Compared it with 23 open tasks', '2 were already there, so I left them out'], ['Added the other 4', 'Each links back to its line in the note']] },
    { day: 'Today', id: 'draft', t: '09:50', name: 'Drafted a reply to Marta', sub: 'Work · not sent', space: 'Work', why: `You let me draft replies. Sending asks you. ${alone}`, cost: '$0.02', acts: ['Open the draft', 'Delete the draft'], made: [['"Thursday 09:00 works. I will bring the revised quote."', 'In your Gmail drafts']], work: [['Read the thread', '3 emails'], ['Checked Thursday', 'Free until 10:30']] },
    { day: 'Today', id: 'mended', t: '09:31', name: 'Changed how I write quotes', sub: 'A skill · you corrected me twice', space: 'Work', why: 'You said twice that my quotes were too long, so I changed how I write them. It is in use.', cost: '$0.03', acts: ['Undo', 'Open the skill'], made: [['Before', 'Three options, with a paragraph each'], ['Now', 'One price. An option only when they asked']], work: [['Read the skill and your two corrections', ''], ['Tried it on its example', 'Passed']] },
    { day: 'Today', id: 'filed', t: '09:12', name: 'Archived 3 emails that need nothing', sub: 'Personal', space: 'Personal', why: `You let me archive newsletters and receipts. ${alone}`, cost: '$0.01', acts: ['Undo all 3'], made: [['Your parcel is being packed', 'Receipts'], ['Two newsletters', 'Reading']], work: [['Sorted 3 new emails', 'Two matched a rule, so only one needed a model']] },
    { day: 'Today', id: 'brief', t: '07:00', name: 'Wrote your morning brief', sub: 'Work and Personal', space: 'Both', why: 'It is one of your routines, every day at 07:00.', cost: '$0.06', acts: ['Open the brief'], made: [], work: [['Read 5 calendars, 41 open tasks and 12 emails', ''], ['Wrote the brief', '9 lines']] },
    { day: 'Today', id: 'slack', t: '06:10', name: "Couldn't read Slack for Contoso", sub: 'Work · tried 4 times since', space: 'Work', failed: true, why: 'You asked me to read their channels every hour.', cost: '$0', acts: [], made: [], work: [['06:10, 06:25, 07:10 and 10:10', 'Slack gave the same answer each time']] },
    { day: 'Yesterday', id: 'wrap', t: '18:05', name: 'Wrapped up the day', sub: '5 done, 1 moved', space: 'Both', why: 'It is one of your routines, every day at 18:00.', cost: '$0.05', acts: ['Open the wrap'], made: [['Call the plumber', 'Moved to today']], work: [['Compared the plan with what was ticked', '']] },
    { day: 'Yesterday', id: 'no', t: '16:40', name: 'Stopped because you declined the email', sub: 'Personal · the draft is saved', space: 'Personal', why: 'You said no at 16:40, so I did nothing more.', cost: '$0.03', acts: ['Open the draft'], made: [], work: [['Wrote an email to the hotel', 'Never sent']] },
    { day: 'Yesterday', id: 'moved', t: '11:02', name: 'Moved 2 tasks after a new meeting', sub: 'Work', space: 'Work', why: `You let me move planned tasks. ${alone}`, cost: '$0', acts: ['Undo both'], made: [['Northwind notes', 'From 11:00 to 08:30'], ['Pricing page', 'From 11:30 to 14:00']], work: [['A meeting appeared at 11:30', 'Planned the rest of the day again']] },
  ];
  const FAILED = '<span class="row small"><span class="dot failed"></span>Failed</span>';
  const act = text => `<button class="btn">${text.startsWith('Undo') ? icon('undo') : ''}${text}</button>`;
  const trouble = '<p class="j-read">The sign-in has expired. Contoso\'s messages since yesterday 18:00 are missing from your brief. Nothing else is affected.</p><dl class="j-facts"><dt>Next try</dt><dd class="num">14:10</dd><dt>Alerts</dt><dd>One, at 07:00. I remind you tomorrow if it lasts.</dd></dl>';
  const why = e => (e.who === 'You' ? '' : `<dl class="j-facts one" data-from="fixed"><dt class="small">Why I could</dt><dd>${e.why}</dd><dt class="small">Cost</dt><dd class="num">${e.cost}</dd></dl>`);
  const pane = e => `<div><h2>${e.name}</h2><p class="muted">${e.day} ${e.t}</p></div>
    <div class="row" data-from="fixed">${e.failed ? '<button class="btn primary" data-go="settings:Connections">Reconnect Slack</button>' : e.changed ? `<div class="j-say"><b>Changed since</b><p>${e.changed}</p></div>` : e.acts.map(act).join('')}</div>
    <div class="j-aside"><div class="j-page">${e.failed ? trouble : ''}${e.made.length ? J.from('setup', J.lines(e.made.map(m => J.line(...m)))) : ''}
      ${e.work.length ? J.section('How I did it', J.from('setup', J.lines(e.work.map(w => J.line(...w))))) : ''}</div>
    ${why(e)}</div>`;

  const filters = who => `<div class="j-filters" data-from="fixed"><span class="seg">${['Jess', 'You'].map(w => `<button data-filter="who:${w}" aria-pressed="${w === who}">${w}</button>`).join('')}</span><span class="seg">${['All', 'Work', 'Personal'].map((s, i) => `<button data-filter="space:${i ? s : ''}" aria-pressed="${!i}">${s}</button>`).join('')}</span><button class="j-pick" data-filter="failed:yes" aria-pressed="false">Only failures</button></div>`;
  const rowOf = (e, on) => J.row({ ...e, right: e.failed ? FAILED : e.t, attrs: `data-space="${e.space}" data-failed="${e.failed ? 'yes' : 'no'}" data-who="${e.who || 'Jess'}"` }, on);
  const list = (on, who) => `${filters(who)}${['Today', 'Yesterday'].map(d => `<div class="j-group" data-from="setup"><span class="label">${d}</span>${E.filter(e => e.day === d).map(e => rowOf(e, on)).join('')}</div>`).join('')}<p class="muted j-none" style="padding:0 10px" hidden>Nothing matches.</p>`;
  const items = Object.fromEntries(E.map(e => [e.id, pane(e)]));
  const whole = (on, who = 'Jess') => `<div class="j-screen"><div class="j-top"><h1 class="grow">Activity</h1><div class="field" style="width:280px;height:36px">${icon('search')}<input aria-label="Search activity" placeholder="Search"></div></div>${J.panes({ list: list(on, who), items, on, back: 'Activity' })}</div>`;
  const ON = { List: 'tasks', Failed: 'slack', 'What you did': 'dropped', 'Changed since': 'regrouped' }, WHO = { 'What you did': 'You', 'Changed since': 'You' };
  const by = (title, rows) => J.section(title, J.from('setup', J.lines(rows.map(([name, value]) => J.line(name, '', `<span class="num">${value}</span>`)))));
  const spent = `<div class="j-page">${J.back('Activity', 'activity:List')}<div><h1>Model and search costs</h1><p class="muted num">$13.00 of $20 in December</p></div>
    ${by('Cost by use', [['Conversations', '$6.40'], ['Sort new mail', '$2.20'], ['Northwind workshop', '$1.90'], ['Morning brief', '$1.50'], ['Everything else', '$1.00']])}
    ${by('Cost by space', [['Work', '$8.40'], ['Personal', '$4.60']])}
    ${by('Cost by model or service', [['Cedar Large', '$9.20'], ['Cedar Small', '$2.10'], ['Other models', '$1.70']])}
    <p class="small muted">The limits are in ${J.link('Tools and models', 'settings:Tools and models')}.</p></div>`;
  screen({
    id: 'activity', group: 'Jess', name: 'Activity', tab: null,
    note: 'Everything Jess did, why it was allowed, what it cost and how to undo it. What you did yourself is one filter away.',
    states: ['List', 'Failed', 'What you did', 'Changed since', 'Model and search costs'],
    desktop: state => (state === 'Model and search costs' ? `<div class="body narrow">${spent}</div>` : `<div class="body full">${whole(ON[state], WHO[state])}</div>`),
    phone: state => (state === 'Model and search costs' ? spent : whole(['List', 'What you did'].includes(state) ? '' : ON[state], WHO[state])),
    ready: root => root.querySelectorAll('[data-panes]').forEach(J.applyFilters),
  });
})();
