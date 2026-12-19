// Ebook Tools: convert, metadata and cover, and what is inside a book.

import { call, request, toast } from '../api.js';
import { button, checkbox, empty, h, heading, icon, iconButton, labelled, plural, select, size } from '../dom.js';
import { number, tabs } from '../edits.js';
import { engineCard } from '../engine.js';
import { browseFiles, listen, removeFiles, state } from '../state.js';
import { fileRow, viewer, workplace } from '../viewer.js';

const TABS = [['convert', 'Convert'], ['metadata', 'Metadata & Cover'], ['extract', 'Contents & Check']];
const NAMES = { epub: 'EPUB', azw3: 'Kindle (AZW3)', mobi: 'Old Kindle (MOBI)', fb2: 'FictionBook (FB2)', pdf: 'PDF', docx: 'Word (DOCX)',
  odt: 'OpenDocument Text (ODT)', html: 'Web page (HTML)', md: 'Markdown (MD)', txt: 'Plain text (TXT)' };
const BOOKS = ['epub', 'azw3', 'mobi', 'fb2'];
const KINDLE = ['azw3', 'mobi', 'fb2'];
const FIELDS = [['title', 'TITLE'], ['author', 'AUTHORS (SEPARATED BY ;)'], ['series', 'SERIES'], ['number', 'NUMBER IN THE SERIES'], ['publisher', 'PUBLISHER'],
  ['date', 'PUBLISHED (YYYY-MM-DD)'], ['language', 'LANGUAGE (CODE LIKE EN)'], ['tags', 'TAGS (SEPARATED BY COMMAS)']];

// Kept while the program runs, so switching pages loses nothing.
let tab = 'convert';
let selected = null;
const convert = { format: 'epub', title: '', author: '', language: '', images: true, first_page: true, paper: 'a5', margin: 15, page_numbers: true };
let edited = { path: null, values: {}, cover: '' };

const usable = () => state.files.filter((file) => file.operations.includes(tab === 'convert' ? 'ebook.convert' : `ebook.${tab}`));
const note = (text, style = 'text-dark-on-surface-variant') => h('p', { class: `text-body-sm ${style}` }, text);

function hint(from, to) {
  if (from === 'pdf') return 'The text is put together again from the positions of the letters. Simple books work well; columns, formulas and complicated tables can get mixed up.';
  if (to === 'mobi') return 'Only for very old Kindles. AZW3 looks better, and for sending a book to a Kindle by email EPUB is the right format.';
  if (to === 'pdf') return 'Every chapter starts on a new page, and the headings become bookmarks.';
  if (to === 'txt') return 'Only the text is kept.';
  if (to === 'md') return 'Headings, lists, links and pictures are kept. Colours and fonts are lost.';
  if (['docx', 'odt'].includes(to)) return 'Text, headings and pictures are kept. Special layouts of the book can look different.';
  if (from === 'txt') return 'Empty lines separate paragraphs. Lines like “Chapter 3” become chapters.';
  if (['html', 'md'].includes(from)) return 'Chapters start at the headings.';
  return '';
}

export function show(root, section, open, wanted) {
  if (wanted) tab = wanted;
  let leave = () => {};
  const top = h('div', { class: 'contents' });
  const body = h('div', { class: 'contents' });
  const calibre = engineCard('calibre', 'This needs Calibre', 'The free ebook program reads and writes Kindle and FB2 files.',
    () => usable().some((file) => [...KINDLE, 'docx', 'odt'].includes(file.format)) || (tab === 'convert' && KINDLE.includes(convert.format) && usable().length > 0), () => draw());
  const office = engineCard('office', 'This needs LibreOffice', 'The free office suite writes Word and OpenDocument files.',
    () => tab === 'convert' && ['docx', 'odt'].includes(convert.format) && usable().length > 0, () => draw());

  function drawTop() {
    const files = state.files.filter((file) => file.operations.includes('ebook.convert'));
    top.replaceChildren(
      heading('Ebook Tools', files.length ? `${plural(files.length, 'file')} · ${size(files.reduce((sum, file) => sum + file.size, 0))}` : 'EPUB, Kindle, FB2, PDF, Word, HTML, Markdown and text',
        files.length > 0 && button('Clear', () => removeFiles(files.map((file) => file.path))),
        button('Add Files', browseFiles, !files.length)),
      tabs(TABS, tab, (chosen) => { tab = chosen; draw(); }));
  }

  function draw() {
    drawTop();
    calibre.draw();
    office.draw();
    leave();
    leave = () => {};
    body.replaceChildren();
    const files = usable();
    if (!files.length) {
      body.append(empty('menu_book', tab === 'convert' ? 'Drop books or texts here.' : 'Drop EPUB, AZW3, MOBI or FB2 files here.'));
      return;
    }
    if (!files.some((file) => file.path === selected)) selected = files[0].path;
    leave = view(files);
  }

  function view(files) {
    const file = files.find((entry) => entry.path === selected);
    const foreign = !BOOKS.includes(file.format);
    let alive = true;
    let facts = null;
    const panel = h('div', { class: 'card lg:col-span-5 p-gutter-lg flex flex-col gap-gutter-md' });
    const preview = viewer({ file, operation: 'ebook.convert', options: () => convert, compare: tab === 'convert', program: 'the helper program' });

    const set = (key, value, redraw = false) => {
      convert[key] = value;
      if (redraw) { drawPanel(); calibre.draw(); office.draw(); }
      if (preview.side() === 'result') preview.later();
    };

    async function start(operation, entries, values) {
      if (await request('submit', operation, entries.map((entry) => entry.path), values) !== undefined) toast(`${plural(entries.length, 'book')} queued`);
    }
    const buttons = (label, operation, values, fitting, shared = values) => [
      h('button', { type: 'button', class: 'btn btn-primary w-full', onclick: () => start(operation, [file], values()) }, label),
      fitting.length > 1 && h('button', { type: 'button', class: 'btn w-full', onclick: () => start(operation, fitting, shared()) }, `Same for All ${fitting.length} Files`),
    ];
    const field = (label, value, oninput, placeholder = '') => labelled(label, h('input', { type: 'text', class: 'field', value, placeholder, oninput: (event) => oninput(event.target.value) }));

    const PANELS = {
      convert() {
        const choices = state.bookTargets[file.format] ?? [];
        if (!choices.includes(convert.format)) convert.format = choices[0];
        const to = convert.format;
        const made = foreign && !['docx', 'odt'].includes(file.format); // Word files bring their own metadata
        return [
          labelled('SAVE AS', select(choices.map((name) => [name, NAMES[name]]), to, (value) => set('format', value, true))),
          made && field('TITLE', convert.title, (value) => set('title', value), 'From the file'),
          made && field('AUTHOR', convert.author, (value) => set('author', value), 'Nobody'),
          made && field('LANGUAGE', convert.language, (value) => { convert.language = value; }, 'Code like en or de'),
          file.format === 'pdf' && checkbox('First page as cover', convert.first_page, (value) => set('first_page', value)),
          file.format === 'pdf' && checkbox('Take pictures along', convert.images, (value) => set('images', value)),
          to === 'pdf' && h('div', { class: 'grid grid-cols-2 gap-gutter-sm' },
            labelled('PAPER', select([['a5', 'A5 (like a book)'], ['a4', 'A4'], ['letter', 'Letter']], convert.paper, (value) => set('paper', value))),
            number('MARGIN (MM)', convert, 'margin', set, '15')),
          to === 'pdf' && checkbox('Page numbers', convert.page_numbers, (value) => set('page_numbers', value)),
          hint(file.format, to) && note(hint(file.format, to)),
          ...buttons('Convert', 'ebook.convert', () => ({ ...convert }), files.filter((entry) => (state.bookTargets[entry.format] ?? []).includes(to)), () => ({ ...convert, title: '', author: '' })),
        ];
      },
      metadata() {
        if (!facts) return [note('Reading…')];
        if (facts.problem) return [note(facts.problem, 'text-status-error')];
        const value = (key) => edited.values[key] ?? facts.values[key];
        return [
          h('div', { class: 'flex gap-gutter-md items-start' },
            facts.cover ? h('img', { src: facts.cover.url, alt: 'Cover', class: 'w-28 rounded-lg border border-dark-outline-variant/40' })
              : h('div', { class: 'w-28 h-40 rounded-lg border border-dashed border-dark-outline-variant flex items-center justify-center text-dark-outline' }, icon('image', 'text-headline-lg')),
            h('div', { class: 'flex-1 min-w-0 flex flex-col gap-gutter-sm' },
              h('span', { class: 'caption' }, facts.cover ? `COVER · ${facts.cover.width} × ${facts.cover.height}` : 'NO COVER'),
              button(facts.cover ? 'Replace Cover' : 'Add Cover', async () => { const path = await request('choose_one', 'image'); if (path && alive) { edited.cover = path; drawPanel(); } }),
              edited.cover && h('div', { class: 'flex items-center gap-gutter-sm' }, h('span', { class: 'caption truncate', title: edited.cover }, edited.cover.split(/[\\/]/).pop()), iconButton('close', 'Keep the old cover', () => { edited.cover = ''; drawPanel(); })),
              facts.cover && button('Save Cover as Picture', () => start('ebook.extract', [file], { what: 'cover' })))),
          ...FIELDS.map(([key, label]) => field(label, value(key), (text) => { edited.values[key] = text; })),
          labelled('DESCRIPTION', h('textarea', { class: 'field', rows: 4, value: value('description'), oninput: (event) => { edited.values.description = event.target.value; } })),
          note('Only what you change is written. The text of the book stays exactly as it is.'),
          ...buttons('Save Copy', 'ebook.metadata', () => ({ values: { ...edited.values }, cover: edited.cover }), files),
        ];
      },
      extract() {
        if (!facts) return [note('Reading…')];
        if (facts.problem) return [note(facts.problem, 'text-status-error')];
        const errors = (facts.issues ?? []).filter((issue) => issue.level === 'error').length;
        return [
          h('p', { class: 'caption' }, [facts.version && `EPUB ${facts.version}`, plural(facts.pages, 'page file'), plural(facts.pictures, 'picture')].filter(Boolean).join(' · ')),
          h('div', { class: 'flex flex-wrap gap-gutter-sm' }, button('Save Pictures', () => start('ebook.extract', [file], { what: 'pictures' })), button('Save All Files', () => start('ebook.extract', [file], { what: 'files' }))),
          h('h2', { class: 'font-title text-title-md' }, 'Check'),
          facts.issues === null ? note('Only EPUB files can be checked.')
            : !facts.issues.length ? h('p', { class: 'text-body-md text-status-complete' }, 'No problems found')
              : note(errors ? `${plural(errors, 'error')}. Stores or strict readers may refuse this book.` : 'No errors, only remarks.', errors ? 'text-status-error' : undefined),
          facts.issues?.length > 0 && h('div', { class: 'flex flex-col gap-gutter-xs max-h-60 overflow-y-auto' }, facts.issues.map((issue) => h('div', { class: 'p-gutter-sm rounded-lg bg-dark-surface-container-low' },
            h('p', { class: 'text-body-sm break-words' }, h('span', { class: `font-mono text-mono-sm ${issue.level === 'error' ? 'text-status-error' : 'text-status-paused'}` }, `${issue.level.toUpperCase()} `), issue.text),
            issue.place && h('p', { class: 'caption break-all' }, issue.place)))),
          h('h2', { class: 'font-title text-title-md' }, 'Table of Contents'),
          facts.toc.length ? h('ol', { class: 'flex flex-col gap-gutter-xs max-h-80 overflow-y-auto text-body-sm' }, facts.toc.map((entry) => h('li', { style: `padding-left:${Math.min(entry.depth, 6) * 16}px` }, entry.title || '–')))
            : note('This book has none.'),
        ];
      },
    };
    const drawPanel = () => panel.replaceChildren(...PANELS[tab]().filter(Boolean));

    const rows = files.map((entry) => fileRow(entry, entry.format === 'pdf' ? 'picture_as_pdf' : BOOKS.includes(entry.format) ? 'menu_book' : 'description', entry.path === selected,
      () => { selected = entry.path; convert.title = convert.author = ''; draw(); }));
    body.append(workplace(preview.element, rows, panel));
    if (tab !== 'convert') {
      if (edited.path !== file.path) edited = { path: file.path, values: {}, cover: '' };
      call('ebook_facts', file.path).then((found) => { facts = found.missing ? { problem: 'This is shown as soon as Calibre is there.' } : found; }, (error) => { facts = { problem: error.message }; })
        .then(() => { if (alive) drawPanel(); });
    }
    drawPanel();
    return () => { alive = false; preview.stop(); };
  }

  root.append(top, calibre.element, office.element, body);
  draw();
  const stop = listen((what) => { if (what === 'files') draw(); });
  return () => { leave(); stop(); calibre.stop(); office.stop(); call('document_stop'); };
}
