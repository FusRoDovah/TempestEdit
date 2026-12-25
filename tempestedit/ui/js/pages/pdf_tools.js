// Split, Compress, Protect and Export: one document at a time, or all with the same options.

import { call, request, started } from '../api.js';
import { button, change, checkbox, h, iconButton, labelled, plural, select, size } from '../dom.js';
import { chooser, colorField, number, slider, tabs } from '../edits.js';
import { fontField } from '../effects.js';
import { tilePanel } from '../panel.js';
import { about, currentFile, fileList, passwordCard, passwordField, pdfs } from './pdf_files.js';

// Kept while the program runs, so switching pages loses nothing.
const options = {
  'pdf.split': { mode: 'extract', ranges: '', every: 1, bookmarks: true },
  'pdf.compress': { images: true, dpi: 150, quality: 75, metadata: true },
  'pdf.protect': { mode: 'protect', password: '', owner: '', print: true, copy: true, edit: true },
  'pdf.stamp': { top_left: '', top_center: '', top_right: '', bottom_left: '', bottom_center: '{page}', bottom_right: '', ranges: '', font: '', size: 10, color: '#000000', margin: 10, start: 1, numbers: '1',
    mark: 'none', mark_text: 'CONFIDENTIAL', mark_font: '', mark_image: '', mark_color: '#808080', mark_size: 70, mark_angle: -45, mark_opacity: 25, mark_tile: false, mark_below: false },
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
  const file = currentFile();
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
        const shown = side === 'result' ? await result(file.path, wanted, page) : { url: await call('pdf_page', file.path, page) };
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
    if (operation === 'pdf.compress') saved.textContent = 'Compressing…';
    clearTimeout(timer);
    timer = setTimeout(preview, 400);
  }

  async function start(all) {
    const paths = all ? usable.map((entry) => entry.path) : [file.path];
    if (await request('submit', operation, paths, values) !== undefined) started(plural(paths.length, 'document'));
  }

  function drawPanel() {
    panelCard.replaceChildren(...[
      ...panel(values, set, info),
      h('button', { type: 'button', class: 'btn btn-primary w-full', disabled: info.access !== 'open', onclick: () => start(false) }, verb(values)),
      usable.length > 1 && h('button', { type: 'button', class: 'btn w-full', onclick: () => start(true) }, `Same for All ${usable.length} Documents`),
    ].filter(Boolean));
  }

  root.append(...[
    info.problem && h('p', { class: 'card p-gutter-md text-body-md text-status-error' }, `${file.name}: ${info.problem}`),
    ['password', 'restricted'].includes(info.access) && passwordCard(file, changed),
    h('section', { class: 'workspace grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
      h('div', { class: 'lg:col-span-7 flex flex-col gap-gutter-md min-w-0' },
        info.pages.length > 0 && h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' },
          h('div', { class: 'flex items-center justify-between gap-gutter-md' }, sides,
            h('div', { class: 'flex items-center gap-gutter-sm ml-auto' }, iconButton('chevron_left', 'Previous page', turn(-1)), position, iconButton('chevron_right', 'Next page', turn(1)))),
          h('div', { class: 'stage h-[520px] rounded-lg bg-dark-surface-container-lowest border border-dark-outline-variant/40 flex items-center justify-center overflow-hidden p-gutter-sm' }, picture, problem),
          operation === 'pdf.compress' && saved),
        fileList(changed)),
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
    labelled('What to do', select([['extract', 'Extract pages into one PDF'], ['remove', 'Remove pages'], ['ranges', 'One PDF for each range'], ['every', 'Split at regular intervals']], values.mode, (value) => set('mode', value, true))),
    values.mode !== 'every' && ranges('Pages', values, set, 'For example 1-8, 12, 20-'),
    values.mode === 'every' && number('Pages per file', values, 'every', (key, value) => set(key, value === '' ? 1 : value), '1'),
    info.pages.length > 0 && note(`This document has ${plural(info.pages.length, 'page')}. ${['every', 'ranges'].includes(values.mode) ? 'Several files are saved in a folder of their own.' : 'The order you enter is kept.'}`),
    checkbox('Keep bookmarks', values.bookmarks, (value) => set('bookmarks', value)),
    info.encrypted && h('p', { class: 'text-body-sm text-status-paused' }, 'The new files have no password.'),
  ].filter(Boolean),
});

const PRESETS = [[72, 'Screen', '72 DPI'], [150, 'Ebook', '150 DPI'], [300, 'Print', '300 DPI'], [0, 'Keep', 'resolution']];
export const compress = (root, page) => tool(root, page, {
  operation: 'pdf.compress',
  result: (path, values, number) => call('pdf_compressed', path, values, number),
  verb: () => 'Compress PDF',
  panel: (values, set, info) => [
    checkbox('Make images smaller', values.images, (value) => set('images', value, true)),
    values.images && h('div', { class: 'grid grid-cols-4 gap-gutter-xs' }, PRESETS.map(([dpi, name, text]) =>
      h('button', { type: 'button', class: 'tab !rounded-lg !px-gutter-xs flex flex-col items-center py-gutter-sm', 'aria-pressed': String(values.dpi === dpi), onclick: () => set('dpi', dpi, true) }, h('span', { class: 'font-bold' }, name), h('span', {}, text)))),
    values.images && slider('Image quality', values, 'quality', [20, 100], set),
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
        passwordField('Password to open', values, 'password'),
        passwordField('Owner password (for restrictions)', values, 'owner'),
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
    labelled('Save as', select([['png', 'PNG images'], ['jpg', 'JPG images'], ['tiff', 'One TIFF with all pages'], ['txt', 'Text'], ['images', 'The images inside the PDF'], ['files', 'Attached files']], values.format, (value) => set('format', value, true))),
    values.format !== 'files' && ranges('Pages', values, set, 'All'),
    ['png', 'jpg', 'tiff'].includes(values.format) && labelled('Resolution', select([[72, '72 DPI (screen)'], [150, '150 DPI'], [300, '300 DPI (print)'], [600, '600 DPI']], values.dpi, (value) => set('dpi', Number(value)))),
    values.format === 'jpg' && slider('Quality', values, 'quality', [10, 100], set),
    values.format === 'txt' && note('Takes out the text of the document. For scanned pages, use Text Recognition.'),
    ['png', 'jpg', 'images', 'files'].includes(values.format) && note('Several files are saved in a folder of their own.'),
  ].filter(Boolean),
});

let topic = 'numbers';
const ROWS = [['top', 'Header'], ['bottom', 'Footer']];
export const stamp = (root, page) => tool(root, page, {
  operation: 'pdf.stamp',
  result: (path, values, number) => call('pdf_edited', 'pdf.stamp', path, values, number),
  verb: () => 'Save',
  panel: (values, set) => {
    const texts = ROWS.flatMap(([row]) => ['left', 'center', 'right'].map((side) => `${row}_${side}`));
    const line = ([row, name]) => h('div', { class: 'flex flex-col gap-gutter-xs' }, h('span', { class: 'caption' }, name),
      h('div', { class: 'grid grid-cols-3 gap-gutter-xs' }, [['left', 'Left'], ['center', 'Centre'], ['right', 'Right']].map(([side, hint]) =>
        h('input', { type: 'text', class: 'field', maxlength: 500, placeholder: hint, 'aria-label': `${name} ${hint}`, value: values[`${row}_${side}`], oninput: (event) => set(`${row}_${side}`, event.target.value) }))));
    const marked = values.mark !== 'none';
    const numbers = () => [[...ROWS.map(line),
      h('div', { class: 'flex flex-wrap gap-gutter-xs' }, [['Only Number', '{page}'], ['1 / 9', '{page} / {pages}'], ['Page 1 of 9', 'Page {page} of {pages}'], ['None', '']].map(([name, text]) => button(name, () => set('bottom_center', text, true)))),
      note('These are replaced: {page} {pages} {title} {file} {date}'),
      ranges('Pages', values, set, 'All, or for example 2-')], [
      h('div', { class: 'grid grid-cols-2 gap-gutter-sm' }, number('First number', values, 'start', (key, value) => set(key, value === '' ? 1 : value)),
        labelled('Numbers as', select([['1', '1, 2, 3'], ['i', 'i, ii, iii'], ['I', 'I, II, III']], values.numbers, (value) => set('numbers', value))),
        number('Size (pt)', values, 'size', (key, value) => { if (value >= 2) set(key, value); }), number('Distance to edge (mm)', values, 'margin', set)),
      fontField(values, 'font', set), colorField('Colour', values, 'color', set)]];
    const watermark = () => [[
      tabs([['none', 'None'], ['text', 'Text'], ['image', 'Picture']], values.mark, (value) => set('mark', value, true)),
      values.mark === 'text' && labelled('Text', h('textarea', { class: 'field', rows: 2, maxlength: 500, value: values.mark_text, oninput: (event) => set('mark_text', event.target.value) })),
      values.mark === 'text' && colorField('Colour', values, 'mark_color', set),
      values.mark === 'image' && chooser('image', values, 'mark_image', set),
      ...(marked ? [slider('Width', values, 'mark_size', [5, 100], set), slider('Angle', values, 'mark_angle', [-180, 180], set, '°'), slider('Opacity', values, 'mark_opacity', [1, 100], set)] : []),
      ranges('Pages', values, set, 'All, or for example 2-')], !marked ? [] : [
      values.mark === 'text' && fontField(values, 'mark_font', set),
      checkbox('Repeat over the whole page', values.mark_tile, (value) => set('mark_tile', value)),
      checkbox('Behind the content', values.mark_below, (value) => set('mark_below', value)),
      values.mark_below && note('Scans and pages with a background cover everything behind them.')]];
    return [tilePanel([
      { id: 'numbers', icon: 'text_fields', name: 'Numbers & Texts', content: numbers, changed: () => texts.some((key) => values[key]) },
      { id: 'watermark', icon: 'branding_watermark', name: 'Watermark', content: watermark, changed: () => values.mark !== 'none' },
    ], { options: values, base: values, set, tile: topic, show: (name) => { topic = name; set('mark', values.mark, true); } })];
  },
});
