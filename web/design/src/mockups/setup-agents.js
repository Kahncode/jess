// Set up: keys for your other agents, a part of Connections (D130, D183).
(() => {
  const head = (name, sub, acts = '') => `<div class="j-head"><div><h2>${name}</h2><p class="muted">${sub}</p></div><div class="row">${acts}</div></div>`;
  const may = (what, sub, on) => J.line(what, sub, J.onOff(on, what));
  const rights = talk => J.section('What it may do', J.from('fixed', J.lines([
    may('Read', 'Tasks, projects, goals and their notes', true), may('Add', 'What it adds waits for your yes', true), may('Update', 'Say what is done, or that it is working on it', true),
    may('Talk to me', 'Ask me things and give me work. It can learn what I know in these spaces', talk)])), 'It can never approve, change a setting or a rule, or see a key.');
  const spaces = J.section('Where', J.picks(['Work', 'Personal'], ['Work']));
  const limits = J.section('Limits', `<div class="row">${J.field('Ends on', '', 'Never')}${J.field('Most a month, in dollars', '', 'No limit')}</div>`);

  const agent = `${head('Claude Code', 'For Work. Last here 12 min ago.', '<button class="btn">New key</button><button class="btn delete">Remove</button>')}<div class="j-two"><div class="j-page">${rights(true)}${spaces}</div><div class="j-page">
    ${J.section('Lately', J.from('setup', J.lines([J.line('Marked "Fix the invoice export" done', 'Today 10:12'), J.line('Asked me what Northwind decided about the logo', 'Today 09:58', J.link('Open the chat', 'chats:Another agent')), J.line('Added "Renew the certificate"', 'Yesterday 17:40. Waiting for your yes')])))}
    <p>${J.link('All it did', 'activity')}</p>${limits}</div></div>`;
  const make = `${head('Let another agent in', 'Any agent on your own devices. Each gets a key of its own.')}<div class="j-two"><div class="j-page">${J.field('Its name', '', 'Claude Code')}${rights(false)}</div><div class="j-page">${spaces}${limits}<div><button class="btn primary" data-go="settings:An agent's key">Make its key</button></div></div></div>`;
  const CONFIG = '{\n  "mcpServers": {\n    "jess": {\n      "type": "http",\n      "url": "https://jess.example.ts.net/mcp",\n      "headers": { "Authorization": "Bearer jess_example_key" }\n    }\n  }\n}';
  const key = `${head('Claude Code can come in', 'Copy this now. The key is not shown again.')}<div class="j-page" style="max-width:640px">${J.code(CONFIG)}<p>Add it to the agent's MCP servers. For a script, the address is ${J.out('jess.example.ts.net/api')}, with the same key.</p><p class="small muted">It works only on devices in your tailnet.</p><div><button class="btn primary" data-go="settings:Another agent">Done</button></div></div>`;
  J.agents = { agent, make, key };
})();
