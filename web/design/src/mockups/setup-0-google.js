// Set up: connecting a Google account, a state of Connections and a step of onboarding. Each account has its own Google app,
// made by its owner (D69). It ends with test calls: what works, and what is missing with the way to fix it (tech §5.1).
(() => {
  const ok = (text, sub) => `<div class="j-line"><span class="row" style="flex-wrap:nowrap"><span class="dot done"></span><span>${text}${J.note(sub)}</span></span></div>`;
  const no = (text, sub, action) => `<div class="j-line wrap"><span class="row" style="flex-wrap:nowrap"><span class="dot failed"></span><span>${text}${J.note(sub)}</span></span><span class="row">${action}</span></div>`;
  const openPage = `<div><button class="btn">${icon('external')}Open the page at Google</button></div>`;
  const step = (n, title, body, sub = '') => `<section class="j-sec"><div><h3><span class="num">${n}.</span> ${title}</h3>${sub ? `<p class="muted">${sub}</p>` : ''}</div>${body}</section>`;
  const kind = (name, sub, on, go) => `<button class="opt" aria-pressed="${on}" data-go="${go}"><i></i><span>${name}${J.note(sub)}</span></button>`;
  const secret = `<label class="j-sec" style="gap:4px"><span class="label">Client secret</span><span class="field secret">${icon('lock')}<input type="password" aria-label="Client secret"></span><span class="small muted">Goes straight to your vault. I never see it.</span></label>`;
  const address = `<pre class="j-code">https://jess.example.ts.net/oauth/google/callback</pre><p class="small">${J.link('Copy the address')} · ${J.link('Show me with pictures')}</p>`;

  const MAKE = {
    personal: ['Make your own Google app', 'Sign in there with the account you want to connect. Choose Web application, add the address below, then continue. Only that account can use it, so Google has nothing to review.'],
    work: ['Make an app inside your organization', 'Sign in there with your work account. Make an Internal app, then a Web application client with the address below. Your admin may have to allow it.'],
  };
  /** The four things to do at Google. `states` are the two states the kind of account switches between. */
  const guide = (which, states) => `<div class="opts" data-from="fixed">${kind('A personal account', 'It ends in gmail.com, or nobody manages it for you', which === 'personal', states[0])}${kind('A work or school account', 'An organization manages it', which === 'work', states[1])}</div>
    ${step(1, MAKE[which][0], address + openPage, MAKE[which][1])}
    ${step(2, 'Bring me its two codes', `${J.field('Client ID', '', 'Ends in apps.googleusercontent.com')}${secret}`, 'Google shows the secret only once.')}
    ${step(3, 'Turn on calendars and contacts', openPage, 'New Google apps start with everything off. The page opens in the right project once I have the client ID.')}
    ${step(4, 'Sign in', '', 'Leave every box ticked. I ask for calendars and contacts only. Mail can wait until you want it.')}`;

  const calendar = (color, name, sub) => `<div class="j-line"><span class="row" style="flex-wrap:nowrap"><span aria-hidden="true" style="width:12px;height:12px;flex:none;border-radius:4px;background:${color}"></span><span>${name}${sub ? J.note(sub) : ''}</span></span></div>`;
  const calendars = J.section('Calendars', J.from('setup', J.lines([calendar('#0b8043', 'Personal', 'Your main one. Travel time goes here'), calendar('#8e24aa', 'Family', 'Shared with you'), calendar('#039be5', 'Public holidays'), calendar('var(--accent)', 'Jess', 'Mine, for your planned tasks')])), 'All of them count when I plan. The colors are the ones you set in Google.');
  const tested = J.section('It works', J.from('fixed', J.lines([ok('I can read your calendars', '3 calendars, 212 events in the next 12 months'), ok('I can write to the Jess calendar', 'I created it, added an event and removed it'), ok('I can add travel time', 'In your main calendar, marked busy'), ok('I can read your contacts', 'Read only')])));
  const missing = J.section('Two things are missing', J.from('fixed', J.lines([no('Contacts are off in your Google app', "I can't find people's addresses until they are on. Google can take a few minutes.", `<button class="btn">${icon('external')}Open the page at Google</button>`), no("I can't add travel time", 'That box was left unticked when you signed in. Everything else works without it.', '<button class="btn">Sign in again</button>'), ok('I can read your calendars', '3 calendars, 212 events in the next 12 months'), ok('I can write to the Jess calendar', 'I created it, added an event and removed it')])));
  const blocked = `${J.section("Your organization doesn't allow it yet", `<p class="muted">Google refused the sign-in because of a rule your admin set. Send them this, then try again.</p><div class="card"><p>Please allow this app under Security, API controls, App access control:</p><pre class="j-code">000000000000-example.apps.googleusercontent.com</pre><p class="small">It reads calendars and contacts, and writes to its own calendar and events it created.</p></div><p class="small">${J.link('Copy the message')}</p>`)}`;

  const inSettings = (title, sub, body, foot) => `<div class="j-page" style="max-width:640px">${J.back('Connections', 'settings:Connections')}<div class="j-head"><div><h2>${title}</h2><p class="muted">${sub}</p></div></div>${body}<div class="row">${foot}</div></div>`;
  const KINDS = ['settings:Connect Google', 'settings:Connect Google, work'];
  const connect = (which, space) => inSettings('Connect a Google account', 'About 5 minutes, once for each account.', `<section class="j-sec"><span class="label">Space</span><div>${J.seg(['Work', 'Personal'], space)}</div></section>${guide(which, KINDS)}`, `<button class="btn primary" data-go="settings:Google connected">${icon('plug')}Sign in at Google</button>`);
  J.pages['Connect Google'] = () => connect('personal', 'Personal');
  J.pages['Connect Google, work'] = () => connect('work', 'Work');
  J.pages['Google connected'] = () => inSettings('Google, personal account', 'For everything in Personal. Connected just now.', tested + calendars, '<button class="btn primary" data-go="settings:Connections">Done</button>');
  const back = J.section('It works again', J.from('fixed', J.lines([ok('I found the Jess calendar', 'The one I had before. Your planned tasks are still in it'), ok('Your calendars are up to date', '4 events changed while I was away'), ok('I can plan again', 'Nothing was lost')])));
  J.pages['Google reconnected'] = () => inSettings('Google, personal account', 'For everything in Personal. Signed in again just now.', back + calendars, '<button class="btn primary" data-go="settings:Connections">Done</button>');
  J.pages['Google, a part missing'] = () => inSettings('Google, personal account', 'For everything in Personal. Connected just now.', missing + calendars, '<button class="btn" data-go="settings:Google connected">Test again</button>');
  J.pages['Google blocked'] = () => inSettings('Google, work account', 'For everything in Work. Not connected yet.', blocked, '<button class="btn primary">Try again</button>');
  const removing = J.section('What happens', J.from('fixed', J.lines([J.line('Its events leave Jess', 'They stay in Google. I stop planning around them'), J.line('The Jess calendar stays in Google', 'I find it again if you connect this account later. Until then, I ask where to make a new one'), J.line('I forget the sign-in and the two codes', 'Connecting again takes about 5 minutes'), J.line('Your tasks stay', 'With the times they have now, and their links to events')])));
  J.pages['Remove Google'] = () => inSettings('Remove Google, personal account?', 'For everything in Personal.', removing, `<button class="btn final" data-go="settings:Connections">${icon('trash')}Remove it</button><button class="btn" data-go="settings:Google open">Keep it</button>`);
  const mapsKey = `<label class="j-sec" style="gap:4px"><span class="label">Key</span><span class="field secret">${icon('lock')}<input type="password" aria-label="Key"></span><span class="small muted">Goes straight to your vault. I never see it.</span></label>`;
  J.pages['Google Maps key'] = () => inSettings('Google Maps key', 'So I can look places up and work out travel time. Without it, I keep addresses as you type them.', step(1, 'Make a key at Google', openPage, 'Turn on Places and Routes there. Google asks for a payment card, and charges only above a free amount each month.') + step(2, 'Bring it here', mapsKey), `<button class="btn primary">${icon('check')}Check the key</button>`);
  J.google = { guide, tested, calendars };
})();
