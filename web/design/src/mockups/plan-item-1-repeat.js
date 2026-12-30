// Plan: repeating and reminding. The Repeat and Remind me forms, a page's past and next times, moving one of them.
(() => {
  const field = (label, value, short) => `<label class="p-field ${short ? 'short' : ''}"><span class="label">${label}</span><span class="field"><input value="${value}"></span></label>`;
  const pick = (label, value) => `<label class="p-field">${label ? `<span class="label">${label}</span>` : ''}<button class="btn">${value}${icon('down')}</button></label>`;
  const seg = (options, on) => `<div class="row"><span class="seg">${options.map(([name, more]) => `<button ${name === on ? 'aria-pressed="true"' : `aria-pressed="false" data-more="${more}"`}>${name}</button>`).join('')}</span></div>`;
  const buttons = (yes, act) => `<div class="row"><button class="btn" data-more="${act}">${icon(yes === 'Remind me' ? 'bell' : 'repeat')}${yes}</button><button class="btn" data-more="close">Leave it</button></div>`;
  const kinds = on => seg([['On a schedule', 'repeat'], ['After I last did it', 'repeat-after']], on);

  /** Repeat: on a schedule, or some time after it was last done (D55). A schedule says what a missed one does (D56). */
  Plan.repeatForm = (it, skip) => `<div class="card" data-from="fixed"><h3>Repeat</h3>${kinds('On a schedule')}
    <div class="row p-fields">${field('Every', '2', true)}${pick('', 'years')}${field('From', '14/12/24', true)}</div>${links('Choose the months and days', 'Set a time', 'Set when it ends')}
    <div class="p-field"><span class="label">If one is missed</span>${seg([['Still needed', 'repeat'], ['Skip it', 'repeat-skip']], skip ? 'Skip it' : 'Still needed')}<span class="small muted">${skip ? 'When the next one comes, a missed one is skipped.' : 'It stays, marked late, until you do it. The next one keeps its date.'}</span></div>
    <p class="small muted">Next: Mon 14/12/26, then 14/12/28. Times are where you are. <button class="d-link">Use one time zone</button></p>${buttons('Repeat', 'repeating')}</div>`;

  /** What is rarer, each asked for from a line of links: the days, the months, a time, when it ends. */
  const links = (...names) => `<p class="small row">${names.map(name => `<button class="d-link">${name}</button>`).join('')}</p>`;
  const toggles = (label, names, on, css = 'row') => `<div class="p-field">${label ? `<span class="label">${label}</span>` : ''}<div class="${css}">${names.map(n => `<button class="btn sm ${on.includes(n) ? 'p-on' : ''}" aria-pressed="${on.includes(n)}">${n}</button>`).join('')}</div></div>`;
  const plain = (names, on) => `<span class="seg">${names.map(name => `<button aria-pressed="${name === on}">${name}</button>`).join('')}</span>`;
  const month = on => `<div class="row">${plain(['Days of the month', 'A day of the week'], on)}</div>`;
  const chosen = (every, unit, parts, next, act, at, missed = 'It stays, marked late, until you do it. The next one keeps its date.') => `<div class="card" data-from="fixed"><h3>Repeat</h3>${kinds('On a schedule')}
    <div class="row p-fields">${field('Every', every, true)}${pick('', unit)}${field('From', '17/12/26', true)}${at ? field('At', at, true) : ''}</div>${parts}
    <div class="p-field"><span class="label">If one is missed</span><div class="row">${plain(['Still needed', 'Skip it'], 'Still needed')}</div><span class="small muted">${missed}</span></div>
    <p class="small muted">Next: ${next}. Times are where you are. <button class="d-link">Use one time zone</button></p>${buttons('Repeat', act)}</div>`;
  const WEEK = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const DATES = [...Array.from({ length: 31 }, (_, i) => String(i + 1)), 'The last day'];
  const ends = `<div class="p-field"><span class="label">Ends</span><div class="row p-fields">${plain(['Never', 'On a date', 'After some times'], 'After some times')}${field('Times', '10', true)}</div></div>`;
  Plan.repeatWeek = () => chosen('1', 'weeks', toggles('On', WEEK, WEEK.slice(0, 5)) + links('Only the day it starts on', 'Add a time', 'Every few hours', 'No set time', 'Set when it ends'), 'Thu 17/12, then Fri 18/12', 'repeating-week', '18:00');
  // Several times a day, one by one or every few hours (D189)
  const each = n => `Each one stays, marked late, until you do it: after a missed day, there are ${n} to do.`;
  Plan.repeatTimes = () => chosen('1', 'days', `<div class="row p-fields">${field('And at', '20:00', true)}<button class="btn sm">Remove</button></div>` + links('Add a time', 'Every few hours', 'No set time', 'Set when it ends'), 'Thu 17/12, 20:00, then Fri 18/12, 08:00', 'repeating-times', '08:00', each(2));
  Plan.repeatHours = () => chosen('1', 'days', `<div class="row p-fields">${field('Hours apart', '3', true)}${field('First at', '09:00', true)}${field('Last by', '18:00', true)}</div><p class="small muted">At 09:00, 12:00, 15:00 and 18:00.</p>` + links('Choose each time', 'No set time', 'Set when it ends'), 'Thu 17/12, 12:00, then Thu 17/12, 15:00', 'repeating-hours', '', each(4));
  Plan.repeatEnds = () => chosen('2', 'weeks', toggles('On', WEEK, ['Tue', 'Thu']) + ends + links('Monday to Friday', 'Only the day it starts on', 'Set a time'), 'Thu 17/12, then Tue 29/12', 'repeating-ends');
  Plan.repeatMonth = () => chosen('1', 'months', month('Days of the month') + toggles('', DATES, ['The last day'], 'p-dates') + links('Only the day it starts on', 'Set a time', 'Set when it ends'), 'Thu 31/12, then 31/01/27', 'repeating-month');
  Plan.repeatYear = () => chosen('1', 'years', toggles('In', MONTHS, ['March', 'September']) + month('A day of the week') + `<div class="row p-fields">${pick('', 'The first')}${pick('', 'Monday')}</div>` + links('Only the day it starts on', 'Set a time', 'Set when it ends'), '01/03/27, then 06/09/27', 'repeating-year');
  Plan.repeatAfter = it => `<div class="card" data-from="fixed"><h3>Repeat</h3>${kinds('After I last did it')}
    <div class="row p-fields">${field('Every', '12', true)}${pick('', 'months')}<span class="p-unit muted">after you last did it</span></div>${links('Set a time')}
    <p class="small muted">Last done 05/10/26, so the next is about 05/10/27. There is only ever one: the next counts from the day you tick it.</p>${buttons('Repeat', 'repeating-after')}</div>`;

  /** Remind me: at a time, or when something happens, with a latest date. */
  const when = on => seg([['At a time', 'remind'], ['When something happens', 'remind-when']], on);
  Plan.remindForm = it => `<div class="card" data-from="fixed"><h3>Remind me</h3>${when('At a time')}
    <div class="row">${['Tomorrow 09:00', 'In an hour', 'A day before it\'s due'].map(t => `<button class="btn sm">${t}</button>`).join('')}</div>
    <div class="row p-fields">${field('Day', '17/12/26', true)}${field('Time', '14:30', true)}</div><p class="small muted">It comes in your Inbox, even if I was offline at that time.</p>${buttons('Remind me', 'reminding')}</div>`;
  Plan.remindWhen = it => `<div class="card" data-from="fixed"><h3>Remind me</h3>${when('When something happens')}
    <div class="row p-fields">${pick('When', 'Book the room is done')}${field('Or at the latest', '18/12/26', true)}</div><p class="small muted">Whichever comes first. It comes in your Inbox.</p>${buttons('Remind me', 'reminding-when')}</div>`;

  /** Moving one time: the others keep their dates. */
  Plan.moveOne = it => `<div class="card" data-from="fixed"><h3>Move this one</h3><p class="muted">Sun 20/12, 10:00. The others stay on Sundays.</p>
    <div class="row p-fields">${field('Day', '19/12/26', true)}${field('Time', '10:00', true)}</div><div class="row"><button class="btn" data-more="moved-one">${icon('cal')}Move it</button><button class="btn" data-more="close">Leave it</button></div></div>`;

  Plan.repeatLines = {
    repeating: "Every 2 years, from 14/12/24. Next: 14/12/28. If it's missed, it stays until done.", 'repeating-after': 'Every 12 months after you last did it. Next: about 05/10/27.',
    'repeating-week': "Every weekday at 18:00. Next: Thu 17/12. If it's missed, it stays until done.", 'repeating-ends': "Every 2 weeks on Tuesday and Thursday, 10 times. Next: Thu 17/12. If it's missed, it stays until done.",
    'repeating-times': "Every day at 08:00 and 20:00. Next: Thu 17/12, 20:00. If it's missed, it stays until done.", 'repeating-hours': "Every day, every 3 hours from 09:00 to 18:00. Next: Thu 17/12, 12:00. If it's missed, it stays until done.",
    'repeating-month': "The last day of each month. Next: Thu 31/12. If it's missed, it stays until done.", 'repeating-year': "The first Monday of March and September. Next: 01/03/27. If it's missed, it stays until done.",
    reminding: "I'll remind you Thu 17/12 at 14:30", 'reminding-when': "I'll remind you when Book the room is done, or Fri 18/12 at the latest",
    'moved-one': 'This one moved to Sat 19/12 10:00. The others stay', 'skipped-one': 'Skipped Sun 20/12, 10:00. Next: Sun 27/12, 10:00',
  };
  Plan.repeatForms = { repeat: Plan.repeatForm, 'repeat-skip': it => Plan.repeatForm(it, true), 'repeat-after': Plan.repeatAfter, 'repeat-week': Plan.repeatWeek, 'repeat-ends': Plan.repeatEnds, 'repeat-times': Plan.repeatTimes, 'repeat-hours': Plan.repeatHours, 'repeat-month': Plan.repeatMonth, 'repeat-year': Plan.repeatYear, remind: Plan.remindForm, 'remind-when': Plan.remindWhen, 'move-one': Plan.moveOne };

  /** The past and next times of a repeating item: [when, what, open]. Open ones can be moved or skipped alone. */
  Plan.times = it => {
    if (!it.times) return '';
    const act = open => (open ? `<span class="row"><button class="btn sm" data-more="move-one">Move this one</button><button class="btn sm" data-more="skipped-one">Skip this one</button></span>` : '');
    const note = what => (/^Late/.test(what) ? `<span class="row small"><span class="dot soon"></span>${what}</span>` : `<span class="small muted">${what}</span>`);
    const rows = it.times.map(([at, what, open]) => `<div class="p-next"><span><span class="num">${at}</span><br>${note(what)}</span>${act(open)}</div>`).join('');
    return `<section class="p-section" data-from="setup"><div class="row"><h2 class="grow">Times</h2><span class="small muted">${it.repeats}</span></div><div>${rows}</div></section>`;
  };

  const base = Plan.items;
  Plan.items = () => ({
    ...base(),
    'Car inspection': {
      kind: 'task', parent: 'Personal', state: ['soon', 'Late since Mon 14/12. Still needed'], owner: 'You', repeats: 'Every 2 years',
      facts: [['Repeats', 'Every 2 years, from 14/12/24'], ['If missed', 'Still needed'], ['Takes', '1 h'], ['Where', 'Inspection centre, Rue Haute <span class="small muted">Google Maps</span>']],
      times: [['Mon 14/12/26', 'Late. It stays until you do it', true], ['14/12/28', 'The next one, on its own date', true], ['14/12/24', 'Done on 20/12/24']],
      jess: { next: [['Today, 18:00', 'Remind you, with the centre\'s hours']] },
      log: [['You', 'Mon 14/12', 'Booked for Saturday, they had nothing sooner.']],
    },
    'Oil change': {
      kind: 'task', parent: 'Personal', state: ['', 'Next about 05/10/27'], owner: 'You', repeats: '12 months after the last',
      facts: [['Repeats', '12 months after you last did it'], ['Last done', '05/10/26'], ['Takes', '1 h 30'], ['Where', 'The garage']],
      times: [['About 05/10/27', 'Counted from 05/10/26'], ['05/10/26', 'Done, 3 months after it was due'], ['08/07/25', 'Done']],
      jess: { next: [['28/09/27', 'Remind you, a week before']] },
    },
    'Water the plants': {
      kind: 'task', parent: 'Home repairs', state: ['', 'Sun 20/12, 10:00'], owner: 'You', repeats: 'Every Sunday',
      facts: [['Repeats', 'Every Sunday at 10:00'], ['If missed', 'Skipped'], ['Takes', '10 min'], ['Label', 'Home']],
      times: [['Sun 20/12, 10:00', 'Next', true], ['Sun 27/12, 10:00', '', true], ['Sun 13/12', 'Missed'], ['Sun 06/12', 'Done']],
      jess: { next: [] },
    },
  });
})();
