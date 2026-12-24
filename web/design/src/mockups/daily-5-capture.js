// Every day: adding things, and checking what Jess made of them.
(() => {
  const { section, question, dentist, count, answers, frames } = DAILY;
  const NOTE = 'Book the train for ski week. Boiler: Mr. Brandt says the cellar is open on Thursdays. Ask Marta about the invoice again. And the thing for Saturday.';
  const textBox = `<h3>Add anything</h3><textarea class="d-write" aria-label="Add anything">${NOTE}</textarea><p class="small muted">Several things at once are fine. You can also drop a file, a photo or a screenshot.</p><div class="row"><button class="btn">${icon('mic')}Talk</button><button class="btn">${icon('file')}Attach</button><span class="grow"></span><button class="btn primary">${icon('plus')}Add</button></div>`;
  const voiceBox = `<h3>Listening</h3><div class="d-wave"><svg class="pencil"></svg><span class="num">0:14</span></div><p class="small muted">Say everything in one go. You can read it before it goes. Or hold the mic and let go: that adds it at once.</p><div class="row"><button class="btn">Discard</button><span class="grow"></span><button class="btn primary">${icon('check')}Stop and read</button></div>`;

  const SORTED = [
    ['Book the train for ski week', 'Task in Ski week · 10 min · today 16:00'],
    ['Boiler: the cellar is open on Thursdays', 'Added to the boiler quotes in Home repairs'],
    ['Ask Marta about the invoice', "Already waiting on Marta. I'll chase Thursday, as planned"],
  ];
  const dump = `<div><h1>4 things from your voice note</h1><p class="muted">Today, 09:40. Three are sorted, one needs you. <button class="d-link">Read the note</button></p></div><div>${question({ q: 'Is "the thing for Saturday" the party or the market?', why: 'Both are on Saturday 19/12.', options: ['The party', 'The market', 'Something else'], by: 'Decide by Friday', across: true })}</div>${section('Sorted', `<div class="d-list" data-from="jess">${SORTED.map(([t, n]) => `<div class="d-row d-plain"><span>${t}<br><span class="small muted">${n}</span></span><button class="btn sm">Change</button></div>`).join('')}</div>`, `<button class="btn sm">${icon('undo')}Undo all</button>`)}`;

  const day = [item('09:00', 'Draft the workshop outline', 'Northwind', '90 min'), item('11:00', 'Review the pricing page', 'Northwind', '45 min'), item('14:30', 'Call the bank about the rate', 'Open 09:00 to 16:00', '20 min'), item('17:11', 'Pick up the parcel', 'On your way home', '10 min')].join('');
  const behind = `<div><h1>Two answers before 18:00</h1><p class="muted">Tuesday 15/12/26. Your day is planned, with 1 h 20 to spare.</p></div><div class="two"><div>${dentist}</div><div class="items">${day}</div></div>`;
  const BOX = { Typing: textBox, Listening: voiceBox }, REVIEW = { 'Review a voice note': dump };

  screen({
    id: 'capture', group: 'Every day', name: 'Adding things', tab: 'Today',
    note: 'Say or type anything in one go. Jess sorts it, shows how it understood each part, and asks only about what is unclear. A longer source, such as a meeting, is reviewed in the inbox.',
    states: ['Typing', 'Listening', 'Review a voice note'],
    desktop: state => (BOX[state] ? `<div class="body">${behind}</div><div class="popover d-sheet">${BOX[state]}</div>` : `<div class="body narrow">${REVIEW[state]}</div>`),
    phone: state => (BOX[state] ? `<div class="col">${BOX[state]}</div>` : REVIEW[state]),
    ready(root) {
      count(root, DAILY.INBOX.ITEMS.length);
      let t = 0;
      const level = () => Math.max(0.04, Math.abs(Math.sin(t++ / 5) * Math.sin(t / 17)) * rand(0.4, 1));
      root.querySelectorAll('.d-wave svg').forEach(svg => { if (svg.clientWidth) drawVoice(svg, level); });
      frames(root).forEach(frame => answers(frame));
    },
  });
})();
