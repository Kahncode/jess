// Plan: who a task is with. One or several people; when it needs to reach them, it is planned when all of them can be (D140).
(() => {
  const TASK = 'Check the numbers together', MORNINGS = 'Mon to Fri, 09:00 to 12:00', LATE = 'Mon to Wed, 14:00 to 17:00';
  const person = (name, hours) => `<div class="p-line"><span class="grow">${name}<br><span class="small muted">${hours}</span></span><button class="btn sm" aria-label="Remove ${name}">Remove</button></div>`;
  const form = paul => `<div class="card" data-from="fixed"><h3>Who is it with?</h3><div>${person('Marta, Contoso', MORNINGS)}${person('Paul Berg, Contoso', paul)}</div>
    <div class="field">${icon('search')}<input aria-label="Add a person" placeholder="Add a person"></div>
    <div class="row"><span class="grow">Plan it when they can be reached</span>${J.onOff(true, 'Plan it when they can be reached')}</div>
    <p class="small muted">Their hours are on their page in the Brain. Someone without hours can be reached any time.</p>
    <div class="row"><button class="btn" data-more="people-saved">Save</button><button class="btn" data-more="close">Leave it</button></div></div>`;
  const never = () => `<div class="card" data-from="fixed"><div><h3>Marta and Paul have no time in common</h3><p class="muted">So I haven't planned this.</p></div><div>${[['Marta', MORNINGS], ['Paul Berg', LATE]].map(([n, h]) => `<div class="p-line"><span class="grow">${n}</span><span class="small muted">${h}</span></div>`).join('')}</div>
    <div class="row"><button class="btn" data-more="people">Change who it's with</button><button class="btn" data-more="close">Plan it anyway</button></div></div>`;
  Object.assign(Plan.repeatForms, { people: () => form('Mon to Thu, 09:00 to 17:00'), 'people-never': never });
  Plan.repeatLines['people-saved'] = 'With Marta and Paul. It counts from your next replan';

  const base = Plan.items;
  Plan.items = () => ({
    ...base(),
    [TASK]: {
      kind: 'task', parent: 'Contoso quote', state: ['', 'Not planned yet'], owner: 'You',
      facts: [['With', 'Marta and Paul Berg'], ['Takes', '30 min'], ['Can happen', 'Tue to Thu, 09:00 to 12:00'], ['Due', '22/12/26']],
      jess: { next: [] },
    },
  });
})();
