// Jess: Brain. Every file Jess knows from: a tree, the open file, and what it links to.
(() => {
  const { FILES, FOLDERS } = J.brain;
  const PINNED = ['core', 'how'], OPEN = ['People', 'Companies', 'Skills'];
  const fileRow = (id, on) => J.row({ id, name: FILES[id].name }, on);
  const folder = ([name, count], on) => {
    const ids = Object.keys(FILES).filter(id => FILES[id].path === name), open = OPEN.includes(name) || (FILES[on] && FILES[on].path === name);
    return `<details ${open ? 'open' : ''}><summary>${icon('folder')}<span class="grow">${name}</span><span class="small muted num">${count}</span></summary><div data-from="setup">${ids.map(id => fileRow(id, on)).join('')}<button class="j-row"><span class="muted">${count - ids.length} more</span></button></div></details>`;
  };
  const tree = on => `<div class="j-tree j-page" style="gap:16px"><div class="j-group" data-from="fixed"><span class="label">Always in mind</span>${PINNED.map(id => fileRow(id, on)).join('')}</div>
    <div class="j-group"><span class="label">Files</span>${FOLDERS.map(f => folder(f, on)).join('')}</div></div>`;

  const isScript = f => f.path === 'Scripts';
  const sides = f => (f.raw ? `<span class="seg" data-from="fixed"><button data-face="page" aria-pressed="true">${isScript(f) ? 'What it does' : 'Page'}</button><button data-face="raw" aria-pressed="false">${isScript(f) ? 'Code' : 'File'}</button></span>` : '');
  const links = f => (f.links && f.links.length ? `<div class="j-group" data-from="setup" style="margin:0 -10px"><span class="label">Linked</span>${f.links.map(id => `<button class="j-row" data-show="${id}"><span>${FILES[id].name}${J.note(FILES[id].path || 'Always in mind')}</span></button>`).join('')}</div>` : '');
  const doc = f => `<div class="j-head" style="align-items:start"><div><p class="small muted">${f.path || 'Always in mind'}</p><h1>${f.name}</h1><p class="small muted">${f.kind}</p></div><div class="row">${sides(f)}<button class="btn">${icon('edit')}Edit</button><button class="btn">${icon('history')}History</button></div></div>
    <div class="j-aside"><div><div class="j-page" data-side="page">${f.page}</div>${f.raw ? J.code(f.raw, { attrs: 'data-side="raw" hidden' }) : ''}</div>
    <div class="j-page" style="gap:16px">${links(f)}<p class="small muted">Something wrong? Change it here, or tell me.</p></div></div>`;

  const HITS = [['bank', 'Offered <b>3.1%</b> fixed for ten years'], ['call', '"<b>3.1</b> for ten years, but only until the end of January"'], ['taxes', 'Keep the offer from <b>the bank</b>']];
  const hit = ([id, text]) => `<button class="j-row ic" data-show="${id}">${icon('file')}<span>${FILES[id].name}${J.note(text)}</span><span class="small muted">${FILES[id].path}</span></button>`;
  const search = `<div class="j-aside"><div class="j-page">
      <div class="j-sec j-read" style="gap:12px">${J.from('jess', '<p>The bank offered <b>3.1% fixed for ten years</b>, if you sign by 31/01/27.</p>')}<p class="small muted" data-from="fixed">The bank says so. You haven't confirmed it.</p></div>
      <section class="j-sec"><h2>3 files</h2><div class="j-group" data-from="setup" style="margin:0 -10px">${HITS.map(hit).join('')}</div></section></div>
    <p class="small muted">An answer names the files it was read from. If none has it, I say so.</p></div>`;

  const typing = `<section class="j-sec"><h2>3 files</h2><div class="j-group" data-from="setup" style="margin:0 -10px">${HITS.map(hit).join('')}</div><p class="small muted">Press Enter to ask me instead.</p></section>`;
  const items = { ...Object.fromEntries(Object.entries(FILES).map(([id, f]) => [id, doc(f)])), search, typing, create: J.brain.create() };
  const ON = { Browse: 'contoso', 'A page': 'contoso', 'A skill': 'skill', 'A draft of a skill': 'skill', 'A script': 'invoice', 'A script I changed': 'invoice', 'A skill with an update': 'theme', 'Two facts disagree': 'marta', Search: 'search', 'Core facts': 'core', 'Search, typing': 'typing', 'No search model': 'typing', 'A person': 'marta', "A person's hours": 'marta', Editing: 'contoso', 'Editing, preview': 'contoso', 'Editing a skill': 'skill', 'New page': 'create' };
  const CHANGED = { 'No search model': () => ({ typing: typing + noModel }), "A person's hours": () => ({ marta: doc({ ...FILES.marta, page: J.brain.person(true) }) }), Editing: () => ({ contoso: J.brain.write(FILES.contoso) }), 'Editing, preview': () => ({ contoso: J.brain.write(FILES.contoso, 'Preview') }), 'Editing a skill': () => ({ skill: J.brain.writeSkill(FILES.skill) }), 'A draft of a skill': () => ({ skill: doc({ ...FILES.skill, page: J.brain.skillDraft() }) }), 'A skill with an update': () => ({ theme: doc({ ...FILES.theme, page: J.brain.skillUpdate() }) }), 'Two facts disagree': () => ({ marta: doc({ ...FILES.marta, page: J.brain.contradiction(FILES.marta.page) }) }), 'A script I changed': () => ({ invoice: doc({ ...FILES.invoice, page: J.brain.scriptChanged() }) }) };
  const TYPED = { Search: 'What did the bank say about the rate?', 'Search, typing': 'bank rate', 'No search model': 'bank rate' };
  const noModel = `<div class="card" data-from="fixed" style="margin-top:24px"><p>These hold the exact words you typed. With a search model, I also find files that say it another way.</p><div><button class="btn" data-go="settings:Tools and models">Pick a model</button></div></div>`;
  const top_ = state => `<div class="j-top"><h1>Brain</h1><div class="field grow" style="max-width:640px;min-width:240px">${icon('search')}<input aria-label="Ask or search" placeholder="Ask, or search every file" value="${TYPED[state] || ''}"></div><span class="grow j-wide-only"></span><button class="btn">${icon('plus')}New page</button></div>`;
  const whole = (state, on) => `<div class="j-screen">${top_(state)}${J.panes({ list: tree(on), items: { ...items, ...(CHANGED[state] ? CHANGED[state]() : {}) }, on, cls: 'brain', back: 'All files' })}</div>`;
  screen({
    id: 'brain', group: 'Jess', name: 'Brain', tab: null,
    note: 'Every file Jess knows from, to browse, read and correct: people, projects, notes, skills, scripts and sources.',
    states: ['Browse', 'A skill', 'A draft of a skill', 'A script', 'A script I changed', 'A skill with an update', 'Two facts disagree', 'Search', 'Core facts', 'A page', 'A person', "A person's hours", 'Editing', 'Editing, preview', 'Editing a skill', 'New page', 'Search, typing', 'No search model'],
    desktop: state => `<div class="body full">${whole(state, ON[state])}</div>`,
    phone: state => whole(state, state === 'Browse' ? '' : ON[state]),
  });
})();
