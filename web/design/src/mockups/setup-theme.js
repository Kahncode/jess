// Set up: Theme, a page of Settings. The preview here really changes the frame, and really goes back after 15 seconds.
(() => {
  const file = (name, size) => J.line(name, '', `<span class="small muted num">${size}</span><button class="btn sm p-square" aria-label="Remove ${name}">${icon('trash')}</button>`);
  const mode = J.section('Light or dark', `<div data-from="setup">${J.seg(['Light', 'Dark'], 'Light')}</div>`);
  const drop = `<div class="j-drop"><p>Drop CSS files here, with the fonts and images they use</p><button class="btn">Choose files</button></div>`;
  const help = J.section('If it goes wrong', `<p>A preview goes back by itself after 15 seconds. If a theme you kept hides something you need, add this to Jess's address:</p><pre class="j-code">?theme=off</pre>`);
  const yours = "Your own look, in CSS. It can change anything you see, so how readable it is is up to you.";
  const on = J.section('Your theme', J.from('setup', J.lines([J.line('Use my theme', 'Green ink, kept on 12/12/26', J.onOff(true, 'Use my theme'))])), yours);
  const none = J.section('Your theme', drop, yours);
  const draft = J.section('Next version', `${J.from('setup', J.lines([file('theme.css', '4 kB'), file('paper.webp', '38 kB')]))}${drop}<div class="row"><button class="btn primary" data-theme-preview>Preview</button><span class="small muted">Nothing changes until you press Keep.</span></div>`);
  const page = body => `<div class="j-cols"><div class="j-page">${body}</div><div class="j-page">${mode}${help}</div></div>`;
  J.pages.Theme = () => page(none);
  J.pages['Theme with files'] = () => page(on + draft);
  J.pages['Theme preview'] = () => page(on + draft);

  const GREEN = { '--accent': '#3f6b4f', '--accent-ink': '#2f5a3f', '--accent-soft': '#dbe8dd', '--paper': '#f1efe6', '--paper-sunken': '#e3e0d2' };
  let timer;
  function stop() {
    clearInterval(timer);
    document.querySelectorAll('[data-previewing]').forEach(frame => { Object.keys(GREEN).forEach(name => frame.style.removeProperty(name)); delete frame.dataset.previewing; });
    document.querySelectorAll('.j-preview').forEach(bar => bar.remove());
  }
  function preview() {
    stop();
    let left = 15;
    document.querySelectorAll('#mock-stage > .app, #mock-stage > .phone').forEach(frame => {
      frame.dataset.previewing = '';
      Object.entries(GREEN).forEach(([name, value]) => frame.style.setProperty(name, value));
      frame.insertAdjacentHTML('beforeend', `<div class="j-preview" role="status"><span class="grow num"></span><button class="btn sm" data-theme-back>Back to before</button><button class="btn sm primary" data-theme-back>Keep</button></div>`);
    });
    const say = () => document.querySelectorAll('.j-preview .grow').forEach(s => { s.textContent = `Previewing. Back to before in ${left} s`; });
    say();
    timer = setInterval(() => { left -= 1; if (left > 0) say(); else stop(); }, 1000);
  }
  J.themePreview = state => { stop(); if (state === 'Theme preview') preview(); };
  document.addEventListener('click', event => {
    if (event.target.closest('[data-theme-preview]')) preview();
    if (event.target.closest('[data-theme-back]')) stop();
  });
})();
