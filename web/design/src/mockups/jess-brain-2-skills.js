// Jess: a change to a skill or a script that waits for you, beside the one in use.
(() => {
  const { FILES } = J.brain;
  const draft = ({ title, why, change, note }) => `<div class="card"><div><h3>${title}</h3><p class="muted" data-from="jess">${why}</p></div>
    <div class="j-doc j-read" data-from="jess">${change}</div><p class="small muted" data-from="fixed">${note}</p>
    <div class="row" data-from="fixed"><button class="btn">${icon('check')}Use it</button><button class="btn">${icon('edit')}Edit</button><button class="btn">${icon('trash')}Drop it</button></div></div>`;
  J.brain.skillDraft = () => draft({
    title: 'One change waits for you', why: 'Marta wrote that prices without tax confuse her accounting. I learned this from her email, so I ask first.',
    change: '<p>3. Give one price<ins>, with and without tax</ins>. Offer an option only when they asked.</p>', note: 'Until you choose, I use the page below as it is.',
  }) + FILES.skill.page;
  /* A skill that came with Jess, changed by you and by an update: both changed the same line, so it waits. */
  FILES.theme = { path: 'Skills', name: 'Write a theme', kind: 'Skill, came with me. You changed it on 02/12/26', links: [],
    page: '<div class="j-md" data-from="jess"><p>How I write or change a theme: both modes, the phone too, and approvals always readable.</p></div>' };
  J.brain.skillUpdate = () => `<div class="card"><div><h3>You and the update changed the same line</h3><p class="muted" data-from="fixed">Until you choose, I use yours as it was.</p></div>
    <div data-from="jess">${J.lines([J.line('New', 'I check the contrast of each pair of colors'), J.line('Stays yours', 'I always start from your green. The update wanted to ask each time')])}</div>
    <div class="row" data-from="fixed"><button class="btn">${icon('check')}Use it</button><button class="btn">${icon('edit')}Edit</button><button class="btn">${icon('close')}Keep mine as it was</button></div></div>` + FILES.theme.page;
  /* Two facts that can't both be true, on the page they are on. */
  J.brain.contradiction = page => `<div class="card" data-from="fixed"><div><h3>Which is right?</h3><p class="muted">Two lines on this page say different things.</p></div><button class="opt" aria-pressed="false"><i></i><span class="grow">Prefers email over calls<br><span class="small muted">You said so, 03/11/26</span></span></button><button class="opt" aria-pressed="false"><i></i><span class="grow">Prefers a call for anything urgent<br><span class="small muted">Her email says so, 10/12/26</span></span></button><button class="opt" aria-pressed="false"><i></i><span class="grow">Both</span></button></div>${page}`;
  /* A change of Jess's own is in use at once: its page says so, with Undo. */
  J.brain.scriptChanged = () => `<div class="card"><div><h3>I changed this yesterday</h3><p class="muted" data-from="jess">You asked twice this month about an invoice I hadn't mentioned yet, so I tell you earlier.</p></div>
    <div data-from="jess">${J.lines([J.line('Before', 'I told you a week before an invoice is due'), J.line('Now', 'I tell you two weeks before'), J.line('This week', 'You also hear about Northwind, €480, due 28/12')])}</div>
    <div class="row" data-from="fixed"><button class="btn">${icon('undo')}Undo</button></div></div>` + FILES.invoice.page;
})();
