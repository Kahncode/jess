// Plan: repeating and reminding. The Repeat and Remind me forms, a page's past and next times, moving one of them.
(() => {
  const field = (label, value, short) => `<label class="p-field ${short ? 'short' : ''}"><span class="label">${label}</span><span class="field"><input value="${value}"></span></label>`;
  const pick = (label, value) => `<label class="p-field">${label ? `<span class="label">${label}</span>` : ''}<button class="btn">${value}${icon('down')}</button></label>`;
  const seg = (options, on) => `<div class="row"><span class="seg">${options.map(([name, more]) => `<button ${name === on ? 'aria-pressed="true"' : `aria-pressed="false" data-more="${more}"`}>${name}</button>`).join('')}</span></div>`;
  const buttons = (yes, act) => `<div class="row"><button class="btn" data-more="${act}">${icon(yes === 'Remind me' ? 'bell' : 'repeat')}${yes}</button><button class="btn" data-more="close">Leave it</button></div>`;
  const kinds = on => seg([['On a schedule', 'repeat'], ['After I last did it', 'repeat-after']], on);

  /** Repeat: on a schedule, or some time after it was last done (D55). A schedule says what a missed one does (D56). */
  Plan.repeatForm = (it, skip) => `<div class="card" data-from="fixed"><h3>Repeat</h3>${kinds('On a schedule')}
    <div class="row p-fields">${field('Every', '2', true)}${pick('', 'years')}${field('From', '14/12/24', true)}</div>
    <div class="p-field"><span class="label">If one is missed</span>${seg([['Still needed', 'repeat'], ['Skip it', 'repeat-skip']], skip ? 'Skip it' : 'Still needed')}<span class="small muted">${skip ? 'When the next one comes, a missed one is skipped.' : 'It stays, marked late, until you do it. The next one keeps its date.'}</span></div>
    <p class="small muted">Next: Mon 14/12/26, then 14/12/28. Times are where you are. <button class="d-link">Use one time zone</button></p>${buttons('Repeat', 'repeating')}</div>`;
  Plan.repeatAfter = it => `<div class="card" data-from="fixed"><h3>Repeat</h3>${kinds('After I last did it')}
    <div class="row p-fields">${field('Every', '12', true)}${pick('', 'months')}<span class="p-unit muted">after you last did it</span></div>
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
    reminding: "I'll remind you Thu 17/12 at 14:30", 'reminding-when': "I'll remind you when Book the room is done, or Fri 18/12 at the latest",
    'moved-one': 'This one moved to Sat 19/12 10:00. The others stay', 'skipped-one': 'Skipped Sun 20/12. Next: Sun 27/12',
  };
  Plan.repeatForms = { repeat: Plan.repeatForm, 'repeat-skip': it => Plan.repeatForm(it, true), 'repeat-after': Plan.repeatAfter, remind: Plan.remindForm, 'remind-when': Plan.remindWhen, 'move-one': Plan.moveOne };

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
