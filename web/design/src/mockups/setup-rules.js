// Set up: Schedule rules. Windows, rules of a kind Jess knows, and rules made from the user's own words.
(() => {
  const strength = on => J.seg(['Always', 'Ask me first', 'When possible'], on);
  const value = text => `<button class="btn sm num">${text}</button>`;
  const rule = (name, val, strict, sub = '') => `<div class="j-rule"><span>${name}${sub ? J.note(sub) : ''}</span>${val ? value(val) : '<span></span>'}${strength(strict)}</div>`;
  const known = [
    rule('Work stays in work hours', '', 'Ask me first'), rule('Calls only in the', 'afternoon', 'When possible'), rule('Gap after a meeting', '15 min', 'When possible'),
    rule('Contoso, at most', '16 h a week', 'Ask me first'), rule('Longest task in one go', '2 h', 'When possible'), rule('Evenings, at most', '1 small task', 'When possible'),
  ].join('');
  const own = rule('No deep work the morning after a late evening', '', 'When possible', 'After 22:30 the evening before, until 11:00');
  const made = `<div class="card"><div><span class="label">You said</span><p>"Never put two client calls back to back, I need to write things down."</p></div>
    ${J.from('jess', '<div class="j-sec" style="gap:4px"><span class="label">I understood</span><p>Between two calls with clients: 30 minutes free, kept for notes. A call with a friend doesn\'t count.</p></div>')}
    <p class="small muted" data-from="setup">Tried on your last 4 weeks: it would have moved 3 calls.</p><div class="row">${strength('When possible')}</div>
    <div class="row"><button class="btn primary">Use this rule</button><button class="btn">Change it</button><button class="btn">Drop it</button></div></div>`;
  const KINDS = ['Hours', 'Gap', 'No-go time', 'Limit a day', 'Limit a week', 'Longest task', 'Preferred time'];
  J.pages['Schedule rules'] = () => `<div class="j-page">
    ${J.section('Your windows', J.from('setup', J.windowsWeek()), 'Drag a window to move it, or its lower edge to make it longer.')}
    <div class="j-two">${J.section('Rules', `${J.from('setup', known)}<div class="row" data-from="fixed"><span class="small muted">Add</span>${KINDS.map(k => `<button class="btn sm">${k}</button>`).join('')}</div><p class="small muted">Meetings and time off are never planned over.</p>`, 'Kinds I know. You set the value and how strict it is.')}
    <div class="j-page">${J.section('In your own words', `${J.from('setup', own)}${made}<div class="add"><div class="field"><input aria-label="Say a rule" placeholder="Say any other rule">${icon('mic')}</div><button class="btn">Add</button></div>`, 'For anything the kinds don\'t cover. I say it back and try it before it counts.')}</div></div></div>`;
})();
