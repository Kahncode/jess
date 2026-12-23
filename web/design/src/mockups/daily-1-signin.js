// Every day: a Google sign-in that ended. Jess plans on every calendar or not at all (tech §2.3), so this comes first.
(() => {
  const { facts, work } = DAILY;
  const { MOMENTS } = DAILY.INBOX;
  const part = (title, html) => `<section class="d-sec"><h3>${title}</h3>${html}</section>`;
  const ended = `<div class="card"><div class="row"><span class="dot failed"></span><h3>I can't read your personal calendars</h3></div><p data-from="fixed">Google ended the sign-in today at 08:12, so I've stopped planning. Nothing is lost: sign in again and I carry on from there. Changing your Google password does this, and so does removing my access there.</p><div class="row"><button class="btn primary">Reconnect</button><button class="btn" data-go="settings:Connections">Open Connections</button></div></div>`;
  MOMENTS['Google sign-in ended'] = { key: 'google', group: 'Today', ic: 'warn', title: "I can't read your personal calendars", gist: 'Planning has stopped', right: '08:12', main: ended,
    context: part('What happened', facts([['Account', 'Google, personal account'], ['Last read', 'Today 08:10'], ['Affects', 'Planning, and the Week from today on']])) + part('Still working', '<p class="muted" data-from="fixed">Your work account, reminders and everything you add yourself.</p>') + work('oauth2.googleapis.com/token 400 invalid_grant') };
})();
