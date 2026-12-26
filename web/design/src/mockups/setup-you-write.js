// Set up: How you write, a page of Settings. What Jess writes in your name sounds like you, and differently to each audience.
(() => {
  /* One page, a part for each place and audience (D145). */
  const part = (name, sub, text) => `<section class="j-sec"><div class="row"><div class="grow"><h3>${name}</h3><p class="small muted">${sub}</p></div>${name === 'Everywhere' ? '' : `<button class="btn sm">${icon('trash')}Remove</button>`}</div><textarea class="d-write" rows="4" aria-label="${name}">${text}</textarea></section>`;
  const PARTS = [
    ['Everywhere', 'I read it for anything I write as you', 'Short sentences. No "I hope this finds you well".\nI say no plainly, with the reason.\nNo exclamation marks.'],
    ['Work email, clients', 'Work account, people outside your company', 'Hi and the first name. The answer in the first line.\nOne question per email.\n"See you then, Alex" or just "Alex".'],
    ['Work email, colleagues', 'Work account, people at your company', 'No greeting after the first email. Lists are fine.'],
    ['Personal email', 'Personal account', 'Warmer. I ask how they are, once, and mean it.'],
    ['WhatsApp, friends', '', 'No capital at the start is fine. One line, no signature.'],
    ['LinkedIn', '', 'Polite and brief. In the language they wrote in.'],
  ];
  const learned = `<div data-from="jess">${DAILY.question({ q: 'Add "I never write Best regards" to Work email, clients?', why: 'You took it out of 3 drafts this week.', options: ['Add it', 'No, only those times'], by: 'No rush' })}</div>`;
  J.pages['How you write'] = () => `<div class="j-page"><div class="j-head"><div><h2>How you write</h2><p class="muted">For what I write in your name. You write differently to a client and to a friend, so each has its part.</p></div><div class="row"><button class="btn primary" data-go="chats:Voice interview">${icon('chat')}Interview me again</button></div></div>
    ${learned}<div class="j-page" data-from="setup">${PARTS.map(p => part(...p)).join('')}</div><div class="row"><button class="btn">Save</button><button class="btn">${icon('plus')}Add a place or an audience</button></div>
    <p class="small muted">Read from 30 emails you sent, your interview on Mon 14/12, and what you change in my drafts. It holds how you write, never what about.</p></div>`;
  J.pages['How you write, empty'] = () => `<div class="j-page"><div class="j-head"><div><h2>How you write</h2><p class="muted">For what I write in your name. So far I write plainly, in the language they wrote in.</p></div></div><div class="card" data-from="fixed"><h3>Let me learn how you write</h3><p>I read 30 emails you sent, then ask you what they don't tell me. About 10 minutes, and you can stop anywhere.</p><div><button class="btn primary" data-go="chats:Voice interview">Start</button></div></div></div>`;
})();
