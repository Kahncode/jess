// Every day: what planning puts in the Inbox. Only what would miss its due date: the rest stays in the Week's own list.
(() => {
  const { question, facts } = DAILY;
  const { MOMENTS, LINES } = DAILY.INBOX;
  const part = (title, html) => `<section class="d-sec"><h3>${title}</h3>${html}</section>`;
  const task = facts([['Due', 'Mon 21/12'], ['Takes', '1 h'], ['After', 'Write the quote, Thu 10:30'], ['Project', 'Contoso quote'], ['Can happen', 'Work hours']]);
  MOMENTS["A task that doesn't fit"] = {
    key: 'nofit', group: 'Today', ic: 'cal', title: '"Check the numbers" doesn\'t fit before Monday', gist: 'Fits only outside work hours', right: 'Thu 18:00', soon: true,
    main: question({ q: '"Check the numbers together" doesn\'t fit before Monday', why: 'It comes after the quote, and the only time left is Thursday 18:30. That breaks your rule "Work stays in work hours".', options: ['Allow Thursday 18:30, this once', 'Do it late, next week', 'Drop it'], by: 'Decide by Thu 17/12 18:00' }),
    context: part('The task', task) + part('Why it is full', '<p data-from="fixed">Thursday has 40 min left after the quote, and you are off on Friday.</p>'),
  };
  Object.assign(LINES, { 'Allow Thursday 18:30, this once': ['Planned Thu 18:30'], 'Do it late, next week': ['Moved to next week'] });
})();
