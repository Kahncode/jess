// Every day: a script that reads your data wants to reach a service for the first time. The only card a script needs.
(() => {
  const { quote, facts, approvalCard } = DAILY;
  const { MOMENTS, LINES } = DAILY.INBOX;
  const part = (title, html) => `<section class="d-sec"><h3>${title}</h3>${html}</section>`;
  MOMENTS['A service a script wants'] = {
    key: 'service', group: 'This week', ic: 'plug', title: 'Let my scripts use Ledgerly', gist: 'To file your invoices', right: '',
    main: approvalCard({
      title: 'Let my scripts send to this service', rows: [['Service', 'api.ledgerly.example'], ['Wanted by', 'File invoices, a new script'], ['It reads', 'Your mail, your files'], ['Key', 'None saved']],
      foot: 'Expires in a week. No answer means no.', options: ['Allow it', "Don't allow it"],
    }),
    context: part('What you asked', quote('You, in "Invoices", today 10:12', 'Put every invoice in Ledgerly too.')) + part('If you allow it', facts([['From then on', 'Any script of mine can send your data there, without asking'], ['Still asks', 'Emails, invitations and payments'], ['Take it back', '<button class="d-link" data-go="settings:Skills and scripts">Skills and scripts</button>']])),
  };
  Object.assign(LINES, { 'Allow it': ['Allowed. File invoices is on.'], "Don't allow it": ['Not allowed. File invoices stays off.'] });
})();
