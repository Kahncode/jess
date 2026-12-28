// Set up: adding any app (D179, D182). One field, what I found about it, the sign-in, then its tools and a test call.
// Nothing here is a list: each app is looked up when it is asked for.
(() => {
  const head = (name, sub) => `<div class="j-head"><div><h2>${name}</h2><p class="muted">${sub}</p></div></div>`;
  const labeled = (label, body) => `<section class="j-sec"><span class="label">${label}</span>${body}</section>`;
  const facts = rows => `<dl class="j-facts" data-from="fixed">${rows.map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join('')}</dl>`;
  const pickOne = (text, sub, on) => `<button class="opt" aria-pressed="${on}"><i></i><span>${text}${J.note(sub)}</span></button>`;
  const may = (what, sub, on) => J.line(what, sub, J.onOff(on, what));
  const space = on => labeled('Space', `<div>${J.seg(['Work', 'Personal'], on)}</div>`);
  const who = labeled('Who writes in it?', `<div class="opts" data-from="fixed">${pickOne('Other people too', 'What I read there never acts without your yes', true)}${pickOne('Only me', 'I treat it as your own words', false)}</div>`);
  const { secret } = J.guide;

  const add = `${head('Add a connection', 'Any app or service. I look up how it connects today, and show you before I connect anything.')}
    <div class="j-page" style="max-width:560px"><label class="j-sec" style="gap:4px"><span class="label">What do you want to connect?</span><textarea class="d-write" rows="3" aria-label="What do you want to connect?" placeholder="Its name, its address, or a configuration from another assistant"></textarea></label>
    <div><button class="btn primary" data-go="settings:What I found">Look it up</button></div>
    <p class="small muted">Not sure which one? ${J.link('Ask me in a chat', 'chats:Connect an app')}, and I compare what there is.</p></div>`;

  const found = `${head('Linear', 'Not connected yet. This is what I found.')}<div class="j-two"><div class="j-page">
    ${facts([['Address', 'mcp.linear.app/mcp'], ['Found on', J.out('linear.app/docs/mcp')], ['Run by', 'linear.app, the same site'], ['Sign-in', 'On their site']])}
    ${space('Work')}</div><div class="j-page">${who}<div><button class="btn primary" data-go="settings:Pick its tools">${icon('plug')}Sign in at Linear</button></div></div></div>`;

  const warned = `${head('Ledgerly', 'Not connected yet. Check one thing first.')}<div class="j-two"><div class="j-page">
    <div class="card" data-from="fixed"><div class="row" style="flex-wrap:nowrap;align-items:start">${icon('warn')}<div><h3>This isn't from Ledgerly</h3><p class="muted">Someone else made it. They will see what I send, your key included.</p></div></div></div>
    ${facts([['Package', 'ledgerly-tools 1.4.2'], ['Found on', J.out('ledgerly-tools.example')], ['Run by', 'ledgerly-tools.example, new since 09/12/26'], ['Runs', 'On your server, apart from everything else'], ['Reaches only', 'api.ledgerly.example']])}</div>
    <div class="j-page">${space('Work')}${secret('Ledgerly key')}<div class="row"><button class="btn">Connect anyway</button><button class="btn" data-go="settings:Add a connection">Look for another</button></div></div></div>`;

  const tools = `${head('Linear', 'For Work. Connected just now.')}<div class="j-two"><div class="j-page">
    ${J.section('It works', J.from('fixed', J.lines([`<div class="j-line"><span class="row" style="flex-wrap:nowrap"><span class="dot done"></span><span>I read your projects${J.note('4 projects, 31 open issues')}</span></span></div>`])))}
    ${J.section('What I may read', J.from('setup', J.lines([may('Issues and projects', '', true), may('Comments', '', true), may('Customers', '', true)])), 'On from the start.')}</div>
    <div class="j-page">${J.section('What I may do', J.from('setup', J.lines([may('Create and change issues', 'Asks each time', true), may('Comment', 'Asks each time', true), may('Delete issues', 'Asks each time', false)])), "From Linear's own list. If it changes, I ask before I use what is new.")}
    <div><button class="btn primary" data-go="settings:Connections">Done</button></div></div></div>`;
  J.connect = { add, found, warned, tools };
})();
