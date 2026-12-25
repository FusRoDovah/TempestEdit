import { request, toast } from '../api.js';
import { button, checkbox, h, heading, labelled, PHONE, select, size } from '../dom.js';
import { engineLine } from '../engine.js';
import { updateParts } from '../update.js';
import { changed, setting, state } from '../state.js';
import { chooseTempestTheme, tempestThemes } from '../tempest.js';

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

  const place = h('div', { class: 'flex flex-col gap-gutter-sm' });
  const drawPlace = () => place.replaceChildren(
    labelled('Folder for temporary files', h('input', { type: 'text', class: 'field', readonly: true, value: state.settings.temp_dir || 'The usual place of Windows' })),
    h('div', { class: 'flex gap-gutter-sm' }, button('Choose Folder', async () => {
      const settings = await request('choose_temp');
      if (settings) { state.settings = settings; drawPlace(); }
    }), ...(state.settings.temp_dir ? [button('Usual Place', async () => { await setting('temp_dir', ''); drawPlace(); })] : [])),
    hint('Large videos and animations need much space while they are made. A change counts from the next start.'));
  drawPlace();

  // Look: Classic, or the Tempest theme that every Tempest app shares.
  const look = h('div', { class: 'flex flex-col gap-gutter-sm' });
  const drawLook = async () => {
    const parts = [labelled('Look', select([['classic', 'Classic'], ['tempest', 'Tempest theme']], state.settings.look,
      async (value) => { await setting('look', value); drawLook(); }))];
    if (state.settings.look === 'tempest') {
      const looks = await tempestThemes();
      parts.push(checkbox('Show the theme\'s background art', state.settings.theme_art, async (value) => { await setting('theme_art', value); drawLook(); }));
      if (looks) {
        parts.push(labelled('Theme for TempestEdit', select([['', `Follow the global theme (${looks.globalName})`],
          ...looks.themes.map((one) => [one.id, one.name])], looks.own ?? '', async (value) => { await chooseTempestTheme(value); drawLook(); })));
        if (looks.mode === 'global') parts.push(hint('TempestHome is set to use one theme for every app, so this choice waits until that changes.'));
      }
    }
    parts.push(hint(PHONE ? 'The same themes as in the other Tempest apps.' : 'Themes are shared by every Tempest app. TempestHome can manage them, but is not needed.'));
    look.replaceChildren(...parts);
  };
  drawLook();

  const menu = h('div', { class: 'flex flex-col gap-gutter-sm' });
  const drawMenu = () => {
    const entry = (key, text) => checkbox(text, state.settings[key], async (value) => { await setting(key, value); drawMenu(); });
    menu.replaceChildren(entry('menu_on', 'Show TempestEdit in the menu'), ...(state.settings.menu_on ? [
      entry('menu_convert', 'Convert to…'), entry('menu_compress', 'Compress'), entry('menu_tools', 'Tools for this kind of file'),
      entry('menu_archive', 'Extract and pack archives'),
      labelled('Save results', select([['beside', 'Next to the original'], ['folder', 'In the output folder']], state.settings.menu_output, (value) => setting('menu_output', value)))] : []));
  };
  drawMenu();

  const defaults = card('Image Defaults',
    labelled('Format', select(state.choices.image_format.map((name) => [name, name.toUpperCase()]),
      state.settings.image_format, (value) => setting('image_format', value))),
    number('Quality in %', 'image_quality'),
    checkbox('Keep metadata', state.settings.keep_metadata, (value) => setting('keep_metadata', value)),
    hint('Used the next time TempestEdit starts.'));
  const performance = card('Performance', number('Files at the same time', 'parallel'),
    hint('More is faster, but needs more memory with large files.'));
  const storage = [number('History entries to keep', 'history_limit'),
    h('div', { class: 'flex items-center justify-between' }, temporary, button('Delete', clearTemporary))];

  if (PHONE) {
    root.append(heading('Settings', `TempestEdit ${state.version}`),
      card('Results', hint('Everything you save goes to the folder TempestEdit in the downloads of this phone. Pictures and videos also appear in the gallery. Existing files are never overwritten.'),
        h('div', {}, button('Open Folder', () => request('open_output_dir')))),
      defaults, card('Appearance', look), performance, card('Storage', ...storage), card('New Versions', ...updateParts()),
      card('Only on the PC', hint('Office documents, ebooks, archives, text recognition, screen recording, RAW photos and removing objects with AI need TempestEdit for Windows.')));
    measure();
    return;
  }

  root.append(heading('Settings', 'Changes are saved immediately'),
    h('div', { class: 'grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg items-start' },
      card('Output',
        labelled('Save files', select([['folder', 'In the output folder'], ['beside', 'Next to the original']],
          state.settings.output_mode, (value) => setting('output_mode', value))),
        labelled('Output folder', folder),
        h('div', {}, button('Choose Folder', chooseFolder)),
        hint('Existing files are never overwritten. New files get a number instead.')),
      defaults,
      card('Appearance', look),
      card('Windows Explorer Menu', menu, checkbox('Show TempestEdit under “Send to”', state.settings.send_to, (value) => setting('send_to', value)),
        hint('Adds TempestEdit to the menu of the right mouse button. In Windows 11 it is under “Show more options” (or press Shift while you right-click). Up to 100 files can be selected.')),
      performance,
      card('TempestHome', checkbox('Share recent file work with TempestHome', state.settings.home_share, (value) => setting('home_share', value)),
        hint('The files you processed last appear on the dashboard of TempestHome. The list stays on this computer, in the shared Tempest folder. TempestEdit works the same without TempestHome.')),
      card('Storage', ...storage, place),
      card('New Versions', ...updateParts()),
      card('Helper Programs', engineLine('office', 'Office documents'), engineLine('calibre', 'Kindle and FB2 books'), engineLine('lama', 'removing objects'))));
  measure();
}
