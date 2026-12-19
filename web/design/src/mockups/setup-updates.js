// Set up: Updates, a page of Settings. Which version runs, when the next one comes, and what happened before.
(() => {
  const pick = (text, sub, on) => `<button class="opt" aria-pressed="${on}"><i></i><span>${text}${J.note(sub)}</span></button>`;
  const past = (version, when, what, news) => J.line(`<span class="num">${version}</span>`, what, `<span class="small muted num">${when}</span>${news ? '<button class="btn sm">See what changed</button>' : ''}`, true);
  const page = ask => `<div class="j-two"><div class="j-page">
    ${J.section('Version <span class="num">0.14.0</span>', `<p>Installed on Sat 12/12 at 03:02. ${ask ? `<b>0.15.0 is ready</b> and waits for your answer in the ${J.link('Inbox', 'inbox:An update')}.` : 'Nothing newer yet.'}</p>`)}
    ${J.section('When a new one is out', `<div class="opts" data-from="setup">${pick('Install it at night', "At 03:00. I'm away for about two minutes", !ask)}${pick('Ask me first', 'One card in your inbox for each version', ask)}</div>`, "If it doesn't start properly, I go back to the one before. Nothing is lost.")}
    ${J.section('To install one at once', '<pre class="j-code">jess update</pre><p class="muted">Run this on your server.</p>')}</div>
    <div class="j-page">${J.section('History', J.from('setup', J.lines([
      past('0.14.0', 'Sat 12/12', 'Installed', true), past('0.13.2', 'Thu 10/12', "Didn't start properly, so I went back to 0.13.1"), past('0.13.1', 'Tue 08/12', 'Installed', true), past('0.13.0', 'Sun 06/12', 'You skipped it', true),
    ])))}</div></div>`;
  J.pages.Updates = () => page(false);
  J.pages['Asks first'] = () => page(true);
})();
