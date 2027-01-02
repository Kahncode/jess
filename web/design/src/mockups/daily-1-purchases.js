// Every day: a purchase to approve, an order that changed, and a payment nobody can be sure of (D215, D216).
(() => {
  const { facts } = DAILY, { MOMENTS, LINES } = DAILY.INBOX;
  const part = (title, html) => `<section class="d-sec"><h3>${title}</h3>${html}</section>`;
  const order = (total, lamp) => [['Shop', 'lamps.example'], ['Items', `1 × Desk lamp, oak, <span class="num">${lamp}</span>`], ['Delivery', 'Home, by Sat 19/12. <span class="num">€4.90</span>'], ['Total', `<b class="num">${total}</b>, taxes included`], ['Paid with', 'Card ending 4242']];
  const code = `<label class="col" style="gap:4px"><span class="label">Security code of the card</span><span class="field secret j-short">${icon('lock')}<input type="password" inputmode="numeric" aria-label="Security code of the card"></span><span class="small muted">Used once, then forgotten. I never see it.</span></label>`;
  const card = ({ title = 'Buy this', rows, warn, foot }) => `<div data-from="fixed"><div class="approval"><div class="title">${icon('lock')}${title}</div><dl>${rows.map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join('')}</dl>${warn ? `<div class="warn">${icon('warn')}<span>${warn}</span></div>` : ''}<div class="col">${code}<div class="row"><button class="btn" data-answer="Buy it">Buy it</button><button class="btn" data-answer="Change it">Change it</button><button class="btn" data-answer="Don't buy">Don't buy</button></div><p class="small muted">${foot}</p></div></div></div>`;
  const asked = part('What you asked', DAILY.quote('You, in "Desk", today 10:12', 'Buy the oak lamp we looked at, if it is under €60.'));
  const left = (spent, after) => part('Your budget', facts([['Home', '€400 a year'], ['Spent so far', `<span class="num">${spent}</span>`], ['After this', `<span class="num">${after}</span> left`]]));
  const FOOT = 'If anything changes or the total is higher, I buy nothing and ask again. Expires today at 18:00.';

  MOMENTS['A purchase to approve'] = { key: 'buy', group: 'Today', ic: 'lock', title: 'Buy the desk lamp', gist: '€54.80 at lamps.example', right: '18:00', soon: true, main: card({ rows: order('€54.80', '€49.90'), foot: FOOT }), context: asked + left('€118.00', '€227.20') };
  MOMENTS['The order changed'] = { key: 'rebuy', group: 'Today', ic: 'lock', title: 'The lamp costs €6 more now', gist: 'I bought nothing', right: '18:00', soon: true, main: card({ rows: order('€60.80', '€55.90'), warn: 'You approved <b class="num">€54.80</b>. The lamp went from €49.90 to €55.90. <b>Nothing was paid.</b>', foot: FOOT }), context: asked + left('€118.00', '€221.20') };
  MOMENTS['Not sure I paid'] = {
    key: 'paid', group: 'Today', ic: 'warn', title: "I can't tell if the lamp is paid", gist: 'I stopped while paying', right: '',
    main: '<div class="card"><div class="row" style="flex-wrap:nowrap"><span class="dot failed"></span><h3>I can\'t tell if the lamp is paid</h3></div><p data-from="fixed">I was stopped while the shop was taking the payment, at 10:41. Look at your orders there, or at your bank. I won\'t pay again.</p><div class="row"><button class="btn" data-answer="It was paid">It was paid</button><button class="btn" data-answer="It wasn\'t paid">It wasn\'t</button></div></div>',
    context: part('What you approved', facts(order('€54.80', '€49.90'))) + '<a class="d-link" href="#inbox">Open your orders at lamps.example</a>',
  };
  MOMENTS['A site needs you'] = {
    key: 'site', group: 'Today', ic: 'external', title: 'lamps.example wants to check you are human', gist: '1 step, then I go on', right: '10:58', soon: true,
    main: '<div class="card decision"><div data-from="fixed"><h3>lamps.example wants to check you are human</h3><p class="muted">I was buying the desk lamp. Do this one step and I go on from there.</p></div><div class="row"><button class="btn primary" data-go="live:A human check">Open the page</button><button class="btn" data-answer="Leave it">Leave it</button></div><div class="row small"><span class="dot soon"></span><span>The page stays open until 10:58. After that I start it again when you come.</span></div></div>',
    context: part('What I did so far', facts([['Cart', '1 × Desk lamp, oak'], ['Delivery', 'Home, by Sat 19/12'], ['Paid', 'Nothing yet']])),
  };
  Object.assign(LINES, { 'Buy it': ['Buying it now. I tell you when it is done.'], "Don't buy": ["Not bought. I won't ask again unless you bring it up."], 'It was paid': ['Noted. It counts in your budget.'], "It wasn't paid": ['Noted. Ask me again if you still want it.'] });
})();
