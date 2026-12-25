// Markup of the components the mockups share. Every name and event is invented. The app's own are in web/src/components.
const $ = selector => document.querySelector(selector);
const icon = name => `<svg class="icon" aria-hidden="true"><use href="#${name}"/></svg>`;

const option = (text, note) => `<button class="opt" aria-pressed="false"><i></i><span>${text}</span>${note ? `<span class="small muted">${note}</span>` : ''}</button>`;
const decideBy = (text, soon) => `<div class="row small ${soon ? '' : 'muted'}">${soon ? '<span class="dot soon"></span>' : ''}<span>${text}</span></div>`;
const decision = ({ q, why, options, by, soon, across }) => `<div class="card decision"><div><h3>${q}</h3><p class="muted">${why}</p></div><div class="opts ${across ? 'across' : ''}">${options.join('')}</div>${decideBy(by, soon)}</div>`;
const item = (time, name, note = '', right = '') => `<div class="item"><button class="check" aria-pressed="false" aria-label="Done: ${name}"></button><span class="num muted"><span class="time">${time}</span></span><span><span class="name">${name}</span>${note ? `<br><span class="small muted">${note}</span>` : ''}</span><span class="small muted num">${right}</span></div>`;
const tabs = on => `<div class="tabs">${['Today', 'Inbox', 'Week', 'Projects'].map(t => `<a ${t === on ? 'aria-current="page"' : ''}><span>${t}</span>${t === 'Inbox' ? '<span class="count">2</span>' : ''}</a>`).join('')}</div>`;
/* The bar is for talking to Jess, the + for adding (D108). */
const jessBar = `<div class="jess-bar"><div class="field"><input aria-label="Ask Jess" placeholder="Ask Jess">${icon('mic')}</div><button class="btn square" data-go="capture:Adding" aria-label="Add something" title="Add something (q)">${icon('plus')}</button></div>`;
const phoneNav = on => `<nav class="phone-nav">${[['Today', 'sun'], ['Inbox', 'inbox'], ['Week', 'cal'], ['Projects', 'folder']].map(([t, i]) => `<a ${t === on ? 'aria-current="page"' : ''}>${icon(i)}${t}</a>`).join('')}</nav>`;
