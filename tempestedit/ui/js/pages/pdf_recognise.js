// Text Recognition: scans and photos become searchable PDF files or plain text.

import { call, request, toast } from '../api.js';
import { button, checkbox, h, labelled, plural, select } from '../dom.js';
import { state } from '../state.js';
import { about, pdfs, withFile } from './pdf_files.js';
import { pageView, place, plainPage } from './pdf_view.js';

// Kept while the program runs, so switching pages loses nothing.
const options = { format: 'pdf', language: '', ranges: '', turn: true };
const seen = new Map(); // path, page and language -> what was recognised
let known = null; // the languages of Windows

const note = (text) => h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, text);
export const pictures = () => state.files.filter((file) => file.kind === 'image' && file.operations.includes('pdf.ocr'));

/** Everything that is chosen. file is the shown document, or nothing if there are only pictures. */
function panel(file, changed) {
  const element = h('div', { class: 'card lg:col-span-4 p-gutter-lg flex flex-col gap-gutter-md' });
  let alive = true;
  let problem = '';

  async function start(paths, word) {
    if (await request('submit', 'pdf.ocr', paths, { ...options }) !== undefined) toast(`${plural(paths.length, word)} queued`);
  }

  async function load() {
    try {
      known = await call('ocr_languages');
      problem = '';
    } catch (error) {
      problem = error.message;
    }
    if (!alive) return;
    if (known && !known.languages.some(([tag]) => tag === options.language)) options.language = known.standard;
    draw();
    changed();
  }

  function draw() {
    const documents = pdfs().filter((entry) => about(entry)?.access === 'open').map((entry) => entry.path);
    const images = pictures().map((entry) => entry.path);
    const ready = Boolean(known?.languages.length);
    element.replaceChildren(...[
      problem && h('p', { class: 'text-body-sm text-status-error' }, problem),
      ready && labelled('LANGUAGE OF THE TEXT', select(known.languages, options.language, (value) => { options.language = value; changed(); })),
      known && !ready && h('p', { class: 'text-body-sm text-status-paused' }, 'Windows has no language for text recognition yet.'),
      known && h('div', { class: 'flex flex-wrap items-center gap-gutter-sm' }, button('Add Languages', () => request('ocr_settings')), button('Check Again', load)),
      known && note('The recognition is part of Windows and works offline. It can read the languages that are installed in the Windows settings.'),
      labelled('SAVE AS', select([['pdf', 'PDF that can be searched'], ['txt', 'Text']], options.format, (value) => { options.format = value; draw(); })),
      file && labelled('PAGES', h('input', { type: 'text', class: 'field', value: options.ranges, placeholder: 'All', oninput: (event) => { options.ranges = event.target.value; } })),
      checkbox('Find pages that are sideways or upside down', options.turn, (value) => { options.turn = value; }),
      note(options.format === 'pdf' ? 'The pages keep their look, only turned ones are set upright. Pages that already have text stay as they are.' : 'Text that is already in the document is used as it is.'),
      file && h('button', { type: 'button', class: 'btn btn-primary w-full', disabled: !ready, onclick: () => start([file.path], 'document') }, 'Recognise Text'),
      file && documents.length > 1 && h('button', { type: 'button', class: 'btn w-full', disabled: !ready, onclick: () => start(documents, 'document') }, `Same for All ${documents.length} Documents`),
      images.length > 0 && h('button', { type: 'button', class: `btn w-full ${file ? '' : 'btn-primary'}`, disabled: !ready, onclick: () => start(images, 'picture') }, `Recognise ${plural(images.length, 'Picture')}`),
    ].filter(Boolean));
  }

  draw();
  load();
  return { element, stop() { alive = false; } };
}

export function recognise(root, page) {
  if (!pdfs().length) {
    const only = panel(null, () => {});
    root.append(h('section', { class: 'grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
      h('div', { class: 'card lg:col-span-8 p-gutter-lg flex flex-col gap-gutter-sm' }, h('span', { class: 'font-title text-title-md' }, plural(pictures().length, 'picture')),
        pictures().slice(0, 100).map((file) => h('span', { class: 'text-body-sm truncate' }, file.name)), note('Every picture becomes a file of its own. To get one document, combine them under Merge & Organize first.')),
      only.element));
    return only.stop;
  }
  return withFile(root, page, (file, info) => {
    const text = h('textarea', { class: 'field font-mono text-mono-sm', rows: 8, readonly: true, 'aria-label': 'Text of this page' });
    const status = h('span', { class: 'caption' });
    let alive = true;
    let busy = false;
    let again = false;

    const view = pageView(file, info, { load: plainPage(file), turned: () => read() });

    function show(found) {
      view.layer.replaceChildren(...(found?.boxes ?? []).map((box) => {
        const element = h('div', { class: 'absolute pointer-events-none border border-status-downloading/70 bg-status-downloading/10' });
        place(element, box);
        return element;
      }));
      text.value = found?.text ?? '';
    }

    /** Only one page at a time; the last one wins. */
    async function read() {
      show(null);
      if (!known?.languages.length) return;
      if (busy) { again = true; return; }
      busy = true;
      do {
        again = false;
        const number = view.page;
        const key = JSON.stringify([file.path, number, options.language]);
        try {
          if (!seen.has(key)) {
            status.textContent = 'Reading this page…';
            seen.set(key, await call('pdf_recognise', file.path, number, options.language));
          }
          if (!alive) return;
          if (again) continue;
          const found = seen.get(key);
          show(found);
          const side = { 90: ' It lies on its side.', 180: ' It is upside down.', 270: ' It lies on its side.' }[found.turn] ?? '';
          status.textContent = found.known ? 'This page already has text.' : found.boxes.length ? `${plural(found.boxes.length, 'word')} recognised.${side}` : 'Nothing was recognised on this page.';
        } catch (error) {
          if (!alive) return;
          status.textContent = error.message;
        }
      } while (again);
      busy = false;
    }

    function copy() {
      text.select();
      document.execCommand('copy');
      toast('Text copied');
    }

    const side = panel(file, read);
    view.refresh();
    return {
      element: [h('div', { class: 'lg:col-span-8 flex flex-col gap-gutter-md min-w-0' },
        h('div', { class: 'card p-gutter-md flex flex-col gap-gutter-sm' }, h('div', { class: 'flex flex-wrap items-center gap-gutter-md' }, status, view.bar), view.problem, view.frame),
        h('div', { class: 'card p-gutter-md flex flex-col gap-gutter-sm' }, h('div', { class: 'flex items-center justify-between' }, h('span', { class: 'caption' }, 'TEXT OF THIS PAGE'), button('Copy', copy)), text)), side.element],
      stop() { alive = false; side.stop(); view.stop(); },
    };
  }, (file) => about(file).access === 'open');
}
