// Every day: pieces its screens share.
const DAILY = (() => {
  const row = ({ ic, title, note = '', right = '', soon, href, attrs = '' }) => {
    const name = href ? 'a' : attrs.includes('data-open') ? 'button' : 'div';
    const end = soon ? `<span class="row small"><span class="dot soon"></span>${right}</span>` : `<span class="small muted num">${right}</span>`;
    return `<${name} ${href ? `href="#${href}"` : ''} class="d-row ${ic ? '' : 'd-plain'}" ${attrs}>${ic ? icon(ic) : ''}<span class="d-text"><span>${title}</span>${note ? `<span class="small muted">${note}</span>` : ''}</span>${end}</${name}>`;
  };
  const section = (title, html, extra = '') => `<section class="d-sec"><div class="d-head"><h2>${title}</h2>${extra}</div>${html}</section>`;
  const work = text => `<details><summary>Show work</summary><p class="code muted" style="margin-top:6px">${text}</p></details>`;
  const from = (who, html) => `<div data-from="${who}">${html}</div>`;
  const quote = (source, text) => `<div class="card outside" data-from="setup"><span class="small muted">${source}</span><p class="d-pre">${text}</p></div>`;
  const facts = rows => `<dl class="d-kv">${rows.map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join('')}</dl>`;

  /** A question: the text is Jess's, the template is fixed. Tapping an option answers it. `allow`: what the tick allows for good. */
  const question = ({ q, why, facts = [], options, by, soon, across, allow }) => `<div class="card decision"><div data-from="jess"><h3>${q}</h3><p class="muted">${why}</p>${facts.length ? `<dl class="facts" style="margin-top:12px">${facts.map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join('')}</dl>` : ''}</div><div class="opts ${across ? 'across' : ''}">${options.map(o => option(...[].concat(o))).join('')}</div>${allow ? `<label class="toggle small"><input type="checkbox">${allow}</label>` : ''}${decideBy(by, soon)}</div>`;

  /** The reserved frame. Rows are [name, value]; every value comes from the real action. Plain buttons, no pencil. `allow`: what the tick allows for good, never beside a warning. `loud`: the large warning, for an address that doesn't fit: what is wrong takes the title bar, and the action moves under it. */
  const loudTop = ({ wrong, compare, why }, title) => `<div class="title">${icon('warn')}<h3>${wrong}</h3></div><div class="compare"><dl>${compare.map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join('')}</dl><p>${why}</p></div><p class="action">${icon('lock')}<b>${title}</b></p>`;
  const approvalCard = ({ title, rows, warn, loud, allow, options, foot }) => from('fixed', `<div class="approval ${loud ? 'loud' : ''}">${loud ? loudTop(loud, title) : `<div class="title">${icon('lock')}${title}</div>`}<dl>${rows.map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join('')}</dl>${warn ? `<div class="warn">${icon('warn')}<span>${warn}</span></div>` : ''}<div class="col">${allow ? `<label class="allow"><input type="checkbox">${allow}</label>` : ''}<div class="row">${options.map(o => `<button class="btn" data-answer="${o}">${o}</button>`).join('')}</div><p class="small muted">${foot}</p></div></div>`);
  const MAIL = 'Hi Marta,\n\nHere is the revised quote for March. It includes the two extra days we discussed.';
  const mailCard = ({ text = MAIL, warn } = {}) => approvalCard({
    title: 'Send this email', warn, foot: 'Expires Thursday 17/12 at 09:00. No answer means no.', options: ['Send it', 'Change it', "Don't send"],
    rows: [['To', 'marta@contoso.example'], ['From', 'Work account'], ['Subject', 'Revised quote for March'], ['Attached', 'quote-march-v2.pdf'], ['Text', `<div class="d-mail">${text}</div>`]],
  });
  const quoteWarning = { text: `${MAIL} As last time, there is a 10% discount.`, warn: 'The discount comes from notes about <b>Northwind</b>, a different client. This goes to <b>Contoso</b>.' };

  const dentist = question({ q: 'Which time for the dentist?', why: 'Thursday needs no travel: you work from home.', options: [['Thursday <span class="num">17/12, 16:30</span>', 'Suggested'], 'Tuesday <span class="num">29/12, 09:00</span>'], by: 'Decide by 18:00 today: they hold both until then', soon: true });
  const empty = (line, title = 'Nothing needs you.') => `<div class="d-empty"><div class="logo" style="width:190px;height:190px"></div><h2>${title}</h2><p class="muted">${line}</p></div>`;
  const count = (root, n) => root.querySelectorAll('.tabs .count').forEach(c => { c.textContent = n; c.style.display = n ? '' : 'none'; });

  /* [while it can still be undone, once it happened] or [what happened] */
  const SAID = {
    'Send it': ['Sending to marta@contoso.example', 'Sent to marta@contoso.example at 10:41'], "Don't send": ["Not sent. I won't ask again unless you bring it up."],
    'Move it': ['Moving the Northwind weekly', 'Moved to Thursday 14:00. The guests know.'], 'Leave it': ['Left where it is'],
  };
  const answerText = element => element.dataset.answer || element.querySelector('span').textContent.trim();

  /** The quiet line after an answer. What leaves Jess is held 10 seconds first. */
  function said(text, undo, lines = SAID[text] || [`Answered: ${text}`]) {
    const line = document.createElement('div'), [first, later] = lines;
    line.className = 'd-said';
    line.setAttribute('role', 'status');
    line.innerHTML = `${icon('check')}<span class="grow"></span><button class="btn sm" data-undo>${icon('undo')}Undo</button>`;
    const label = line.querySelector('.grow');
    let left = 10, timer;
    label.textContent = later ? `${first} in ${left} s` : first;
    if (later) {
      timer = setInterval(() => {
        left -= 1;
        label.textContent = left > 0 ? `${first} in ${left} s` : later;
        if (left > 0) return;
        clearInterval(timer);
        line.querySelector('[data-undo]').remove();
      }, 1000);
    }
    line.querySelector('[data-undo]').addEventListener('click', event => { event.stopPropagation(); clearInterval(timer); line.remove(); undo(); });
    return line;
  }

  const ANSWER = '.opts .opt, [data-answer]';
  /** Every answer inside `host` counts on the first tap; the card gives way to one line with Undo. */
  function answers(host, { done = () => {}, lines = {} } = {}) {
    host.addEventListener('click', event => {
      const picked = event.target.closest(ANSWER), card = picked && picked.closest('.decision, .approval');
      if (!card || 'busy' in card.dataset) return;
      const text = answerText(picked);
      if (text === 'Change it') return;
      card.dataset.busy = '';
      const back = () => {
        delete card.dataset.busy;
        card.hidden = false;
        card.style.display = '';
        if (picked.matches('[aria-pressed="true"]')) choose(picked);
        done();
      };
      answerBeat(picked, card).then(() => {
        card.hidden = true;
        card.style.display = 'none';
        card.after(said(text, back, lines[text]));
        done();
      });
    });
  }

  /** Leaves one found thing out of a review, or puts it back. */
  function skip(card, button) {
    const line = button.closest('.d-found'), skipped = line.classList.toggle('skipped');
    button.textContent = skipped ? 'Keep' : 'Skip';
    if (skipped) strike(line, line.querySelector('.name')); else rub(line, line.querySelectorAll('.pencil'));
    card.querySelector('[data-keep]').textContent = `Keep ${card.querySelectorAll('.d-found:not(.skipped)').length}`;
  }
  const frames = root => root.querySelectorAll('.app, .phone');
  /** A follow-up that waited too long: the email is written, and waiting longer is one of the answers. */
  const followUp = (text = 'Hello,\n\nCould you send me the tax form for 2026? I need it before 31/01 to finish on time.') => approvalCard({
    title: 'Send this email', foot: 'No answer means I wait another week.', allow: "Don't ask again to email office@accountant.example", options: ['Send it', 'Change it', 'Wait a week'],
    rows: [['To', 'office@accountant.example'], ['From', 'Personal account'], ['Subject', 'The tax form for 2026'], ['Text', `<div class="d-mail">${text}</div>`]],
  });
  return { followUp, row, section, work, from, quote, facts, question, approvalCard, mailCard, quoteWarning, dentist, empty, count, said, answers, answerText, ANSWER, skip, frames };
})();
