// Set up: Connections, a page of Settings. Accounts by space beside the open one, and the keys Jess holds but never shows.
(() => {
  const reconnect = '<button class="btn primary">Reconnect</button>';
  const always = '<span class="small muted">Always on</span>';
  const may = (what, sub, on) => J.line(what, sub, on === undefined ? always : J.onOff(on, what));
  const pickOne = (text, sub, on) => `<button class="opt" aria-pressed="${on}"><i></i><span>${text}${J.note(sub)}</span></button>`;
  const head = (name, sub, acts = '') => `<div class="j-head"><div><h2>${name}</h2><p class="muted">${sub}</p></div><div class="row">${acts}</div></div>`;
  const remove = `<button class="btn delete">${icon('trash')}Remove</button>`;
  const alone = `<p>${J.link('What I can do here without asking', 'settings:What I can do alone')}</p>`;

  const google = (name, sub, acts, showCalendars) => `${head(name, sub, acts)}<div class="j-two">
    ${J.section('What I may use', J.from('fixed', J.lines([may('Mail', 'Read all of it, add labels, write drafts'), may('Calendars', 'Read every one, so your whole day counts'), may('Jess calendar', 'Write your planned tasks there'), may('Travel time', 'In your main calendar, marked busy', true), may('Guests', 'Invite people to events, asking each time', true), may('Drive', 'Only files I make, and folders you share with me', true), may('Contacts', 'Read only', true)])))}
    <div class="j-page">${J.section('Sending mail', `<div class="opts" data-from="fixed">${pickOne('Drafts only', 'You press send in Gmail', true)}${pickOne('Drafts and sending', 'Asks before every send. Needs a new sign-in at Google.', false)}</div>`)}
      ${showCalendars ? J.google.calendars : ''}${J.section('What I asked Google for', '<p>Read mail, write drafts, read calendars, change events, use the files I make, read contacts. Nothing else.</p>')}${alone}<div>${remove.replace('<button', '<button data-go="settings:Remove Google"')}</div></div></div>`;
  const slack = `${head('Slack, Contoso', 'For Work. Failed since 06:10 today.', reconnect + remove)}<p class="j-read">The sign-in has expired, so I can't read their messages. Contoso is missing from your brief since yesterday 18:00.</p>
    ${J.section('What I may use', J.from('setup', J.lines([may('Read the 3 channels you picked', '', true), may('Post messages', 'Asks each time', true)])))}${alone}`;
  const notion = `${head('Notion', 'For Work. Read 20 min ago.', remove)}${J.section('What I may use', J.from('setup', J.lines([may('Read pages you shared', '', true), may('Create and change pages', 'Asks each time', true), may('Delete pages', 'Asks each time', false)])))}${alone}`;
  const key = (name, use, last, site) => `${head(name, use, '<button class="btn">Replace</button><button class="btn delete">Delete</button>')}<dl class="j-facts" data-from="setup"><dt>Saved</dt><dd class="num">02/12/26</dd><dt>Last used</dt><dd>${last}</dd><dt>Goes only to</dt><dd>${site}</dd></dl><p class="small muted j-read">Kept in your vault. It gets used for you, but the model never sees it, and no screen shows it again.</p>`;

  const CATALOG = [['Google', 'Mail, calendar, files'], ['Linear', 'Issues and projects'], ['Notion', 'Pages'], ['Slack', 'Messages'], ['Todoist', 'Tasks']];
  const labeled = (label, body) => `<section class="j-sec"><span class="label">${label}</span>${body}</section>`;
  const add = `${head('Add a connection', 'Anything with an official connection works, also what is not in this list.')}<div class="j-two">
    <div class="j-sec" data-scope><div class="field">${icon('search')}<input data-find aria-label="Find a service" placeholder="Find a service, or paste its address"></div><div class="j-lines" data-from="setup">${CATALOG.map(([n, s]) => `<a class="j-line ${n === 'Linear' ? 'on' : ''}" ${n === 'Google' ? 'data-go="settings:Connect Google"' : ''} data-word="${n} ${s}"><span>${n}${J.note(s)}</span>${icon('right')}</a>`).join('')}</div></div>
    <div class="j-page"><div><h3>Linear</h3><p class="muted">The official connection, run by Linear.</p></div>${labeled('Space', `<div>${J.seg(['Work', 'Personal'], 'Work')}</div>`)}
      ${labeled('What I may use, from Linear\'s own list', J.from('setup', J.lines([may('Read issues and projects', '', true), may('Create and change issues', 'Asks each time', true), may('Delete issues', 'Asks each time', false)])))}
      ${labeled('Who writes in it?', `<div class="opts" data-from="fixed">${pickOne('Other people too', 'What I read there never acts without your yes', true)}${pickOne('Only me', 'I treat it as your own words', false)}</div>`)}
      <div class="j-sec"><div><button class="btn primary">Sign in at Linear</button></div><p class="small muted">You sign in on their site, not here. Then I make one test call and tell you whether it worked.</p></div></div></div>`;

  const items = {
    gwork: google('Google, work account', 'For everything in Work. Read 2 min ago.', ''), ghome: google('Google, personal account', 'For everything in Personal. The sign-in ends on Fri 18/12.', reconnect, true), slack, notion, add,
    k1: key('OpenRouter key', 'For my models', '1 min ago', 'openrouter.ai'), k2: key('Web search key', 'For searching the web', 'yesterday', 'the search service'), k6: key('Google Maps key', 'For places and travel time', '20 min ago', 'maps.googleapis.com'), k3: key('Water company login', 'To send your meter reading', '01/12/26', 'the water company\'s site'),
    k4: key('Backup bucket key', 'For your backups, every hour', 'today 14:00', 'your bucket at storage.example.com'), k5: key('Heartbeat addresses', 'So you hear when I am down', '3 min ago', 'the heartbeat service'),
  };
  const health = (kind, text) => `<span class="row small" style="flex-wrap:nowrap"><span class="dot ${kind}"></span>${text}</span>`;
  const group = (name, rows, on) => `<div class="j-group" data-from="setup"><span class="label">${name}</span>${rows.map(r => J.row(r, on)).join('')}</div>`;
  const list = on => `<div style="padding:0 10px"><button class="btn" data-show="add">${icon('plus')}Add a connection</button></div>
    ${group('Work', [{ id: 'gwork', name: 'Google, work account', right: health('done', 'Working') }, { id: 'slack', name: 'Slack, Contoso', right: health('failed', 'Failed') }, { id: 'notion', name: 'Notion', right: health('done', 'Working') }], on)}
    ${group('Personal', [{ id: 'ghome', name: 'Google, personal account', right: health('soon', 'Ends Fri') }], on)}
    ${group('Keys and logins', [{ id: 'k1', name: 'OpenRouter key' }, { id: 'k2', name: 'Web search key' }, { id: 'k6', name: 'Google Maps key' }, { id: 'k3', name: 'Water company login' }, { id: 'k4', name: 'Backup bucket key' }, { id: 'k5', name: 'Heartbeat addresses' }], on)}`;
  const page = on => J.panes({ list: list(on), items, on, back: 'Connections' });
  J.pages.Connections = phone => page(phone ? '' : 'slack');
  J.pages['Google open'] = () => page('gwork');
  J.pages['Add a connection'] = () => page('add');
})();
