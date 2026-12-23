// The setup guide: how every screen helps with something done outside Jess (features §18c). Numbered steps, each with one
// action and the exact page, then a test. "Help me with this" opens a chat beside it that knows the guide and the step.
J.guide = (() => {
  const step = (n, title, body, sub = '') => `<section class="j-sec"><div><h3><span class="num">${n}.</span> ${title}</h3>${sub ? `<p class="muted">${sub}</p>` : ''}</div>${body}</section>`;
  const page = (where = 'Google') => `<div><button class="btn">${icon('external')}Open the page at ${where}</button></div>`;
  const secret = (label, value = '') => `<label class="j-sec" style="gap:4px"><span class="label">${label}</span><span class="field secret">${icon('lock')}<input type="password" ${value ? `value="${value}"` : ''} aria-label="${label}"></span><span class="small muted">Goes straight to your vault. I never see it.</span></label>`;
  const copy = (value, what) => `<pre class="j-code">${value}</pre><p class="small">${J.link(`Copy the ${what}`)}</p>`;
  const help = go => `<p class="small">Stuck, or does the page look different? ${J.link('Help me with this', go)}</p>`;

  /* A chat like any other. It has the guide, the step and the last test; never a key. */
  const says = html => `<div class="d-says" data-from="jess">${html}</div>`;
  const chat = back => `<section class="j-sec"><div class="row"><h3 class="grow">Help with this</h3>${J.link('Close', back)}</div>
    <div class="me">There is no "Web application" on this page.</div>
    ${says('<p>You are on step 1. Google asks for the kind of app before it shows that choice. Go back one page and look for a list of client types.</p><p>If you don\'t see one, send me a screenshot. Hide any code in it first.</p>')}
    <div class="me">Found it. I signed in, but it says something is missing.</div>
    ${says('<p>I tested again. Contacts are still off in your Google app, which is step 3. Turn them on there, wait a minute, and I can test once more.</p><button class="btn sm">Test again</button>')}
    <div class="add"><div class="field"><input aria-label="Your message" placeholder="What do you see?">${icon('mic')}</div><button class="btn">Send</button></div>
    <p class="small muted">Keys go in the guide's own fields, never here.</p></section>`;
  /** On the phone the chat covers the guide; Close brings the guide back. */
  const withHelp = (guide, back, phone) => (phone ? chat(back) : `<div class="j-two"><div class="j-page">${guide}</div>${chat(back)}</div>`);
  return { step, page, secret, copy, help, withHelp };
})();
