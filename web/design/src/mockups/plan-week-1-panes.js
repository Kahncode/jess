// Plan: what the Week screen shows around its grid. What a replan did and what didn't fit, travel.
Plan.week = (() => {
  const section = (title, html, extra = '') => `<section class="p-section" data-from="setup"><div class="row"><h3 class="grow">${title}</h3>${extra}</div>${html}</section>`;
  /* What didn't fit: the reason, and only the ways out that exist. Nothing is dropped without a tap. */
  const LEFT = [
    { name: 'Check the numbers together', facts: '1 h, due Mon 21/12', soon: true, why: 'It comes after the quote, and Thursday has 40 min left. Thursday 18:30 would do, but that breaks your rule "Work stays in work hours".', ways: ['Allow Thu 18:30', 'Move to next week', 'Drop it'] },
    { name: 'List what changed this year', facts: '30 min, no due date', why: "Nothing depends on it, and I keep what's left of the week free for surprises.", ways: ['Move to next week', 'Drop it'] },
    { name: 'Renew the passport', facts: 'No length yet', why: "I can't plan it until I know how long it takes.", ways: ['15 min', '45 min', '2 h'] },
  ];
  const leftRow = (l, i) => `<div class="p-left-out" data-left="${i}"><div class="row"><b class="grow">${l.name}</b><span class="small num ${l.soon ? '' : 'muted'}">${l.soon ? '<span class="dot soon"></span> ' : ''}${l.facts}</span></div><p class="small">${l.why}</p><div class="row">${l.ways.map(w => `<button class="btn sm num" data-way="${w}">${w}</button>`).join('')}</div></div>`;
  const leftList = () => section(`${LEFT.length} didn't fit`, `<div>${LEFT.map(leftRow).join('')}</div>`);
  const SAID = { 'Allow Thu 18:30': 'Planned Thu 18:30, this once', 'Move to next week': 'Moved to next week', 'Drop it': 'Dropped' };
  const settled = (i, way) => `<div class="p-next"><span>${LEFT[i].name}<br><span class="small muted">${SAID[way] || `Takes ${way}. Planned Wed 14:15`}</span></span><button class="btn sm" data-unsettle="${i}">Undo</button></div>`;
  /** The same reason and ways out, on the objective's own pane. */
  const leftOne = name => { const i = LEFT.findIndex(l => l.name === name); return `<div class="card" data-left="${i}"><p>${LEFT[i].why}</p><div class="row">${LEFT[i].ways.map(w => `<button class="btn sm num" data-way="${w}">${w}</button>`).join('')}</div></div>`; };
  const leftButton = `<button class="btn sm" data-leftlist>${icon('list')}${LEFT.length} didn't fit</button>`;

  const replanned = () => `<div><h2 class="p-panetitle">Your week is planned</h2><p class="muted num">Today 10:40</p></div>
    <p data-from="fixed">I moved 3 blocks and added 2. You had put <b>Compare boiler quotes</b> on Saturday yourself, so I left it there.</p>
    <div class="row" data-from="fixed"><button class="btn" data-pane-home>Undo the plan</button><button class="btn">Talk it over</button></div>
    ${section('What moved', `<div>${[['Slides, second pass', 'Wed 14:00', 'Thu 13:30'], ['Contoso quote', 'Thu 14:00', 'Thu 10:30'], ['Call the bank', 'Tue 16:00', 'Tue 14:30']].map(([n, was, now]) => `<div class="p-line"><span class="grow">${n}</span><span class="small num"><s class="muted">${was}</s> ${now}</span></div>`).join('')}</div>`)}${leftList()}`;
  const nothing = () => `<div><h2 class="p-panetitle">Nothing is planned yet</h2><p class="muted">Your appointments are here. 14 tasks are waiting for a time.</p></div><div class="row" data-from="fixed"><button class="btn primary" data-replan>Plan my week</button></div><p class="small muted">Pick your <button class="d-link" data-tabto="No objectives yet">objectives</button> first, and I plan them before the rest.</p>`;
  /** On a phone, above the day: your appointments stay in sight. Objectives are a tab away. */
  const fresh = () => `<div class="row" data-from="fixed"><p class="grow"><b>Nothing is planned yet</b><br><span class="small muted">14 tasks are waiting for a time.</span></p><button class="btn primary" data-replan>Plan my week</button></div>`;

  /* Travel: the mode is yours to change for one trip. */
  const MODES = [['Bike', '15 min, and 5 to park'], ['Public transport', '25 min, leaves 12:05'], ['Taxi', '10 min, and 10 to be picked up'], ['On foot', '45 min']];
  const travel = () => `<section class="p-section" data-from="fixed"><h3>How</h3><div class="opts">${MODES.map(([name, note], i) => `<button class="opt" aria-pressed="${i === 0}"><i></i><span>${name}<br><span class="small muted num">${note}</span></span></button>`).join('')}</div></section>
    <div data-from="setup">${Plan.facts([['For', 'Lunch with Tom'], ['From', 'Home'], ['To', 'Café on the square']])}</div><p class="small muted" data-from="fixed">In your main calendar as busy. It moves with the lunch. Which one I pick first is in <button class="d-link" data-go="settings:Schedule rules">Schedule rules</button>.</p>`;

  /** Clicks in the pane that aren't about a block. `pane` draws HTML in the frame's pane. Returns true when it was one. */
  function click(event, pane) {
    const hit = name => event.target.closest(`[data-${name}]`), way = hit('way'), undo = hit('unsettle'), tab = hit('tabto');
    if (hit('replan')) show('week', 'Just replanned');
    else if (tab) show('week', tab.dataset.tabto);
    else if (hit('leftlist')) pane(leftList());
    else if (way) { const row = way.closest('[data-left]'); row.outerHTML = settled(Number(row.dataset.left), way.dataset.way); }
    else if (undo) undo.closest('.p-next').outerHTML = leftRow(LEFT[undo.dataset.unsettle], undo.dataset.unsettle);
    else if (hit('pane-home')) show('week');
    else return false;
    return true;
  }
  return { replanned, nothing, fresh, travel, leftButton, leftOne, click };
})();
