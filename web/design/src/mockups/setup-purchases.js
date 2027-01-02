// Set up: Purchases, the browser, and logins for sites (D215 to D219).
(() => {
  const { secret } = J.guide;
  const pick = (text, sub, on) => `<button class="opt" aria-pressed="${on}"><i></i><span>${text}${J.note(sub)}</span></button>`;
  const inside = (back, title, sub, body) => `<div class="j-page" style="max-width:640px">${J.back(back, `settings:${back}`)}<div class="j-head"><div><h2>${title}</h2><p class="muted">${sub}</p></div></div>${body}</div>`;
  const budget = (name, sub, spent, share) => `<div class="j-sec" style="gap:4px"><div class="row"><span class="grow">${name}${J.note(sub)}</span><span class="num muted">${spent}</span><button class="btn sm">Change</button></div><div class="meter"><i style="width:${share}%"></i></div></div>`;
  const bought = (name, sub, price) => J.line(name, sub, `<span class="num">${price}</span>`);

  J.pages.Purchases = () => `<div class="j-two"><div class="j-page">
    ${J.section('Who pays', `<div class="opts" data-from="fixed">${pick('You pay', 'I fill the cart and hand it to you', false)}${pick('I pay, once you approve', 'Each time, with your passkey, for the exact order', true)}</div>`, 'I never buy anything without asking.')}
    ${J.section('Your card', J.from('setup', J.lines([J.line('Card ending 4242', 'Until 09/28. In your vault; the model never sees it', '<button class="btn sm">Replace</button><button class="btn sm delete">Delete</button>')])) + '<p class="small muted">I don\'t keep its security code. You type it when you approve.</p>', 'When a shop takes payments made for agents and you connected one, I use that instead.')}</div>
    <div class="j-page">${J.section('Budgets', `<div class="j-sec" data-from="setup">${budget('Fashion', '€2,000 a year', '€640 spent', 32)}${budget('Home repairs', '€6,000, for the project', '€280 spent', 5)}</div><div><button class="btn">${icon('plus')}Add a budget</button></div>`, 'Only what I buy counts. I warn you on the card when an order goes over.')}
    ${J.section('What I bought', J.from('setup', J.lines([bought('Desk lamp', 'lamps.example, Sat 12/12. Order 88213', '€49.90'), bought('Two train tickets', 'rail.example, Thu 03/12. Order R-5521', '€118.00')])))}</div></div>`;

  J.pages['Logins for sites'] = () => inside('Connections', 'Logins for sites', 'I sign in where you ask me to do something. The model never sees a password, and each goes only to its own site.', `
    ${J.from('setup', J.lines([J.line('lamps.example', 'alex@home.example. Signed in since 12/12', '<button class="btn sm">Sign out</button><button class="btn sm delete">Delete</button>'), J.line('water.example', 'Customer 20418. Signed out', '<button class="btn sm delete">Delete</button>')]))}
    <div class="row"><button class="btn">${icon('plus')}Add one</button><button class="btn" data-go="settings:Bring logins over">Bring them from a password manager</button></div>`);
  const found = (site, who, on) => `<label class="j-line"><span>${site}${J.note(who)}</span><input type="checkbox" ${on ? 'checked' : ''} aria-label="Keep ${site}"></label>`;
  J.pages['Bring logins over'] = () => inside('Connections', 'Which ones may I use?', 'From your password manager\'s export, a CSV file. 143 logins in it. Pick only what you want me to sign in to.', `
    <div class="field">${icon('search')}<input aria-label="Find a site" placeholder="Find a site"></div>
    <div class="j-lines" data-from="setup">${found('lamps.example', 'alex@home.example', true)}${found('rail.example', 'alex@home.example', true)}${found('bank.example', 'alex', false)}${found('forum.example', 'alex_w', false)}</div>
    <div class="row"><button class="btn primary">Keep 2</button><button class="btn">Cancel</button></div>
    <p class="small muted">I kept nothing of the file. Delete it from your computer: it holds every password in plain text.</p>`);

  const rule = (site, way) => J.line(site, '', `${J.seg(['Server', 'Home', 'Cloud'], way)}<button class="btn sm p-square" aria-label="Remove ${site}">${icon('trash')}</button>`, true);
  J.pages['The browser'] = () => inside('Tools and models', 'The browser', 'For things only a website lets me do: fill a form, book, buy.', `
    ${J.section('Where it goes out from', `<div data-from="fixed">${J.seg(['Server', 'Home', 'Cloud'], 'Server')}</div>`, 'Some shops and banks refuse servers.')}
    ${J.section('For these sites', J.from('setup', J.lines([rule('lamps.example', 'Home'), rule('*.bank.example', 'Home')])) + `<div><button class="btn">${icon('plus')}Add a site</button></div>`)}
    ${J.section('When your home computer is off', `<div class="opts" data-from="fixed">${pick('Wait for it', 'I go on when it is back', true)}${pick('Go out from the server', '', false)}${pick('Use the cloud browser', '', false)}</div>`)}
    ${J.section('Cloud browser', `${J.field('Address', '', 'wss://')}${secret('Key')}<div><button class="btn">Test it</button></div>`, 'Any service that gives an address to drive a browser. It sees what I type there, passwords and card included.')}`);
})();
