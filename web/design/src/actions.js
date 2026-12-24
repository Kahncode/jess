// One icon per meaning, on every button. The first pattern that fits the label wins.
const ACTION_ICONS = [
  [/^(don't|leave|let it go|dismiss|discard|close|no$)/i, 'close'], [/^(delete|remove|drop)/i, 'trash'], [/^(undo|back to|go back)/i, 'undo'],
  [/^send/i, 'plane'], [/^(wait|later|another time|not yet|not now)/i, 'clock'], [/^remind/i, 'bell'], [/^(ask me again|keep telling|keep asking|repeat)/i, 'repeat'],
  [/^(skip)/i, 'skip'], [/^pause/i, 'pause'], [/^stop/i, 'close'], [/^(resume|start|run|unfreeze|try|test)/i, 'run'], [/^freeze/i, 'lock'],
  [/^(change|edit|review|write)/i, 'edit'], [/^(reconnect|connect|sign in|set up|set it up|replace|enter the key)/i, 'plug'], [/^create a passkey/i, 'key'],
  [/^(move|plan|replan|put it in)/i, 'cal'], [/^(open in)/i, 'external'], [/^(open|see|show|preview)/i, 'eye'], [/^download/i, 'download'], [/^install/i, 'install'],
  [/^(add|new)/i, 'plus'], [/^(talk|ask)/i, 'chat'], [/^(give it to|prepare)/i, 'right'], [/^(i'll do it)/i, 'user'], [/^less of/i, 'down'],
  [/^continue/i, 'right'], [/^clear/i, 'close'], [/^sort/i, 'list'], [/^choose/i, 'file'],
  [/^(done|keep|use|yes|confirm|accept|allow|save|just do it|check|tell me)/i, 'check'],
];
const actionIcon = label => (ACTION_ICONS.find(([pattern]) => pattern.test(label.trim().replace(/’/g, "'"))) || [])[1];

/** Adds the icon to each button that has none. A button that shows a value ("07:00", "€30 a month") keeps none. */
function iconize(root) {
  for (const button of root.querySelectorAll('.btn:not([data-iconized])')) {
    button.dataset.iconized = '';
    const name = button.querySelector('svg') || button.closest('.mock-tools') ? null : actionIcon(button.textContent);
    if (name) button.insertAdjacentHTML('afterbegin', `<svg class="icon" aria-hidden="true"><use href="#${name}"/></svg>`);
  }
}
new MutationObserver(() => iconize(document)).observe(document.documentElement, { childList: true, subtree: true });

/**
 * The name of a pressed key, whatever the keyboard. Letters are what the keycap says. The digit row counts as digits
 * even where digits need Shift, as on AZERTY. A keyboard with no Latin letters falls back to the key's position.
 */
function keyName(event) {
  const digit = /^(?:Digit|Numpad)(\d)$/.exec(event.code);
  if (digit) return digit[1];
  const letter = /^Key([A-Z])$/.exec(event.code);
  if (event.key.length > 1 || !letter) return event.key;
  return /[a-z]/i.test(event.key) ? event.key.toLowerCase() : letter[1].toLowerCase();
}
