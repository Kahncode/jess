// Set up: Notifications, and Tools and models.
(() => {
  const note = (what, sub, on = true) => J.line(what, sub, J.onOff(on, what));
  const tell = (what, sub, how) => J.line(what, sub, J.seg(['At once', 'In my brief'], how), true);
  J.pages.Notifications = () => `<div class="j-two"><div class="j-page">
    ${J.section('Why I may interrupt you', J.from('fixed', J.lines([
      note('A question that can\'t wait', 'Its time runs out before your next check-in'), note('Something you depend on failed', 'One alert per problem'), note('Something you asked for', 'A reminder, or anything in the list below'), note('Your check-ins', '07:00 and 18:00'), note('A session with me starts', 'Wednesday 17:00'),
    ])), 'Only these five. Everything else waits in the inbox.')}
    ${J.section('Tell me when', `${J.from('setup', J.lines([
      tell('The parcel ships', 'Looks every hour', 'At once'), tell('Marta replies about the invoice', 'Ends with the reply', 'At once'), tell('A Lisbon flight changes', 'Until Wed 23/12', 'At once'), tell('My models reach $15', 'Each month', 'In my brief'), tell('Someone books my Friday', 'Always', 'In my brief'),
    ]))}<div class="add"><div class="field"><input aria-label="Tell me when" placeholder="Tell me when the ski pass goes on sale">${icon('mic')}</div><button class="btn">Add</button></div>
      <p class="small muted">Each one is also in ${J.link('Automations', 'automations:All')}, with what it last saw.</p>`, 'Anything you can say. I work out how to check it.')}</div>
    <div class="j-page">${J.section('At most', `<div class="row" data-from="setup"><span class="field j-short"><input value="5" aria-label="Alerts a day" inputmode="numeric"></span><span>a day</span></div>`, "What you asked for doesn't count.")}
    ${J.section('Quiet hours', `<div class="row" data-from="setup"><span class="field j-short"><input value="21:30" aria-label="From"></span><span>to</span><span class="field j-short"><input value="07:00" aria-label="To"></span></div>`, 'They follow your windows and your time zone. Held alerts arrive when they end.')}
    ${J.section('Where', J.from('setup', J.lines([note('This computer', 'When the app is closed'), note('Your phone', 'Only if you are not at the computer'), note('Slack message', '', false)])))}</div></div>`;

  /* Model names are invented */
  const money = value => `<span class="num muted">${value}</span>`, allow = (name, spent, most) => J.line(name, '', `${money(spent)}<span class="field j-short"><input value="${most}" placeholder="No limit" aria-label="Most a month for ${name}"></span>`), change = '<button class="btn sm">Change</button>';
  J.pages['Tools and models'] = () => `<div class="j-two"><div class="j-page">
    ${J.section('Models', J.from('setup', J.lines([J.line('Main model', 'Cedar Large · about $4 per million words read, $20 written', money('$9.20 this month') + change), J.line('Cheap model', 'Cedar Small · about $0.30 per million words read, $1.40 written', money('$2.10 this month') + change)])) + J.summary('Models by job', J.from('fixed', J.lines([J.line('Conversation', 'Main', change), J.line('Planning', 'Main', change), J.line('Drafting', 'Main', change), J.line('Sorting', 'Cheap', change), J.line('Summaries', 'Cheap', change)]))), 'Each job uses one of the two. Speech needs its own kind of model, and asks when it arrives.')}
    ${J.section('Tools', J.from('fixed', J.lines([J.line('Web search', '$0.005 a search. If it fails, I say so and stop.', money('$1.10 this month') + change), J.line('Reading pages', 'Free, through the same service', money('$0 this month') + change), J.line('Browser', 'Goes out from the server', J.seg(['Server', 'Home'], 'Server'), true)])))}</div>
    <div class="j-page">${J.section('Model and search costs', `<div class="j-sec" data-from="setup"><div class="row"><span class="grow">This month</span><span class="num">$13.00 of $20</span></div><div class="meter"><i style="width:65%"></i></div>${J.link('See model and search costs', 'activity:Model and search costs')}</div><div class="row" style="align-items:end">${J.field('Most per month, in dollars', '20', '')}<button class="btn">Save</button></div>`, 'I warn you at 80%. At the limit, what I do by myself stops; I still answer what you type.')}
    ${J.section('Cost limits by space and project', J.from('setup', J.lines([allow('Work', '$8.40', '$12'), allow('Personal', '$4.60', ''), allow('Northwind workshop', '$1.90', '$5'), allow('Sort new mail', '$2.20', '')])), 'Optional. A project or routine sets its own on its page; anything without one counts against the month.')}
    <p class="small muted">What a tool may do without asking is in ${J.link('What I can do alone', 'settings:What I can do alone')}.</p></div></div>`;

  /* The soul file: yours to write. Loaded in every conversation, so it is short. */
  const SOUL = 'Be dry and brief.\nCall me by my first name.\nWhen a plan looks too full, say so once, then do what I ask.';
  J.pages['How to work with me'] = () => `<div class="j-page">${J.section('Voice and character', J.from('setup', `<textarea class="d-write" aria-label="Voice and character">${SOUL}</textarea>`) + '<div class="j-sec" data-from="fixed"><div class="meter"><i style="width:22%"></i></div><div class="row"><span class="small muted grow">22% full. I read all of it in every conversation.</span><button class="btn">Save</button></div></div>', 'Optional. Leave it empty and I stay plain.')}</div>`;
})();
