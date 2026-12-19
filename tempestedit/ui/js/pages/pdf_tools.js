// Split, Compress, Protect and Export: one document at a time, or all with the same options.

import { call, request, toast } from '../api.js';
import { change, checkbox, h, icon, iconButton, labelled, plural, select, size } from '../dom.js';
import { number, slider, tabs } from '../edits.js';
import { removeFiles } from '../state.js';
import { about, passwordCard, passwordField, pdfs } from './pdf_files.js';

// Kept while the program runs, so switching pages loses nothing.
let selected = null;
const options = {
  'pdf.split': { mode: 'extract', ranges: '', every: 1, bookmarks: true },
  'pdf.compress': { images: true, dpi: 150, quality: 75, metadata: true },
  'pdf.protect': { mode: 'protect', password: '', owner: '', print: true, copy: true, edit: true },
  'pdf.export': { format: 'png', ranges: '', dpi: 150, quality: 85 },
};

const note = (text) => h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, text);
const ranges = (text, values, set, hint) => labelled(text, h('input', { type: 'text', class: 'field', value: values.ranges, placeholder: hint, oninput: (event) => set('ranges', event.target.value) }));

/**
 * The frame all four tools share. panel(values, set, file) returns the options,
 * verb is the text of the button, result(path, values, page) creates a preview of the result.
 */
function tool(root, { changed }, { operation, panel, verb, result }) {
  const values = options[operation];
  const files = pdfs();
  const usable = files.filter((entry) => about(entry).access === 'open');
  if (!files.some((entry) => entry.path === selected)) selected = (usable[0] ?? files[0]).path;
  const file = files.find((entry) => entry.path === selected);
  const info = about(file);
  let alive = true;
  let page = 0;
  const compare = result && info.access === 'open';
  let side = compare ? 'result' : 'original';
  let timer = 0;
  let busy = false;
  let again = false;

  const picture = h('img', { class: 'max-w-full max-h-full object-contain', alt: 'Page', hidden: true });
  const problem = h('p', { class: 'text-body-md text-dark-on-surface-variant text-center px-gutter-lg' }, 'Creating preview…');
  const position = h('span', { class: 'caption tabular-nums' });
  const sides = h('div');
  const saved = h('span', { class: 'font-mono text-mono-sm tabular-nums h-4' });
  const panelCard = h('div', { class: 'card lg:col-span-5 p-gutter-lg flex flex-col gap-gutter-md' });

  /** Only one preview at a time; the last change wins. */
  async function preview() {
    if (busy) { again = true; return; }
    busy = true;
    do {
      again = false;
      const wanted = { ...values };
      try {
        const shown = side === 'result' ? await call(result, file.path, wanted, page) : { url: await call('pdf_page', file.path, page) };
        if (!alive) return;
        if (again) continue;
        picture.src = shown.url;
        picture.hidden = false;
        problem.hidden = true;
        if (shown.size !== undefined) {
          saved.textContent = `${size(file.size)} → ${size(shown.size)} · ${change(file.size, shown.size)}`;
          saved.classList.toggle('text-status-complete', shown.size < file.size);
        }
      } catch (error) {
        if (!alive) return;
        picture.hidden = true;
        problem.hidden = false;
        problem.textContent = error.message;
      }
    } while (again);
    busy = false;
  }

  function drawSides() {
    position.textContent = `${page + 1} / ${info.pages.length}`;
    if (compare) sides.replaceChildren(tabs([['original', 'Original'], ['result', 'Result']], side, (name) => { side = name; drawSides(); preview(); }));
  }
  const turn = (step) => () => {
    page = Math.min(info.pages.length - 1, Math.max(0, page + step));
    drawSides();
    preview();
  };

  function set(key, value, redraw = false) {
    values[key] = value;
    if (redraw) drawPanel();
    if (!compare) return;
    saved.textContent = 'Compressing…';
    clearTimeout(timer);
    timer = setTimeout(preview, 400);
  }

  async function start(all) {
    const paths = all ? usable.map((entry) => entry.path) : [file.path];
    if (await request('submit', operation, paths, values) !== undefined) toast(`${plural(paths.length, 'document')} queued`);
  }

  function drawPanel() {
    panelCard.replaceChildren(...[
      ...panel(values, set, info),
      h('button', { type: 'button', class: 'btn btn-primary w-full', disabled: info.access !== 'open', onclick: () => start(false) }, verb(values)),
      usable.length > 1 && h('button', { type: 'button', class: 'btn w-full', onclick: () => start(true) }, `Same for All ${usable.length} Documents`),
    ].filter(Boolean));
  }

  const row = (entry) => {
    const { access, pages, problem: broken } = about(entry);
    return h('div', { class: `flex items-center gap-gutter-sm px-gutter-sm rounded-lg border ${entry.path === selected ? 'border-status-downloading/50 bg-dark-secondary-container/60' : 'border-transparent bg-dark-surface-container-low'}` },
      h('button', { type: 'button', class: 'flex-1 min-w-0 flex items-center gap-gutter-sm py-gutter-sm text-left', title: entry.path, onclick: () => { selected = entry.path; changed(); } },
        icon({ open: 'picture_as_pdf', broken: 'error' }[access] ?? 'lock', 'text-headline-md text-dark-outline'),
        h('span', { class: 'flex-1 truncate text-body-sm' }, entry.name),
        h('span', { class: 'caption tabular-nums' }, broken ? 'damaged' : `${pages.length ? `${plural(pages.length, 'page')} · ` : ''}${size(entry.size)}`)),
      iconButton('close', `Remove ${entry.name}`, () => removeFiles([entry.path])));
  };

  root.append(...[
    info.problem && h('p', { class: 'card p-gutter-md text-body-md text-status-error' }, `${file.name}: ${info.problem}`),
    ['password', 'restricted'].includes(info.access) && passwordCard(file, changed),
    h('section', { class: 'grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
      h('div', { class: 'lg:col-span-7 flex flex-col gap-gutter-md min-w-0' },
        info.pages.length > 0 && h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' },
          h('div', { class: 'flex items-center justify-between gap-gutter-md' }, sides,
            h('div', { class: 'flex items-center gap-gutter-sm ml-auto' }, iconButton('chevron_left', 'Previous page', turn(-1)), position, iconButton('chevron_right', 'Next page', turn(1)))),
          h('div', { class: 'h-[520px] rounded-lg bg-dark-surface-container-lowest border border-dark-outline-variant/40 flex items-center justify-center overflow-hidden p-gutter-sm' }, picture, problem),
          result && saved),
        h('div', { class: 'card p-gutter-md flex flex-col gap-gutter-xs max-h-64 overflow-y-auto' }, files.map(row))),
      panelCard),
  ].filter(Boolean));
  drawPanel();
  if (info.pages.length) {
    drawSides();
    preview();
  }
  return () => { alive = false; clearTimeout(timer); };
}

export const split = (root, page) => tool(root, page, {
  operation: 'pdf.split',
  verb: (values) => (values.mode === 'extract' ? 'Extract Pages' : values.mode === 'remove' ? 'Remove Pages' : 'Split PDF'),
  panel: (values, set, info) => [
    labelled('WHAT TO DO', select([['extract', 'Extract pages into one PDF'], ['remove', 'Remove pages'], ['ranges', 'One PDF for each range'], ['every', 'Split at regular intervals']], values.mode, (value) => set('mode', value, true))),
    values.mode !== 'every' && ranges('PAGES', values, set, 'For example 1-8, 12, 20-'),
    values.mode === 'every' && number('PAGES PER FILE', values, 'every', (key, value) => set(key, value === '' ? 1 : value), '1'),
    info.pages.length > 0 && note(`This document has ${plural(info.pages.length, 'page')}. ${['every', 'ranges'].includes(values.mode) ? 'Several files are saved in a folder of their own.' : 'The order you enter is kept.'}`),
    checkbox('Keep bookmarks', values.bookmarks, (value) => set('bookmarks', value)),
    info.encrypted && h('p', { class: 'text-body-sm text-status-paused' }, 'The new files have no password.'),
  ].filter(Boolean),
});

const PRESETS = [[72, 'Screen', '72 DPI'], [150, 'Ebook', '150 DPI'], [300, 'Print', '300 DPI'], [0, 'Keep', 'resolution']];
export const compress = (root, page) => tool(root, page, {
  operation: 'pdf.compress',
  result: 'pdf_compressed',
  verb: () => 'Compress PDF',
  panel: (values, set, info) => [
    checkbox('Make images smaller', values.images, (value) => set('images', value, true)),
    values.images && h('div', { class: 'grid grid-cols-4 gap-gutter-xs' }, PRESETS.map(([dpi, name, text]) =>
      h('button', { type: 'button', class: 'tab !rounded-lg !px-gutter-xs flex flex-col items-center py-gutter-sm', 'aria-pressed': String(values.dpi === dpi), onclick: () => set('dpi', dpi, true) }, h('span', { class: 'font-bold' }, name), h('span', {}, text)))),
    values.images && slider('IMAGE QUALITY', values, 'quality', [20, 100], set),
    checkbox('Keep title, author and other metadata', values.metadata, (value) => set('metadata', value)),
    note(values.images ? 'Text and drawings always stay sharp. Only images lose detail.' : 'Nothing visible changes, only the structure of the file.'),
    info.signed && h('p', { class: 'text-body-sm text-status-paused' }, 'A digital signature cannot stay valid in a changed document.'),
  ].filter(Boolean),
});

export const protect = (root, page) => {
  const stop = tool(root, page, {
    operation: 'pdf.protect',
    verb: (values) => (values.mode === 'protect' ? 'Protect PDF' : 'Remove Protection'),
    panel: (values, set, info) => [
      tabs([['protect', 'Protect'], ['unlock', 'Remove protection']], values.mode, (mode) => set('mode', mode, true)),
      ...(values.mode === 'protect' ? [
        passwordField('PASSWORD TO OPEN', values, 'password'),
        passwordField('OWNER PASSWORD (FOR RESTRICTIONS)', values, 'owner'),
        checkbox('Allow printing', values.print, (value) => set('print', value)),
        checkbox('Allow copying text and images', values.copy, (value) => set('copy', value)),
        checkbox('Allow changes', values.edit, (value) => set('edit', value)),
        note('AES-256. Not all PDF programs respect the restrictions; only the password to open really protects the content. A forgotten password cannot be recovered.'),
      ] : [note(info.encrypted ? 'Saves a copy that opens without a password.' : 'This document is not protected.')]),
    ],
  });
  return () => {
    stop();
    Object.assign(options['pdf.protect'], { password: '', owner: '' });
  };
};

export const convert = (root, page) => tool(root, page, {
  operation: 'pdf.export',
  verb: () => 'Export',
  panel: (values, set) => [
    labelled('SAVE AS', select([['png', 'PNG images'], ['jpg', 'JPG images'], ['tiff', 'One TIFF with all pages'], ['txt', 'Text'], ['images', 'The images inside the PDF']], values.format, (value) => set('format', value, true))),
    ranges('PAGES', values, set, 'All'),
    ['png', 'jpg', 'tiff'].includes(values.format) && labelled('RESOLUTION', select([[72, '72 DPI (screen)'], [150, '150 DPI'], [300, '300 DPI (print)'], [600, '600 DPI']], values.dpi, (value) => set('dpi', Number(value)))),
    values.format === 'jpg' && slider('QUALITY', values, 'quality', [10, 100], set),
    values.format === 'txt' && note('Takes out the text of the document. Scanned pages contain only pictures of text.'),
    ['png', 'jpg', 'images'].includes(values.format) && note('Several images are saved in a folder of their own.'),
  ].filter(Boolean),
});
