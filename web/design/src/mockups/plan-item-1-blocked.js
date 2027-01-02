// Plan: what blocks an item and what it blocks (D220). Links to other items, as many as needed, never text.
(() => {
  const STATES = { done: 'Done', active: 'In progress', waiting: 'Waiting', '': 'Planned' };
  const line = (editing, kind) => ([name, state, when]) => `<div class="p-line"><span class="grow"><a class="link" href="#item">${name}</a><br><span class="small muted num">${STATES[state]}${when ? `${state === 'waiting' ? ' on' : ','} ${when}` : ''}</span></span>${editing ? `<button class="btn sm" aria-label="Remove ${name} from ${kind}">Remove</button>` : ''}</div>`;
  const find = label => `<div class="field">${icon('search')}<input aria-label="${label}" placeholder="${label}"></div>`;
  const list = (title, rows, editing) => (rows.length || editing ? `<div>${title === 'Blocks' ? '<span class="label">It blocks</span>' : rows.length ? '' : '<p class="muted">Nothing.</p>'}${rows.map(line(editing, title.toLowerCase())).join('')}${editing ? find(title === 'Blocked by' ? 'Add what has to come first' : 'Add what has to wait') : ''}</div>` : '');
  const loop = '<div class="warn" role="alert">"Book the installer" already waits for "Measure the wall", which waits for this one. They can\'t wait for each other.</div>';
  /* What it is in waits for something: so does this, which has no link of its own. */
  const inside = ([above, name]) => `<p class="small">Not planned before <a class="link" href="#item">${name}</a>: "${above}", which this is in, waits for it.</p>`;
  /** The part of the page. `it.blocked`: { by, holds }, each [name, state, when], and `above`, each [what it is in, name]. */
  Plan.blocked = it => {
    const { by = [], holds = [], above = [] } = it.blocked || {}, editing = ['blocked', 'blocked-loop'].includes(it.more);
    if (!by.length && !holds.length && !above.length && !editing) return '';
    const waits = by.filter(b => b[1] !== 'done').length;
    return `<section class="p-section" data-from="setup"><div class="row"><h2 class="grow">Blocked by</h2><button class="btn sm" data-more="${editing ? 'close' : 'blocked'}">${editing ? 'Done' : 'Edit'}</button></div>${waits && !editing ? `<p class="small">Not planned before ${waits === 1 ? 'the one' : `the ${waits}`} still open below.</p>` : ''}${editing ? '' : above.map(inside).join('')}${list('Blocked by', by, editing)}${it.more === 'blocked-loop' ? loop : ''}${list('Blocks', holds, editing)}</section>`;
  };
})();
