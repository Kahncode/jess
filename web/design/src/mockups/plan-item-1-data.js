// Plan: what the pages show. One shape for a task, a project and a goal; a part that is missing is not drawn.
// { kind, parent, state, owner, facts, doc, docBy, progress, tasks, chart, habits, files, sources, jess, log }
(() => {
  const can = (days, text) => `<span>${text}</span><span class="p-can" aria-hidden="true">${['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((d, i) => `<i class="${days[i]}">${d}</i>`).join('')}</span>`;

  Plan.items = () => ({
    'Compare boiler quotes': {
      kind: 'task', parent: 'Home repairs', state: ['', 'Planned, moved three times'], owner: 'You',
      facts: [['When', 'Sat 19/12, 10:00'], ['Takes', '45 min. You said 30 min'], ['Can happen', can(['half', 'half', 'half', 'half', 'half', 'on', 'on'], 'Evenings and weekends')], ['Where', 'Home'], ['Priority', 'Medium'], ['Label', 'Home']],
      blocked: { by: [['Boiler access', 'waiting', 'on Mr. Brandt'], ['Ask for a second quote', 'done', 'Thu 10/12']], holds: [['Book the installer', '', 'Mon 04/01']] },
      docBy: 'Jess, Thu 10/12',
      doc: `Two quotes are in, and they are closer than they look: the first leaves out taking the old boiler away. <span class="sure claimed">The old one is from 2004</span>, so it needs replacing this winter.

        | | First quote | Second quote |
        | - | - | - |
        | Boiler and work | €4,850 | €5,300 |
        | Takes out the old one | No, €280 more | Yes |
        | Guarantee | 2 years | 5 years |
        | Earliest date | 11/01/27 | 25/01/27 |

        **First step:** decide whether the longer guarantee is worth €170.`,
      sources: [['mail', 'Quote from the second company', 'Email, 10/12/26'], ['file', 'quote-boiler-1.pdf', 'You uploaded it on 02/12/26']],
      jess: { next: [['Fri 18/12', 'Chase Mr. Brandt about access'], ['Sat 19/12, 09:45', 'Remind you, with both quotes open']] },
      log: [['Jess', 'today 08:02', 'This has moved three times. What is in the way?'], ['You', 'Sat 12/12', 'I don&#39;t know what a fair price is.'], ['Jess', 'Sat 12/12', 'Added what three neighbors paid, from the building&#39;s forum.'], ['Jess', 'Thu 10/12', 'The second quote arrived. I put the numbers in the table.']],
    },
    'Call the bank about the rate': {
      kind: 'task', parent: 'Personal', state: ['', 'Planned'], owner: 'You',
      facts: [['When', 'Today, 14:30'], ['Takes', '20 min'], ['Can happen', 'Weekdays, 09:00 to 16:00']],
      jess: { next: [['Today, 14:30', 'Remind you, with the number to call']] },
    },
    'Northwind workshop': {
      kind: 'project', parent: 'Work', state: ['active', 'In progress'], owner: 'You, with Jess',
      facts: [['Due', '14/01/27, the day of the workshop'], ['Room', '5 days'], ['This week', '4 h of 8 h'], ['Can happen', can(['on', 'on', 'on', 'on', 'on', '', ''], 'Work hours, mornings first')], ['Priority', 'High']],
      docBy: 'You and Jess, today 10:31',
      doc: 'A half-day workshop for 20 people on 14/01/27. The outline is done. Slides come next, then a run-through in the first week of January.\n\n- They want two breaks, not one\n- The room needs a second screen',
      progress: { part: 33, text: '3 of 9 tasks done, 14 h left', note: '2 tasks added this week. It still fits, with 5 days of room.' },
      tasks: [['Slides, first pass', 'Wed 16/12 09:00'], ['Slides, second pass', 'Thu 17/12 13:30'], ['Run-through', 'Tue 05/01']],
      files: [['file', 'Workshop plan', 'I keep this up to date. You commented twice'], ['file', 'Workshop slides', 'Made by Jess, 12 slides. Today 11:20'], ['link', 'Northwind shared folder', 'Google Drive. I can read it, not change it']],
      jess: { working: 'Finding three examples', next: [['Today, 14:00', 'Put the examples in the plan'], ['Fri 18/12', 'Ask Northwind about the room again'], ['Mon 04/01', 'Chase the list of guests']] },
      log: [['Jess', 'today 10:31', 'Found two of three examples. They are in the plan.'], ['You', 'today 10:30', 'Finished the outline.'], ['Jess', 'Mon 14/12', 'Added 2 tasks from the weekly call: handouts and the guest list.']],
    },
    'Run 10 km by June': {
      kind: 'goal', parent: 'Personal', state: ['done', 'On track'], owner: 'You', act: ['plus', 'Add a run'],
      facts: [['Measure', 'Longest run, in km'], ['Target', '10 km by 30/06/27'], ['How I know', 'You tell me in the weekly review'], ['Label', 'Health']],
      docBy: 'Jess, Sun 13/12',
      doc: '**6.5 km now, 10 km by June.** You need about 500 m more each month. You have added more than that since October.',
      chart: { points: [[0, 4], [3, 4.5], [5, 5.5], [8, 6], [10, 6.5]], target: 10, now: '6.5 now', goal: '10 km by June' },
      habits: [['Tuesday run', 'Every week, 40 min', 'Done 5 of the last 6'], ['Long run on Saturday', 'Every week, 60 min', 'Done 4 of the last 6']],
      jess: { next: [['Sun 20/12', 'Ask how far you ran']] },
      log: [['You', 'Sun 13/12', '6.5 km, slow but fine.'], ['Jess', 'Sun 29/11', 'Moved the midweek run from Thursday to Tuesday. Thursdays were missed four times.']],
    },
    'Save €6,000 in 2027': {
      kind: 'goal', parent: 'Personal', state: ['soon', 'Behind: €900, and €1,500 by now'], owner: 'You',
      facts: [['Measure', 'Saved this year, in euros'], ['Target', '€6,000 by 31/12/27'], ['How I know', 'I ask you each month'], ['Reviewed', 'In the goals review, every 3 months']],
      docBy: 'Jess, Tue 30/03',
      doc: '**€900 now, €6,000 by December.** At this pace you reach €3,600. It needs about €570 a month from April.',
      progress: { part: 15, text: '€900 of €6,000', note: 'A quarter of the year is gone. On pace would be €1,500.' },
      tasks: [['Compare savings accounts', '45 min'], ['Cancel the second phone plan', '15 min']],
      jess: { next: [['Fri 30/04', 'Ask how much you saved'], ['In the weekly review', 'Suggest one of these tasks first']] },
      log: [['You', 'Wed 31/03', '€300 again.']],
    },
    'Learn Portuguese': {
      kind: 'goal', parent: 'Personal', state: ['', 'No number yet'], owner: 'You',
      facts: [['By', '31/12/27']],
      measure: true,
      jess: { next: [] },
      log: [['You', 'Today, 10:38', 'Added from the Jess bar.']],
    },
    'Find three examples': {
      kind: 'task', parent: 'Northwind workshop', state: ['active', 'In progress'], owner: 'Jess',
      facts: [['Who', 'Jess'], ['Started', 'Today, 10:02'], ['Cost so far', '$0.09']],
      blocked: { by: [], holds: [['Slides, first pass', '', 'Wed 16/12']] },
      docBy: 'Jess, now',
      doc: 'Workshops of about 20 people that open with an exercise.\n\n- [A pricing game in pairs](#item), 15 min, needs cards\n- [Rewrite one bad page](#item), 20 min, needs laptops\n\nStill looking for one that works without any material.',
      sources: [['link', '14 pages read', 'Two used, with links in the notes']],
      jess: { working: 'Reading a page about warm-ups', next: [['Today, 14:00', 'Put all three in the workshop plan'], ['After that', 'Tell you in your evening wrap']] },
      log: [['Jess', 'today 10:31', 'Found two of three.'], ['You', 'today 10:00', 'Nothing that needs a projector.']],
    },
  });

  const t = (name, who, when, due = '', takes = '') => ({ name, who, when, due, takes });
  Plan.projects = () => [
    { name: 'Northwind workshop', due: 'Due 14/01/27', done: 3, total: 9, left: '14 h left', tasks: [
      t('Find three examples', 'Jess', 'Working now'), t('Slides, first pass', 'You', 'Wed 16/12 09:00', '17/12', '2 h 30'), t('Slides, second pass', 'You', 'Thu 17/12 13:30', '05/01', '2 h'), t('Book the room', 'Northwind', 'Chase Fri 18/12'), t('Invite the last guests', 'You', 'No time yet', '04/01', '20 min'), t('Run-through', 'You', 'Tue 05/01 09:00', '11/01', '1 h 30')] },
    { name: 'Contoso quote', due: 'Due 22/12', done: 1, total: 4, left: '4 h left', tasks: [
      t('Write the quote', 'You', 'Thu 17/12 10:30', '18/12', '1 h 30'), t('Invoice for November', 'Marta', 'Chase Thu 17/12'), t('Check the numbers together', 'Together', 'No time yet', '21/12', '1 h')] },
    { name: 'Northwind pricing page', done: 5, total: 6, left: '45 min left', tasks: [t('Review the pricing page', 'You', 'Today 11:00', '', '45 min')] },
    { name: 'Home repairs', ongoing: '2 done this month', tasks: [
      t('Compare boiler quotes', 'You', 'Sat 19/12 10:00', '', '45 min'), t('Boiler access', 'Mr. Brandt', 'Chase Fri 18/12'), t('Book the installer', 'You', 'Mon 04/01', '', '15 min'), t('Fix the kitchen drawer', 'You', 'No time yet', '', '30 min')] },
    { name: 'Lisbon trip', due: '21 to 23/12', done: 4, total: 6, left: '25 min left', tasks: [t('Packing list', 'You', 'Fri 18/12 19:00', '20/12', '20 min'), t('Ask Tom to water the plants', 'You', 'No time yet', '20/12', '5 min')] },
    { name: 'Ski week', due: '03/02 to 10/02/27', done: 2, total: 6, left: '2 h left', tasks: [t('Rent the skis', 'Jess', 'Working now'), t('Book the train', 'You', 'Today 16:00', '', '10 min'), t('Check the travel insurance', 'Jess', 'Mon 11/01'), t('Pack', 'You', 'Tue 02/02 18:00', '02/02', '1 h')] },
    { name: 'Taxes 2026', due: 'Due 31/05/27', done: 0, total: 5, left: '6 h left', tasks: [t('Collect receipts', 'Jess', 'Every month'), t('Ask the bank for the yearly statement', 'Jess', 'Mon 04/01'), t('List what changed this year', 'You', 'No time yet', '', '30 min'), t('Fill in the form', 'Together', 'No time yet', '30/04', '3 h'), t('Send it in', 'You', 'No time yet', '31/05', '15 min')] },
    { name: 'On its own', ongoing: '9 done this month', tasks: [t('Call the bank about the rate', 'You', 'Today 14:30', '', '20 min'), t('Pick up the parcel', 'You', 'Today 17:11', '', '10 min'), t('Buy a lamp for the desk', 'You', 'No time yet', '', '20 min')] },
  ];

  /** The page of any row: its own data when there is more, else only what the row knows. */
  Plan.find = (name, store) => {
    if (store[name]) return store[name];
    const p = Plan.projects().find(x => x.tasks.some(r => r.name === name));
    const r = p ? p.tasks.find(x => x.name === name) : { who: 'You', when: 'No time yet' };
    const waits = /Chase/.test(r.when), working = /Working/.test(r.when), unplanned = /No time/.test(r.when);
    const facts = [['When', waits ? 'When they answer' : r.when], r.takes && ['Takes', r.takes], r.due && ['Due', r.due], ['Who', r.who]].filter(Boolean);
    const next = waits ? [[r.when.replace('Chase ', ''), `Chase ${r.who}`]] : r.who === 'Jess' ? [[working ? 'When it is done' : r.when, working ? 'Tell you in your evening wrap' : 'Do it, then tell you']] : [];
    const state = waits ? ['', 'Waiting'] : working ? ['active', 'In progress'] : ['', unplanned ? 'Not planned' : 'Planned'];
    store[name] = { kind: 'task', parent: p ? p.name : 'Personal', state, owner: r.who, facts, jess: { next, working: working ? 'On it since 10:31' : '' } };
    return store[name];
  };
})();
