// Plan: when a task or a project can happen. Your side (windows, days, a weekly limit) and theirs (opening hours).
// A project hands its answer to its tasks; a task can differ. Everything set here is also listed in Schedule rules.
(() => {
  const toggle = (text, on) => `<button class="btn sm ${on ? 'p-on' : ''}" aria-pressed="${on}" onclick="this.classList.toggle('p-on'); this.setAttribute('aria-pressed', this.matches('.p-on'))">${text}</button>`;
  const part = (label, html, note = '') => `<div class="p-field"><span class="label">${label}</span><div class="row">${html}</div>${note ? `<span class="small muted">${note}</span>` : ''}</div>`;
  const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], WINDOWS = ['Work', 'Deep work', 'Personal'];
  const chips = (names, on) => names.map(n => toggle(n, on.includes(n))).join('');
  const strict = on => part('How strict', J.seg(['Always', 'Ask me first', 'When possible'], on));
  const end = '<div class="row"><button class="btn" data-more="can-happen-saved">Save</button><button class="btn" data-more="close">Leave it</button></div>';

  const project = () => `<div class="card" data-from="fixed"><h3>When can Contoso quote happen?</h3>${part('In your windows', chips(WINDOWS, ['Work']))}${part('On', chips(DAYS, ['Tue', 'Wed', 'Thu']))}
    ${part('At most', `<button class="btn sm num">16 h a week${icon('down')}</button>`)}${strict('Ask me first')}<p class="small muted">Its tasks follow this. This and all your other rules are in <button class="d-link" data-go="settings:Schedule rules">Schedule rules</button>.</p>${end}</div>`;
  const task = () => `<div class="card" data-from="fixed"><h3>When can it happen?</h3>${part('In your windows', chips(WINDOWS, ['Work', 'Personal']), 'From your Personal space. Change it for this task only.')}
    ${part('They are open', `<button class="btn sm num">Mon to Fri, 09:00 to 16:00${icon('down')}</button>`, 'Their hours, in their time zone.')}<p><b>So it can happen:</b> weekdays, 09:00 to 16:00.</p>${end}</div>`;
  Plan.repeatForms['can-happen'] = it => (it.kind === 'project' ? project() : task());
  Plan.repeatLines['can-happen-saved'] = 'Saved. It counts from your next replan';

  Plan.repeatLines['this-week'] = "In this week's objectives. Its due date hasn't changed";

  const base = Plan.items;
  Plan.items = () => ({
    ...base(),
    'Contoso quote': {
      kind: 'project', parent: 'Work', state: ['active', 'In progress'], owner: 'You',
      facts: [['Due', '22/12/26'], ['This week', '0 h of 16 h at most'], ['Can happen', 'Tue to Thu, in work hours'], ['Priority', 'High']],
      progress: { part: 25, text: '1 of 4 tasks done, 4 h left', note: 'Due in a week, with 1 day of room.' },
      tasks: [['Write the quote', 'Thu 17/12 10:30'], ['Check the numbers together', 'No time yet']],
      jess: { next: [['Thu 17/12', 'Chase Marta about the November invoice']] },
    },
  });
})();
