// Compare: two versions of a document next to each other, with their differences marked.

import { call, request, started } from '../api.js';
import { button, checkbox, h, iconButton, labelled, plural, select } from '../dom.js';
import { browseFiles } from '../state.js';
import { about, fileList, passwordCard, pdfs } from './pdf_files.js';
import { place } from './pdf_view.js';

// Kept while the program runs, so switching pages loses nothing.
let chosen = ['', '']; // paths: old, new
let onlyChanges = true;
let zoom = 1;

const note = (text) => h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, text);
const COLORS = ['bg-[#ff8a8a]', 'bg-[#7fe08f]'];

export function compare(root, { changed }) {
  const files = pdfs();
  const locked = files.filter((file) => ['password', 'restricted'].includes(about(file).access));
  const usable = files.filter((file) => about(file).access === 'open' && about(file).pages.length);
  root.append(...locked.map((file) => passwordCard(file, changed)));
  if (usable.length < 2) {
    root.append(h('div', { class: 'card p-gutter-lg flex flex-col items-start gap-gutter-md' }, h('span', { class: 'font-title text-title-md' }, 'Two documents are needed'),
      note('Add both versions of the PDF, the old and the new one.'), button('Add Files', browseFiles, true)), fileList(changed));
    return undefined;
  }
  const paths = usable.map((file) => file.path);
  if (!paths.includes(chosen[0])) chosen[0] = paths.find((path) => path !== chosen[1]);
  if (!paths.includes(chosen[1]) || chosen[1] === chosen[0]) chosen[1] = paths.find((path) => path !== chosen[0]);

  let alive = true;
  let found = null;
  let problem = '';
  let at = 0; // the shown pair of pages
  let current = null; // the chosen change
  let wanted = 0;
  const sheets = [0, 1].map(() => {
    const picture = h('img', { class: 'absolute inset-0 w-full h-full', alt: 'Page', draggable: 'false' });
    const layer = h('div', { class: 'absolute inset-0' });
    const empty = h('p', { class: 'absolute inset-0 flex items-center justify-center caption' }, 'No such page');
    return { picture, layer, empty, element: h('div', { class: 'relative flex-1 min-w-0 bg-dark-surface-container-high' }, empty, picture, layer) };
  });
  const row = h('div', { class: 'flex items-start gap-gutter-md' }, sheets.map((sheet) => sheet.element));
  const frame = h('div', { class: 'reader h-[72vh] min-h-[420px] overflow-auto rounded-lg bg-dark-surface-container-lowest border border-dark-outline-variant/40 p-gutter-md' }, row);
  const position = h('span', { class: 'caption tabular-nums min-w-24 text-center' });
  const scale = h('span', { class: 'caption tabular-nums w-12 text-center' });
  const panel = h('div', { class: 'card lg:col-span-4 p-gutter-lg flex flex-col gap-gutter-md' });
  const list = h('div', { class: 'flex flex-col gap-gutter-xs max-h-[50vh] overflow-y-auto' });

  function magnify(factor) {
    zoom = Math.min(4, Math.max(1, Math.round(zoom * factor * 100) / 100));
    row.style.width = `${zoom * 100}%`;
    scale.textContent = `${Math.round(zoom * 100)}%`;
  }

  async function showPair() {
    const pair = found.pairs[at];
    const turn = ++wanted;
    position.textContent = pair.map((page) => (page === null ? '–' : page + 1)).join(' | ');
    sheets.forEach((sheet, side) => {
      const page = pair[side];
      const [width, height] = about(usable.find((file) => file.path === chosen[side])).pages[page ?? 0];
      sheet.element.style.aspectRatio = `${width} / ${height}`;
      sheet.empty.hidden = page !== null;
      sheet.empty.classList.toggle('!hidden', page !== null);
      sheet.picture.hidden = true;
      sheet.layer.replaceChildren(...(found[side ? 'new' : 'old'][page] ?? []).map((box) => {
        const mark = h('div', { class: `absolute mix-blend-multiply pointer-events-none ${COLORS[side]}` });
        place(mark, box);
        return mark;
      }));
    });
    await Promise.all(sheets.map(async (sheet, side) => {
      if (pair[side] === null) return;
      const url = await request('pdf_page', chosen[side], pair[side]);
      if (!alive || turn !== wanted || url === undefined) return;
      sheet.picture.src = url;
      sheet.picture.hidden = false;
    }));
  }

  function go(next) {
    if (!found) return;
    at = Math.min(found.pairs.length - 1, Math.max(0, next));
    frame.scrollTo(0, 0);
    showPair();
  }

  function choose(change) {
    current = change;
    const side = change.page_new === null ? 0 : 1;
    go(found.pairs.findIndex((pair) => pair[side] === (side ? change.page_new : change.page_old)));
    drawList();
  }

  function drawList() {
    const where = (change) => `p. ${(change.page_new ?? change.page_old) + 1}`;
    const line = (text, style) => text && h('span', { class: `line-clamp-2 min-w-0 break-words ${style}` }, text);
    list.replaceChildren(...found.changes.slice(0, 500).map((change) => h('button', { type: 'button', onclick: () => choose(change),
      class: `flex gap-gutter-sm p-gutter-xs rounded-lg text-left text-body-sm ${change === current ? 'bg-dark-secondary-container' : 'bg-dark-surface-container-low'}` },
    h('span', { class: 'caption shrink-0' }, where(change)), h('span', { class: 'flex flex-col min-w-0' },
      [line(change.old, change.whole ? 'text-status-error' : 'text-status-error line-through'), line(change.new, 'text-status-complete'), change.looks && line('The page looks different', '')].filter(Boolean)))));
  }

  async function save() {
    if (await request('submit', 'pdf.compare', [chosen[0]], { other: chosen[1], only_changes: onlyChanges }) !== undefined) started('the report');
  }

  function drawPanel() {
    const names = usable.map((file) => [file.path, file.name]);
    const pick = (side) => select(names, chosen[side], (path) => {
      if (path === chosen[1 - side]) chosen[1 - side] = chosen[side];
      chosen[side] = path;
      changed();
    });
    panel.replaceChildren(...[
      labelled('Old version', pick(0)), labelled('New version', pick(1)),
      button('Swap', () => { chosen.reverse(); changed(); }),
      problem ? h('p', { class: 'text-body-sm text-status-error' }, problem)
        : !found ? note('Comparing…')
          : !found.count ? h('p', { class: 'text-body-md text-status-complete' }, 'Both documents have the same content.')
            : h('span', { class: 'font-title text-title-md' }, plural(found.count, 'difference')),
      found?.count > 500 && note('The first 500 are listed.'),
      found?.count > 0 && list,
      found?.count > 0 && checkbox('Only pages with differences in the report', onlyChanges, (value) => { onlyChanges = value; }),
      found?.count > 0 && h('button', { type: 'button', class: 'btn btn-primary w-full', onclick: save }, 'Save Report as PDF'),
    ].filter(Boolean));
  }

  root.append(h('section', { class: 'grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
    h('div', { class: 'card lg:col-span-8 p-gutter-md flex flex-col gap-gutter-sm min-w-0' },
      h('div', { class: 'flex flex-wrap items-center gap-gutter-xs' },
        h('span', { class: 'caption flex items-center gap-gutter-xs' }, h('span', { class: `w-3 h-3 rounded-sm ${COLORS[0]}` }), 'removed', h('span', { class: `w-3 h-3 rounded-sm ml-gutter-sm ${COLORS[1]}` }), 'new'),
        h('div', { class: 'flex items-center gap-gutter-xs ml-auto' }, iconButton('zoom_out', 'Smaller', () => magnify(1 / 1.25)), scale, iconButton('zoom_in', 'Larger', () => magnify(1.25)), h('span', { class: 'w-gutter-sm' }),
          iconButton('chevron_left', 'Previous pages', () => go(at - 1)), position, iconButton('chevron_right', 'Next pages', () => go(at + 1)))),
      frame), panel), fileList(changed));
  magnify(1);
  drawPanel();
  call('pdf_compare', ...chosen).then((result) => { found = result; }, (error) => { problem = error.message; }).then(() => {
    if (!alive) return;
    drawPanel();
    if (!found) return;
    drawList();
    if (found.changes.length) choose(found.changes[0]);
    else go(0);
  });
  return () => { alive = false; };
}
