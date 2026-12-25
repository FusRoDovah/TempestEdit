// New versions: the note below the name of the app, and the card in the settings.

import { call, request, toast } from './api.js';
import { button, checkbox, h, PHONE } from './dom.js';
import { setting, state } from './state.js';

let newest = '';
const page = () => request('update_page');

function note() {
  const element = document.getElementById('update');
  element.hidden = !newest;
  element.textContent = `v${newest} is available`;
  element.onclick = page;
}

/** At the start. Nobody is asked if the user did not switch it on, and a missing connection is no news. */
export async function lookQuietly() {
  try { newest = await call('update_look', false); } catch { return; }
  note();
  if (PHONE && newest) toast(`TempestEdit ${newest} is available`, false, { label: 'Look', run: page });
}

export function updateParts() {
  const text = h('p', { class: 'flex-1 text-body-sm' });
  const actions = h('div', { class: 'flex flex-wrap gap-gutter-sm' });

  async function look() {
    const answer = await request('update_look', true);
    if (answer === undefined) return;
    newest = answer;
    if (!newest) toast('This is the newest version');
    note();
    draw();
  }

  function draw() {
    text.textContent = newest ? `Version ${newest} is available, you have ${state.version}. ${PHONE ? 'Download the file for Android and open it' : 'Download the installer and start it'}; your settings stay.` : `You have version ${state.version}.`;
    actions.replaceChildren(...[newest && button('Open the Download Page', page, true), button('Look Now', look)].filter(Boolean));
  }
  draw();
  return [text, actions, checkbox('Look for new versions once a day', state.settings.look_for_updates, (value) => setting('look_for_updates', value)),
    h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'This asks GitHub for the newest version. Nothing about you or your files is sent.')];
}
