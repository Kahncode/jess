// Set up: You, and Spaces, two pages of Settings. Labels have no Add: one exists as soon as a task uses it.
(() => {
  const zone = `<label class="j-sec" style="gap:4px"><span class="label">Home time zone</span><select class="field k-region"><option>Central European Time</option><option>Western European Time</option></select></label>`;
  const you = J.section('About you', `<div class="j-sec" style="gap:12px" data-from="setup">${J.field('Name', 'Alex')}${J.field('Home address', '12 Example Street, Exampletown')}${zone}</div><div><button class="btn">Save</button></div>`, 'Your address tells me how long it takes to get places.');

  const space = (name, holds, files) => J.line(name, `${holds}<br>Files are kept in ${files}`, `<button class="btn sm">${icon('file')}Files</button><button class="btn sm">${icon('edit')}Rename</button><button class="btn sm" data-go="settings:Remove a space">Remove</button>`, true);
  const removing = `<div class="card decision" data-from="fixed"><div><h3>Move what is in Work first</h3><p class="muted">Work holds 23 tasks, 3 projects and 3 connections. A space can be removed only when it's empty.</p></div><div class="row"><button class="btn" data-go="settings:Spaces">${icon('folder')}Move it all to Personal</button><button class="btn" data-go="settings:Spaces">Leave it</button></div></div>`;
  const add = (label, placeholder) => `<div class="add"><div class="field"><input aria-label="${label}" placeholder="${placeholder}"></div><button class="btn">Add</button></div>`;
  const spaces = open => J.section('Your spaces', `${J.from('setup', J.lines([space('Work', '23 tasks, 3 projects, 3 connections', 'Google Drive, work account'), open ? removing : '', space('Personal', '18 tasks, 5 projects, 1 connection', 'Jess')]))}${add('Add a space', 'Name of a new space')}`, 'Each keeps its own accounts and rules. I plan them together.');

  const label = (name, count) => J.line(name, '', `<span class="small muted num">${count}</span><button class="btn sm p-square" aria-label="Rename ${name}">${icon('edit')}</button><button class="btn sm p-square" aria-label="Remove ${name}">${icon('trash')}</button>`);
  const labels = J.section('Labels', `${J.from('setup', J.lines([label('Home', 6), label('Health', 4), label('Family', 2), label('Money', 5)]))}<p class="small muted">Removing a label leaves its tasks where they are.</p>`, 'Add one on any task, or ask me. I label what I add, and suggest a new one when none of yours fits.');
  const setup = J.section('Setup', J.from('setup', J.lines([J.line('Backups', 'You skipped this one', '<button class="btn sm">Set up</button>'), J.line('Everything else is done', '', J.link('Go through it again', 'onboarding:About you'))])));

  const page = open => `<div class="j-two">${spaces(open)}${labels}</div>`;
  J.pages.You = () => `<div class="j-two">${you}${setup}</div>`;
  J.pages.Spaces = () => page(false);
  J.pages['Remove a space'] = () => page(true);
})();
