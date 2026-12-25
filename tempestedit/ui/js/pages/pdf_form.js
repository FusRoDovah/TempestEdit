// Forms: fields are filled in directly on the page. Read & Info: search, facts and metadata.

import { call, request, started, toast } from '../api.js';
import { button, checkbox, h, icon, labelled, plural, select, size, touch } from '../dom.js';
import { tabs } from '../edits.js';
import { fold } from '../panel.js';
import { about, withFile } from './pdf_files.js';
import { pageView, place, plainPage } from './pdf_view.js';

// Kept while the program runs, so switching pages loses nothing.
const filled = new Map(); // path -> { values, flatten }
const changes = new Map(); // path -> metadata that was typed in
let last = { path: '', text: '', found: null };

const note = (text) => h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, touch(text));
const layout = (view, above, panel) => [
  h('div', { class: 'card lg:col-span-8 p-gutter-md flex flex-col gap-gutter-sm min-w-0' },
    h('div', { class: 'flex flex-wrap items-center gap-gutter-md' }, above, view.bar), view.problem, view.frame), panel];
const sidePanel = () => h('div', { class: 'card lg:col-span-4 p-gutter-lg flex flex-col gap-gutter-md' });

// Forms --------------------------------------------------------------

export const forms = (root, page) => withFile(root, page, (file, info) => {
  const work = filled.get(file.path) ?? filled.set(file.path, { values: {}, flatten: false }).get(file.path);
  const panel = sidePanel();
  const sides = h('div');
  let side = 'fill';
  let fields = null;
  let problem = '';
  let alive = true;

  const view = pageView(file, info, {
    load: async (number) => (side === 'fill' ? plainPage(file)(number) : call('pdf_edited', 'pdf.form', file.path, { ...work }, number)),
    turned: () => drawFields(),
  });
  const valueOf = (field) => work.values[field.name] ?? field.value;

  function set(field, value) {
    if (JSON.stringify(value) === JSON.stringify(field.value)) delete work.values[field.name];
    else work.values[field.name] = value;
    drawPanel();
  }

  function control(field, spot) {
    const common = { class: 'absolute border border-status-downloading/60 bg-[#dff6ff] text-black font-sans focus:border-status-downloading focus:ring-1 focus:ring-status-downloading p-0 px-[0.15em] disabled:opacity-40',
      title: field.label, 'aria-label': field.label, disabled: field.read_only };
    const points = (spot.box[3] - spot.box[1]) * info.pages[view.page][1];
    const letters = `calc(var(--point) * ${Math.min(12, field.multiline ? 11 : points * 0.68).toFixed(1)})`;
    const value = valueOf(field);
    if (field.kind === 'check' || field.kind === 'radio') {
      const on = field.kind === 'check' ? value : value === spot.state;
      return h('button', { ...common, type: 'button', role: field.kind === 'check' ? 'checkbox' : 'radio', 'aria-checked': String(Boolean(on)), class: `${common.class} flex items-center justify-center overflow-hidden`,
        style: `font-size: calc(var(--point) * ${(points * 0.9).toFixed(1)}); line-height: 1`, onclick: () => {
          set(field, field.kind === 'check' ? !on : on ? '' : spot.state);
          drawFields();
        } }, on ? '✓' : '');
    }
    if (field.kind === 'list' || (field.kind === 'choice' && !field.editable)) {
      const many = field.kind === 'list' && field.many;
      const chosen = [value].flat();
      const choices = field.kind === 'choice' && !field.choices.some(([key]) => key === '') ? [['', ''], ...field.choices] : field.choices;
      return h('select', { ...common, style: `font-size: ${letters}`, multiple: many, size: field.kind === 'list' ? 3 : null,
        onchange: (event) => { const all = [...event.target.selectedOptions].map((option) => option.value); set(field, field.kind === 'list' ? all : all[0] ?? ''); } },
      choices.map(([key, text]) => h('option', { value: key, selected: chosen.includes(key) }, text)));
    }
    const element = h(field.multiline ? 'textarea' : 'input', { ...common, type: field.multiline ? null : field.password ? 'password' : 'text', maxlength: field.limit || null, value, autocomplete: 'off', spellcheck: 'false',
      style: `font-size: ${letters}; resize: none`, list: field.editable ? `choices-${fields.indexOf(field)}` : null, oninput: () => set(field, element.value) });
    return field.editable ? [element, h('datalist', { id: `choices-${fields.indexOf(field)}` }, field.choices.map(([, text]) => h('option', { value: text })))] : element;
  }

  function drawFields() {
    if (!fields || side !== 'fill') { view.layer.replaceChildren(); return; }
    view.layer.replaceChildren(...fields.flatMap((field) => field.places.filter((spot) => spot.page === view.page).flatMap((spot) => {
      const parts = [control(field, spot)].flat();
      place(parts[0], spot.box);
      parts[0].dataset.field = field.name;
      return parts;
    })));
  }

  function jump(field) {
    side = 'fill';
    drawSides();
    view.go(field.places[0].page);
    drawFields();
    const element = [...view.layer.children].find((entry) => entry.dataset.field === field.name);
    element?.scrollIntoView({ block: 'center', inline: 'nearest' });
    element?.focus();
  }

  function drawSides() {
    sides.replaceChildren(tabs([['fill', 'Fill In'], ['result', 'Result']], side, (name) => { side = name; drawSides(); drawFields(); view.refresh(); }));
  }

  async function save() {
    if (await request('submit', 'pdf.form', [file.path], { ...work }) !== undefined) started('the document');
  }

  function drawPanel() {
    if (!fields) {
      panel.replaceChildren(note(problem || 'Looking for fields…'));
      return;
    }
    if (!fields.length) {
      panel.replaceChildren(h('span', { class: 'font-title text-title-md' }, 'No fields to fill in'),
        note('This PDF has no form fields. You can write on it under Edit: choose the text tool and click where the text belongs.'));
      return;
    }
    const empty = (value) => value === '' || value === false || (Array.isArray(value) && !value.length);
    const missing = fields.filter((field) => field.required && !field.read_only && empty(valueOf(field)));
    const count = Object.keys(work.values).length;
    const pages = new Set(fields.flatMap((field) => field.places.map((spot) => spot.page)));
    panel.replaceChildren(...[
      h('span', { class: 'font-title text-title-md' }, `${plural(fields.length, 'field')} on ${plural(pages.size, 'page')}`),
      note('Click a field on the page and type. Press Tab to get to the next one.'),
      !pages.has(view.page) && button('Go to the First Field', () => jump(fields[0])),
      missing.length > 0 && h('div', { class: 'flex flex-col gap-gutter-xs' }, h('span', { class: 'text-body-sm text-status-paused' }, `Still needed: ${missing.length}`),
        missing.slice(0, 5).map((field) => h('button', { type: 'button', class: 'text-left text-body-sm truncate hover:text-status-downloading', onclick: () => jump(field) }, field.label))),
      fields.some((field) => field.calculated) && note('This form calculates some fields by itself in Adobe Reader. Here you have to fill them in.'),
      info.access === 'open' && checkbox('Make the result unchangeable', work.flatten, (value) => { work.flatten = value; drawPanel(); if (side === 'result') view.refresh(); }),
      info.signed && h('p', { class: 'text-body-sm text-status-paused' }, 'A digital signature cannot stay valid in a changed document.'),
      count > 0 && button('Reset', () => { work.values = {}; drawPanel(); drawFields(); if (side === 'result') view.refresh(); }),
      h('button', { type: 'button', class: 'btn btn-primary w-full', disabled: !count && !work.flatten, onclick: save }, count ? `Save with ${plural(count, 'Field')}` : 'Save'),
    ].filter(Boolean));
  }

  drawSides();
  drawPanel();
  view.refresh();
  call('pdf_form', file.path).then((found) => { fields = found; }, (error) => { problem = error.message; }).then(() => {
    if (!alive) return;
    drawPanel();
    drawFields();
  });
  return { element: layout(view, sides, panel), stop() { alive = false; view.stop(); } };
}, (file) => ['open', 'restricted'].includes(about(file).access));

// Read & Info ----------------------------------------------------------

const FIELDS = [['title', 'Title'], ['author', 'Author'], ['subject', 'Subject'], ['keywords', 'Keywords']];

export const read = (root, page) => withFile(root, page, (file, info) => {
  const panel = sidePanel();
  const results = h('div', { class: 'flex flex-col gap-gutter-xs max-h-72 overflow-y-auto' });
  let alive = true;
  let facts = null;
  let current = null;
  if (last.path !== file.path) last = { path: file.path, text: '', found: null };

  const view = pageView(file, info, { load: plainPage(file), turned: () => mark() });

  function mark() {
    const here = (last.found ?? []).filter(([number]) => number === view.page);
    view.layer.replaceChildren(...here.map((entry) => {
      const element = h('div', { class: `absolute pointer-events-none mix-blend-multiply ${entry === current ? 'bg-[#ff9d2e]' : 'bg-[#ffe94d]'}` });
      place(element, entry.slice(2));
      return element;
    }));
  }

  function show(entry) {
    current = entry;
    view.go(entry[0]);
    mark();
    drawResults();
    const [, , , top, , bottom] = entry;
    view.frame.scrollTo({ top: ((top + bottom) / 2) * view.layer.offsetHeight - view.frame.clientHeight / 2, behavior: 'smooth' });
  }

  function drawResults() {
    const { found } = last;
    results.replaceChildren(...(!found ? [] : found.length ? [h('span', { class: 'caption' }, found.length >= 500 ? 'The first 500 places' : plural(found.length, 'place')),
      ...found.slice(0, 200).map((entry) => h('button', { type: 'button', class: `flex gap-gutter-sm p-gutter-xs rounded-lg text-left text-body-sm ${entry === current ? 'bg-dark-secondary-container' : 'bg-dark-surface-container-low'}`, onclick: () => show(entry) },
        h('span', { class: 'caption shrink-0' }, `p. ${entry[0] + 1}`), h('span', { class: 'line-clamp-2 min-w-0' }, entry[1])))] : [note('Not found. Scanned pages can only be searched after Text Recognition.')]));
  }

  async function search(event) {
    event.preventDefault();
    const found = await request('pdf_search', file.path, last.text);
    if (!alive || found === undefined) return;
    last.found = last.text.trim() ? found : null;
    current = null;
    mark();
    drawResults();
    const next = found.find(([number]) => number >= view.page) ?? found[0];
    if (next) show(next);
  }

  async function save(mode) {
    if (await request('submit', 'pdf.info', [file.path], { mode, ...changes.get(file.path) }) !== undefined) started('the document');
  }

  const fact = (name, value) => value && h('div', { class: 'flex justify-between gap-gutter-md text-body-sm' }, h('span', { class: 'text-dark-on-surface-variant shrink-0' }, name), h('span', { class: 'text-right break-words min-w-0' }, value));
  const millimetres = ([width, height]) => {
    const [a, b] = [width, height].map((side) => Math.round((side * 25.4) / 72));
    const name = { '210 × 297': 'A4', '297 × 420': 'A3', '148 × 210': 'A5', '216 × 279': 'Letter', '216 × 356': 'Legal' }[`${Math.min(a, b)} × ${Math.max(a, b)}`];
    return `${a} × ${b} mm${name ? ` (${name}${a > b ? ' landscape' : ''})` : ''}`;
  };

  function drawPanel() {
    const sizes = [...new Set(info.pages.map(millimetres))];
    const typed = changes.get(file.path);
    panel.replaceChildren(...[
      h('form', { class: 'flex gap-gutter-sm', onsubmit: search }, h('input', { type: 'search', class: 'field', placeholder: 'Search in this PDF', 'aria-label': 'Search in this PDF', value: last.text, oninput: (event) => { last.text = event.target.value; } }),
        h('button', { type: 'submit', class: 'btn btn-icon', title: 'Search', 'aria-label': 'Search' }, icon('search', 'text-title-md'))),
      results,
      ...(!facts ? [note('Reading…')] : [
        h('div', { class: 'flex flex-col gap-gutter-xs' },
          fact('File', size(file.size)), fact('Pages', String(info.pages.length)), fact('Page size', sizes.length > 3 ? `${sizes.length} different sizes` : sizes.join(', ')), fact('PDF version', facts.version),
          fact('Created', facts.creationdate), fact('Changed', facts.moddate), fact('Created with', facts.creator), fact('Written by', facts.producer),
          fact('Protection', facts.protection), fact('Not allowed', facts.forbidden.join(', ')), fact('Digital signature', info.signed && 'yes, not checked'), fact('Comments', facts.comments ? String(facts.comments) : ''), fact('Scripts', facts.scripts && 'contains JavaScript')),
        facts.fonts.length > 0 && fold('fonts', `Fonts (${facts.fonts.length})`, h('div', { class: 'flex flex-col gap-gutter-xs' }, facts.fonts.map(([name, inside]) => fact(name, inside ? 'embedded' : 'not embedded')))),
        facts.attachments.length > 0 && fold('attachments', `Attached Files (${facts.attachments.length})`, h('div', { class: 'flex flex-col gap-gutter-xs' }, facts.attachments.map(([name, bytes]) => fact(name, size(bytes)))),
          info.access === 'open' && button('Save Attached Files', async () => {
            if (await request('submit', 'pdf.export', [file.path], { format: 'files' }) !== undefined) started('the document');
          })),
        info.access === 'open' && fold('metadata', 'Change Metadata', ...FIELDS.map(([key, text]) => labelled(text, h('input', { type: 'text', class: 'field', maxlength: 5000, value: typed[key], oninput: (event) => { typed[key] = event.target.value; } }))),
          h('button', { type: 'button', class: 'btn btn-primary w-full', onclick: () => save('edit') }, 'Save Metadata'), button('Remove All Metadata', () => save('remove')),
          note('Both create a new file. Removing also deletes program names, dates and hidden descriptions of pictures.')),
      ]),
    ].filter(Boolean));
    drawResults();
  }

  drawPanel();
  view.refresh();
  mark();
  call('pdf_facts', file.path).then((found) => {
    facts = found;
    if (!changes.has(file.path)) changes.set(file.path, Object.fromEntries(FIELDS.map(([key]) => [key, found[key]])));
    if (alive) drawPanel();
  }, (error) => toast(error.message, true));
  return { element: layout(view, h('span', { class: 'font-title text-title-md truncate flex-1 min-w-0' }, about(file).title || file.name), panel), stop() { alive = false; view.stop(); } };
}, (file) => ['open', 'restricted'].includes(about(file).access));
