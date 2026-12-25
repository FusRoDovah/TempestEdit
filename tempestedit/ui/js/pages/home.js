// Start page: add files, choose what to do with them, or find a tool.

import { KINDS, OFFERS, POPULAR, SECTIONS } from '../catalog.js';
import { button, h, icon, iconButton, PHONE, plural, size } from '../dom.js';
import { tabs } from '../edits.js';
import { browseFiles, browseFolder, listen, removeFiles, state } from '../state.js';

const SHOWN = 100;
const others = PHONE ? 0 : 1; // what every file can be used for: packing it
let query = '';
let shelf = 'popular'; // which tools are shown while nothing is searched
const kindOf = (file) => (file.animated ? 'animation' : file.kind);

function dropzone() {
  const some = state.files.length > 0;
  return h('section', { class: `card !border-status-downloading/40 flex flex-wrap items-center justify-between gap-gutter-lg ${some ? 'p-gutter-md' : 'p-gutter-xl !border-dashed'}` },
    h('div', { class: 'flex items-center gap-gutter-md' },
      icon('upload_file', `${some ? 'text-headline-lg' : 'text-display-lg'} status-accent-text`),
      h('div', {},
        h('h1', { class: `font-headline text-dark-on-surface ${some ? 'text-headline-md' : 'text-headline-lg'}` }, PHONE ? (some ? 'Add more files' : 'What do you want to edit?') : some ? 'Drop more files here' : 'Drop files or folders here'),
        !some && h('p', { class: 'text-body-md text-dark-on-surface-variant' }, PHONE ? 'Choose files here, or share them with TempestEdit from another app. They stay on this phone, and originals are never changed.'
          : 'Then choose what to do with them. Your files stay on this computer, and originals are never changed.'))),
    h('div', { class: 'flex gap-gutter-sm' }, !PHONE && button('Add Folder', browseFolder), button(some ? 'Add Files' : 'Choose Files', browseFiles, !some)));
}

/** One line for every kind of file, with what is done most often with it. */
function offers(open) {
  const kinds = Object.keys(OFFERS).map((kind) => [kind, state.files.filter((file) => kindOf(file) === kind)]).filter(([, files]) => files.length);
  return h('section', { class: 'flex flex-col gap-gutter-sm' },
    h('h2', { class: 'font-headline text-headline-md' }, 'What do you want to do?'),
    kinds.map(([kind, files]) => {
      const [name, picture, choices] = OFFERS[kind];
      const possible = choices.filter(([, , section]) => SECTIONS.some((entry) => entry.id === section) && (section !== 'convert' || files.some((file) => file.targets.length)));
      if (!possible.length) return null;
      return h('div', { class: 'offer card p-gutter-md flex items-center gap-gutter-md' },
        icon(picture, 'text-headline-lg status-accent-text'),
        h('div', { class: 'w-40 shrink-0 min-w-0' },
          h('span', { class: 'font-title text-title-md block' }, plural(files.length, name)),
          h('span', { class: 'caption block truncate', title: files[0].path }, files.length > 1 ? `${files[0].name}, …` : files[0].name)),
        h('div', { class: 'flex-1 flex flex-wrap gap-gutter-sm' }, possible.map(([title, symbol, section, part, topic]) =>
          h('button', { type: 'button', class: 'btn', onclick: () => open(section, part, topic) }, icon(symbol, 'text-title-md status-accent-text'), title))));
    }));
}

function fileList(open) {
  if (!state.files.length) return [];
  return [offers(open), h('section', { class: 'card p-gutter-md flex flex-col gap-gutter-sm' },
    h('div', { class: 'flex items-center justify-between gap-gutter-md' },
      h('h2', { class: 'font-title text-title-md' }, plural(state.files.length, 'added file')),
      button('Remove All', () => removeFiles(state.files.map((file) => file.path)))),
    h('div', { class: 'max-h-56 overflow-y-auto flex flex-col gap-gutter-xs pr-gutter-xs' },
      state.files.slice(0, SHOWN).map((file) => h('div', { class: 'flex items-center gap-gutter-md px-gutter-sm py-gutter-xs rounded-lg bg-dark-surface-container-low' },
        icon(KINDS[file.kind], `text-headline-md ${file.operations.length > others ? 'status-accent-text' : 'text-dark-outline'}`),
        h('span', { class: 'flex-1 min-w-0 truncate text-body-md', title: file.path }, file.name),
        file.mislabeled && h('span', { class: 'font-mono text-mono-sm text-status-paused' }, 'wrong extension'),
        file.operations.length <= others && h('span', { class: 'font-mono text-mono-sm text-dark-outline' }, PHONE ? 'only on the PC' : 'can only be packed'),
        h('span', { class: 'caption w-16 text-right truncate' }, file.format.toUpperCase()),
        h('span', { class: 'caption w-16 text-right tabular-nums' }, size(file.size)),
        iconButton('close', `Remove ${file.name}`, () => removeFiles([file.path])))),
      state.files.length > SHOWN && h('p', { class: 'caption p-gutter-sm' }, `and ${state.files.length - SHOWN} more`)))];
}

function tools(open) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = (...texts) => words.every((word) => texts.join(' ').toLowerCase().includes(word));
  const cards = [];
  const wanted = (section, title, text) => (words.length ? matches(title, text, section.title)
    : shelf === 'popular' ? POPULAR.includes(title) : shelf === section.id);
  for (const section of SECTIONS) {
    for (const [title, text, name, part, topic] of section.tools ?? []) {
      if (wanted(section, title, text)) {
        cards.push(h('button', { type: 'button', onclick: () => open(section.id, part, topic), class: 'card p-gutter-md hover:!border-status-downloading/60 transition-colors duration-state-change flex items-start gap-gutter-md text-left' },
          icon(name, 'text-headline-lg status-accent-text'),
          h('span', { class: 'min-w-0' }, h('span', { class: 'font-title text-title-md text-dark-on-surface block' }, title),
            h('span', { class: 'text-body-sm text-dark-on-surface-variant' }, text))));
      }
    }
  }
  for (const section of SECTIONS) {
    for (const title of section.planned ?? []) {
      if (words.length && matches(title, section.title)) {
        cards.push(h('div', { class: 'card p-gutter-md flex flex-col gap-gutter-xs text-dark-outline' },
          icon('schedule', 'text-headline-lg'),
          h('span', { class: 'font-title text-title-md' }, title),
          h('span', { class: 'text-body-sm' }, `${section.title} · not available yet`)));
      }
    }
  }
  return cards.length ? cards : [h('p', { class: 'text-body-md text-dark-on-surface-variant col-span-full' }, 'No tool found')];
}

export function show(root, section, open) {
  const top = h('div', { class: 'contents' });
  const shelves = h('div');
  const grid = h('div', { class: 'toolcards grid grid-cols-2 lg:grid-cols-3 gap-gutter-md items-stretch' });
  const search = h('input', { type: 'search', class: 'field !w-72', placeholder: 'Search all tools', 'aria-label': 'Search all tools', value: query,
    oninput: (event) => { query = event.target.value; drawTools(); } });
  const choices = [['popular', 'Popular'], ...SECTIONS.filter((entry) => entry.area === 'Tools').map((entry) => [entry.id, entry.label ?? entry.title])];
  function drawTools() {
    shelves.replaceChildren(tabs(choices, query.trim() ? null : shelf, (id) => { shelf = id; query = ''; search.value = ''; drawTools(); }));
    grid.replaceChildren(...tools(open));
  }
  const draw = () => top.replaceChildren(dropzone(), ...fileList(open));
  root.append(top,
    h('section', { class: 'flex flex-col gap-gutter-md' },
      h('div', { class: 'flex items-center justify-between gap-gutter-md' },
        h('h2', { class: 'font-headline text-headline-md' }, 'Tools'), search), shelves, grid));
  draw();
  drawTools();
  return listen((what) => { if (what === 'files') draw(); });
}
