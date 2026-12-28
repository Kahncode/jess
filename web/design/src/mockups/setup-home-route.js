// Set up: reading pages from home (D181), and what I see in Drive (D184). Both are pages reached from Settings.
(() => {
  const { step, secret, help } = J.guide;
  const inSettings = (back, title, sub, body) => `<div class="j-page" style="max-width:640px">${J.back(back, `settings:${back}`)}<div class="j-head"><div><h2>${title}</h2><p class="muted">${sub}</p></div></div>${body}</div>`;
  J.pages['Read from home'] = () => inSettings('Tools and models', 'Browse from home', 'Sites and search engines often refuse servers. Through a computer at home they let me in, and I get no access to your home network. About 5 minutes, once.', `
    ${step(1, 'Let your computer pass my traffic on', '', `In Tailscale on that computer, turn on "Run exit node". Then allow it on ${J.out('its page in Tailscale')}, under Edit route settings.`)}
    ${step(2, 'Give me a rule and a key', `${J.code('"tagOwners": { "tag:jess-exit": ["autogroup:admin"] },\n"grants": [{\n  "src": ["tag:jess-exit"],\n  "dst": ["autogroup:internet"],\n  "ip": ["*"]\n}]')}${secret('Tailscale key')}`, `Add these lines to ${J.out('your access rules')}. They let me out to the internet, and to none of your devices. Then make ${J.out('an auth key')}, used once, with the tag jess-exit.`)}
    ${step(3, 'Choose the computer', J.from('setup', `<div>${J.seg(['Desk computer', 'Laptop'], 'Desk computer')}</div>`))}
    ${help('')}<div><button class="btn primary" data-go="settings:Tools and models">Test it</button></div>`);
  const pick = (text, sub, on) => `<button class="opt" aria-pressed="${on}"><i></i><span>${text}${J.note(sub)}</span></button>`;
  J.pages['What I see in Drive'] = () => inSettings('Connections', 'What I see in Drive', 'Google, personal account. I search Drive where it is and never copy it.', `
    <div class="opts" data-from="fixed">${pick('Only files I make', '', false)}${pick('Also notes from Google Meet', 'What Gemini writes in meetings you host, wherever it is saved', false)}${pick('Also folders you pick', 'And the notes from Google Meet', true)}${pick('All of it', '', false)}</div>
    ${J.section('Folders', J.from('setup', J.lines([J.line('Ski week', 'With what is in it, 23 files', '<button class="btn sm">Remove</button>'), J.line('House', 'With what is in it, 140 files', '<button class="btn sm">Remove</button>')])) + `<div><button class="btn">${icon('plus')}Add a folder</button></div>`, "Google can't limit me to folders, so it will say that I can read everything. My vault refuses the rest.")}
    ${J.from('fixed', J.lines([J.line('File things there too', 'Create, move and change files. Deleting and sharing ask each time', J.onOff(false, 'File things there too'))]))}
    <div><button class="btn primary">${icon('plug')}Sign in at Google</button></div>`);
})();
