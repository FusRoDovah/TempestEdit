import { request, toast } from '../api.js';
import { button, checkbox, h, heading, labelled, select, size } from '../dom.js';
import { changed, setting, state } from '../state.js';

const card = (title, ...children) => h('section', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' },
  h('h2', { class: 'font-headline text-headline-md' }, title), ...children);
const hint = (text) => h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, text);

function number(text, key) {
  const [min, max] = state.ranges[key];
  const field = h('input', { type: 'number', min, max, value: state.settings[key], class: 'field tabular-nums',
    onchange: async () => {
      await setting(key, field.value);
      field.value = state.settings[key]; // Python may have corrected it
    } });
  return labelled(`${text} (${min}–${max})`, field);
}

/** The downloaded LibreOffice, if there is one. */
function officeCard() {
  const text = hint('…');
  const action = h('div');
  async function look() {
    const office = await request('office_status');
    if (!office) return;
    text.textContent = office.running ? `LibreOffice is being prepared: ${Math.round(office.progress * 100)}%`
      : !office.ready ? `Not there. It is downloaded when an Office document is converted for the first time (${size(office.download)}).`
        : office.own ? `LibreOffice ${office.version}, downloaded by TempestEdit. Uses about ${size(office.disk)}.`
          : 'The LibreOffice installed on this computer is used.';
    action.replaceChildren(...(office.own ? [button('Remove', async () => { if (await request('office_remove') !== undefined) toast('LibreOffice removed'); look(); })] : []));
  }
  look();
  return card('Office Documents', text, action);
}

export function show(root) {
  const folder = h('input', { type: 'text', class: 'field', value: state.settings.output_dir,
    onchange: async () => { await setting('output_dir', folder.value); folder.value = state.settings.output_dir; } });
  const chooseFolder = async () => {
    const settings = await request('choose_output');
    if (!settings) return;
    state.settings = settings;
    folder.value = settings.output_dir;
    changed('settings');
  };
  const temporary = h('span', { class: 'caption' });
  const measure = async () => { temporary.textContent = `Temporary files: ${size(await request('temp_size'))}`; };
  const clearTemporary = async () => {
    if (await request('clear_temp') !== undefined) toast('Temporary files deleted');
    measure();
  };

  root.append(heading('Settings', 'Changes are saved immediately'),
    h('div', { class: 'grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg items-start' },
      card('Output',
        labelled('SAVE FILES', select([['folder', 'In the output folder'], ['beside', 'Next to the original']],
          state.settings.output_mode, (value) => setting('output_mode', value))),
        labelled('OUTPUT FOLDER', folder),
        h('div', {}, button('Choose Folder', chooseFolder)),
        hint('Existing files are never overwritten. New files get a number instead.')),
      card('Image Defaults',
        labelled('FORMAT', select(state.choices.image_format.map((name) => [name, name.toUpperCase()]),
          state.settings.image_format, (value) => setting('image_format', value))),
        number('QUALITY IN %', 'image_quality'),
        checkbox('Keep metadata', state.settings.keep_metadata, (value) => setting('keep_metadata', value)),
        hint('Used the next time TempestEdit starts.')),
      card('Performance', number('FILES AT THE SAME TIME', 'parallel'),
        hint('More is faster, but needs more memory with large files.')),
      card('Storage', number('HISTORY ENTRIES TO KEEP', 'history_limit'),
        h('div', { class: 'flex items-center justify-between' }, temporary, button('Delete', clearTemporary))),
      officeCard()));
  measure();
}
