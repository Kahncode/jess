// Every day: an email to an address that doesn't fit the person, and one to an address that is only new (D133).
(() => {
  const { quote, facts, approvalCard } = DAILY;
  const { MOMENTS, LINES } = DAILY.INBOX;
  const part = (title, html) => `<section class="d-sec"><h3>${title}</h3>${html}</section>`;
  const foot = 'Expires today at 18:00. No answer means no.';
  const mail = text => ['Text', `<div class="d-mail">${text}</div>`];

  MOMENTS["An address that isn't Anna's"] = {
    key: 'imitated', group: 'Today', ic: 'warn', title: 'The cake order for Anna', gist: "This isn't Anna's usual address", right: '18:00', soon: true,
    main: approvalCard({
      title: 'Send this email', foot, options: ['Send to the usual address', 'Send to the new one anyway', "Don't send"],
      loud: { wrong: "This isn't Anna's usual address", compare: [['This email goes to', 'anna@bake<mark>rr</mark>y.example'], ['Anna\'s usual address', 'anna@bake<mark>r</mark>y.example']], why: 'One letter is different. People who pretend to be someone else often do this.' },
      rows: [['From', 'Personal account'], ['Subject', 'The cake for Saturday'], mail('Hi Anna,\n\nYes to the lemon one, for 12 people. I pick it up on Saturday at 10:00.')],
    }),
    context: part('What you asked', quote('You, in "Saturday", today 10:20', 'Tell Anna yes for the lemon cake.')) + part('Where the address comes from', facts([['The new one', 'An email received today at 09:41'], ['The usual one', '14 emails since March']])),
  };

  MOMENTS['An address that looks wrong'] = {
    key: 'unknown', group: 'Today', ic: 'warn', title: 'The contract for Paul Berg', gist: 'This may not be Paul Berg', right: '18:00', soon: true,
    main: approvalCard({
      title: 'Send this email', foot, options: ["Don't send", 'Send it anyway'],
      loud: { wrong: 'This may not be Paul Berg', compare: [['This email goes to', 'paul.berg.contoso@<wbr><mark>freemail.example</mark>'], ['Contoso writes from', '<mark>contoso.example</mark>']], why: "It's a free mailbox, not one of Contoso's. You've never written to this address." },
      rows: [['From', 'Work account'], ['Subject', 'The signed contract'], ['Attached', 'contract-contoso.pdf'], mail('Hello Paul,\n\nHere is the signed contract.')],
    }),
    context: part('What you asked', quote('You, in "Contoso", today 10:31', 'Send Paul the signed contract.')) + part('Before you answer', '<p data-from="fixed">Ask Paul another way, by phone or through someone you know at Contoso.</p>') + part('What I checked', facts([['The name', 'Fits Paul Berg'], ['The company', "Doesn't fit Contoso"], ['Gets mail', 'Yes'], ['Age of the domain', "Couldn't check"]])),
  };

  const visit = text => approvalCard({
    title: 'Send this email', foot, options: ['Send it', 'Change it', "Don't send"], allow: "Don't ask again to email lena.holm@fabrikam.example",
    rows: [['To', 'lena.holm@fabrikam.example<br><span class="small muted">You\'ve never written to this address.</span>'], ['From', 'Work account'], ['Subject', 'Your visit on Thursday'], mail(text)],
  });
  MOMENTS['A first email'] = {
    key: 'first', group: 'Today', ic: 'lock', title: 'The visit with Lena Holm', gist: 'A first email to Lena', right: '18:00', soon: true,
    main: visit('Hello Lena,\n\nThursday at 14:00 works. I will meet you at the entrance.'),
    revised: () => ['I made it shorter.', visit('Hello Lena,\n\nThursday at 14:00 works.')], change: 'Shorter, please.',
    context: part('What you asked', quote('You, in "This week", today 10:37', 'Confirm Thursday at 14:00 with Lena from Fabrikam.')) + part('What I checked', facts([['The name', 'Fits Lena Holm'], ['The company', 'Fits Fabrikam'], ['Gets mail', 'Yes'], ['Age of the domain', '11 years']])),
  };

  Object.assign(LINES, {
    'Send to the usual address': ['Sending to anna@bakery.example', 'Sent to anna@bakery.example at 10:41'], 'Send to the new one anyway': ['Sending to anna@bakerry.example', 'Sent to anna@bakerry.example at 10:41'],
    'Send it anyway': ['Sending to paul.berg.contoso@freemail.example', 'Sent to paul.berg.contoso@freemail.example at 10:41'],
  });
})();
