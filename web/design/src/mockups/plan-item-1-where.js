// Plan: where a task happens. Places come from Google Maps when it has a key; without one, what you type is kept as it is.
(() => {
  const found = [['Garage Example, Rue Haute 12', 'Car repair. 1.4 km from home'], ['Garage Example, Avenue du Parc 3', 'Car repair. 6 km from home']];
  const saved = [['Home', '12 Example Street'], ['Marta, Contoso', 'From your contacts']];
  const place = ([name, sub]) => `<button class="opt" aria-pressed="false" data-more="placed"><i></i><span>${name}<br><span class="small muted">${sub}</span></span></button>`;
  const group = (label, rows) => `<div class="p-field"><span class="label">${label}</span><div class="opts">${rows.map(place).join('')}</div></div>`;
  const form = (typed, body, note, buttons) => `<div class="card" data-from="fixed"><h3>Where is it?</h3><div class="field">${icon('search')}<input aria-label="Place or address" value="${typed}"></div>${body}<p class="small muted">${note}</p><div class="row">${buttons}<button class="btn" data-more="close">Leave it</button></div></div>`;
  Object.assign(Plan.repeatForms, {
    place: () => form('garage ex', group('Found', found) + group('Yours', saved), 'Places from Google Maps.', ''),
    'place-typed': () => form('Garage Example, Rue Haute 12', group('Yours', saved), "I keep the address as you type it. To look places up, I need a Google Maps key. <button class=\"d-link\" data-go=\"settings:Google Maps key\">Set it up</button>", `<button class="btn" data-more="placed">${icon('check')}Use this address</button>`),
  });
  Plan.repeatLines.placed = 'Where: Garage Example, Rue Haute 12';
})();
