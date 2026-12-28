// The windows editor: a week from 08:00 to 22:00. Used in onboarding and in Settings, Schedule rules, which shows one open.
(() => {
  const HOUR = 26, FROM = 8, DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  const clock = h => `${String(Math.floor(h)).padStart(2, '0')}:${h % 1 ? '30' : '00'}`;
  const win = (name, from, to, kind = '') => `<div class="j-win ${kind}" style="top:${(from - FROM) * HOUR}px;height:${(to - from) * HOUR}px"><span>${name}</span>${kind.includes('low') ? '' : '<br>'}<span class="num j-at">${clock(from)} to ${clock(to)}</span></div>`;
  const dayOf = i => {
    if (i > 4) return win('Personal', 10, 20, 'own');
    const deep = i === 0 || i === 2;
    return win('Work', 9, 18, deep ? 'low' : '') + (deep ? win('Deep work', 9, 11.5, 'deep') : '') + win('Personal', 18.5, 21.5, 'own');
  };
  const hours = `<div class="j-hours">${[10, 12, 14, 16, 18, 20].map(h => `<span class="num" style="top:${(h - FROM) * HOUR}px">${clock(h)}</span>`).join('')}</div>`;
  const week = `<div class="j-week j-wide-only"><b></b>${DAYS.map(d => `<b>${d}</b>`).join('')}${hours}${DAYS.map((_, i) => `<div class="j-day">${dayOf(i)}</div>`).join('')}</div>`;
  const oneDay = `<div class="j-phone-only j-sec" style="gap:12px">${J.seg(DAYS, 'Mon')}<div class="j-week one">${hours}<div class="j-day">${dayOf(0)}</div></div></div>`;
  J.windowsWeek = () => week + oneDay;
  /** The window open under the week. */
  J.windowOpen = () => `<section class="card" aria-label="Work, Monday"><h3>Work, Monday</h3>${J.field('Name', 'Work')}
    <div class="row">${J.field('From', '09:00')}${J.field('To', '18:00')}</div>
    <div class="j-sec" style="gap:4px"><span class="label">At these times on</span>${J.picks(DAYS, DAYS.slice(0, 5))}</div>
    ${J.lines([J.line('This is work', 'Your evening wrap and weekly review follow when work ends.', J.onOff(true, 'This is work'))])}
    <div class="j-sec"><span class="label">On a date</span><div class="row"><button class="btn sm">${icon('plus')}Add an exception</button></div></div>
    <div class="row"><button class="btn">Done</button><button class="btn">Not on Monday</button><button class="btn">Remove the window</button></div></section>`;

  /** Drag a window to move it, or its bottom edge to resize it, in steps of half an hour. */
  document.addEventListener('pointerdown', event => {
    const box = event.target.closest('.j-win');
    if (!box) return;
    event.preventDefault();
    const top = box.offsetTop, height = box.offsetHeight, start = event.clientY, limit = box.parentNode.clientHeight;
    const resize = start > box.getBoundingClientRect().bottom - 12;
    const snap = px => Math.round(px / (HOUR / 2)) * (HOUR / 2);
    const move = e => {
      const by = e.clientY - start;
      const y = resize ? top : Math.max(0, Math.min(limit - height, snap(top + by)));
      const h = resize ? Math.max(HOUR, Math.min(limit - top, snap(height + by))) : height;
      box.style.top = `${y}px`;
      box.style.height = `${h}px`;
      box.querySelector('.j-at').textContent = `${clock(FROM + y / HOUR)} to ${clock(FROM + (y + h) / HOUR)}`;
    };
    addEventListener('pointermove', move);
    addEventListener('pointerup', () => removeEventListener('pointermove', move), { once: true });
  });
})();
