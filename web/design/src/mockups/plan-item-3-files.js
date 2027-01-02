// Plan: a project's files (D221). Kept in Drive or in Jess; the project's page looks the same.
(() => {
  const PLAN = `The workshop is for 20 people on 14/01/27, from 09:00 to 13:00.

    ## Morning

    - 09:00 Opening exercise, in pairs, 25 min
    - 09:30 What a good page does, 40 min
    - 10:15 First break

    ## To decide

    Whether the second exercise needs laptops. <span style="background:var(--accent-soft)">The room has 12 seats with power.</span>`;
  const version = (who, when, what, on) => J.line(who, `${when}. ${what}`, on ? '<span class="small muted">This one</span>' : '<button class="btn sm">Look</button><button class="btn sm">Bring back</button>');
  const head = (name, sub, acts) => `<div data-from="fixed">${J.back('Northwind workshop', 'item:Project')}<h1>${name}</h1><p class="small muted">${sub}</p>${acts ? `<div class="row" style="margin-top:12px">${acts}</div>` : ''}</div>`;
  const versions = rows => J.section('Versions', J.from('setup', J.lines(rows)));
  const text = `<div class="j-two" style="grid-template-columns:minmax(0,1.6fr) minmax(0,1fr)"><div data-from="jess">${Md.shown(PLAN)}<p><button class="btn sm">${icon('chat')}Talk about this passage</button></p></div>${versions([version('Jess', 'Today 10:31', 'Added two examples', true), version('You', 'Mon 14/12', 'Two breaks, not one'), version('Jess', 'Fri 11/12', 'First version')])}</div>`;
  const slide = (n, title) => `<div class="card" style="aspect-ratio:16/9;align-content:center;text-align:center" data-from="jess"><span class="small muted num">${n}</span><b>${title}</b></div>`;
  const deck = `<div class="j-two" style="grid-template-columns:minmax(0,1.6fr) minmax(0,1fr)"><div class="j-two" style="gap:16px">${slide(1, 'What a good page does')}${slide(2, 'Try it: explain my project')}${slide(3, 'Three pages, side by side')}${slide(4, 'What would stop you?')}</div>${versions([version('Jess', 'Today 11:20', 'Slides 2 and 4 changed: shorter titles', true), version('You', 'Today 09:05', 'A new version you added'), version('Jess', 'Mon 14/12', 'First version')])}</div>`;
  const place = `<div class="card" data-from="fixed"><h3>Where should files of Northwind workshop be?</h3><div class="opts"><button class="opt" aria-pressed="true"><i></i><span>In Google Drive, work account<br><span class="small muted">Open and change them there. In a folder I make, "Jess / Northwind workshop"</span></span></button><button class="opt" aria-pressed="false"><i></i><span>In Jess<br><span class="small muted">Kept on your server, with every version</span></span></button></div><label class="allow"><input type="checkbox" checked>Move the 2 files there are</label><div class="row"><button class="btn">Save</button><button class="btn">Leave it</button></div><p class="small muted">Work uses Google Drive unless a project says otherwise. Change that in ${J.link('Spaces', 'settings:Spaces')}.</p></div>`;
  const VIEWS = {
    'A text in Jess': head('Workshop plan', 'In Jess. I keep this up to date', `<button class="btn">${icon('edit')}Edit</button><button class="btn p-square" aria-label="Download">${icon('download')}</button><button class="btn p-square" aria-label="More">${icon('more')}</button>`) + text,
    'Slides in Jess': head('Workshop slides.pptx', 'In Jess. 12 slides, made by Jess', `<button class="btn">${icon('download')}Download</button><button class="btn">Add a new version</button><button class="btn p-square" aria-label="More">${icon('more')}</button>`) + deck,
    'Where files are kept': head('Files', 'Northwind workshop', '') + place,
  };
  const view = state => `<div class="col" style="gap:24px">${VIEWS[state]}</div>`;
  screen({ id: 'file', group: 'Plan', name: 'A file of a project', tab: 'Projects', note: 'A file kept in Jess opens here. One kept in Drive opens in Drive.', states: Object.keys(VIEWS), desktop: state => `<div class="body narrow" style="max-width:1100px">${view(state)}</div>`, phone: state => view(state).replaceAll(/ style="grid-template-columns:[^"]*"/g, ''), ready: root => J.fillChosen(root) });
})();
