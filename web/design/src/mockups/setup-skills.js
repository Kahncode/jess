// Set up: Settings, Skills and scripts. What looks after them, the services scripts may use, and what is parked.
(() => {
  const open = state => `<button class="btn sm" data-go="brain:${state}">Open</button>`;
  J.pages['Skills and scripts'] = () => `<div class="j-two"><div class="j-page">
    ${J.section('Waiting for you', J.from('setup', J.lines([J.line('Write a quote', 'A skill. Learned from an email, so I ask first', open('A draft of a skill')), J.line('Invoice check', 'A script. It would do something new', open('A draft of a script')), J.line('Write a theme', 'A skill that came with me. I put the update into your version', open('A skill with an update'))])), 'Changes I want to make. What is in use stays as it is until you choose.')}
    ${J.section('Keeping things in order', J.from('fixed', J.lines([
      J.line('Skills and scripts', 'Sundays 04:00. I merge what is double, update and test. Nothing changes what they do', J.seg(['Weekly', 'Monthly', 'Off'], 'Weekly'), true),
      J.line('The brain', 'Sundays 05:00. I mend links and merge double pages. I never change a line you wrote', J.seg(['Weekly', 'Monthly', 'Off'], 'Weekly'), true),
      J.line('Learn from our work', 'When you correct me, or when something took several tries', J.onOff(true, 'Learn from our work')),
    ])) + J.from('setup', `<p class="small muted">Last time, Sun 13/12: 2 scripts now share one part, 1 package updated, 312 tests pass. ${J.link('See what changed', 'activity')}</p>`))}</div>
    <div class="j-page">${J.section('Services scripts may use', J.from('setup', J.lines([J.line('api.ledgerly.example', 'Allowed on 15/12/26', '<button class="btn sm">Take back</button>'), J.line('api.parcels.example', 'With a key you saved, 02/11/26', '<button class="btn sm">Take back</button>')])), 'Scripts that read your data reach only these.')}
    ${J.section('Parked', J.from('setup', J.lines([J.line('Plan a move', 'A skill, last used 03/08/26', '<button class="btn sm">Bring back</button>'), J.line('Compare phone plans', 'A skill, last used 21/07/26', '<button class="btn sm">Bring back</button>')])), 'Not used for 90 days. Nothing is deleted, and I bring one back when it is needed.')}
    <p class="small muted">All of them are in the ${J.link('Brain', 'brain:A skill')}: 14 skills, 23 scripts.</p></div></div>`;
})();
