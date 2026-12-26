// Every day: Today.
(() => {
  const { row, section, question, dentist, empty, count, answers, frames, INBOX } = DAILY;
  const event = (time, name, note, right) => `<div class="d-event">${icon('cal')}<span class="num muted">${time}</span><span>${name}<br><span class="small muted">${note}</span></span><span class="small muted num">${right}</span></div>`;
  const travel = '<div class="travel hatch small"><span class="num">12:10</span><span>Bike to lunch, 15 min</span></div>';
  const dayList = `<div class="items">${item('09:00', 'Draft the workshop outline', 'Northwind', '90 min')}${item('11:00', 'Review the pricing page', 'Northwind', '45 min')}</div>${travel}${event('12:30', 'Lunch with Tom', 'Café on the square', '60 min')}<div class="items" style="border-top:1px solid var(--line)">${item('14:30', 'Call the bank about the rate', 'Open 09:00 to 16:00', '20 min')}${item('17:11', 'Pick up the parcel', 'On your way home', '10 min')}</div>`;
  const yourDay = `<section class="col rel d-day" data-day><h2>Your day</h2><div class="row" style="gap:16px;min-height:24px;margin-top:8px"><div class="tally" aria-hidden="true"></div><span class="small muted num" data-count></span></div><div data-from="setup">${dayList}</div><form class="d-add"><div class="field"><input aria-label="Add to today" placeholder="Add to today"></div><button class="btn">${icon('plus')}Add</button></form></section>`;

  const list = html => `<div class="d-list" data-from="setup">${html}</div>`;
  const to = key => `data-to="${key}"`;
  const approvalRow = `<a class="card d-ask" href="#inbox" ${to('event')}><span class="row">${icon('lock')}<b class="grow">Move the Northwind weekly</b>${icon('right')}</span><span class="muted" data-from="jess">It changed after your yes, so I need a new one.</span><span class="row small"><span class="dot soon"></span>Decide by 18:00 today</span></a>`;
  const canWait = section('Can wait', list(row({ ic: 'lock', title: 'Send the quote to Contoso', right: 'Thu 09:00', href: 'inbox', attrs: to('quote') }) + row({ ic: 'warn', title: "I can't read your Drive", note: 'Holds up Taxes 2026 only', right: 'Thursday', href: 'inbox', attrs: to('drive') }) + row({ ic: 'lock', title: 'Follow up with your accountant?', note: 'No answer in 14 days', right: 'Friday', href: 'inbox', attrs: to('accountant') }) + row({ ic: 'inbox', title: `${INBOX.ITEMS.length - 5} more in your inbox`, right: 'Friday or later', href: 'inbox', attrs: to('meeting') })));
  const motion = section("What I'm doing", list(row({ ic: 'clock', title: 'Comparing skis to rent', note: 'For ski week, since 10:31', href: 'chats' }) + row({ ic: 'clock', title: 'Finding three workshop examples', note: 'Two found, for Wednesday 09:00', href: 'item' })));
  const readyFor = section('Ready for you', list(row({ ic: 'check', title: 'Trains for ski week', note: '08:10 going out, €42', right: '09:52', href: 'chats' })));
  const head = (title, note, right = '') => `<div class="d-head"><div><h1>${title}</h1><p class="muted">${note}</p></div>${right}</div>`;
  const brief = '<button class="d-link small">Read this morning\'s brief</button>';

  /* The morning brief: what the rest of the page doesn't show. Code picks every row; a model only writes the first lines. */
  const listen = `<button class="btn sm">${icon('speaker')}Listen</button>`;
  const matters = section('What matters most', list([['Write the quote for Contoso', 'Next: check the numbers, 11:00', 'Due Fri'], ['Workshop slides', 'Next: draft the outline, 09:00', 'Due 05/01'], ['Call the bank about the rate', 'They close at 16:00', '14:30']].map(([title, note, right]) => row({ title, note, right })).join('')));
  const toAnswer = section('Messages to answer', list(row({ ic: 'mail', title: 'Marta, Contoso', note: 'Can we start at 09:00? A reply is ready', right: 'Last night', href: 'inbox' }) + row({ ic: 'mail', title: 'The school', note: 'Museum trip, €14 by Friday', right: 'Mon', href: 'inbox' })));
  const since = section('Since yesterday', list(row({ ic: 'right', title: 'Review the pricing page', note: 'Slipped. Now today 11:00', right: `<button class="btn sm">${icon('check')}I did it</button>` }) + row({ ic: 'check', title: 'The second boiler quote came', note: 'I added it to Home repairs' })));
  const waiting = section('Waiting on others', list(row({ ic: 'clock', title: 'Your accountant, the tax form', note: '14 days. A follow-up is ready', href: 'inbox' })));
  const coming = section('Coming up', list(row({ ic: 'warn', title: 'Contoso quote, due Friday', note: 'Only Thursday morning is left for it' })));
  const overnight = section("What I'm doing", list(row({ ic: 'clock', title: 'Finding three workshop examples', note: 'Two found, for Wednesday 09:00', href: 'item' })));
  const morning = `<div class="card d-brief" data-from="jess"><div class="d-head"><h2>Your morning brief</h2><div class="row">${listen}<button class="btn sm">${icon('close')}Close</button></div></div><p>The quote for Contoso is what counts today: after this, only Thursday morning is left. Leave at 12:10 for lunch with Tom. Two answers are due before 18:00.</p><div class="d-brief-parts">${matters}<div class="d-stack">${toAnswer}${waiting}</div><div class="d-stack">${since}${coming}</div></div></div>`;

  /* The evening wrap. What slipped has a new time already; a question only when something else would have to move. */
  const slip = ([name, when, why]) => `<div class="d-slip"><div class="d-row d-plain"><span>${name}<br><span class="small muted">${why}</span></span><span class="num">${when}</span></div><div class="row"><button class="btn sm">${icon('check')}I did it</button><button class="btn sm" aria-label="Change the time of ${name}">${icon('edit')}Change</button></div></div>`;
  const slipped = section('Slipped, with a new time', `${list([['Call the bank about the rate', 'Tomorrow 10:00', 'Lunch ran until 15:00'], ['Pick up the parcel', 'Tomorrow 17:10', 'Not ticked']].map(slip).join(''))}<button class="d-link small" style="justify-self:start">Undo both</button>`);
  const own = section('One good thing today', `<div class="field"><input aria-label="One good thing today" placeholder="Say it or type it">${icon('mic')}</div><p class="small muted">Your own part. I keep it in your journal.</p>`);
  const bank = question({ q: 'Move the slides to finish the quote?', why: 'The quote slipped and is due Friday. Only Thursday morning is long enough, and the slides are there.', options: [['Move the slides to <span class="num">Monday</span>', 'Suggested'], 'Leave the slides, the quote will be late'], by: 'Decide by tomorrow evening' });
  const took = name => `<div class="d-row d-plain"><span>${name}</span><span class="seg" role="group" aria-label="How long it took"><button>Quicker</button><button>About right</button><button>Longer</button></span></div>`;
  const doneToday = section('Done', `${list(took('Workshop outline') + took('Pricing page'))}<p class="small muted">How long they took helps me plan. Skip it if you like.</p>`);
  const message = (who, text, app) => `<div class="d-row d-plain"><span>${who}<br><span class="small muted" data-from="jess">${text}</span></span><button class="btn sm">Open in ${app}</button></div>`;
  const sendList = section('Messages for you to send', `<div class="d-list">${message('Tom', '"Thanks for lunch. Next one is on me."', 'WhatsApp')}${message('Mr. Brandt', '"When can we get to the boiler this week?"', 'Messages')}</div>`);
  const NEXT = [['Slides, first pass', 'Northwind workshop', '09:00, 2 h 30'], ['Design review', 'Northwind', '13:00, 60 min'], ['School play', 'Personal', '15:00, 90 min'], ['Our session', '5 suggestions', '17:00, 30 min']];
  const tomorrow = section('Tomorrow', list(NEXT.map(([title, note, right]) => row({ title, note, right })).join('')));
  const wrapHead = head('Two done, three slipped', 'Tuesday 15/12/26, 18:00. Your evening wrap.', listen);

  const HEADS = {
    Morning: ['Two answers before 18:00', 'Tuesday 15/12/26. Your day is planned, with 1 h 20 to spare.'],
    'Morning brief': ['Two answers before 18:00', 'Tuesday 15/12/26. Your day is planned, with 1 h 20 to spare.'],
    'Nothing needs you': ['Your day is planned', 'Tuesday 15/12/26. You have 1 h 20 to spare.'],
    'Day finished': ['Tuesday 15/12/26', 'Your evening is free.'],
  };
  const three = (a, b, c) => `<div class="d-three"><div class="d-stack">${a}</div>${b}<div class="d-stack">${c}</div></div>`;
  const VIEW = {
    Morning: () => three(`<div class="col">${dentist}${approvalRow}</div>${canWait}`, yourDay, readyFor + motion),
    'Morning brief': () => `${morning}${three(`<div class="col">${dentist}${approvalRow}</div>${canWait}`, yourDay, overnight)}`,
    'Nothing needs you': () => three(empty('Next check-in at 18:00.'), yourDay, readyFor + motion),
    'Day finished': () => three(empty('First thing tomorrow: slides, at 09:00.'), yourDay, tomorrow),
    'Evening wrap': () => three(`<div class="col">${bank}</div>${slipped}`, `<div class="d-stack">${doneToday}${sendList}</div>`, tomorrow + own),
  };
  const desktop = state => `<div class="body">${state === 'Evening wrap' ? wrapHead : head(...HEADS[state], ['Day finished', 'Morning brief'].includes(state) ? '' : brief)}${VIEW[state]()}</div>`;
  function phoneView(state) {
    if (state === 'Evening wrap') return `${wrapHead}<div class="col">${bank}</div>${slipped}${doneToday}${sendList}${tomorrow}${own}`;
    if (state === 'Morning brief') return `${head('Two answers before 18:00', 'Tuesday 15/12/26')}${morning}<div class="col">${dentist}${approvalRow}</div>${yourDay}${canWait}${overnight}`;
    if (state === 'Morning') return `${head('Two answers before 18:00', 'Tuesday 15/12/26')}<div class="col">${dentist}${approvalRow}</div>${yourDay}${canWait}${readyFor}${motion}`;
    if (state === 'Nothing needs you') return `${head('Nothing needs you', 'Tuesday 15/12/26. Next check-in at 18:00.')}${yourDay}${readyFor}${motion}`;
    return `<div style="height:16px"></div>${yourDay}`;
  }

  function addTo(host, input) {
    const text = input.value.trim(), holder = document.createElement('div'), lists = host.querySelectorAll('.items');
    if (!text) return;
    holder.innerHTML = item('Later', '', 'Not planned yet');
    holder.querySelector('.name').textContent = text;
    const added = holder.firstChild;
    lists[lists.length - 1].append(added);
    input.value = '';
    writeIn(added);
  }

  function runDay(host) {
    const heading = host.querySelector('h2');
    let finished = false;
    const update = () => {
      const items = host.querySelectorAll('.item').length, done = host.querySelectorAll('.item[data-state="done"]').length;
      host.querySelector('[data-count]').textContent = `${done} of ${items} done`;
      tally(host.querySelector('.tally'), done, items);
      circleNext(host);
      if (done === items && !finished) {
        finished = true;
        setTimeout(() => { if (finished) { heading.textContent = "That's everything. Good job."; finishDay(host, heading); } }, still ? 0 : 620);
      } else if (done < items && finished) {
        finished = false;
        heading.textContent = 'Your day';
        rub(host, host.querySelectorAll(':scope > .finish'));
      }
    };
    host.addEventListener('click', event => { if (event.target.closest('.check')) setTimeout(update); });
    host.querySelector('form').addEventListener('submit', event => { addTo(host, event.target.querySelector('input')); update(); });
    update();
  }

  const LINES = { ...INBOX.LINES, 'Move the slides to Monday': ['Quote on Thursday 09:00, slides on Monday 13:00'], 'Leave the slides, the quote will be late': ['The slides stay. The quote is planned for Monday.'] };
  function runFrame(frame, state, start) {
    const days = frame.querySelector('[data-day]'), title = frame.querySelector('h1'), was = title?.textContent;
    if (days) {
      [...days.querySelectorAll('.item')].slice(0, { 'Day finished': 4, 'Morning brief': 0 }[state] ?? 1).forEach(toggleDone);
      runDay(days);
    }
    const done = () => {
      const open = frame.querySelectorAll('.decision:not([hidden])').length, all = frame.querySelectorAll('.decision').length;
      title.textContent = open ? was : state.startsWith('Morning') ? 'One answer before 18:00' : 'Today is wrapped up';
      count(frame, start - (all - open));
    };
    answers(frame, { done, lines: LINES });
  }

  screen({
    id: 'today', group: 'Every day', name: 'Today', tab: 'Today', desktop, phone: phoneView,
    note: 'What has to be decided today, the day itself, and what is in motion. Everything else waits in the inbox.',
    states: ['Morning brief', 'Morning', 'Nothing needs you', 'Evening wrap', 'Day finished'],
    ready(root, state) {
      const start = { 'Morning brief': INBOX.ITEMS.length, Morning: INBOX.ITEMS.length, 'Evening wrap': INBOX.ITEMS.length }[state] || 0;
      count(root, start);
      root.querySelectorAll('[data-to]').forEach(a => a.addEventListener('click', () => { DAILY.start = a.dataset.to; }));
      frames(root).forEach(frame => runFrame(frame, state, start));
    },
  });
})();
