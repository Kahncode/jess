// Every day: the work Jess takes. It offers, learns from the answers, and comes back with what it made.
(() => {
  const { question, facts, work } = DAILY;
  const { MOMENTS, LINES } = DAILY.INBOX;
  const part = (title, html) => `<section class="d-sec"><h3>${title}</h3>${html}</section>`;
  const table = (heads, rows) => `<table data-from="jess"><tr>${heads.map(h => `<th>${h}</th>`).join('')}</tr>${rows.map(r => `<tr>${r.map(c => `<td class="num">${c}</td>`).join('')}</tr>`).join('')}</table>`;
  const task = facts([['Task', 'Renew the car insurance'], ['Who', 'You'], ['Due', '14/01/27'], ['Space', 'Personal']]);
  const OFFERS = table(['', 'Yours', 'First', 'Second'], [['A year', '€612', '€480', '€455'], ['You pay first', '€300', '€300', '€600'], ['Help abroad', 'Yes', 'Yes', 'No']]);

  const insurance = question({ q: 'Which car insurance do you want?', why: 'I compared six. These two are better than yours, and the second leaves out help abroad.', options: [['The first, €480 a year', 'Suggested'], 'The second, €455 a year', 'Keep mine, €612'], by: 'Decide by 31/12. Then I fill in the form, and you sign it' });
  const lunch = question({ q: 'Tell you the school lunch every Monday?', why: 'You asked me for it three Mondays in a row.', options: ['Every Monday, in the brief', 'No'], by: 'You can stop it in Automations' });
  const trust = question({ q: 'Compare offers without asking first?', why: 'You said yes the last five times. I only look and compare: buying or signing still asks you.', options: ['Compare without asking', 'Keep asking'], by: 'For Personal only. I ask this once' });
  DAILY.WORK = { insurance, lunch, trust, OFFERS, task };

  Object.assign(MOMENTS, {
    'Work I can take': { key: 'offer', group: 'No rush', ic: 'plus', title: 'Compare car insurances?', gist: 'Yours renews on 14/01/27', right: '',
      main: question({ q: 'Shall I compare car insurances for you?', why: 'Yours renews on 14/01/27 at €612. I bring you the best two, side by side.', options: [['Compare them', 'Suggested'], "I'll do it myself", 'Not this one'], allow: "Don't ask again to compare offers, in Personal", by: 'No rush' }),
      context: part('Your task', task) + part('What I would do', facts([['Without you', 'Read the offers, compare them, fill in the form'], ['With your yes', 'Send anything, or sign up']])) },
    'My work is ready': { key: 'ready', group: 'This week', ic: 'check', title: 'Which car insurance do you want?', gist: 'I compared six. Two are better', right: '31/12', main: insurance,
      context: part('Side by side', OFFERS) + part('Your task', task) + work('read your policy<br>read 9 pages on 6 sites<br>compared 6 offers<br>6 minutes · $0.18') },
    'I need to know something': { key: 'asks', group: 'This week', ic: 'chat', title: 'Does Tom drive your car too?', gist: 'It changes which insurance fits', right: 'Fri',
      main: question({ q: 'Does Tom drive your car too?', why: 'A second driver adds €60 to €210 a year, so it changes which offer is best. Your policy names only you.', options: ['Yes, he does', 'No, only me'], by: 'The comparison waits for this. I go on with my other work' }),
      context: part('So far', OFFERS) + part('Your task', task) },
    "I couldn't do it": { key: 'stuck', group: 'This week', ic: 'warn', title: "I couldn't compare the insurances", gist: 'Four of six want a phone call', right: 'Fri',
      main: question({ q: 'I could only compare two of six insurances', why: 'The other four give a price by phone only. I kept what I found, with their numbers.', options: [["I'll call them", 'The task goes back to you'], 'Choose from these two', 'Leave it for now'], by: 'No rush' }),
      context: part('What I found', OFFERS) + part('To call', facts([['Harbour', '555 0101'], ['Northline', '555 0102'], ['Fernside', '555 0103'], ['Oakwell', '555 0104']])) },
    'Stop asking?': { key: 'trust', group: 'No rush', ic: 'sliders', title: 'Compare offers without asking first?', gist: 'You said yes five times in a row', right: '', main: trust,
      context: part('Your last answers', facts([['Car insurance', 'Yes, 15/12'], ['Boiler quotes', 'Yes, 02/12'], ['Phone plan', 'Yes, 20/11'], ['Trains for ski week', 'Yes, 14/11'], ['Desk lamp', 'Yes, 03/11']])) + '<p class="small muted" data-from="fixed">You can take it back in <button class="d-link" data-go="settings:What I can do alone">What I can do alone</button>.</p>' },
  });
  MOMENTS['A change from an email'] = { key: 'skill', group: 'No rush', ic: 'edit', title: 'Give prices with and without tax?', gist: 'For the quotes I write', right: '',
    main: question({ q: 'Give prices with and without tax in quotes?', why: "Marta wrote that prices without tax confuse her accounting. I learned this from her email, so I ask first.", options: ['Do it from now on', 'Leave it as it is'], by: 'No rush' }),
    context: part('What would be different', facts([['Before', 'Total: €4,800'], ['After', 'Total: €4,800, €5,760 with tax']])) + '<p class="small muted" data-from="fixed">It changes <button class="d-link" data-go="brain:A draft of a skill">Write a quote</button>, a skill.</p>' };
  Object.assign(LINES, {
    'Do it from now on': ['Quotes give both prices from now on'], 'Leave it as it is': ['Quotes stay as they are'],
    'Compare them': ["I'm on it. The best two come here."], "I'll do it myself": ['It stays yours'], 'Not this one': ["All right. I'll offer this less."],
    'The first, €480 a year': ['The first one. I fill in the form.'], 'The second, €455 a year': ['The second one. I fill in the form.'], 'Keep mine, €612': ['Yours stays. The task is done.'],
    'Yes, he does': ['Noted. I go on with two drivers.'], 'No, only me': ['Noted. I go on with you alone.'], "I'll call them": ['The task is yours, with the numbers on it'],
    'Compare without asking': ['I compare offers in Personal without asking now'], 'Keep asking': ["I'll keep asking"],
  });
})();
