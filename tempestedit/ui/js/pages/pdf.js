// PDF Tools: the added files, their passwords, and one tab for every kind of work.

import { call, toast } from '../api.js';
import { button, empty, h, heading, PHONE, plural, size } from '../dom.js';
import { tileBar } from '../panel.js';
import { browseFiles, listen, removeFiles, state } from '../state.js';
import { about, known, pdfs } from './pdf_files.js';
import { book, organize } from './pdf_organize.js';
import { edit } from './pdf_edit.js';
import { compare } from './pdf_compare.js';
import { forms, read } from './pdf_form.js';
import { pictures, recognise } from './pdf_recognise.js';
import { compress, convert, protect, split, stamp } from './pdf_tools.js';

const VIEWS = { organize, edit, stamp, forms, split, compress, protect, convert, recognise, compare, read };
const TABS = [['organize', 'picture_as_pdf', 'Merge & Organize'], ['split', 'content_cut', 'Split'], ['compress', 'compress', 'Compress'], ['edit', 'edit_note', 'Edit & Sign'],
  ['forms', 'checklist', 'Fill In Form'], ['stamp', 'branding_watermark', 'Numbers & Watermark'], ['convert', 'image', 'Export'], ['protect', 'lock', 'Protect'],
  ['recognise', 'document_scanner', 'Recognise Text'], ['compare', 'compare', 'Compare'], ['read', 'info', 'Read & Info']].filter(([id]) => !PHONE || id !== 'recognise');

// Kept while the program runs, so switching pages loses nothing.
let tab = 'organize';

export function show(root, section, open, wanted) {
  if (wanted) tab = wanted;
  let here = true;
  let leave = () => {};
  let reading = false;
  const top = h('div', { class: 'contents' });
  const body = h('div', { class: 'contents' });

  /** Find out about new files, one after the other. */
  async function read() {
    if (reading) return;
    reading = true;
    let file;
    while (here && (file = pdfs().find((entry) => !known.has(entry.path)))) {
      try {
        known.set(file.path, await call('pdf_info', file.path));
      } catch (error) {
        known.set(file.path, { access: 'broken', pages: [], problem: error.message });
        toast(`${file.name}: ${error.message}`, true);
      }
    }
    reading = false;
    if (here) draw();
  }

  function drawTop() {
    const files = pdfs();
    const pages = files.reduce((sum, file) => sum + (about(file)?.pages.length ?? 0), 0);
    top.replaceChildren(
      heading('PDF Tools', files.length ? `${plural(files.length, 'document')} · ${plural(pages, 'page')} · ${size(files.reduce((sum, file) => sum + file.size, 0))}`
        : 'Merge, edit, fill in, split, compress, protect and export',
      files.length > 0 && button('Clear', () => removeFiles(files.map((file) => file.path))),
      button('Add Files', browseFiles, !files.length)),
      tileBar(TABS, tab, (chosen) => { tab = chosen; draw(); }));
  }

  function draw() {
    drawTop();
    leave();
    leave = () => {};
    const files = pdfs();
    if (files.some((file) => !known.has(file.path))) {
      read();
      body.replaceChildren(h('p', { class: 'caption' }, 'Reading files…'));
      return;
    }
    const nothing = tab === 'organize' ? !book.items.length && !state.files.some((file) => file.operations.includes('pdf.build')) : !files.length && !(tab === 'recognise' && pictures().length);
    body.replaceChildren();
    if (nothing) body.replaceChildren(empty('picture_as_pdf', tab === 'organize' ? 'Drop PDF files or images here.' : tab === 'recognise' ? 'Drop scanned PDF files or photos of text here.' : 'Drop PDF files here.'));
    else leave = VIEWS[tab](body, { changed: draw }) ?? (() => {});
  }

  root.append(top, body);
  draw();
  const stop = listen((what) => { if (what === 'files') draw(); });
  return () => { here = false; leave(); stop(); };
}
