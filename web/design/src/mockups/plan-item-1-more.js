// Plan: what opens on a page. The More menu, waiting on someone, notes that changed elsewhere, finishing a project.
(() => {
  const MENU = {
    task: [['clock', 'Wait for someone', 'wait'], ['repeat', 'Repeat', 'repeat'], ['bell', 'Remind me', 'remind'], ['cal', 'Do it this week', 'this-week'], ['sliders', 'When it can happen', 'can-happen'], ['user', 'Who it is with', 'people'], ['right', 'Blocked by', 'blocked'], ['plus', 'Add a subtask'], ['folder', 'Move to another project'], ['list', 'Labels', 'labels'], ['pause', 'Set aside'], null, ['trash', 'Drop it', 'drop']],
    project: [['check', 'Finish the project', 'finish'], ['cal', 'Do it this week', 'this-week'], ['sliders', 'When it can happen', 'can-happen'], ['right', 'Blocked by', 'blocked'], ['file', 'Where its files are kept'], ['clock', 'Wait for someone', 'wait'], ['repeat', 'Repeat', 'repeat'], ['folder', 'Move to another space'], ['list', 'Labels', 'labels'], ['pause', 'Set aside'], null, ['trash', 'Drop it', 'drop']],
    goal: [['check', 'Finish the goal'], ['folder', 'Move to another space'], ['list', 'Labels', 'labels'], ['pause', 'Set aside'], null, ['trash', 'Drop it', 'drop']],
  };
  const field = (label, value, short) => `<label class="p-field ${short ? 'short' : ''}"><span class="label">${label}</span><span class="field"><input value="${value}"></span></label>`;
  const said = text => `<div class="p-notice" role="status" data-from="fixed">${icon('check')}<p class="grow">${text}</p><button class="btn sm" data-more="close">${icon('undo')}Undo</button></div>`;

  const wait = () => `<div class="card" data-from="fixed"><h3>Who are you waiting for?</h3>${field('Who', 'Mr. Brandt')}${field('For what', 'Access to the cellar')}${field('Chase on', '18/12/26', true)}
    <div class="row"><button class="btn" data-more="waiting">${icon('clock')}Wait</button><button class="btn" data-more="close">Leave it</button></div><p class="small muted">It stays yours. When the wait ends, it's back with you.</p></div>`;
  /* Labels: yours to tap on and off. A new name makes a new label. */
  const ALL = ['Home', 'Health', 'Family', 'Money'];
  const labelsOf = it => ((it.facts.find(f => f[0] === 'Label') || [])[1] || '').split(', ').filter(Boolean);
  const labels = it => {
    const on = labelsOf(it);
    return `<div class="card" data-from="fixed"><h3>Labels</h3><div class="row">${[...new Set([...ALL, ...on])].map(l => `<button class="btn sm ${on.includes(l) ? 'p-on' : ''}" aria-pressed="${on.includes(l)}" data-label="${l}">${l}</button>`).join('')}</div>
      <div class="row"><div class="field grow"><input aria-label="New label" placeholder="New label" data-new-label></div><button class="btn" data-label>Add</button></div><div><button class="btn" data-more="close">${icon('check')}Done</button></div></div>`;
  };
  Plan.label = (it, name) => {
    if (!/^[\p{L}\p{N}][\p{L}\p{N} -]*$/u.test(name)) return;
    const known = [...ALL, ...labelsOf(it)].find(l => l.toLowerCase() === name.toLowerCase()) || name, on = labelsOf(it);
    const next = on.includes(known) ? on.filter(l => l !== known) : [...on, known];
    it.facts = [...it.facts.filter(f => f[0] !== 'Label'), ...(next.length ? [['Label', next.join(', ')]] : [])];
  };
  const left = it => it.progress ? Number(it.progress.text.split(' of ')[1].split(' ')[0]) - Number(it.progress.text.split(' of ')[0]) : 0;
  const finish = it => `<div class="card decision" data-from="fixed"><div><h3>${left(it)} tasks are still open</h3><p class="muted">Finishing the project means nobody does them.</p></div><div class="row"><button class="btn" data-more="finished">${icon('trash')}Drop them</button><button class="btn" data-more="close">${icon('check')}Keep the project open</button></div></div>`;
  const LINES = { waiting: () => 'Waiting on Mr. Brandt. I chase on Fri 18/12.', finished: it => `Finished, with ${left(it)} tasks dropped`, drop: it => (it.kind === 'task' ? 'Dropped' : `Dropped, with its ${left(it)} open tasks`) };

  /** What sits under the page's buttons: the menu, a small form or question, or the line that says what happened. */
  Plan.more = it => {
    const on = it.more;
    if (on === 'menu') return `<div class="p-morebox"><div class="popover p-menu">${MENU[it.kind].map(m => (m ? `<a role="button" tabindex="0" data-more="${m[2] || 'close'}">${icon(m[0])}${m[1]}</a>` : '<hr>')).join('')}</div></div>`;
    if (on === 'labels') return labels(it);
    if (on === 'wait') return wait();
    if (on === 'finish') return finish(it);
    if (Plan.repeatForms[on]) return Plan.repeatForms[on](it);
    if (Plan.repeatLines[on]) return said(Plan.repeatLines[on]);
    return LINES[on] ? said(LINES[on](it)) : '';
  };

  /** The notes being written, or as they will look. `side`: Write or Preview. */
  const VISIT = '## Before the visit\n\nTwo quotes are **in**, one is ~~late~~ lost.\nAsk for the *total*.\n\n- [x] Measure the cupboard\n- [ ] Send the photos\n- Ask about\n  - the guarantee\n  - the `EN_12828` papers\n\n| | First | Second |\n| --- | --- | --- |\n| Guarantee | 2 years | 5 years |\n\n> We can come on Tuesday.';
  const VISIT_SHOWN = `<h3>Before the visit</h3><p>Two quotes are <strong>in</strong>, one is <del>late</del> lost.<br>Ask for the <em>total</em>.</p>
    <ul>${Md.task(true, 'Measure the cupboard')}${Md.task(false, 'Send the photos')}<li>Ask about<ul><li>the guarantee</li><li>the <code>EN_12828</code> papers</li></ul></li></ul>
    <div class="table-scroll"><table><tr><th></th><th>First</th><th>Second</th></tr><tr><td>Guarantee</td><td>2 years</td><td>5 years</td></tr></table></div>
    <blockquote><p>We can come on Tuesday.</p></blockquote>`;
  Plan.writing = side => `<section class="p-section" data-from="fixed">${Md.field({ label: 'Notes', heading: '<h2>Notes</h2>', typed: VISIT, preview: VISIT_SHOWN, side })}
    <div class="row"><button class="btn">${icon('check')}Save</button><button class="btn">${icon('close')}Cancel</button></div></section>`;

  /** Two versions of the same notes. Nothing is merged: the user picks, or edits both by hand. */
  Plan.conflict = () => {
    const version = (title, note, text, keep) => `<div class="card"><div><h3>${title}</h3><p class="small muted">${note}</p></div>${Md.shown(text)}<div><button class="btn" data-more="kept">${icon('check')}${keep}</button></div></div>`;
    return `<section class="p-section"><h2>Notes</h2><p data-from="fixed">These notes changed while you were writing. Yours aren't saved yet: which do you keep?</p>
      <div class="p-versions">${version('Yours', 'Not saved', 'Two quotes are in. <ins>I prefer the second company: they answered the same day.</ins>\n\n**First step:** decide whether the longer guarantee is worth €170.', 'Keep yours')}
      ${version('Saved by Jess', 'Today 10:32', 'Two quotes are in. <ins>The first one now includes taking the old boiler away.</ins>\n\n**First step:** decide whether the longer guarantee is worth <ins>€450</ins>.', 'Keep this one')}</div>
      <div><button class="btn" data-more="kept">${icon('edit')}Edit both together</button></div></section>`;
  };
})();
