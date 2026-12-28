// Set up: onboarding, second half, and the frame every step shares.
(() => {
  const { say, choice } = window.J_SETUP;
  const dump = {
    html: say("Tell me what's on your mind", 'Anything, in any order. I sort it and show you what I understood.')
      + `<div class="card"><div class="row" style="gap:16px;flex-wrap:nowrap"><button class="btn j-mic" aria-label="Record">${icon('mic')}</button><span>Tap, and talk for as long as you like${J.note('Or type below, one thing after another')}</span></div><textarea class="j-area" aria-label="Type it" placeholder="Book the train, call the bank, something about the boiler"></textarea></div><div class="card"><div class="row"><span class="grow">You have it somewhere else already?${J.note('Another assistant, a task app, a folder of notes. You go on here, and it comes to your Inbox in parts')}</span><button class="btn" data-go="chats:Bringing things over">${icon('file')}Bring it over</button></div></div>`,
    go: 'Sort it', to: 'What I understood',
  };
  /* Sorting needs a model: set up, it comes back here */
  window.J_PARTS['Brain dump, no model'] = ['Brain dump', { html: say("Tell me what's on your mind", 'I need a model to sort what you tell me, and I have none yet. Set it up first, then we come back here.'), go: 'Set up models', to: 'Models' }];
  window.J_PARTS['What I understood'] = ['Brain dump', { html: DAILY.firstReview, go: 'Continue', to: 'First plan', back: 'Brain dump', skip: '' }];
  const line = (time, name, sub, right) => `<div class="j-line time"><span class="num muted">${time}</span><span>${name}${J.note(sub)}</span><span class="small muted num">${right}</span></div>`;
  const plan = {
    html: say('Your first plan', "I left room on purpose: I don't know yet how long things take you.")
      + `<div class="card"><div class="j-sec"><h3>Today</h3>${J.lines([line('14:30', 'Call the bank about the rate', 'They close at 16:00', '20 min'), line('17:11', 'Pick up the parcel', 'On your way home', '10 min')])}</div><div class="j-sec"><h3>Tomorrow</h3>${J.lines([line('09:00', 'Draft the workshop outline', 'In your deep work window', '90 min'), line('11:00', 'Review the pricing page', '', '45 min')])}</div><p class="small muted">3 more are waiting for a time. Nothing is in your calendar yet.</p></div>`,
    go: 'Put it in my calendar', skip: 'Not yet',
  };
  const routine = (name, when, sub) => J.line(name, sub, `<button class="btn sm num">${when}</button>${J.onOff(true, name)}`);
  const routines = {
    html: say('Three moments together', 'Between them I stay quiet unless something can\'t wait.')
      + `<div class="card">${J.lines([routine('Morning brief', '07:00', 'Today, what changed, what needs you'), routine('Evening wrap', '18:00', 'What got done, what moved, what is first tomorrow'), routine('Weekly review', 'Fri 16:00', 'I prepare it, you decide')])}</div><p class="small muted">The times follow your hours. Later you can change what is in each, and add your own.</p><div class="card"><h3>Let me reach you on this device</h3><p class="muted">For these three, your reminders, and what can\'t wait. Nothing else.</p><div class="row"><button class="btn">${icon('bell')}Allow notifications</button></div></div>`,
    go: 'Keep these',
  };
  const trust = {
    html: say('I ask before I act for you', 'What only affects you, I do when you ask, and you can undo it. To stop a question for good, tick "Don\'t ask again" on its card. You can take it back.')
      + `<div class="card">${J.lines([J.line('Plan your day', 'You can undo any of it', '<span class="chip">Tells you after</span>'), J.line('Send, invite, share or delete', 'Anything that reaches someone else', '<span class="chip">Asks first</span>'), J.line('Spend money', 'With your passkey', '<span class="chip">Always asks</span>'), J.line('Anything new', 'Also what a connection adds later', '<span class="chip">Asks first</span>')])}</div>`,
    go: 'Continue',
  };
  const last = {
    html: say('Keep a copy somewhere safe', 'If you lose the server, this and your recovery kit bring everything back.')
      + `<div class="card">${J.lines([J.line('Backups', 'A copy of everything, in storage you own', '<button class="btn sm" data-go="settings:Set up backups">Set up</button>')])}<p class="small muted">Setting up backups changes your recovery kit, so I'll ask you to save it again.</p></div>`,
    go: 'Open Today', skip: '',
  };

  const home = {
    html: say('Let me browse from your home', "Optional. I search the web from your server, and many sites refuse servers. You already use Tailscale, so a computer at home can pass that traffic on.")
      + `<div class="card">${J.lines([J.line('Your home network', 'I get no access to it, nor to your other devices'), J.line('When that computer is off', 'I go out from the server, as before'), J.line('It takes', 'About 5 minutes')])}</div>`,
    go: 'Set it up',
  };
  const STEPS = [...window.J_STEPS, ['Brain dump', dump], ['First plan', plan], ['Routines', routines], ['Trust', trust], ['Browse from home', home], ['Backups', last]];
  const names = STEPS.map(s => s[0]), PARTS = window.J_PARTS;
  const states = names.flatMap(n => [n, ...Object.keys(PARTS).filter(p => PARTS[p][0] === n)]);
  const skipFor = (step, i) => (i === 0 || step.skip === '' ? '' : `<button class="btn" data-go="onboarding:${step.skipTo || names[i + 1]}">${step.skip || 'Skip for now'}</button>`);
  function page(state) {
    const part = PARTS[state], i = names.indexOf(part ? part[0] : state), step = part ? part[1] : STEPS[i][1], next = step.to || names[i + 1];
    return `<div class="j-setup ${step.wide ? 'wide' : ''}"><div class="row" style="gap:16px"><span class="wordmark grow">jess</span><div class="tally" data-done="${i}" aria-hidden="true"></div><span class="small muted num">${i + 1} of ${names.length}</span></div>${step.html}
      <div class="j-end"><button class="btn primary" data-go="${next ? `onboarding:${next}` : 'today'}">${step.go}</button>${skipFor(step, i)}${step.skipNote ? `<span class="small muted">${step.skipNote}</span>` : ''}<span class="grow"></span>${i ? J.link('Back', `onboarding:${step.back || names[i - 1]}`) : ''}</div></div>`;
  }
  screen({
    id: 'onboarding', group: 'Set up', name: 'Onboarding', tab: null, bare: true,
    note: 'From a fresh server to a first plan in about 10 minutes. One question per step, nearly all of them can wait.',
    states, desktop: page, phone: page,
    ready(root) { J.fillChosen(root); root.querySelectorAll('.tally').forEach(t => { if (t.offsetParent) tally(t, Number(t.dataset.done), names.length); }); },
  });
})();
