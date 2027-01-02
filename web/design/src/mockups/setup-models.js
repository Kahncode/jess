// Set up: where models come from, and what comes next when one can't answer (D212 to D214). Model names are invented.
J.models = (() => {
  const { step, secret, help } = J.guide;
  const money = value => `<span class="num muted">${value}</span>`;
  const change = go => `<button class="btn sm" ${go ? `data-go="settings:${go}"` : ''}>Change</button>`;
  /* One pick: the first model, then what follows it, in order. */
  const then = names => (names.length ? `Then ${names.join(', then ')}` : 'Nothing after it');
  const pick = (name, first, next, spent, go) => J.line(name, `${first}<br>${then(next)}`, money(spent) + change(go), true);

  const limit = (name, used, left, resets) => `<div class="j-sec" style="gap:4px"><div class="row small"><span class="grow">${name}</span><span class="num">${used}% used</span></div><div class="meter"><i style="width:${used}%"></i></div><div class="row small muted"><span class="grow num">Resets ${resets}</span><span>I leave you</span><span class="field j-short"><input value="${left}%" aria-label="Left to you, ${name}"></span></div></div>`;
  const plan = (name, state, limits, acts) => `<div class="card"><div class="row"><h3 class="grow">${name}</h3>${acts}</div>${state}${limits}</div>`;
  const claude = resting => plan('Claude plan', resting ? '<p class="row small"><span class="dot soon"></span>Resting until 14:00. What used it goes on with the next model.</p>' : '<p class="row small"><span class="dot done"></span>Working. Last used 2 min ago.</p>', limit('5 hours', resting ? 90 : 62, 10, 'today 14:00') + limit('Week', 66, 5, 'Tue 22/12, 09:00'), '<button class="btn sm delete">Remove</button>');
  const chatgpt = plan('ChatGPT plan', '<p class="row small"><span class="dot done"></span>Working. Last used yesterday.</p>', limit('Week', 18, 5, 'Fri 18/12, 16:00'), '<button class="btn sm delete">Remove</button>');
  const places = resting => J.section('Where my models come from', `<div class="j-sec" data-from="setup">${claude(resting)}${chatgpt}${J.lines([J.line('OpenRouter', 'With your key. You pay by use', money('$11.61 this month') + J.link('Key', 'settings:Connections')), J.line('OpenAI', 'With your key. You pay by use', money('$0.05 this month') + J.link('Key', 'settings:Connections'))])}</div><div><button class="btn" data-go="settings:Add a place for models">${icon('plus')}Add another</button></div>`, 'Mix them as you like. A plan is already paid for, so I share it with you: past the part I leave you, I use the next model.');

  const picks = J.section('Models', J.from('setup', J.lines([
    pick('Main model', 'Cedar Large, Claude plan', ['Birch Pro, ChatGPT plan', 'Cedar Large, OpenRouter'], '$9.20 this month', 'What comes next'),
    pick('Cheap model', 'Cedar Small, Claude plan', ['Elm Mini, OpenRouter'], '$2.10 this month', 'What comes next'),
    J.line('Brain search', 'Cedar Find, OpenRouter', money('$0.01 this month') + change()), J.line('Speech', 'Birch Voice, OpenAI with your key', money('$0.05 this month') + change()),
    J.line('Reading aloud', 'Cedar Say, Anna, OpenRouter', money('$0.30 this month') + `<button class="btn sm">${icon('speaker')}Listen</button>` + change()),
  ])) + J.summary('Models by use', J.from('fixed', J.lines([J.line('Conversation', 'Main', change()), J.line('Planning', 'Main', change()), J.line('Drafting', 'Birch Pro, ChatGPT plan. Then the main ones', change('What comes next')), J.line('Pictures', 'Main', change()), J.line('Sorting', 'Cheap', change()), J.line('Summaries', 'Cheap', change())]))), 'Everything I do uses the main or the cheap one, unless you give it its own. Brain search, speech and reading aloud need their own kind, which a plan doesn\'t include.');

  const inside = (title, sub, body) => `<div class="j-page" style="max-width:640px">${J.back('Tools and models', 'settings:Tools and models')}<div class="j-head"><div><h2>${title}</h2><p class="muted">${sub}</p></div></div>${body}</div>`;
  /* The list of one pick. The order is the preference; what is in it is what may cost money. */
  const place = (n, name, about, last) => J.line(`<span class="num">${n}.</span> ${name}`, about, `<button class="btn sm p-square" aria-label="Move ${name} up" ${n === 1 ? 'disabled' : ''}>${icon('down').replace('class="icon"', 'class="icon" style="transform:rotate(180deg)"')}</button><button class="btn sm p-square" aria-label="Move ${name} down" ${last ? 'disabled' : ''}>${icon('down')}</button><button class="btn sm p-square" aria-label="Remove ${name}">${icon('trash')}</button>`);
  J.pages['What comes next'] = () => inside('Main model', 'I use the first that can answer. When one is at its limit or down I go on with the next, and come back when I can.', `
    ${J.from('setup', J.lines([place(1, 'Cedar Large', 'Claude plan. No cost'), place(2, 'Birch Pro', 'ChatGPT plan. No cost'), place(3, 'Cedar Large', 'OpenRouter. About $4 per million words read, $20 written', true)]))}
    <div><button class="btn">${icon('plus')}Add a model</button></div>
    <p class="small muted">The last one costs money, within your $20 a month. Without it, I would wait for a plan to reset.</p>`);

  const kind = (name, sub, go) => J.line(name, sub, `<button class="btn sm" data-go="settings:${go}">Set up</button>`);
  J.pages['Add a place for models'] = () => inside('Where should models come from?', 'You can have several.', J.from('fixed', J.lines([
    kind('Claude plan', 'The plan you pay Anthropic for', 'Claude plan'), kind('ChatGPT plan', 'Plus or Pro. You sign in with a code', 'ChatGPT plan'), kind('OpenRouter', 'Most models, one key. You pay by use', 'Connections'),
    kind('OpenAI', 'With your key. Speech too. You pay by use', 'Connections'), kind('Anthropic', 'With your key. You pay by use', 'Connections')])));
  J.pages['ChatGPT plan'] = () => inside('Use your ChatGPT plan', 'About a minute.', `
    ${step(1, 'Allow codes', '', `In ChatGPT, ${J.out('Settings, Security')}, turn on device code login.`)}
    ${step(2, 'Type this code', `${J.code('QKZT-7M4P')}<p class="small muted" role="status">Waiting for you. The code works for 15 minutes.</p>`, `On ${J.out('OpenAI\'s page')}, sign in and type it.`)}
    ${help('')}`);
  J.pages['Claude plan'] = () => inside('Use your Claude plan', 'About 2 minutes.', `
    ${step(1, 'Make a token', J.code('claude setup-token'), `On a computer with ${J.out('Claude Code')}, run this and sign in. It prints a token that works for a year.`)}
    ${step(2, 'Bring it here', secret('Token'))}${help('')}<div><button class="btn primary" data-go="settings:Tools and models">Test it</button></div>`);
  J.pages['A plan is resting'] = () => `<div class="j-two"><div class="j-page">${picks}</div><div class="j-page">${places(true)}</div></div>`;
  return { picks, places, money, change };
})();
