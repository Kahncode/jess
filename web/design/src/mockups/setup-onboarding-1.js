// Set up: onboarding. One thing at a time: Jess says why, a card asks, and almost every step can be skipped.
(() => {
  const say = (title, text) => `<div class="j-say"><h1>${title}</h1><p>${text}</p></div>`;
  const choice = (name, sub, on) => `<button class="opt" aria-pressed="${!!on}"><i></i><span>${name}${sub ? J.note(sub) : ''}</span></button>`;
  const signIn = {
    html: say("I'm Jess. Let's make this yours.", 'About 10 minutes to a first plan. You can stop at any step and come back.')
      + `<div class="card">${J.field('Setup code', '', 'Shown on your server, like 4F7K-29QM')}<p class="small muted">It works once and proves this server is yours. After that you sign in with a passkey: your fingerprint, face or device code. There is no password.</p></div>`,
    go: `${icon('key')}Create a passkey`,
  };
  const about = {
    html: say('What should I call you?', 'Your address tells me how long it takes to get places.')
      + `<div class="card">${J.field('Name', '', 'The name you like to hear')}${J.field('Home address', '', 'Street and city')}${J.field('Time zone, from this device', 'Central European Time')}</div>`,
    go: 'Continue',
  };
  const kit = {
    html: say('Save your recovery kit', "If you ever lose the server, this file brings everything back. Without it, your saved connections and keys can't be opened again, not even by me.")
      + `<div class="card"><div class="j-sec" style="gap:8px"><span class="label">On your server, run</span>${J.code('sudo jess recovery-kit')}<p class="small muted">It shows the kit there, never here: it holds the key to your vault. Keep it in your password manager.</p></div>${J.field('Check code, from the last line of the kit', '', '6 letters')}</div>`,
    go: 'Check the code', skip: 'Later', skipNote: "It stays in your Inbox until it's done.",
  };
  const { step, secret } = J.guide;
  const models = {
    html: say('Give me a model to think with', 'I need one to talk with you and to sort what you tell me.')
      + step(1, 'Where from?', `<div class="opts">${choice('OpenRouter', 'Most models, one key. You pay by use')}${choice('A plan you have', 'Claude or ChatGPT')}${choice('OpenAI or Anthropic', 'With your key. You pay by use')}</div>`, 'Start with one. You can add the others in Settings.')
      + step(2, 'Make a key at OpenRouter', '', `Add a little ${J.out('credit')}, then make a key in ${J.out('Keys')}. Which companies may see your data is in its ${J.out('privacy settings')}.`)
      + step(3, 'Bring it here', secret('Key'))
      + `<div class="card">${J.lines([J.line('Main model', 'Talks with you and plans. You pick it next.'), J.line('Cheap model', 'Sorts and sums up. You pick it next.')])}</div>`,
    go: 'Check the key', to: 'Models to pick', skipNote: "Until then I can't talk, or sort what you tell me.",
  };
  /* Once the key works. It is part of the step, so the count doesn't move. */
  const pick = {
    html: say('Give me a model to think with', 'I need one to talk with you and to sort what you tell me.')
      + J.section('The key works', '<div><a class="link" href="#onboarding" data-go="onboarding:Models">Use another key</a></div>')
      + `<div class="card">${J.lines([J.line('Main model', 'Talks with you and plans. About $4 per million words read, $20 written', '<button class="btn sm">Cedar Large</button>'), J.line('Cheap model', 'Sorts and sums up. About $0.30 per million words read, $1.40 written', '<button class="btn sm">Cedar Small</button>'), J.line('Brain search', 'Finds your notes by what they mean. Without it, by the words in them', '<button class="btn sm">Pick one</button>'), J.line('Spending limit', 'For my models and searches. What I do by myself stops when it is reached.', '<button class="btn sm num">$20 a month</button>')])}</div>`,
    go: 'Continue', to: 'What to help with', back: 'Models', skipNote: "Until then I can't talk, or sort what you tell me.",
  };
  const help = {
    html: say('What should I help with?', 'Work and personal life share one plan, and keep their own accounts and rules.')
      + `<div class="card"><div class="j-sec"><span class="label">Spaces</span>${J.picks(['Work', 'Personal'], ['Work', 'Personal'])}</div><div class="j-sec"><span class="label">Parts of your life to make room for</span>${J.picks(['Home', 'Health', 'Family', 'Friends', 'Money', 'Learning'], ['Home', 'Health'])}</div></div>`,
    go: 'Continue',
  };
  const calendar = {
    html: say('Connect your calendars and mail', 'I plan around what is already there, and find what needs you in your mail. You choose what I may do with it.')
      + `<div class="card">${J.lines([J.line('I read every calendar in the account', 'So nothing is planned on top of a meeting'), J.line('I write to one new calendar, called Jess', 'I leave your own events alone unless you say yes'), J.line('Travel time goes in your main calendar', 'Marked busy, so nobody books you on the way'), J.line('I read your mail and write drafts', 'Sending is off unless you turn it on. You can leave mail out')])}<p class="small muted">You sign in at Google. I never see your password.</p></div>`,
    go: 'Connect Google', to: 'Set up Google', skipNote: 'Without a calendar I plan from your tasks alone.',
  };
  const windows = {
    wide: true,
    html: say('When do you do what?', 'A starting point. Drag to fit your week. For now these are wishes, not walls: you can make any of them strict later.') + J.windowsWeek(),
    go: 'Use this week',
  };
  /* What the Calendar step opens. They are part of it, so the count doesn't move. */
  const KINDS = ['onboarding:Set up Google', 'onboarding:Set up Google, work'];
  const google = which => ({ html: say('Connect a Google account', 'About 5 minutes, once for each account. You can add the others later.') + J.google.guide(which, KINDS), go: 'Sign in at Google', to: 'Google works', back: 'Calendars and mail' });
  const works = { html: say('Your calendars and mail are in', 'From now on I plan around them.') + J.google.tested + J.google.lookBack + J.google.calendars, go: 'Continue', skip: 'Add another account', skipTo: 'Set up Google', back: 'Set up Google' };
  window.J_PARTS = { 'Models to pick': ['Models', pick], 'Set up Google': ['Calendars and mail', google('personal')], 'Set up Google, work': ['Calendars and mail', google('work')], 'Google works': ['Calendars and mail', works] };
  window.J_STEPS = [
    ['Sign in', signIn], ['About you', about], ['Recovery kit', kit], ['Models', models], ['What to help with', help], ['Calendars and mail', calendar], ['Windows', windows],
  ];
  window.J_SETUP = { say, choice };
})();
