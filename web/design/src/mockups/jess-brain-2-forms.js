// Jess: what you change in the Brain. Writing a file, a new page, and when a person can be reached.
(() => {
  const { FILES } = J.brain;
  const buttons = save => `<div class="row"><button class="btn primary">${save}</button><button class="btn">Leave it</button></div>`;
  const toggle = (text, on) => `<button class="btn sm ${on ? 'p-on' : ''}" aria-pressed="${on}">${text}</button>`;
  const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  const time = (label, value) => `<span class="field j-short"><input value="${value}" aria-label="${label}"></span>`;

  J.brain.write = f => `<div class="j-head"><div><p class="small muted">${f.path}</p><h1>${f.name}</h1></div></div>
    <div class="j-sec" data-from="fixed"><textarea class="d-write" rows="16" aria-label="${f.name}">${f.raw.replace(/^---[^]*?---\n/, '')}</textarea><p class="small muted">A line you write under Facts is something you said. [[Marta]] links to Marta's page.</p>${buttons('Save')}</div>`;
  J.brain.create = () => `<div class="j-head"><h1>New page</h1></div>
    <div class="j-sec j-read" data-from="fixed" style="gap:16px">${J.field('Name', '', 'Boiler prices')}<div class="j-sec" style="gap:4px"><span class="label">Kind</span>${J.seg(['Note', 'Person', 'Company', 'Project'], 'Note')}</div>
      <label class="j-sec" style="gap:4px"><span class="label">What you know</span><textarea class="d-write" rows="8" aria-label="What you know"></textarea></label>${buttons('Add')}</div>`;

  /* The hours on a person's page: a line, or the form that changes it. */
  const hours = open => J.section('When Marta can be reached', open
    ? `<div class="card" data-from="fixed"><div class="row">${DAYS.map((d, i) => toggle(d, i < 5)).join('')}</div><div class="row">${time('From', '09:00')}<span>to</span>${time('To', '12:00')}<span class="small muted">Lisbon time</span><button class="btn sm">Change</button></div><div><button class="btn sm">${icon('plus')}Other hours on some days</button></div><div class="row"><button class="btn">Save</button><button class="btn">Any time</button></div></div>`
    : J.from('setup', J.lines([J.line('Mon to Fri, 09:00 to 12:00', 'Lisbon time. You said so, 03/11/26', '<button class="btn sm" data-go="brain:A person\'s hours">Change</button>')])), 'I plan calls and meetings with Marta in these hours.');
  J.brain.person = open => `${J.from('jess', '<p>Your contact at Contoso since October. Decides on quotes together with Paul Berg.</p>', 'j-md')}${hours(open)}
    ${J.section('Last contact', J.from('setup', J.lines([J.line('Marta wrote to you', 'Email "Thursday", today 08:52'), J.line('You met', 'Contoso review, Thu 10/12'), J.line('You wrote to Marta', 'Email "Next quarter", 09/12/26')])) + `<div class="row">${J.link('Show 31 more')}</div>` + J.lines([J.line('Keep in touch', 'Off. With a rhythm, I remind you when it has been that long', '<button class="btn sm">Every 6 weeks</button><button class="btn sm">Another</button>', true)]))}
    ${J.section('Addresses', J.from('setup', J.lines([J.line('marta@contoso.example', 'You confirmed it, 20/10/26'), J.line('<span class="sure claimed">+351 555 0142</span>', 'An email from Marta says so, 10/12/26', '<button class="btn sm">Confirm</button><button class="btn sm">Delete</button>', true)])))}
    ${J.section('Facts', J.from('setup', J.lines([J.line('<span class="sure stated">Prefers email over calls</span>', 'You said so, 03/11/26'), J.line('<span class="sure inferred">Answers fastest before 10:00</span>', 'Worked out from 9 replies', '<button class="btn sm">Confirm</button><button class="btn sm">Delete</button>', true)])))}`;
  FILES.marta.page = J.brain.person(false);
})();
