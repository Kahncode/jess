// Runs the mockup page once every group has registered its screens.
const press = (seg, value) => seg.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b.value === value));
function setView(view) { stage().dataset.view = view; press($('#mock-view'), view); if (current) show(current.id, currentState); }
function setOrigin(on) { stage().toggleAttribute('data-origin', on); $('#mock-origin').setAttribute('aria-pressed', on); }
function setMockTheme(theme) { document.documentElement.dataset.theme = theme; press($('#mock-theme'), theme); }

document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!event.target.closest('.popover, .jess-menu')) document.querySelectorAll('.popover.jess').forEach(p => p.remove());
  if (!button) return;
  if (button.closest('#mock-view')) setView(button.value);
  else if (button.closest('#mock-theme')) setMockTheme(button.value);
  else if (button.id === 'mock-origin') setOrigin(!stage().hasAttribute('data-origin'));
  else if (button.closest('#mock-states')) show(current.id, button.value);
  else if (button.classList.contains('jess-menu')) toggleMenu(button);
  else if (button.closest('.seg')) button.parentNode.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b === button));
  else if (button.classList.contains('check')) { const list = button.closest('[data-next]'); toggleDone(button.closest('.item')); if (list) circleNext(list); }
  else if (button.classList.contains('opt')) choose(button);
});
document.addEventListener('submit', event => event.preventDefault());
addEventListener('hashchange', () => { show(location.hash.slice(1)); scrollTo(0, 0); });

const query = new URLSearchParams(location.search);
document.fonts.ready.then(() => {
  setMockTheme(query.get('theme') || 'light');
  setView(query.get('view') || 'both');
  show(location.hash.slice(1), query.get('state'));
  if (query.has('origin')) setOrigin(true);
});
