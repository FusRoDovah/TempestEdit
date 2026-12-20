// Saved presets: giving options a name, and using them for the files that were added.

import { request, toast } from './api.js';
import { button, h, iconButton, plural } from './dom.js';
import { state } from './state.js';

/** A small form that asks for the name. `save(name)` returns undefined if it failed, `close` removes the form. */
export function nameForm(save, close) {
  const field = h('input', { type: 'text', class: 'field', maxlength: 60, placeholder: 'Name of the preset', 'aria-label': 'Name of the preset',
    onkeydown: (event) => { if (event.key === 'Escape') close(); } });
  const form = h('form', { class: 'flex items-center gap-gutter-sm', onsubmit: async (event) => {
    event.preventDefault();
    if (await save(field.value) === undefined) return;
    toast('Preset saved. It is in Batch Processing');
    close();
  } }, field, h('button', { type: 'submit', class: 'hidden' }), button('Save', () => form.requestSubmit(), true), button('Cancel', close));
  requestAnimationFrame(() => field.focus());
  return form;
}

/** The list of all presets. It loads itself. */
export function presetList() {
  const list = h('div', { class: 'flex flex-col gap-gutter-sm' });
  const element = h('section', { class: 'card p-gutter-lg flex-col gap-gutter-md hidden' },
    h('h2', { class: 'font-title text-title-md' }, 'Presets'), list);
  let presets = [];

  async function use(preset) {
    const started = await request('preset_run', preset.id, state.files.map((file) => file.path));
    if (started !== undefined) toast(`${plural(started, 'file')} queued`);
  }

  function draw() {
    element.classList.toggle('hidden', !presets.length);
    element.classList.toggle('flex', presets.length > 0);
    list.replaceChildren(...presets.map((preset) => {
      const fitting = state.files.filter((file) => file.operations.includes(preset.operation)).length;
      const start = button(fitting ? `Use for ${plural(fitting, 'File')}` : 'No Fitting Files', () => use(preset), fitting > 0);
      start.disabled = !fitting;
      return h('div', { class: 'flex items-center gap-gutter-md' },
        h('div', { class: 'flex-1 min-w-0' }, h('span', { class: 'block truncate' }, preset.name),
          h('span', { class: 'caption block truncate', title: preset.summary }, `${preset.title} · ${preset.summary}`)),
        start, iconButton('delete', 'Delete preset', async () => take(await request('preset_remove', preset.id))));
    }));
  }

  const take = (found) => { if (found) { presets = found; draw(); } };
  const load = async () => take(await request('presets'));
  load();
  return { element, draw, load };
}
