// Merge & Organize: pages of several PDF files and images in any order.

import { call, request, started, toast } from '../api.js';
import { arrange } from '../arrange.js';
import { Book } from '../book.js';
import { button, checkbox, h, icon, iconButton, labelled, plural, select, size } from '../dom.js';
import { tabs } from '../edits.js';
import { removeFiles, state } from '../state.js';
import { about, passwordCard, pdfs } from './pdf_files.js';

// Kept while the program runs, so switching pages loses nothing.
export const book = new Book();
const taken = new Set(); // files that were added already; removing their pages does not bring them back
const options = { name: '', bookmarks: true, image_page: 'a4' };
let view = 'pages';

const baseName = (name) => name.replace(/\.[^.]+$/, '');

export function organize(root, { changed }) {
  let alive = true;

  // New PDF files are added by themselves, images only on request.
  for (const path of taken) if (!state.files.some((file) => file.path === path)) taken.delete(path);
  for (const file of pdfs()) {
    if (!taken.has(file.path) && about(file).access === 'open') {
      taken.add(file.path);
      if (!book.has(file.path)) book.add(file, about(file).pages);
    }
  }
  const images = state.files.filter((file) => file.kind === 'image' && file.operations.includes('pdf.build') && !taken.has(file.path));

  async function addImages() {
    for (const file of images) {
      taken.add(file.path);
      try {
        const { pages } = await call('pdf_info', file.path);
        book.add(file, pages);
      } catch (error) {
        toast(`${file.name}: ${error.message}`, true);
      }
    }
    if (alive) changed();
  }

  const notes = [
    ...pdfs().filter((file) => ['password', 'restricted'].includes(about(file).access)).map((file) => passwordCard(file, changed)),
    images.length > 0 && h('div', { class: 'card p-gutter-md flex items-center gap-gutter-md' },
      icon('image', 'text-headline-lg status-accent-text'),
      h('span', { class: 'flex-1 text-body-md' }, `${plural(images.length, 'added image')} can become ${images.length === 1 ? 'a page' : 'pages'} of this PDF.`),
      button(`Add ${plural(images.length, 'Image')}`, addImages, !book.items.length)),
  ].filter(Boolean);
  root.append(...notes);
  if (!book.items.length) return () => { alive = false; };

  // Pages ---------------------------------------------------------------

  const viewTabs = h('div');
  const tools = h('div', { class: 'flex flex-wrap items-center gap-gutter-xs' });
  const grid = h('div', { class: 'flex flex-wrap gap-gutter-sm max-h-[600px] overflow-y-auto p-0.5', tabindex: 0, role: 'listbox', 'aria-label': 'Pages', 'aria-multiselectable': 'true' });
  const files = h('div', { class: 'flex flex-col gap-gutter-sm' });

  function card(item, index) {
    const url = book.picture(item);
    const name = book.docs[item.doc]?.name;
    const paper = item.doc < 0
      ? h('span', { class: `block bg-white rounded-sm ${item.width > item.height ? 'w-28 h-20' : 'w-20 h-28'}` })
      : url ? h('img', { src: url, alt: '', draggable: 'false', class: 'max-w-[120px] max-h-[120px] rounded-sm', style: `transform:rotate(${item.turn}deg)` })
        : h('span', { class: 'block w-20 h-28 rounded-sm bg-dark-surface-container-high' });
    return h('div', { class: 'frame page', role: 'option', draggable: 'true', 'data-index': index, title: name ? `${name}, page ${item.index + 1}` : 'Blank page',
      'aria-selected': String(book.selected.has(item.id)), 'data-current': index === book.current },
    h('span', { class: 'w-32 h-32 flex items-center justify-center' }, paper),
    h('span', { class: 'font-mono text-mono-sm text-center tabular-nums w-32 truncate' }, `${index + 1}`,
      book.docs.length > 1 && h('span', { class: 'text-dark-outline' }, ` · ${name ? `${baseName(name)} ${item.index + 1}` : 'blank'}`)));
  }

  function drawGrid() {
    const top = grid.scrollTop;
    grid.replaceChildren(...book.items.map(card));
    grid.scrollTop = top;
  }

  const act = (action) => () => { action(); edited(); };
  const remove = () => { if (book.remove()) edited(); else toast('At least one page has to stay', true); };

  function drawTools() {
    const count = book.selected.size;
    const undo = iconButton('undo', 'Undo (Ctrl+Z)', act(() => book.undo()));
    undo.disabled = !book.history.length;
    const all = new Set(book.items.map((item) => item.id));
    const wide = book.landscape;
    tools.replaceChildren(undo, ...(view === 'files' ? [] : [
      iconButton('rotate_left', count ? 'Turn selection left' : 'Turn all left', act(() => book.turn(-90, count ? book.selected : all))),
      iconButton('rotate_right', count ? 'Turn selection right' : 'Turn all right', act(() => book.turn(90, count ? book.selected : all))),
      iconButton('delete', 'Delete (Del)', remove),
      iconButton('content_copy', 'Duplicate (Ctrl+D)', act(() => book.duplicate())),
      iconButton('arrow_back', 'Move forward', act(() => book.shift(-1))),
      iconButton('arrow_forward', 'Move back', act(() => book.shift(1))),
      iconButton('swap_horiz', count > 1 ? 'Reverse selection' : 'Reverse all', act(() => book.reverse())),
      iconButton('note_add', 'Insert a blank page', act(() => book.blank())),
      count > 0 ? button('Keep Only These', act(() => book.keep())) : '',
      wide.size > 0 && wide.size < all.size ? button('Turn Wide Pages Upright', act(() => book.turn(90, wide))) : '',
    ]), h('span', { class: 'caption ml-auto tabular-nums' }, count && view === 'pages' ? `${count} of ${plural(book.items.length, 'page')} selected` : plural(book.items.length, 'page')));
  }

  const stopKeys = arrange(grid, book, { remove, edited, selected: () => { drawGrid(); drawTools(); }, key: () => view !== 'pages' });

  // Files ---------------------------------------------------------------

  let target = -1;
  let dragged = -1;
  function drawFiles() {
    const parts = book.parts;
    files.replaceChildren(...parts.map((part, index) => h('article', { class: 'card p-gutter-md flex items-center gap-gutter-md file-row', draggable: 'true',
      ondragstart: (event) => { dragged = index; event.dataTransfer.setData('text/plain', 'file'); },
      ondragover: (event) => {
        if (dragged < 0) return;
        event.preventDefault();
        const row = event.currentTarget;
        const box = row.getBoundingClientRect();
        target = index + (event.clientY > box.top + box.height / 2 ? 1 : 0);
        files.querySelectorAll('[data-drop]').forEach((element) => element.removeAttribute('data-drop'));
        row.dataset.drop = target > index ? 'after' : 'before';
      },
      ondragend: () => {
        if (target >= 0) book.movePart(dragged, target);
        target = -1;
        dragged = -1;
        edited();
      } },
    icon('drag_indicator', 'text-headline-md text-dark-outline cursor-grab'),
    icon(part.doc?.image ? 'image' : 'picture_as_pdf', 'text-headline-lg status-accent-text'),
    h('div', { class: 'flex-1 min-w-0' },
      h('span', { class: 'font-title text-title-md block truncate', title: part.doc?.path }, part.doc?.name ?? 'Blank pages'),
      h('span', { class: 'caption' }, `${plural(part.items.length, 'page')}${part.doc ? ` · ${size(part.doc.size)}` : ''}`)),
    h('div', { class: 'flex gap-gutter-xs' },
      iconButton('arrow_upward', 'Move up', act(() => book.movePart(index, index - 1))),
      iconButton('arrow_downward', 'Move down', act(() => book.movePart(index, index + 2))),
      iconButton('rotate_left', 'Turn left', act(() => book.turn(-90, new Set(part.items.map((item) => item.id))))),
      iconButton('rotate_right', 'Turn right', act(() => book.turn(90, new Set(part.items.map((item) => item.id))))),
      iconButton('close', `Remove ${part.doc?.name ?? 'blank pages'}`, () => {
        book.removePart(part.number);
        if (!part.doc) edited();
        else if (state.files.some((file) => file.path === part.doc.path)) removeFiles([part.doc.path]); // redraws everything
        else changed();
      })))));
  }

  // Result --------------------------------------------------------------

  const panel = h('div', { class: 'card lg:col-span-4 p-gutter-lg flex flex-col gap-gutter-md' });

  function drawPanel() {
    const parts = book.parts.filter((part) => part.doc);
    const signed = pdfs().some((file) => about(file).signed && book.has(file.path));
    const locked = pdfs().some((file) => about(file).encrypted && book.has(file.path));
    const note = (text) => h('p', { class: 'text-body-sm text-status-paused' }, text);
    panel.replaceChildren(...[
      labelled('File name', h('input', { type: 'text', class: 'field', value: options.name, placeholder: parts.length ? baseName(parts[0].doc.name) : '', oninput: (event) => { options.name = event.target.value; } })),
      parts.some((part) => part.doc.image) && labelled('Size of image pages', select([['a4', 'A4, image as large as possible'], ['image', 'As large as the image']], options.image_page, (value) => { options.image_page = value; })),
      checkbox(parts.length > 1 ? 'Keep bookmarks and add one per file' : 'Keep bookmarks', options.bookmarks, (value) => { options.bookmarks = value; }),
      signed && note('A digital signature cannot stay valid in a changed document.'),
      locked && note('The new file has no password. You can protect it afterwards.'),
      h('button', { type: 'button', class: 'btn btn-primary w-full', onclick: save }, parts.length > 1 ? `Merge ${parts.length} Files` : 'Save PDF'),
    ].filter(Boolean));
  }

  async function save() {
    const recipe = book.recipe();
    if (!recipe.sources.length) { toast('Add at least one page of a file', true); return; }
    if (await request('submit', 'pdf.build', [recipe.sources[0]], { ...options, ...recipe }) !== undefined) started('your file');
  }

  // All together --------------------------------------------------------

  function edited() {
    drawView();
    if (view === 'pages') grid.children[book.current]?.scrollIntoView({ block: 'nearest' });
  }

  function drawView() {
    viewTabs.replaceChildren(tabs([['pages', 'Pages'], ['files', 'Files']], view, (name) => { view = name; drawView(); }));
    grid.hidden = view !== 'pages';
    files.hidden = view !== 'files';
    if (view === 'pages') drawGrid(); else drawFiles();
    drawTools();
    drawPanel();
  }

  book.onpictures = (doc) => {
    if (doc.problem) { toast(`${doc.name}: ${doc.problem}`, true); return; }
    if (view !== 'pages') return;
    book.items.forEach((item, index) => {
      const place = grid.children[index]?.firstChild.firstChild;
      if (book.docs[item.doc] === doc && place?.tagName === 'SPAN' && book.picture(item)) grid.children[index].replaceWith(card(item, index));
    });
  };

  root.append(h('section', { class: 'grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
    h('div', { class: 'lg:col-span-8 flex flex-col gap-gutter-md min-w-0' },
      h('div', { class: 'card p-gutter-md flex flex-col gap-gutter-md' }, h('div', { class: 'flex flex-wrap items-center gap-gutter-md' }, viewTabs, h('div', { class: 'wide flex-1' }, tools)), grid, files)),
    panel));
  drawView();
  return () => { alive = false; stopKeys(); book.onpictures = () => {}; };
}
