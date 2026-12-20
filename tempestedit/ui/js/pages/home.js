// Start page: add files, see what they are, find a tool.

import { KINDS, SECTIONS } from '../catalog.js';
import { button, h, icon, iconButton, plural, size } from '../dom.js';
import { browseFiles, browseFolder, listen, removeFiles, state } from '../state.js';

const SHOWN = 100;
let query = '';

function dropzone() {
  return h('section', { class: 'card p-gutter-lg !border-status-downloading/40 flex flex-wrap items-center justify-between gap-gutter-lg' },
    h('div', { class: 'flex items-center gap-gutter-md' },
      h('div', { class: 'w-14 h-14 rounded-xl bg-dark-surface-container-high border border-status-downloading/40 flex items-center justify-center shrink-0' },
        icon('upload_file', 'text-headline-lg status-accent-text')),
      h('div', {},
        h('h1', { class: 'font-headline text-headline-lg text-dark-on-surface' }, 'Drop files or folders here'),
        h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'Everything runs on this computer. Originals are never changed.'))),
    h('div', { class: 'flex gap-gutter-sm' }, button('Add Folder', browseFolder), button('Browse Files', browseFiles, true)));
}

function fileList(open) {
  if (!state.files.length) return [];
  const images = state.files.filter((file) => file.operations.includes('image.convert')).length;
  const moving = state.files.filter((file) => file.animated).length;
  const count = (kind) => state.files.filter((file) => file.kind === kind).length;
  const pdfs = count('pdf');
  return [h('section', { class: 'card p-gutter-md flex flex-col gap-gutter-sm' },
    h('div', { class: 'flex items-center justify-between gap-gutter-md' },
      h('h2', { class: 'font-headline text-headline-md shrink-0' }, plural(state.files.length, 'file')),
      h('div', { class: 'flex flex-wrap justify-end gap-gutter-sm' },
        button('Clear', () => removeFiles(state.files.map((file) => file.path))),
        state.files.some((file) => file.targets.length) && button('Convert', () => open('convert'), true),
        moving > 0 && button(`Open GIF & Animation (${moving})`, () => open('gif'), true),
        count('audio') > 0 && button(`Open Audio Tools (${count('audio')})`, () => open('audio'), true),
        count('video') > 0 && button(`Open Video Tools (${count('video')})`, () => open('video'), true),
        pdfs > 0 && button(`Open PDF Tools (${pdfs})`, () => open('pdf'), true),
        count('document') > 0 && button(`Open Document Tools (${count('document')})`, () => open('document'), true),
        count('ebook') > 0 && button(`Open Ebook Tools (${count('ebook')})`, () => open('ebook'), true),
        count('archive') > 0 && button(`Open Archive Tools (${count('archive')})`, () => open('archive', 'extract'), true),
        images > 0 && button(`Edit ${plural(images, 'image')}`, () => open('image'), true))),
    h('div', { class: 'max-h-72 overflow-y-auto flex flex-col gap-gutter-xs pr-gutter-xs' },
      state.files.slice(0, SHOWN).map((file) => h('div', { class: 'flex items-center gap-gutter-md px-gutter-sm py-gutter-xs rounded-lg bg-dark-surface-container-low' },
        icon(KINDS[file.kind], `text-headline-md ${file.operations.length > 1 ? 'status-accent-text' : 'text-dark-outline'}`),
        h('span', { class: 'flex-1 min-w-0 truncate text-body-md', title: file.path }, file.name),
        file.mislabeled && h('span', { class: 'font-mono text-mono-sm text-status-paused' }, 'wrong extension'),
        file.operations.length < 2 && h('span', { class: 'font-mono text-mono-sm text-dark-outline' }, 'can only be packed'),
        h('span', { class: 'caption w-16 text-right truncate' }, file.format.toUpperCase()),
        h('span', { class: 'caption w-16 text-right tabular-nums' }, size(file.size)),
        iconButton('close', `Remove ${file.name}`, () => removeFiles([file.path])))),
      state.files.length > SHOWN && h('p', { class: 'caption p-gutter-sm' }, `and ${state.files.length - SHOWN} more`)))];
}

function tools(open) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = (...texts) => words.every((word) => texts.join(' ').toLowerCase().includes(word));
  const cards = [];
  for (const section of SECTIONS) {
    for (const [title, text, name, part] of section.tools ?? []) {
      if (matches(title, text, section.title)) {
        cards.push(h('button', { type: 'button', onclick: () => open(section.id, part), class: 'card p-gutter-md hover:!border-status-downloading/60 transition-colors duration-state-change flex flex-col gap-gutter-xs text-left' },
          icon(name, 'text-headline-lg status-accent-text'),
          h('span', { class: 'font-title text-title-md text-dark-on-surface' }, title),
          h('span', { class: 'text-body-sm text-dark-on-surface-variant' }, text)));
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
  const files = h('div', { class: 'contents' });
  const grid = h('div', { class: 'grid grid-cols-2 lg:grid-cols-4 gap-gutter-md items-stretch' });
  const search = h('input', { type: 'search', class: 'field !w-72', placeholder: 'Search tools', 'aria-label': 'Search tools', value: query,
    oninput: (event) => { query = event.target.value; grid.replaceChildren(...tools(open)); } });
  const draw = () => files.replaceChildren(...fileList(open));
  root.append(dropzone(), files,
    h('section', { class: 'flex flex-col gap-gutter-md' },
      h('div', { class: 'flex items-center justify-between gap-gutter-md' },
        h('h2', { class: 'font-headline text-headline-md' }, 'Tools'), search), grid));
  draw();
  grid.replaceChildren(...tools(open));
  return listen((what) => { if (what === 'files') draw(); });
}
