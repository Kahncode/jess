// Every day: the live view. A page Jess had open, which you take over for one step (tech §5.5).
(() => {
  const site = body => `<div style="background:#fff;color:#222;min-height:320px;padding:24px;display:grid;gap:16px;align-content:start;font-family:Arial,sans-serif" data-from="setup">${body}</div>`;
  const PAGES = {
    'A human check': ['lamps.example wants to check you are human', 'https://lamps.example/checkout', site('<b style="font-size:20px">lamps.example</b><div style="border:1px solid #ccc;padding:16px;width:280px;max-width:100%">☐ I am not a robot</div>')],
    'Your bank asks': ['Your bank wants you to confirm €54.80', 'https://secure.bank.example/3ds', site('<b style="font-size:20px">Your bank</b><p>Confirm this payment in your banking app: lamps.example, €54.80.</p>')],
  };
  const view = state => {
    const [title, address, body] = PAGES[state] || PAGES['A human check'], off = state === 'Closed meanwhile';
    const page = off ? `<div class="d-empty"><h2>The page closed while it waited</h2><p class="muted">Nothing was paid. I can fill the cart again and call you at this step.</p><button class="btn">Start again</button></div>` : `<div class="card" style="padding:0;overflow:hidden"><div class="row small" style="padding:8px 12px;border-bottom:1px solid var(--line)" data-from="fixed">${icon('lock')}<span class="grow num" style="overflow-wrap:anywhere">${address}</span></div>${body}</div>`;
    return `<div class="col" style="gap:16px"><div data-from="fixed">${J.back('Inbox', 'inbox:A site needs you')}<h1>${title}</h1><p class="muted">You are in my browser now. What you type goes to this site, and no model sees it.</p></div>${page}${off ? '' : `<div class="row" data-from="fixed"><button class="btn primary">${icon('check')}Done, go on</button><button class="btn">Stop here</button><span class="grow"></span><button class="btn">${icon('external')}Do it in my own browser</button></div>`}</div>`;
  };
  screen({
    id: 'live', group: 'Every day', name: 'Live view', tab: 'Inbox', note: 'The page Jess stopped at, as it is in its browser. You do the step, then Jess goes on. On the phone it opens from the notification.',
    states: ['A human check', 'Your bank asks', 'Closed meanwhile'], desktop: state => `<div class="body narrow">${view(state)}</div>`, phone: view,
  });
})();
