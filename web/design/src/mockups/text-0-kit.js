// Text in Markdown, and the field it is written in, for every screen: the app's markdown.tsx and markdown-field.tsx.
const Md = (() => {
  const inline = text => text.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/\[(.+?)\]\((.+?)\)/g, '<a class="link" href="$2">$1</a>');
  function table(lines) {
    const cells = line => line.split('|').slice(1, -1).map(c => inline(c.trim())), [head, , ...body] = lines.map(cells);
    return `<div class="table-scroll"><table><tr>${head.map(c => `<th>${c}</th>`).join('')}</tr>${body.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</table></div>`;
  }
  /** The parts of Markdown the mockups' texts use: paragraphs, headings, lists, tables, links and bold. */
  const blocks = text => text.trim().split(/\n\s*\n/).map(chunk => {
    const lines = chunk.split('\n').map(l => l.trim());
    if (lines[0].startsWith('|')) return table(lines);
    if (lines[0].startsWith('- ')) return `<ul>${lines.map(l => `<li>${inline(l.slice(2))}</li>`).join('')}</ul>`;
    if (lines[0].startsWith('## ')) return `<h3>${inline(lines[0].slice(3))}</h3>`;
    return `<p>${inline(lines.join('<br>'))}</p>`;
  }).join('');
  /** Elements already made, or a text in Markdown. */
  const html = (shown, from = '') => `<div class="md" ${from ? `data-from="${from}"` : ''}>${shown}</div>`;
  const shown = text => html(blocks(text));

  /** One step of a list, ticked or not. It is only shown. */
  const task = (done, text) => `<li class="task"><span class="box" role="img" aria-label="${done ? 'Done' : 'Not done'}">${done ? icon('check') : ''}</span><div>${text}</div></li>`;

  /** Write and Preview. `typed` is the Markdown, `preview` its elements, empty when nothing is written yet. */
  function field({ label, heading = `<span class="label">${label}</span>`, typed = '', preview = '', side = 'Write' }) {
    const button = name => `<button type="button" data-md-side="${name}" aria-pressed="${name === side}">${name}</button>`;
    return `<div class="md-field"><div class="head">${heading}<span class="seg" role="group" aria-label="${label}, as">${button('Write')}${button('Preview')}</span></div>
      <textarea aria-label="${label}, in Markdown" ${side === 'Write' ? '' : 'hidden'}>${typed}</textarea>
      <div class="preview" ${side === 'Preview' ? '' : 'hidden'}>${preview ? html(preview) : '<p class="muted">Nothing written yet.</p>'}</div></div>`;
  }
  document.addEventListener('click', event => {
    const pressed = event.target.closest('[data-md-side]');
    if (!pressed) return;
    const host = pressed.closest('.md-field'), side = pressed.dataset.mdSide;
    host.querySelectorAll('[data-md-side]').forEach(b => b.setAttribute('aria-pressed', b === pressed));
    host.querySelector('textarea').hidden = side !== 'Write';
    host.querySelector('.preview').hidden = side !== 'Preview';
  });
  return { shown, html, task, field };
})();
