// Document Tools: convert, merge, split, make smaller and metadata, with one tab for each.

import { call, request, toast } from '../api.js';
import { button, checkbox, empty, h, heading, iconButton, labelled, plural, select, size } from '../dom.js';
import { number, slider, tabs } from '../edits.js';
import { engineCard } from '../engine.js';
import { browseFiles, listen, removeFiles, state } from '../state.js';
import { fileRow, viewer, workplace } from '../viewer.js';
import { passwordField } from './pdf_files.js';

const TABS = [['convert', 'Convert'], ['merge', 'Merge'], ['split', 'Split'], ['compress', 'Compress'], ['metadata', 'Metadata']];
const NAMES = { pdf: 'PDF', docx: 'Word (DOCX)', doc: 'Word 97–2003 (DOC)', odt: 'OpenDocument Text (ODT)', rtf: 'Rich Text (RTF)',
  html: 'Web page (HTML)', md: 'Markdown (MD)', txt: 'Plain text (TXT)', xlsx: 'Excel (XLSX)', xls: 'Excel 97–2003 (XLS)',
  ods: 'OpenDocument Spreadsheet (ODS)', csv: 'Table as text (CSV)', pptx: 'PowerPoint (PPTX)', ppt: 'PowerPoint 97–2003 (PPT)',
  odp: 'OpenDocument Presentation (ODP)', png: 'Pages as PNG', jpg: 'Pages as JPG' };
const PLAIN = ['html', 'md', 'txt', 'csv'];
const WRITER = ['docx', 'doc', 'odt', 'rtf'];
const TEXTS = [...WRITER, 'html', 'md', 'txt'];
const SHEETS = ['xlsx', 'xls', 'ods', 'csv'];
const SLIDES = ['pptx', 'ppt', 'odp'];
const FIELDS = { title: 'TITLE', author: 'AUTHOR', subject: 'SUBJECT', keywords: 'KEYWORDS', description: 'COMMENTS', company: 'COMPANY' };

// Kept while the program runs, so switching pages loses nothing.
let tab = 'convert';
let selected = null;
let order = []; // paths in the order of merging
const left = new Set(); // paths that are not merged
const common = { password: '', archive: false, dpi: 0, paper: 'a4', landscape: false, margin: 18, online: false,
  delimiter: 'comma', pdf_mode: 'flow', images: true };
const options = {
  convert: { format: 'pdf', ...common },
  merge: { format: 'pdf', name: '', ...common },
  split: { level: 1, password: '' },
  compress: { side: 1920, quality: 80 },
  metadata: { strip: false, values: {} },
};
let described = null; // the file the metadata fields were filled in for

const documents = (operation) => state.files.filter((file) => file.operations.includes(operation));
const usable = (name = tab) => documents(`document.${name}`);
const note = (text, style = 'text-dark-on-surface-variant') => h('p', { class: `text-body-sm ${style}` }, text);

/** What may be different afterwards, in plain words. */
function warning(from, to, values) {
  if (from === 'pdf' && SLIDES.includes(to)) return 'Every page becomes a slide. Text can be edited line by line.';
  if (from === 'pdf' && !WRITER.includes(to)) return 'The text is put together again from the positions of the letters. Columns, formulas and complicated tables can get mixed up.';
  if (from === 'pdf') return values.pdf_mode === 'layout' ? 'Looks like the original, but every line is a text box of its own, so longer changes are laborious. Fonts that are not on this computer are replaced.'
    : 'Paragraphs, headings, lists and tables that are easy to edit. The layout of the pages is lost.';
  if (to === 'txt') return 'Only the text is kept.';
  if (to === 'csv') return 'Only the values are kept: no colours, formulas or charts. Several sheets are saved as several files.';
  if (to === 'md') return 'Headings, lists, tables, links and pictures are kept. Colours, fonts and page layout are lost.';
  if (PLAIN.includes(from)) return '';
  if (to === 'html') return 'Web pages have no pages: headers, footers and columns change.';
  if (['doc', 'xls', 'ppt', 'rtf'].includes(to)) return 'This is an old format. Newer effects and formatting can get lost.';
  return 'Text, tables and images are kept. Line and page breaks can move, above all if a font is missing on this computer.';
}

export function show(root, section, open, wanted) {
  if (wanted) tab = wanted;
  let leave = () => {};
  const top = h('div', { class: 'contents' });
  const body = h('div', { class: 'contents' });

  const engine = engineCard('office', 'Office documents need LibreOffice', 'The free office suite converts them.',
    () => !['compress', 'metadata'].includes(tab) && usable().some((file) => !PLAIN.includes(file.format) && (file.format !== 'pdf' || tab === 'convert')), () => draw());

  // The frame ---------------------------------------------------------------

  function drawTop() {
    const files = documents('document.convert');
    top.replaceChildren(
      heading('Document Tools', files.length ? `${plural(files.length, 'document')} · ${size(files.reduce((sum, file) => sum + file.size, 0))}` : 'Word, Excel, PowerPoint, OpenDocument, PDF, Markdown, HTML, CSV and text',
        files.length > 0 && button('Clear', () => removeFiles(files.map((file) => file.path))),
        button('Add Files', browseFiles, !files.length)),
      tabs(TABS, tab, (chosen) => { tab = chosen; draw(); }));
  }

  function draw() {
    drawTop();
    engine.draw();
    leave();
    leave = () => {};
    body.replaceChildren();
    const files = usable();
    if (!files.length) {
      body.append(empty('description', { convert: 'Drop documents here.', merge: 'Drop the documents to merge here.',
        split: 'Drop texts, spreadsheets or presentations here. For PDF files there is Split in PDF Tools.',
        compress: 'Drop Word, Excel, PowerPoint or OpenDocument files here. For PDF files there is Compress in PDF Tools.',
        metadata: 'Drop Word, Excel, PowerPoint, OpenDocument or PDF files here.' }[tab]));
      return;
    }
    if (tab === 'merge') {
      const paths = files.map((file) => file.path);
      order = [...order.filter((path) => paths.includes(path)), ...paths.filter((path) => !order.includes(path))];
    }
    if (!files.some((file) => file.path === selected)) selected = files[0].path;
    leave = view(files) ?? (() => {});
  }

  /** Preview and file list on the left, options on the right. */
  function view(files) {
    const file = files.find((entry) => entry.path === selected);
    const values = options[tab];
    let alive = true;
    let facts = null;
    const preview = viewer({ file, operation: 'document.convert', options: () => values, compare: tab === 'convert', program: 'LibreOffice' });
    const panelCard = h('div', { class: 'card lg:col-span-5 p-gutter-lg flex flex-col gap-gutter-md' });

    const set = (key, value, redraw = false) => {
      values[key] = value;
      if (redraw) drawPanel();
      if (preview.side() === 'result' || key === 'password') preview.later();
    };

    async function start(paths, given = values) {
      if (await request('submit', `document.${tab}`, paths, given) !== undefined) toast(`${plural(tab === 'merge' ? 1 : paths.length, 'document')} queued`);
    }

    /** The button for this file, and one for all files it makes sense for. */
    const buttons = (label, fitting = files) => [
      h('button', { type: 'button', class: 'btn btn-primary w-full', onclick: () => start([file.path]) }, label),
      fitting.length > 1 && h('button', { type: 'button', class: 'btn w-full', onclick: () => start(fitting.map((entry) => entry.path)) }, `Same for All ${fitting.length} Documents`),
    ];

    const PANELS = {
      convert() {
        const choices = state.targets[file.format] ?? [];
        if (!choices.includes(values.format)) values.format = choices[0];
        const to = values.format;
        const printed = to === 'pdf' && PLAIN.includes(file.format);
        const fromPdf = file.format === 'pdf';
        return [
          labelled('SAVE AS', select(choices.map((name) => [name, NAMES[name]]), to, (value) => set('format', value, true))),
          fromPdf && WRITER.includes(to) && tabs([['flow', 'Easy to edit'], ['layout', 'Same look']], values.pdf_mode, (mode) => set('pdf_mode', mode, true)),
          fromPdf && !SLIDES.includes(to) && to !== 'txt' && !(WRITER.includes(to) && values.pdf_mode === 'layout') && checkbox('Take pictures along', values.images, (value) => set('images', value)),
          to === 'pdf' && checkbox('For archiving (PDF/A)', values.archive, (value) => set('archive', value, true)),
          printed && !values.archive && h('div', { class: 'grid grid-cols-2 gap-gutter-sm' },
            labelled('PAPER', select([['a4', 'A4'], ['a3', 'A3'], ['a5', 'A5'], ['letter', 'Letter'], ['legal', 'Legal']], values.paper, (value) => set('paper', value))),
            number('MARGIN (MM)', values, 'margin', set, '18')),
          printed && !values.archive && checkbox('Landscape', values.landscape, (value) => set('landscape', value)),
          printed && !values.archive && ['html', 'md'].includes(file.format) && checkbox('Load pictures and styles from the internet', values.online, (value) => set('online', value)),
          to === 'pdf' && !PLAIN.includes(file.format) && labelled('IMAGES', select([[0, 'Keep resolution'], [300, 'Up to 300 DPI (print)'], [150, 'Up to 150 DPI'], [72, 'Up to 72 DPI (screen)']], values.dpi, (value) => set('dpi', Number(value)))),
          ['png', 'jpg'].includes(to) && labelled('RESOLUTION', select([[0, '150 DPI'], [72, '72 DPI (screen)'], [300, '300 DPI (print)']], values.dpi === 150 ? 0 : values.dpi, (value) => set('dpi', Number(value)))),
          to === 'csv' && labelled('BETWEEN THE CELLS', select([['comma', 'Comma'], ['semicolon', 'Semicolon (Excel in Europe)'], ['tab', 'Tab']], values.delimiter, (value) => set('delimiter', value))),
          !PLAIN.includes(file.format) && !fromPdf && passwordField('PASSWORD OF THE DOCUMENT (IF IT HAS ONE)', values, 'password'),
          !PLAIN.includes(file.format) && !fromPdf && values.password && h('div', {}, button('Try Password', preview.show)),
          warning(file.format, to, values) && note(warning(file.format, to, values)),
          ...buttons('Convert', files.filter((entry) => (state.targets[entry.format] ?? []).includes(to))),
        ];
      },
      merge() {
        const chosen = order.filter((path) => !left.has(path));
        const formats = chosen.map((path) => files.find((entry) => entry.path === path).format);
        const choices = ['pdf', ...(formats.every((name) => TEXTS.includes(name)) ? ['docx', 'odt'] : []), ...(formats.every((name) => SHEETS.includes(name)) ? ['xlsx', 'ods'] : [])];
        if (!choices.includes(values.format)) values.format = 'pdf';
        return [
          labelled('SAVE AS', select(choices.map((name) => [name, NAMES[name]]), values.format, (value) => set('format', value, true))),
          labelled('NAME', h('input', { type: 'text', class: 'field', value: values.name, placeholder: 'Name of the first document', oninput: (event) => { values.name = event.target.value; } })),
          note({ pdf: 'All kinds of documents one after the other, with a bookmark for each.', xlsx: 'All sheets in one file.', ods: 'All sheets in one file.' }[values.format]
            ?? 'Every document starts on a new page. Headers, footers and paper size come from the first one.'),
          choices.length === 1 && note('Word and Excel files as results need documents that are all texts or all spreadsheets.'),
          h('button', { type: 'button', class: 'btn btn-primary w-full', disabled: chosen.length < 2, onclick: () => start([chosen[0]], { ...values, sources: chosen }) }, `Merge ${plural(chosen.length, 'Document')}`),
        ];
      },
      split: () => [
        WRITER.includes(file.format) ? labelled('A NEW FILE AT', select([[1, 'Main headings'], [2, 'Headings of level 1 and 2'], [3, 'Headings of level 1 to 3']], values.level, (value) => set('level', Number(value))))
          : note(SHEETS.includes(file.format) ? 'Every sheet becomes a file. Formulas that use other sheets keep their result as a value.' : 'Every slide becomes a file.'),
        WRITER.includes(file.format) && note('Only paragraphs formatted as headings count. To split a text by pages, convert it to PDF first.'),
        passwordField('PASSWORD OF THE DOCUMENT (IF IT HAS ONE)', values, 'password'),
        values.password && h('div', {}, button('Try Password', preview.show)),
        ...buttons('Split Document'),
      ],
      compress: () => [
        h('div', { class: 'grid grid-cols-4 gap-gutter-xs' }, [[1280, 'Screen', '1280 px'], [1920, 'Full HD', '1920 px'], [3000, 'Print', '3000 px'], [0, 'Keep', 'size']].map(([side_, name, hint]) =>
          h('button', { type: 'button', class: 'tab !rounded-lg !px-gutter-xs flex flex-col items-center py-gutter-sm', 'aria-pressed': String(values.side === side_), onclick: () => set('side', side_, true) }, h('span', { class: 'font-bold' }, name), h('span', {}, hint)))),
        slider('IMAGE QUALITY', values, 'quality', [20, 100], set),
        note('Only the images inside the document change. Text, tables and formatting stay exactly as they are.'),
        ...buttons('Compress Document'),
      ],
      metadata() {
        if (described !== file.path) { described = file.path; values.values = {}; }
        if (!facts) return [note('Reading…')];
        if (facts.problem) return [note(facts.problem, 'text-status-error')];
        const entries = [...Object.entries(facts.numbers).map(([name, value]) => `${value} ${name}`), facts.program, facts.created && `created ${facts.created}`,
          facts.changed && `changed ${facts.changed}`, facts.macros && 'contains macros'].filter(Boolean);
        return [
          entries.length > 0 && h('p', { class: 'caption' }, entries.join(' · ')),
          ...Object.keys(facts.values).map((name) => labelled(FIELDS[name], h('input', { type: 'text', class: 'field', value: values.values[name] ?? (values.strip ? '' : facts.values[name]),
            oninput: (event) => { values.values[name] = event.target.value; } }))),
          checkbox('Remove everything else', values.strip, (value) => set('strip', value, true)),
          note(values.strip ? 'Author, dates, company and all other facts about the document are removed, except what you entered here. Names in comments and tracked changes stay.'
            : 'Only the fields you change are written. The content stays exactly as it is.'),
          ...buttons('Save Copy'),
        ];
      },
    };

    const drawPanel = () => panelCard.replaceChildren(...PANELS[tab]().filter(Boolean));

    const choose = (entry) => {
      selected = entry.path;
      draw();
    };
    const move = (path, step) => {
      const from = order.indexOf(path);
      const to = from + step;
      if (to < 0 || to >= order.length) return;
      [order[from], order[to]] = [order[to], order[from]];
      draw();
    };
    const listed = tab === 'merge' ? order.map((path) => files.find((entry) => entry.path === path)) : files;
    const row = (entry) => fileRow(entry, entry.format === 'pdf' ? 'picture_as_pdf' : 'description', entry.path === selected, choose,
      tab === 'merge' && h('input', { type: 'checkbox', class: 'check', checked: !left.has(entry.path), 'aria-label': `Merge ${entry.name}`, onchange: (event) => { if (event.target.checked) left.delete(entry.path); else left.add(entry.path); drawPanel(); } }),
      tab === 'merge' && iconButton('arrow_upward', `Move ${entry.name} up`, () => move(entry.path, -1)),
      tab === 'merge' && iconButton('arrow_downward', `Move ${entry.name} down`, () => move(entry.path, 1)));

    body.append(workplace(preview.element, listed.map(row), panelCard));
    drawPanel();
    if (tab === 'metadata') {
      call('document_facts', file.path).then((found) => { facts = found; }, (error) => { facts = { problem: error.message }; }).then(() => { if (alive) drawPanel(); });
    }
    return () => { alive = false; preview.stop(); };
  }

  root.append(top, engine.element, body);
  draw();
  const stop = listen((what) => { if (what === 'files') draw(); });
  return () => { engine.stop(); options.convert.password = options.split.password = ''; leave(); stop(); call('document_stop'); };
}
