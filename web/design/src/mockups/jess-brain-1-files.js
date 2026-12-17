// Jess: the files of the Brain, as the tree lists them. Each has a page (how it reads) and some show the file itself.
J.brain = (() => {
  const decide = '<button class="btn sm">Confirm</button><button class="btn sm">Delete</button>';
  const fact = (text, kind, how, actions = '') => J.line(`<span class="sure ${kind}">${text}</span>`, how, actions, true);
  const md = html => J.from('jess', html, 'j-md');
  const section = (title, rows) => J.section(title, J.from('setup', J.lines(rows)));
  const good = text => `<span class="row small"><span class="dot done"></span>${text}</span>`;
  const plain = (path, name, kind, text, links = []) => ({ path, name, kind, page: md(`<p>${text}</p>`), links });

  const contoso = {
    path: 'Companies', name: 'Contoso', kind: 'Company, updated yesterday', links: ['marta', 'quote', 'skill'],
    page: `${md('<p>A client since October. They are waiting for a revised quote for March, and the project starts with a kickoff on Thursday.</p>')}${section('Facts', [
      fact('Marta is the person to write to', 'stated', 'You said so, 03/11/26'), fact('Pays invoices about 10 days late', 'inferred', 'Worked out from the last 4 invoices', decide),
      fact('Wants quotes as a PDF', 'inferred', 'Worked out from 3 quotes', decide), fact('Their office moves in March', 'claimed', 'An email from Marta says so, 10/12/26')])}
      ${section('Before', [J.line('Asked for a second version of the quote', '06/11/26'), J.line('First quote sent', '20/10/26')])}`,
    raw: '---\ntype: company\nupdated: 2026-12-14\n---\nA client since October. They are waiting for a revised quote for\nMarch, and the project starts with a kickoff on Thursday.\n\n## Facts\n- [[Marta]] is the person to write to  (you said, 2026-11-03)\n- Pays invoices about 10 days late  (worked out, 4 invoices)\n- Wants quotes as a PDF  (worked out, 3 quotes)\n- Their office moves in March  (claimed, email 2026-12-10)',
  };
  const CORE = [['You', 'You work for yourself, with two clients: Northwind and Contoso. You work from home on Thursdays.'], ['People', 'Tom, a close friend. Mr. Brandt, the landlord.'], ['This season', 'Run 10 km by June. Ski week 03/02 to 10/02/27.']];
  const core = {
    name: 'Core facts', kind: 'I read this in every conversation, so I keep it short. You can change any of it', links: ['how'],
    page: `${md(CORE.map(([t, p]) => `<div><h3>${t}</h3><p>${p}</p></div>`).join(''))}
      <div class="j-sec j-read" data-from="fixed"><div class="meter"><i style="width:56%"></i></div><span class="small muted">56% full. Half a page is the most it can hold. When it is full, I merge and drop what is old.</span></div>`,
  };
  const OWN = [['Tone', 'Short answers. Say it when a plan looks wrong, once.'], ['What to ask me about', 'Anything that costs money or reaches a client. <ins>Don\'t ask which bike route to take.</ins>'], ['Planning', 'Put hard things in the morning. Leave one evening a week empty.'], ['In Work', 'Write to clients in English. Sign with my first name only.']];
  const how = {
    name: 'How to work with me', kind: 'You wrote this. I can suggest a change; only you make it', links: ['core', 'method'],
    page: `<div class="card"><div><h3>One change to accept?</h3><p class="muted">You told me twice not to ask about bike routes. It is highlighted below.</p></div><div class="row"><button class="btn">Accept</button><button class="btn">Dismiss</button></div></div>
      ${J.from('setup', OWN.map(([t, p]) => `<div><h3>${t}</h3><p>${p}</p></div>`).join(''), 'j-doc j-read')}`,
  };
  const skill = {
    path: 'Skills', name: 'Write a quote', kind: 'Skill, used 11 times. Changed on 12/12/26, after you shortened a quote', links: ['contoso', 'quote', 'method'],
    page: `${md('<p>What to ask first, how to set out the price, and what you always want in a quote. I follow it when you or a client ask for one.</p><h3>Steps</h3><ol style="margin:0;padding-left:20px"><li>Read the last two quotes for this client, and the notes since.</li><li>One page: what they get, the price, the dates.</li><li>Give one price. Offer an option only when they asked.</li><li>Never carry a discount over from another client.</li></ol>')}
      ${section('Checked against', [J.line('The October quote for Contoso', 'Same price and dates', good('Passes')), J.line('A quote with a discount from someone else', 'It must refuse', good('Passes'))])}`,
    raw: '---\nname: write-a-quote\nuse_when: you or a client ask for a quote\n---\n1. Read the last two quotes for this client, and the notes since.\n2. One page: what they get, the price, the dates.\n3. Give one price. Offer an option only when they asked.\n4. Never carry a discount over from another client.',
  };
  const script = {
    path: 'Scripts', name: 'Invoice check', kind: 'Script, no model needed. Ran 214 times, failed twice', links: ['sortmail', 'taxes'],
    page: `${md('<p>Looks through new mail for invoices, saves the PDF to Taxes 2026, and reads the amount and the due date. It tells you only when one is due within a week.</p>')}
      ${section('Used by', [J.line('Check for new invoices', 'Weekdays 14:00', J.link('Open', 'automations:All'))])}
      ${section('Tests', [J.line('12 tests', 'Last run today 03:10, after a shared part changed', good('All pass'))])}`,
    raw: 'from jess_scripts.files import save\nfrom jess_scripts.mail import attachments, new_messages\nfrom jess_scripts.money import read_invoice\n\n\ndef check_invoices(since):\n    """Save new invoices and return those due within a week."""\n    due = []\n    for message in new_messages(since, has_attachment=True):\n        for pdf in attachments(message, kind="pdf"):\n            invoice = read_invoice(pdf)\n            if invoice is None:\n                continue\n            save(pdf, "Taxes 2026/invoices", invoice.file_name)\n            if invoice.days_left &lt;= 7:\n                due.append(invoice)\n    return due',
  };
  const FILES = {
    core, how, method: plain(undefined, 'Your method', 'The default, unchanged', 'One trusted list. Every task gets a next step, and is done, handed over, put off or dropped. Deadlines first, then what matters, then what is quick.'),
    marta: plain('People', 'Marta', 'Person, at Contoso', 'Your contact at Contoso. Prefers email over calls, and replies in the morning.', ['contoso']),
    brandt: plain('People', 'Mr. Brandt', 'Person, the landlord', 'Has the key to the cellar, which is open on Thursdays.', ['boiler']),
    tom: plain('People', 'Tom', 'Person, a friend', 'Lunch about once a month, often at the café on the square.'),
    contoso, northwind: plain('Companies', 'Northwind', 'Company, a client', 'A client since the spring. One call a week, on Monday at 11:30. The workshop is on 14/01/27.', ['weekly', 'plan']),
    bank: plain('Companies', 'The bank', 'Company', 'Offered 3.1% fixed for ten years, if you sign by 31/01/27. The bank says so; you have not confirmed it.', ['call']),
    taxes: plain('Projects', 'Taxes 2026', 'Project notes', 'What is needed by 31/05/27, and where each paper is.', ['invoice']),
    lisbon: plain('Projects', 'Lisbon trip', 'Project notes', 'Two nights, one client call. On foot and by public transport.'),
    boiler: plain('Notes', 'Boiler prices', 'Note, from the building\'s forum', 'Three neighbors paid between €4,600 and €5,500, all with removal of the old one.', ['brandt']),
    ideas: plain('Notes', 'Workshop ideas', 'Note', 'Start with their own pricing page. Two breaks, not one.', ['northwind']),
    today: plain('Journal', '15/12/26', 'Journal. I fill only "What happened"', 'What happened: the outline is done. Lunch with Tom at 12:30.'),
    yesterday: plain('Journal', '14/12/26', 'Journal', 'What happened: five of six done. Northwind wants two breaks.'),
    skill, meet: plain('Skills', 'Read a meeting', 'Skill, used 9 times', 'How I go through a transcript: one topic at a time, what exists already first, and never a new project without asking.', ['weekly']),
    coach: plain('Skills', 'Coach me', 'Skill, used when you ask', 'Facts and dates first, then one question. Never blame.'),
    invoice: script, sortmail: plain('Scripts', 'Sort mail', 'Script, with one model decision per email', 'Rules first. Only what no rule covers goes to a model, which picks one of five labels.'),
    parcel: plain('Scripts', 'Parcel tracker', 'Script, no model needed', 'Asks the carrier once an hour and reports only a change.'),
    quote: plain('Project files', 'quote-march-v2.pdf', 'File in Contoso quote, 2 pages', 'The revised quote for March, with the two extra days.', ['contoso']),
    plan: plain('Project files', 'Workshop plan', 'Document in Northwind workshop. I keep it up to date', 'A half day for 20 people. Outline done, two of three examples found.', ['northwind']),
    weekly: plain('Sources', 'Northwind weekly, 14/12/26', 'Transcript, 52 min, kept as it came', '5 things came out of it: 3 for the workshop, 1 for the pricing page, 1 fact.', ['northwind']),
    call: plain('Sources', 'Call with the bank, 08/12/26', 'Notes, kept as they came', '"3.1 for ten years, but only until the end of January."', ['bank']),
  };
  const FOLDERS = [['People', 42], ['Companies', 17], ['Projects', 12], ['Notes', 136], ['Journal', 311], ['Skills', 14], ['Scripts', 23], ['Project files', 58], ['Sources', 204]];
  return { FILES, FOLDERS };
})();
