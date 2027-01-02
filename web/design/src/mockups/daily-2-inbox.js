// Every day: the inbox. A list beside a pane that always has the next thing open.
(() => {
  const { row, mailCard, empty, count, said, answerText, ANSWER, skip, frames, INBOX } = DAILY;
  const { ITEMS, LINES, MOMENTS } = INBOX;
  const WHEN = ['Today', 'This week', 'No rush'];
  const keys = () => (KEYS.shown ? `<p class="small muted d-keys">${KEYS.kbd('next')}${KEYS.kbd('previous')} move&ensp;${KEYS.kbd('undo')} undo&ensp;<button class="d-link" data-go="settings:Keys and formats">Change keys</button></p>` : '');
  // An approval never shares a key with a question: going fast must not approve.
  const QUESTION = ['one', 'two', 'three'], APPROVAL = ['yes', 'change', 'no'];
  // A large warning has a key for no, and none for yes.
  const keyOf = (button, i, all) => (button.closest('.approval.loud') ? (button.dataset.answer.startsWith("Don't") ? 'no' : undefined) : button.closest('.approval') ? APPROVAL[all.length === 2 && i ? 2 : i] : QUESTION[i]);
  const offline = `<div class="d-band small">${icon('history')}<span>You're offline. This is from 10:32. Your answers go when you're back.</span></div>`;

  const updating = `<div class="d-band small">${icon('install')}<span>I'm updating. You can read everything. Your answers go in when I'm back, in about 2 min.</span></div>`;
  const band = state => ({ Offline: offline, Updating: updating }[state] || '');

  const desktop = state => `<div class="body full">${band(state)}<div class="d-inbox"><div class="d-side" data-list></div><div class="d-pane"><div class="d-scroll" data-pane></div><div class="d-foot"><div class="grow" data-said></div>${keys()}</div></div></div></div>`;
  const phoneView = state => `${band(state)}<div class="row" data-top></div><div data-list hidden></div><div data-pane></div><div data-said class="d-dock"></div>`;

  const listHtml = (left, open) => WHEN.map(g => [g, left.filter(i => i.group === g)]).filter(([, items]) => items.length)
    .map(([g, items]) => `<div><div class="label">${g}</div>${items.map(i => row({ ...i, note: i.gist, attrs: `data-open="${i.key}" data-from="jess" aria-current="${i === open}"` })).join('')}</div>`).join('');
  const changing = '<form class="d-change"><label class="label" for="d-change">What should change?</label><div class="d-add"><div class="field"><input id="d-change" value="The discount was for Northwind. Leave it out."></div><button class="btn primary">Change it</button></div></form>';
  const revised = (text, entry) => {
    const [reply, card] = entry.revised ? entry.revised() : ['I took the discount out. Nothing else changed.', mailCard()];
    return `<div class="me">${text}</div><p data-from="jess">${reply}</p>${card}`;
  };

  const paneHtml = (open, isPhone) => `<div class="d-item"><div class="col" style="gap:16px"><div class="col" style="gap:16px" data-main>${open.main}</div><div><button class="btn" data-key="talk" data-go="chats:About an Inbox card">${icon('chat')}Talk about it${isPhone ? '' : KEYS.kbd('talk')}</button></div></div><aside class="d-context">${open.context}</aside></div>`;
  function topHtml(left, open, showList) {
    const at = left.indexOf(open), step = (by, name, ic, off) => `<button class="btn sm" data-step="${by}" aria-label="${name}" ${off ? 'disabled' : ''}>${icon(ic)}</button>`;
    const tools = `<span class="small muted num">${at + 1} of ${left.length}</span>${step(-1, 'Previous', 'left', at === 0)}${step(1, 'Next', 'right', at === left.length - 1)}<button class="btn sm" data-toggle aria-pressed="${showList}">${icon('list')}All</button>`;
    return `<h1 class="grow">Inbox</h1>${open ? tools : ''}`;
  }

  /** One inbox. `left` are the open items, `last` is the latest one answered, for Undo. */
  function run(frame, state) {
    const find = name => frame.querySelector(`[data-${name}]`), isPhone = frame.matches('.phone');
    const extra = MOMENTS[state], all = extra ? [extra, ...ITEMS] : ITEMS;
    let left = state === 'Empty' ? [] : [...all], last, busy = false, showList = false;
    let open = left.find(i => i.key === (DAILY.start || (extra && extra.key) || (state === 'Approval open' && 'quote'))) || left[0];

    function numberAnswers() {
      if (!isPhone) find('pane').querySelectorAll(ANSWER).forEach((a, i, all) => { const key = keyOf(a, i, all); if (!key) return; a.dataset.key = key; a.insertAdjacentHTML('beforeend', KEYS.kbd(key)); });
    }
    function render() {
      count(frame, left.length);
      find('list').innerHTML = (isPhone ? '' : '<h1>Inbox</h1>') + listHtml(left, open);
      find('pane').innerHTML = open ? paneHtml(open, isPhone) : empty('Next check-in at 18:00.');
      numberAnswers();
      if (!isPhone) { find('pane').scrollTop = 0; return; }
      find('top').innerHTML = topHtml(left, open, showList);
      find('list').hidden = !showList;
      find('pane').hidden = showList;
      frame.querySelector('.inside').scrollTop = 0;
    }
    function openItem(item) { if (item) { open = item; showList = false; render(); } }
    const step = by => openItem(left[left.indexOf(open) + by]);

    function putBack() {
      if (!last) return;
      left = all.filter(i => left.includes(i) || i === last);
      [open, last] = [last, null];
      find('said').replaceChildren();
      render();
    }
    function answer(element) {
      const text = answerText(element), item = open;
      if (busy) return;
      if (text === 'Change it') return askChange();
      busy = true;
      const rowOf = find('list').querySelector('[aria-current="true"]');
      answerBeat(element, find('pane').firstElementChild, rowOf).then(() => {
        const at = left.indexOf(item);
        left = left.filter(i => i !== item);
        open = left[at] || left[at - 1];
        [last, busy] = [item, false];
        find('said').replaceChildren(said(text, putBack, ['Offline', 'Updating'].includes(state) ? [`Saved here: ${text}. Not sent yet.`] : (item.lines && item.lines[text]) || LINES[text]));
        render();
        arrive(find('pane').firstElementChild);
      });
    }
    function askChange() {
      if (!find('main').querySelector('form')) find('main').insertAdjacentHTML('beforeend', changing);
      if (open.change) find('main').querySelector('input').value = open.change;
      find('main').querySelector('input').focus({ preventScroll: !isPhone });
      find('main').querySelector('form').scrollIntoView({ block: 'nearest' });
    }
    function onClick({ target }) {
      const picked = target.closest(ANSWER), entry = target.closest('[data-open]'), by = target.closest('[data-step]'), left1 = target.closest('[data-skip]');
      /* A question about one part of an import: the part stays open for its Keep */
      const partOnly = open?.stays && picked?.matches('.opt');
      if (picked && picked.closest('[data-pane]')) { if (!partOnly) answer(picked); }
      else if (entry) openItem(left.find(i => i.key === entry.dataset.open));
      else if (by) step(Number(by.dataset.step));
      else if (target.closest('[data-toggle]')) { showList = !showList; render(); }
      else if (left1) skip(left1.closest('.card'), left1);
    }

    frame.addEventListener('click', onClick);
    frame.addEventListener('submit', event => {
      if (!event.target.matches('.d-change')) return;
      find('main').innerHTML = revised(event.target.querySelector('input').value, open);
      numberAnswers();
    });
    frame.inboxKey = key => {
      if (!key) return false;
      if (key === 'next') step(1);
      else if (key === 'previous') step(-1);
      else if (key === 'undo') frame.querySelector('[data-undo]')?.click();
      else {
        const button = find('pane').querySelector(`[data-key="${key}"]`);
        if (!button) return false;
        button.click();
      }
      return true;
    };
    render();
    if (state === 'After an answer') find('pane').querySelector('.opt').click();
  }

  document.addEventListener('keydown', event => {
    if (current?.id !== 'inbox' || event.ctrlKey || event.metaKey || event.altKey || event.target.matches('input, textarea')) return;
    const frame = [...frames(stage())].find(f => f.offsetWidth);
    if (frame?.inboxKey?.(KEYS.action(event))) event.preventDefault();
  });

  screen({
    id: 'inbox', group: 'Every day', name: 'Inbox', tab: 'Inbox', desktop, phone: phoneView,
    note: 'One tap answers and the next one opens, with everything needed to decide beside it. Keys: 1, 2, 3 answer a question; y, e, n an approval, so going fast never approves one; c, Talk about it, opens a chat with the card in it; j and k move, z undoes. Change them in Settings.',
    states: ['Questions', 'Approval open', 'An approval you can allow', 'A service a script wants', "An address that isn't Anna's", 'An address that looks wrong', 'A first email', 'May I write replies?', 'A reply is ready', 'A reply, drafts only', "The day's mail", 'A long thread', 'What a thread holds', 'Tasks you bring over', 'Notes you bring over', 'A routine you bring over', 'A meeting agreed by email', 'A message for WhatsApp', 'Work I can take', 'My work is ready', 'I need to know something', "I couldn't do it", 'Stop asking?', 'A change from an email', 'Orders from strangers', 'Prompt injection warning', 'Not sure it happened', 'A purchase to approve', 'The order changed', 'Not sure I paid', 'A site needs you', 'After an answer', "A task that doesn't fit", 'An update', 'Something new', 'Sites refuse me', 'A new label', 'Weekly review', 'A better model', 'A reminder', 'A late reminder', 'Missed while offline', 'A routine failed', 'Kit not saved', 'A backup failed', 'Backups near the limit', 'Google sign-in ended', 'Offline', 'Updating', 'Empty'],
    ready(root, state) { frames(root).forEach(frame => run(frame, state)); DAILY.start = null; },
  });
})();
