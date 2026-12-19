// Image Tools: one set of options for all added images, with a real preview of the result.

import { call, request, toast } from '../api.js';
import { button, change, checkbox, empty, h, heading, icon, iconButton, labelled, plural, select, size } from '../dom.js';
import { browseFiles, browseFolder, listen, removeFiles, state } from '../state.js';

const OPERATION = 'image.convert';
const FORMATS = [['webp', 'WebP (small, modern)'], ['png', 'PNG (lossless)'], ['jpg', 'JPG (compatible)'],
  ['avif', 'AVIF (smallest, slower)'], ['tiff', 'TIFF (lossless)'], ['bmp', 'BMP (uncompressed)']];
const RESIZE = [['none', 'Keep'], ['fit', 'Fit'], ['exact', 'Exact'], ['percent', 'Percent']];
const LOSSY = ['webp', 'jpg', 'avif'];
const SHOWN = 100;

let options = null; // kept while the program runs, so switching pages loses nothing
let selected = null;

export function show(root) {
  options ??= { format: state.settings.image_format, quality: state.settings.image_quality,
    metadata: state.settings.keep_metadata, resize: 'none', width: '', height: '', percent: 50,
    palette: false, background: '#ffffff' };

  const images = () => state.files.filter((file) => file.operations.includes(OPERATION));
  let alive = true;
  let original = null; // { path, url, width, height, size }
  let side = 'result';
  let result = null;
  let running = false;
  let again = false;
  let problem = '';
  let timer = 0;

  const title = h('div');
  const body = h('div', { class: 'contents' });
  const list = h('div', { class: 'flex flex-col gap-gutter-xs max-h-56 overflow-y-auto pr-gutter-xs' });
  const picture = h('img', { class: 'max-w-full max-h-full object-contain', alt: 'Preview' });
  const note = h('p', { class: 'text-body-md text-dark-on-surface-variant text-center px-gutter-lg' });
  const sideButton = (name, text) => h('button', { type: 'button', class: 'tab', onclick: () => { side = name; drawPreview(); } }, text);
  const before = sideButton('original', 'Original');
  const after = sideButton('result', 'Result');
  const facts = h('span', { class: 'caption tabular-nums' });
  const saved = h('span', { class: 'font-mono text-mono-sm tabular-nums h-4' });

  // Preview -------------------------------------------------------------

  function drawPreview() {
    const shown = side === 'original' ? original : result;
    before.setAttribute('aria-pressed', String(side === 'original'));
    after.setAttribute('aria-pressed', String(side === 'result'));
    picture.hidden = !shown;
    if (shown) picture.src = shown.url;
    note.hidden = Boolean(shown);
    note.textContent = problem || 'Creating preview…';
    facts.textContent = shown ? `${shown.width} × ${shown.height} · ${shown.format.toUpperCase()} · ${size(shown.size)}` : '';
    const smaller = original && result && result.size <= original.size;
    saved.textContent = original && result ? `${size(original.size)} → ${size(result.size)} · ${change(original.size, result.size)}` : '';
    saved.classList.toggle('text-status-complete', Boolean(smaller));
    saved.classList.toggle('text-status-paused', !smaller);
  }

  /** Only one test run at a time; the last change wins. */
  async function preview() {
    if (running) { again = true; return; }
    running = true;
    do {
      again = false;
      const path = selected;
      const wanted = { ...options };
      if (!path) break;
      try {
        if (original?.path !== path) {
          const loaded = await call('picture', path);
          if (selected !== path) { again = true; continue; }
          original = { ...loaded, path };
        }
        const tried = await call('trial', OPERATION, path, wanted);
        if (selected === path && !again) { result = tried; problem = ''; }
      } catch (error) {
        if (selected === path && !again) { result = null; problem = error.message; }
      }
      if (alive) drawPreview();
    } while (again && alive);
    running = false;
  }

  function choose(path) {
    selected = path;
    result = null;
    problem = '';
    if (original?.path !== path) original = null;
    drawList();
    drawPreview();
    preview();
  }

  // Options -------------------------------------------------------------

  const panel = h('div', { class: 'card lg:col-span-5 p-gutter-lg flex flex-col gap-gutter-md' });

  function set(key, value, redraw = false) {
    options[key] = value;
    if (redraw) drawOptions();
    clearTimeout(timer);
    timer = setTimeout(preview, 350);
  }

  const number = (text, key, hint = '') => labelled(text, h('input', { type: 'number', min: 1, class: 'field tabular-nums',
    placeholder: hint, value: options[key], oninput: (event) => set(key, event.target.value) }));

  function sizeFields() {
    if (options.resize === 'percent') return number('PERCENT', 'percent');
    if (options.resize === 'none') return null;
    const fit = options.resize === 'fit';
    return h('div', { class: 'grid grid-cols-2 gap-gutter-sm' },
      number(fit ? 'MAX WIDTH (PX)' : 'WIDTH (PX)', 'width', fit ? 'any' : ''),
      number(fit ? 'MAX HEIGHT (PX)' : 'HEIGHT (PX)', 'height', fit ? 'any' : ''));
  }

  function drawOptions() {
    const count = images().length;
    const quality = h('span', { class: 'caption' }, `QUALITY: ${options.quality}%`);
    panel.replaceChildren(...[
      h('h2', { class: 'font-headline text-headline-md' }, 'Size & Format'),
      h('div', { class: 'flex flex-wrap gap-gutter-xs' }, RESIZE.map(([key, text]) => h('button', {
        type: 'button', class: 'tab', 'aria-pressed': String(options.resize === key),
        onclick: () => set('resize', key, true) }, text))),
      sizeFields(),
      labelled('TARGET FORMAT', select(FORMATS, options.format, (value) => set('format', value, true))),
      LOSSY.includes(options.format) && h('label', { class: 'flex flex-col gap-gutter-xs' }, quality,
        h('input', { type: 'range', min: 10, max: 100, value: options.quality, class: 'w-full accent-status-downloading',
          oninput: (event) => {
            quality.textContent = `QUALITY: ${event.target.value}%`;
            set('quality', Number(event.target.value));
          } })),
      options.format === 'png' && checkbox('Reduce to 256 colours (much smaller)', options.palette, (value) => set('palette', value)),
      ['jpg', 'bmp'].includes(options.format) && h('label', { class: 'flex items-center justify-between gap-gutter-md p-gutter-sm rounded-lg bg-dark-surface-container-low border border-dark-outline-variant/40' },
        h('span', { class: 'text-body-sm' }, 'Colour behind transparent areas'),
        h('input', { type: 'color', value: options.background, class: 'w-10 h-6 bg-transparent', oninput: (event) => set('background', event.target.value) })),
      checkbox('Keep metadata (camera, date, location)', options.metadata, (value) => set('metadata', value)),
      button(count === 1 ? 'Save Image' : `Save ${count} Images`, start, true),
    ].filter(Boolean));
  }

  async function start() {
    const files = images().map((file) => file.path);
    if (await request('submit', OPERATION, files, options) !== undefined) {
      toast(`${plural(files.length, 'image')} queued`);
    }
  }

  // Files ---------------------------------------------------------------

  function row(file) {
    const look = file.path === selected ? 'border-status-downloading/50 bg-dark-secondary-container/60'
      : 'border-transparent bg-dark-surface-container-low';
    return h('div', { class: `flex items-center gap-gutter-sm px-gutter-sm rounded-lg border ${look}` },
      h('button', { type: 'button', class: 'flex-1 min-w-0 flex items-center gap-gutter-sm py-gutter-sm text-left', title: file.path, onclick: () => choose(file.path) },
        icon('image', 'text-headline-md text-dark-outline'),
        h('span', { class: 'flex-1 truncate text-body-sm' }, file.name),
        h('span', { class: 'caption tabular-nums' }, size(file.size))),
      iconButton('close', `Remove ${file.name}`, () => removeFiles([file.path])));
  }

  function drawList() {
    const files = images();
    const rows = files.slice(0, SHOWN).map(row);
    if (files.length > SHOWN) rows.push(h('p', { class: 'caption p-gutter-sm' }, `and ${files.length - SHOWN} more`));
    const scrolled = list.scrollTop;
    list.replaceChildren(...rows);
    list.scrollTop = scrolled;
  }

  const workspace = h('section', { class: 'grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
    h('div', { class: 'lg:col-span-7 flex flex-col gap-gutter-md min-w-0' },
      h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' },
        h('div', { class: 'flex items-center justify-between gap-gutter-md' }, h('div', { class: 'flex gap-gutter-xs' }, before, after), facts),
        h('div', { class: 'checkered h-[400px] rounded-lg border border-dark-outline-variant/40 flex items-center justify-center overflow-hidden' }, picture, note),
        saved),
      h('div', { class: 'card p-gutter-md' }, list)),
    panel);

  function draw() {
    const files = images();
    const total = files.reduce((sum, file) => sum + file.size, 0);
    title.replaceChildren(heading('Image Tools', files.length ? `${plural(files.length, 'image')} · ${size(total)}` : 'Resize, convert and compress',
      files.length > 0 && button('Clear', () => removeFiles(files.map((file) => file.path))),
      button('Add Folder', browseFolder), button('Add Images', browseFiles, !files.length)));
    if (!files.length) {
      selected = null;
      body.replaceChildren(empty('image', state.files.length ? 'None of the added files is a supported image.'
        : 'Drop images here or add them with the button above.'));
      return;
    }
    if (!workspace.isConnected) body.replaceChildren(workspace);
    drawOptions();
    if (files.some((file) => file.path === selected) && original) drawList();
    else choose(files.some((file) => file.path === selected) ? selected : files[0].path);
  }

  root.append(title, body);
  draw();
  const stop = listen((what) => { if (what === 'files') draw(); });
  return () => { alive = false; clearTimeout(timer); stop(); };
}
