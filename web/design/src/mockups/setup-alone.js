// Set up: What I can do alone. One list of actions per connection, read from the connection itself. Not listed means ask.
(() => {
  const LEVELS = ['Ask me', 'Tell me after', 'Just do it'];
  const C = [
    { id: 'own', name: 'Your plan and tasks', from: 'Jess', made: 'Built in', acts: [
      ['Move planned tasks', 1], ['Plan a new task', 1], ['Mark a task done when I see it happened', 1, [2]], ['Add a task from your own notes', 2], ['Add a task from an email', 0], ['Add a task from a meeting', 0], ['Drop a task', 0], ['Change a deadline', 0], ['Start a new project', 0]] },
    { id: 'work', name: 'Work I take', from: 'Jess', made: 'Learned from your answers. A new kind of work asks first. Whatever I send, buy or sign asks too.', acts: [
      ['Compare offers, in Personal', 1], ['Prepare bills, in Personal', 1], ['Draft a letter, in Personal', 0], ['Find examples for a workshop, in Work', 0]] },
    { id: 'gwork', name: 'Google, work account', from: 'Google', made: 'From Google\'s own list, read today 03:00. 2 new actions since last week, both ask.', acts: [
      ['Write a reply when someone expects one', 1], ['Add a label', 0], ['Archive an email that needs nothing', 0], ['Write planned tasks to the Jess calendar', 2], ['Add travel time to your main calendar', 1], ['Email office@accountant.example', 1], ['Send an email to anyone else', 0], ['Reply to an invitation', 0], ['Create, move or change an event without guests', 0], ['Delete an event without guests', 0, [2]], ['Move or change an event with guests', 0], ['Invite guests', 0], ['Delete an event with guests', 0, [2]], ['Create a file in Drive', 0], ['Change a file I made', 0], ['Share a file', 0], ['Delete a file I made', 0, [2]], ['Add a contact', 0], ['Change a contact', 0]], more: 6 },
    { id: 'ghome', name: 'Google, personal account', from: 'Google', made: 'From Google\'s own list, read today 03:00.', acts: [['Write a reply when someone expects one', 0], ['Archive an email that needs nothing', 2], ['Add travel time to your main calendar', 1], ['Send an email', 0], ['Create, move or change an event without guests', 0], ['Delete an event without guests', 0, [2]]], more: 17 },
    { id: 'slack', name: 'Slack, Contoso', from: 'Slack', made: 'From Slack\'s own list. It can\'t be read since 06:10, so this is yesterday\'s.', acts: [['Post a message', 0], ['Reply in a thread', 0], ['React with an emoji', 0], ['Set your status', 0], ['Create a channel', 0]], more: 9 },
    { id: 'notion', name: 'Notion', from: 'Notion', made: 'From Notion\'s own list, read today 03:00.', acts: [['Comment on a page', 1], ['Create a page', 0], ['Change a page', 0], ['Move a page', 0], ['Delete a page', 0, [2]]], more: 13 },
    { id: 'web', name: 'Websites', from: 'Built in', made: 'Built in', acts: [['Search and read public pages', 2], ['Fill in a form', 0], ['Sign in to a site', 0], ['Send your meter reading to the water company', 1]] },
    { id: 'money', name: 'Money', from: 'Built in', made: 'Always asks, with your passkey', acts: [['Prepare a cart', 1], ['Buy something', 0, [1, 2]], ['Start a subscription', 0, [1, 2]]] },
  ];
  const act = ([name, level, locked = []]) => `<div class="j-rule" style="grid-template-columns:minmax(0,1fr) auto" data-word="${name}"><span>${name}</span>${J.seg(LEVELS, LEVELS[level], locked.map(i => LEVELS[i]))}</div>`;
  const pane = c => {
    const free = c.acts.filter(a => a[1]), asks = c.acts.filter(a => !a[1]), total = c.acts.length + (c.more || 0);
    return `<div class="j-page" data-scope><div class="j-head"><div><h2>${c.name}</h2><p class="small muted" data-from="fixed">${c.made}</p></div><div class="field" style="width:260px;height:36px">${icon('search')}<input data-find aria-label="Find an action" placeholder="Find one of ${total} actions"></div></div>
      ${free.length ? `<section class="j-sec"><h3>I do these without asking</h3>${J.from('setup', free.map(act).join(''))}</section>` : '<p>Nothing here happens without your yes.</p>'}
      <section class="j-sec"><h3>These ask first</h3>${J.from('setup', asks.map(act).join(''))}${c.more ? `<div><button class="btn sm">Show ${c.more} more</button></div>` : ''}</section></div>`;
  };
  const list = on => `<div class="j-sec" style="padding:0 10px"><p class="small muted">What only affects you and can be undone, I do when you ask for it in a chat. Everything else asks first, unless you allow it here or tick "Don't ask again" on a card.</p></div>
    <div class="j-group" data-from="setup">${C.map(c => { const free = c.acts.filter(a => a[1]).length; return J.row({ id: c.id, name: c.name, sub: free ? `${free} of ${c.acts.length + (c.more || 0)} without asking` : `All ${c.acts.length + (c.more || 0)} ask` }, on); }).join('')}</div>`;
  const items = Object.fromEntries(C.map(c => [c.id, pane(c)]));
  J.pages['What I can do alone'] = phone => J.panes({ list: list(phone ? '' : 'gwork'), items, on: phone ? '' : 'gwork', back: 'All connections' });
})();
