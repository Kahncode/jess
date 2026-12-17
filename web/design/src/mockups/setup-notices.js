// Set up: Notifications, and Tools and models.
(() => {
  const note = (what, sub, on = true) => J.line(what, sub, J.onOff(on, what));
  const tell = (what, sub, how) => J.line(what, sub, J.seg(['At once', 'In my brief'], how), true);
  J.pages.Notifications = () => `<div class="j-two"><div class="j-page">
    ${J.section('Why I may interrupt you', J.from('fixed', J.lines([
      note('A question that can\'t wait', 'Its time runs out before your next check-in'), note('Something you depend on failed', 'One alert per problem'), note('Something you asked for', 'A reminder, or anything in the list below'), note('Your check-ins', '07:00 and 18:00'), note('A session with me starts', 'Wednesday 17:00'),
    ])), 'Only these five. Everything else waits in the inbox.')}
    ${J.section('Tell me when', `${J.from('setup', J.lines([
      tell('The parcel ships', 'Looks every hour', 'At once'), tell('Marta replies about the invoice', 'Ends with the reply', 'At once'), tell('A Lisbon flight changes', 'Until Wed 23/12', 'At once'), tell('My models reach €25', 'Each month', 'In my brief'), tell('Someone books my Friday', 'Always', 'In my brief'),
    ]))}<div class="add"><div class="field"><input aria-label="Tell me when" placeholder="Tell me when the ski pass goes on sale">${icon('mic')}</div><button class="btn">Add</button></div>
      <p class="small muted">Each one is also in ${J.link('Automations', 'automations:All')}, with what it last saw.</p>`, 'Anything you can say. I work out how to check it.')}</div>
    <div class="j-page">${J.section('At most', `<div class="row" data-from="setup"><span class="field j-short"><input value="5" aria-label="Alerts a day" inputmode="numeric"></span><span>a day</span></div>`, "What you asked for doesn't count.")}
    ${J.section('Quiet hours', `<div class="row" data-from="setup"><span class="field j-short"><input value="21:30" aria-label="From"></span><span>to</span><span class="field j-short"><input value="07:00" aria-label="To"></span></div>`, 'They follow your windows and your time zone. Held alerts arrive when they end.')}
    ${J.section('Where', J.from('setup', J.lines([note('This computer', 'When the app is closed'), note('Your phone', 'Only if you are not at the computer'), note('Slack message', '', false)])))}</div></div>`;

  /* Model names are invented */
  const money = value => `<span class="num muted">${value}</span>`, change = '<button class="btn sm">Change</button>';
  J.pages['Tools and models'] = () => `<div class="j-two"><div class="j-page">
    ${J.section('Models', J.from('setup', J.lines([J.line('Conversation', 'Cedar Large', money('€6.10') + change), J.line('Sorting mail and notes', 'Cedar Small', money('€1.20') + change), J.line('Writing drafts', 'Fir Writer', money('€2.40') + change), J.line('Speech to text', 'Fir Voice', money('€0.60') + change)])), 'A new model is tested on your saved examples before it takes over.')}
    ${J.section('Tools', J.from('fixed', J.lines([J.line('Web search', 'Working. If it fails, I say so and stop.', money('€1.10') + change), J.line('Reading pages', 'Through the same service', money('€0') + change), J.line('Browser', 'Goes out from the server', J.seg(['Server', 'Home'], 'Server'), true)])))}</div>
    <div class="j-page">${J.section('Spending', `<div class="j-sec" data-from="setup"><div class="row"><span class="grow">This month</span><span class="num">€11.40 of €30</span></div><div class="meter"><i style="width:38%"></i></div></div><div class="row" style="align-items:end">${J.field('Most per month, in euros', '30', '')}<button class="btn">Save</button></div>`, 'I warn you at 80%. At the limit I stop, and you can still talk to me to raise it.')}
    <p class="small muted">What a tool may do without asking is in ${J.link('What I can do alone', 'settings:What I can do alone')}.</p></div></div>`;
})();
