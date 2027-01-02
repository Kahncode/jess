// Set up: mail in a Google account. What Jess may do there, and how far back it looks.
(() => {
  const pick = (text, sub, on) => `<button class="opt" aria-pressed="${on}"><i></i><span>${text}${J.note(sub)}</span></button>`;
  const may = (what, sub, on) => J.line(what, sub, on === undefined ? '<span class="small muted">With mail, always</span>' : J.onOff(on, what));

  /** What Jess may do in the mailbox. Only what is on is asked of Google (D141). */
  const mail = ({ on = true, send = false, sort = false, away = true } = {}) => J.section('Mail', J.from('fixed', J.lines([
    J.line('Use mail in this account', 'Off, I only use calendars and contacts', J.onOff(on, 'Use mail in this account')),
    may('Read it and write drafts', 'All of it but Spam and Trash. I never delete an email'),
    may('Send', 'Asks before every send, unless you allow someone by name', send), may('Label and archive', "Asks first, until you say I needn't", sort), may('Turn on automatic replies', 'For your time off. Shows you the text first', away)])));
  /** How far back Jess looks for the people you know: addresses and dates, no model and no cost (D146). */
  const lookBack = J.section('How far back should I look for people?', `<div class="opts" data-from="fixed">${pick('3 months', '', false)}${pick('A year', 'Suggested. About 10 min, in the background', true)}${pick('Everything', 'About an hour for 40,000 emails', false)}${pick("Don't look back", 'I learn who you know from now on', false)}</div>`, 'I add everyone you wrote to, with when you last spoke. I read only names, addresses and dates, so it costs nothing.');
  J.google = { mail, lookBack };
})();
