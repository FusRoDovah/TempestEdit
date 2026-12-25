// Image Tools. Edit: one set of options for all added images, with a real preview of the result.
// The other tabs are in image_more.js.

import { call, request, started } from '../api.js';
import { brushTool } from '../brush.js';
import { actions, button, change, checkbox, empty, h, heading, icon, iconButton, labelled, PHONE, plural, select, size } from '../dom.js';
import { colorField, colourTile, cropTile, cropTool, defaults, sizeTile, slider, tabs } from '../edits.js';
import { CANVAS, canvas, effectTiles, keeper, LIGHT, light } from '../effects.js';
import { engineCard } from '../engine.js';
import { isLayers, layerTiles, layerTool, tileOf } from '../overlay.js';
import { tilePanel } from '../panel.js';
import { browseFiles, browseFolder, listen, removeFiles, state } from '../state.js';
import { combine, details, split } from './image_more.js';

const OPERATION = 'image.convert';
const FORMATS = [['webp', 'WebP (small, modern)'], ['png', 'PNG (lossless)'], ['jpg', 'JPG (compatible)'],
  ['avif', 'AVIF (smallest, slower)'], ['tiff', 'TIFF (lossless)'], ['bmp', 'BMP (uncompressed)'],
  ['heic', 'HEIC (iPhone, small)'], ['jxl', 'JPEG XL (small, new)'], ['ico', 'ICO (Windows icon)']];
const LOSSY = ['webp', 'jpg', 'avif', 'heic', 'jxl'];
const RAW = ['dng', 'cr2', 'cr3', 'crw', 'nef', 'nrw', 'arw', 'sr2', 'srf', 'orf', 'rw2', 'raf', 'pef', 'srw', 'erf', 'kdc', 'dcr', 'mrw', 'mef', 'mos', 'iiq', '3fr', 'fff', 'rwl', 'x3f'];
const SHOWN = 100;
const hint = (text) => h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, text);

let options = null; // kept while the program runs, so switching pages loses nothing
let selected = null;
let tab = 'edit';
let tile = 'format'; // the topic of the options
const TABS = [['edit', 'Edit'], ['combine', 'Combine & Collage'], ['split', 'Split'], ['info', 'Metadata & Colours']];
const VIEWS = { combine, split, info: details };

export function show(root, section, open, wanted, topic) {
  if (wanted) tab = wanted;
  if (topic) tile = topic;
  options ??= { ...state.defaults[OPERATION], ...defaults(), format: state.settings.image_format, quality: state.settings.image_quality,
    metadata: state.settings.keep_metadata, palette: false, background: '#ffffff', layers: [] };

  const images = () => state.files.filter((file) => file.operations.includes(OPERATION));
  let alive = true;
  let original = null; // { path, url, width, height, size }
  let side = 'result';
  let result = null;
  let running = false;
  let again = false;
  let problem = '';
  let timer = 0;

  let leave = () => {};
  const title = h('div', { class: 'contents' });
  const body = h('div', { class: 'contents' });
  const list = h('div', { class: 'flex flex-col gap-gutter-xs max-h-56 overflow-y-auto pr-gutter-xs' });
  const picture = h('img', { class: 'max-w-full max-h-full object-contain', alt: 'Preview' });
  const note = h('p', { class: 'text-body-md text-dark-on-surface-variant text-center px-gutter-lg' });
  const sideButton = (name, text) => h('button', { type: 'button', class: 'tab', onclick: () => {
    side = name;
    if (side === 'result' && crop.active) crop.toggle(false);
    if (side === 'result' && protect.active) protect.toggle(false);
    drawPreview();
  } }, text);
  const before = sideButton('original', 'Original');
  const after = sideButton('result', 'Result');
  const sides = h('div', { class: 'flex gap-gutter-xs' }, before, after);
  const facts = h('span', { class: 'caption tabular-nums' });
  const saved = h('span', { class: 'font-mono text-mono-sm tabular-nums h-4' });

  const crop = cropTool(picture, () => options, (final) => {
    if (crop.active) { side = 'original'; protect.active = false; }
    if (final) touched();
    drawOptions();
    drawPreview();
  });

  const layers = { still: true, layers: options.layers, selected: options.layers.length - 1, frames: 1, selection: () => null };
  const handles = layerTool(picture, layers, (redraw) => {
    if (redraw) {
      tile = tileOf(layers.layers[layers.selected]);
      drawOptions();
    }
    touched();
  });
  const protect = keeper(() => options, () => brush, (final) => {
    if (protect.active && crop.active) crop.toggle(false);
    side = protect.active ? 'original' : 'result';
    if (final) touched();
    drawOptions();
    drawPreview();
  });
  const brush = brushTool(picture, () => {
    if (crop.active) return null;
    if (protect.active) return protect.target();
    const layer = arranging() && layers.layers[layers.selected];
    return layer?.kind === 'paint' && result ? { strokes: layer.strokes, set: (strokes) => { layer.strokes = strokes; drawOptions(); touched(); } } : null;
  });
  layers.brush = brush;
  const engine = engineCard('lama', 'Removing objects needs an AI model', 'Until it is there, the preview only continues the colours around the object.',
    () => options.layers.some((layer) => layer.method === 'remove'), () => preview());
  const arranging = () => tab === 'edit' && isLayers(tile); // shows the picture without borders, so that the handles fit

  // Preview -------------------------------------------------------------

  function drawPreview() {
    const shown = side === 'original' ? original : result;
    sides.hidden = arranging();
    before.setAttribute('aria-pressed', String(side === 'original'));
    after.setAttribute('aria-pressed', String(side === 'result'));
    picture.hidden = !shown;
    if (shown && picture.src !== shown.url) picture.src = shown.url;
    crop.draw();
    handles.draw(arranging() && result?.boxes && side === 'result' ? result.boxes : []);
    brush.draw();
    note.hidden = Boolean(shown);
    note.textContent = problem || 'Creating preview…';
    facts.textContent = shown ? `${shown.width} × ${shown.height} · ${shown.format.toUpperCase()}${shown.size === undefined ? '' : ` · ${size(shown.size)}`}` : '';
    const weighed = original && result?.size !== undefined;
    const smaller = weighed && result.size <= original.size;
    saved.textContent = weighed ? `${size(original.size)} → ${size(result.size)} · ${change(original.size, result.size)}` : '';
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
          if (alive) drawOptions();
        }
        const mode = arranging();
        const tried = await (arranging() ? call('image_stage', path, wanted) : call('trial', OPERATION, path, wanted));
        if (selected === path && !again && mode === arranging()) { result = tried; problem = ''; brush.settled(); }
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

  function touched() {
    clearTimeout(timer);
    timer = setTimeout(preview, 350);
  }

  function set(key, value, redraw = false) {
    options[key] = value;
    if (redraw) drawOptions();
    touched();
  }

  const base = { ...state.defaults[OPERATION], ...defaults() };
  const format = () => [[
    labelled('Save as', select(FORMATS.filter(([key]) => !state.missing.includes(key)), options.format, (value) => set('format', value, true))),
    LOSSY.includes(options.format) && slider('Quality', options, 'quality', [10, 100], set),
    options.format === 'png' && checkbox('Reduce to 256 colours (much smaller)', options.palette, (value) => set('palette', value)),
    ['jpg', 'bmp'].includes(options.format) && colorField('Colour behind transparent areas', options, 'background', set),
    options.format === 'ico' && hint('All usual sizes up to 256 pixels in one file. Transparent borders make the picture square.'),
    options.format === 'heic' && hint('Many programs outside of phones cannot open HEIC. JPG or WebP are safer for sharing.'),
    options.format === 'jxl' && hint('Only few programs can open JPEG XL so far. A quality of 100% is without any loss.'),
    original?.format === 'svg' && hint('This is a drawing without fixed pixels. It stays sharp in every size you choose.'),
    RAW.includes(original?.format) && hint('RAW photo, developed with the white balance of the camera.'),
    checkbox('Keep metadata (camera, date, location)', options.metadata, (value) => set('metadata', value))]];

  /** Another topic of options. */
  function turnTo(name) {
    const before = arranging();
    tile = name;
    protect.active = false;
    if (crop.active) crop.toggle(false);
    side = 'result';
    drawOptions();
    if (before !== arranging()) { result = null; preview(); }
    drawPreview();
  }

  function drawOptions() {
    engine.draw();
    const count = images().length;
    const { effects, background, frame } = effectTiles(options, set, protect);
    const name = FORMATS.find(([key]) => key === options.format)[1].split(' (')[0];
    panel.replaceChildren(...[
      tilePanel([{ id: 'format', icon: 'transform', name: 'Format', content: format }, sizeTile(options, set, canvas(options, set), CANVAS), cropTile(options, set, crop),
        colourTile(options, set, light(options, set), LIGHT), effects, background, frame,
        ...layerTiles(layers, (redraw) => { if (redraw) drawOptions(); touched(); })], { options, base, set, tile, show: turnTo }),
      arranging() && options.layers.length > 0 && count > 1 && hint('All added images get the same. Positions and sizes fit to every image.'),
      actions(button(`${count === 1 ? 'Save Image' : `Save ${count} Images`} as ${name}`, start, true)),
    ].filter(Boolean));
  }

  async function start() {
    const files = images().map((file) => file.path);
    if (await request('submit', OPERATION, files, options) !== undefined) {
      started(plural(files.length, 'image'));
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

  const workspace = h('section', { class: 'workspace grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
    h('div', { class: 'lg:col-span-7 flex flex-col gap-gutter-md min-w-0 lg:sticky lg:top-0' },
      h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' },
        h('div', { class: 'flex items-center justify-between gap-gutter-md' }, sides, facts),
        h('div', { class: 'stage relative checkered h-[400px] rounded-lg border border-dark-outline-variant/40 flex items-center justify-center overflow-hidden' }, picture, handles.layer, crop.layer, brush.layer, note),
        saved),
      h('div', { class: 'late card p-gutter-md' }, list)),
    panel);

  function draw() {
    const files = images();
    const total = files.reduce((sum, file) => sum + file.size, 0);
    title.replaceChildren(heading('Image Tools', files.length ? `${plural(files.length, 'image')} · ${size(total)}` : 'Edit, convert, compress, combine and split',
      files.length > 0 && button('Clear', () => removeFiles(files.map((file) => file.path))),
      !PHONE && button('Add Folder', browseFolder), button('Add Images', browseFiles, !files.length)),
    tabs(TABS, tab, (key) => {
      tab = key;
      side = 'result';
      result = null;
      problem = '';
      if (crop.active) crop.toggle(false);
      protect.active = false;
      draw();
      if (!VIEWS[tab] && images().length) choose(selected);
    }));
    leave();
    leave = () => {};
    if (!files.length) {
      selected = null;
      body.replaceChildren(empty('image', state.files.length ? 'None of the added files is a supported image.'
        : PHONE ? 'Add images with the button above.' : 'Drop images here or add them with the button above.'));
      return;
    }
    if (VIEWS[tab]) {
      body.replaceChildren();
      leave = VIEWS[tab](body, files) ?? (() => {});
      return;
    }
    if (!workspace.isConnected) body.replaceChildren(workspace);
    drawOptions();
    if (files.some((file) => file.path === selected) && original) drawList();
    else choose(files.some((file) => file.path === selected) ? selected : files[0].path);
  }

  root.append(title, engine.element, body);
  draw();
  const stop = listen((what) => { if (what === 'files') draw(); });
  return () => { alive = false; clearTimeout(timer); leave(); stop(); engine.stop(); };
}
