// Set up: reading pages from home (D181), and what I see in Drive (D184). Both are pages reached from Settings.
(() => {
  const { step, secret, help } = J.guide;
  const inSettings = (back, title, sub, body) => `<div class="j-page" style="max-width:640px">${J.back(back, `settings:${back}`)}<div class="j-head"><div><h2>${title}</h2><p class="muted">${sub}</p></div></div>${body}</div>`;
  // Tailscale's default rule, from "*" to "*", would cancel ours: it starts from your own devices instead (D191)
  const RULES = `"tagOwners": {
  "tag:jess-exit": ["autogroup:admin"],
},
"grants": [
  {"src": ["autogroup:member"], "dst": ["*"], "ip": ["*"]},
  {"src": ["tag:jess-exit"], "dst": ["autogroup:internet"], "ip": ["*"]},
],`;
  const key = secret('Tailscale key', '', 'Used once, to join your tailnet, and kept nowhere. I never see it.');
  J.pages['Read from home'] = () => inSettings('Tools and models', 'Browse from home', 'Sites and search engines often refuse servers. Through a computer at home they let me in, and I get no access to your home network. About 5 minutes, once.', `
    ${step(1, 'Let your computer pass my traffic on', '', `In Tailscale on that computer, choose "Exit node", then "Run exit node". On Linux, it takes ${J.out('two commands')}. Then find it in ${J.out('Machines')}, choose "Edit exit node" in its menu, and tick "Allow exit node routing".`)}
    ${step(2, 'Give me a rule and a key', `${J.code(RULES)}<p class="muted">Your own devices still reach everything, this server too. A device with a tag can be reached, but reaches nothing until a rule names it. Then, in ${J.out('Keys')}, choose "Generate auth key": leave Reusable off, turn on Pre-approved and Tags, and pick tag:jess-exit.</p>${key}`, `In ${J.out('Access controls')}, JSON editor, put these lines in place of "grants", or of "acls" if you have that instead, then save. Keep any other tag or rule you wrote, but none that starts from "*": rules add up, so that one would let me reach your devices.`)}
    ${step(3, 'Choose the computer', J.from('setup', `<div>${J.seg(['Desk computer', 'Laptop'], 'Desk computer')}</div>`))}
    ${help('')}<div><button class="btn primary" data-go="settings:Tools and models">Test it</button></div>`);
  const pick = (text, sub, on) => `<button class="opt" aria-pressed="${on}"><i></i><span>${text}${J.note(sub)}</span></button>`;
  J.pages['What I see in Drive'] = () => inSettings('Connections', 'What I see in Drive', 'Google, personal account. I search Drive where it is and never copy it.', `
    <div class="opts" data-from="fixed">${pick('Only files I make', '', false)}${pick('Also notes from Google Meet', 'What Gemini writes in meetings you host, wherever it is saved', false)}${pick('Also folders you pick', 'And the notes from Google Meet', true)}${pick('All of it', '', false)}</div>
    ${J.section('Folders', J.from('setup', J.lines([J.line('Ski week', 'With what is in it, 23 files', '<button class="btn sm">Remove</button>'), J.line('House', 'With what is in it, 140 files', '<button class="btn sm">Remove</button>')])) + `<div><button class="btn">${icon('plus')}Add a folder</button></div>`, "Google can't limit me to folders, so it will say that I can read everything. My vault refuses the rest.")}
    ${J.from('fixed', J.lines([J.line('File things there too', 'Create, move and change files. Deleting and sharing ask each time', J.onOff(false, 'File things there too'))]))}
    <div><button class="btn primary">${icon('plug')}Sign in at Google</button></div>`);
})();
