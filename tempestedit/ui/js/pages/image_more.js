// Image Tools: combine several images, split one, and see or change metadata and colours.

import { call, copyText, request, started, toast } from '../api.js';
import { button, checkbox, h, icon, iconButton, labelled, plural, select, size, touch } from '../dom.js';
import { number, slider, tabs } from '../edits.js';
import { maybeColor } from '../effects.js';
import { hsl, tiles } from '../picture.js';
import { removeFiles } from '../state.js';

const FORMATS = [['png', 'PNG (lossless)'], ['jpg', 'JPG (compatible)'], ['webp', 'WebP (small, modern)'], ['avif', 'AVIF (smallest, slower)'],
  ['heic', 'HEIC (iPhone, small)'], ['jxl', 'JPEG XL (small, new)'], ['tiff', 'TIFF (lossless)'], ['bmp', 'BMP (uncompressed)']];
const LOSSY = ['webp', 'jpg', 'avif', 'heic', 'jxl'];
const SHOWN = 200;

// Kept while the program runs, so switching pages loses nothing.
const joined = { files: [], left: new Set(), options: { layout: 'collage', equal: true, gap: 0, margin: 0, columns: 0, rows: 0, shape: 'first', fit: 'fill', corners: 0, width: '', background: '', format: 'png', quality: 85 } };
const cut = { mode: 'parts', columns: 2, rows: 2, width: 500, height: 500, format: 'png', quality: 85 };
const typed = new Map(); // path -> metadata that was typed in
const picked = []; // colours, the newest first
let selected = null;

const note = (text, style = 'text-dark-on-surface-variant') => h('p', { class: `text-body-sm ${style}` }, text);
const whole = (options, key, set, least = 0) => (name, value) => set(key, value === '' ? least : Math.max(least, Math.round(Number(value)) || least));
const saveAs = (options, set) => [labelled('Save as', select(FORMATS.filter(([key]) => !state.missing.includes(key)), options.format, (value) => set('format', value, true))),
  LOSSY.includes(options.format) && slider('Quality', options, 'quality', [10, 100], set)];

const frame = (...children) => h('div', { class: 'stage relative checkered h-[480px] rounded-lg border border-dark-outline-variant/40 flex items-center justify-center overflow-hidden' }, ...children);
const layout = (left, panel) => h('section', { class: 'workspace grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' }, h('div', { class: 'lg:col-span-7 flex flex-col gap-gutter-md min-w-0' }, ...left), panel);
const sidePanel = () => h('div', { class: 'card lg:col-span-5 p-gutter-lg flex flex-col gap-gutter-md' });

/** The list of files, to choose the one that is shown. */
function fileList(files, choose) {
  if (!files.some((file) => file.path === selected)) selected = files[0].path;
  return h('div', { class: 'late card p-gutter-md flex flex-col gap-gutter-xs max-h-64 overflow-y-auto' }, files.slice(0, SHOWN).map((file) =>
    h('div', { class: `flex items-center gap-gutter-sm px-gutter-sm rounded-lg border ${file.path === selected ? 'border-status-downloading/50 bg-dark-secondary-container/60' : 'border-transparent bg-dark-surface-container-low'}` },
      h('button', { type: 'button', class: 'flex-1 min-w-0 flex items-center gap-gutter-sm py-gutter-sm text-left', title: file.path, onclick: () => { selected = file.path; choose(); } },
        icon('image', 'text-headline-md text-dark-outline'), h('span', { class: 'flex-1 truncate text-body-sm' }, file.name), h('span', { class: 'caption tabular-nums' }, size(file.size))),
      iconButton('close', `Remove ${file.name}`, () => removeFiles([file.path])))));
}

// Combine ----------------------------------------------------------------

const LAYOUTS = [['collage', 'Collage'], ['row', 'Side by side'], ['column', 'Below each other'], ['grid', 'Grid']];
const SHAPES = [['first', 'Like the first image'], ['1:1', 'Square'], ['4:3', '4 : 3'], ['3:4', '3 : 4'], ['3:2', '3 : 2'], ['2:3', '2 : 3'], ['16:9', '16 : 9']];
const MOST = 100;

export function combine(root, files) {
  const { options, left } = joined;
  const known = new Map(files.map((file) => [file.path, file]));
  joined.files = joined.files.filter((path) => known.has(path));
  for (const path of known.keys()) if (!joined.files.includes(path) && !left.has(path) && joined.files.length < MOST) joined.files.push(path);
  for (const path of left) if (!known.has(path)) left.delete(path);

  let alive = true;
  let busy = false;
  let again = false;
  let timer = 0;
  const picture = h('img', { class: 'max-w-full max-h-full object-contain', alt: 'Preview', hidden: true });
  const problem = h('p', { class: 'text-body-md text-dark-on-surface-variant text-center px-gutter-lg' });
  const facts = h('span', { class: 'caption tabular-nums' });
  const order = h('div', { class: 'card p-gutter-md flex flex-col gap-gutter-xs max-h-72 overflow-y-auto' });
  const panel = sidePanel();

  /** Only one preview at a time; the last change wins. */
  async function preview() {
    if (busy) { again = true; return; }
    busy = true;
    do {
      again = false;
      problem.textContent = joined.files.length < 2 ? 'Choose at least two images.' : 'Creating preview…';
      problem.hidden = !picture.hidden && joined.files.length > 1;
      picture.hidden = picture.hidden || joined.files.length < 2;
      if (joined.files.length < 2) { facts.textContent = ''; break; }
      try {
        const shown = await call('image_joined', { ...options, files: [...joined.files] });
        if (!alive) return;
        if (again) continue;
        picture.src = shown.url;
        picture.hidden = false;
        problem.hidden = true;
        facts.textContent = `${shown.width} × ${shown.height}`;
      } catch (error) {
        if (!alive) return;
        picture.hidden = true;
        problem.hidden = false;
        problem.textContent = error.message;
        facts.textContent = '';
      }
    } while (again);
    busy = false;
  }

  const set = (key, value, redraw = false) => {
    options[key] = value;
    if (redraw) drawPanel();
    clearTimeout(timer);
    if (!['format', 'quality'].includes(key)) timer = setTimeout(preview, 300);
  };

  function changedOrder() {
    drawOrder();
    drawPanel();
    preview();
  }

  function drawOrder() {
    const { files: chosen } = joined;
    const move = (index, step) => () => {
      chosen.splice(index + step, 0, ...chosen.splice(index, 1));
      changedOrder();
    };
    const style = 'flex items-center gap-gutter-sm px-gutter-sm rounded-lg';
    order.replaceChildren(
      ...chosen.map((path, index) => h('div', { class: `${style} bg-dark-surface-container-low` },
        h('span', { class: 'font-mono text-mono-sm w-6 text-center status-accent-text' }, String(index + 1)), h('span', { class: 'flex-1 truncate text-body-sm', title: path }, known.get(path).name),
        index > 0 && iconButton('arrow_upward', 'Further to the front', move(index, -1)),
        index < chosen.length - 1 && iconButton('arrow_downward', 'Further back', move(index, 1)),
        iconButton('close', 'Leave out', () => { left.add(path); chosen.splice(index, 1); changedOrder(); }))),
      ...[...known.values()].filter((file) => !chosen.includes(file.path)).map((file) => h('button', { type: 'button', class: `${style} py-gutter-sm text-left opacity-60 hover:opacity-100`, title: 'Use this image',
        onclick: () => { if (chosen.length >= MOST) { toast(`At most ${MOST} images are possible`, true); return; } left.delete(file.path); chosen.push(file.path); changedOrder(); } },
      h('span', { class: 'w-6 text-center' }, '·'), h('span', { class: 'flex-1 truncate text-body-sm' }, file.name), h('span', { class: 'caption' }, 'left out'))));
  }

  async function save() {
    if (await request('submit', 'image.join', [joined.files[0]], { ...options, files: [...joined.files] }) !== undefined) started('the image');
  }

  function drawPanel() {
    const { layout: kind } = options;
    const pair = (...children) => h('div', { class: 'grid grid-cols-2 gap-gutter-sm' }, ...children);
    const count = (text, key, hint) => labelled(text, h('input', { type: 'number', min: 0, max: MOST, class: 'field tabular-nums', placeholder: hint, value: options[key] || '', oninput: (event) => whole(options, key, set)(key, event.target.value) }));
    panel.replaceChildren(...[
      tabs(LAYOUTS, kind, (key) => set('layout', key, true)),
      kind === 'collage' && note('The images fill rows of the same width. Nothing is cut off.'),
      kind === 'collage' && count('Rows', 'rows', 'automatic'),
      ['row', 'column'].includes(kind) && checkbox(kind === 'row' ? 'Same height for all' : 'Same width for all', options.equal, (value) => set('equal', value)),
      kind === 'grid' && pair(count('Columns', 'columns', 'automatic'), labelled('Shape of the fields', select(SHAPES, options.shape, (value) => set('shape', value)))),
      kind === 'grid' && tabs([['fill', 'Fill the fields'], ['whole', 'Show whole images']], options.fit, (key) => set('fit', key, true)),
      pair(number('Gap (px)', options, 'gap', whole(options, 'gap', set)), number('Outer margin (px)', options, 'margin', whole(options, 'margin', set))),
      slider('Round corners', options, 'corners', [0, 50], set),
      maybeColor('Colour behind the images (otherwise transparent)', options, 'background', set),
      number('Width of the result (px)', options, 'width', set, 'automatic'),
      ...saveAs(options, set),
      !options.background && ['jpg', 'bmp'].includes(options.format) && note('This format has no transparency. Empty places become white.'),
      h('button', { type: 'button', class: 'btn btn-primary w-full', disabled: joined.files.length < 2, onclick: save }, `Combine ${plural(joined.files.length, 'Image')}`),
    ].filter(Boolean));
  }

  root.append(layout([h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' }, h('div', { class: 'flex justify-between' }, h('span', { class: 'caption' }, 'Preview'), facts), frame(picture, problem)), order], panel));
  changedOrder();
  return () => { alive = false; clearTimeout(timer); };
}

// Split --------------------------------------------------------------------

export function split(root, files) {
  let alive = true;
  let original = null;
  const picture = h('img', { class: 'max-w-full max-h-full object-contain', alt: 'Image', onload: () => drawLines() });
  const lines = h('div', { class: 'absolute pointer-events-none', hidden: true });
  const facts = h('span', { class: 'caption tabular-nums' });
  const summary = note('');
  const panel = sidePanel();
  const list = h('div', { class: 'contents' });

  function drawLines() {
    lines.hidden = !original;
    if (!original) return;
    const { across, down, count } = tiles(cut, original.width, original.height);
    Object.assign(lines.style, { left: `${picture.offsetLeft}px`, top: `${picture.offsetTop}px`, width: `${picture.offsetWidth}px`, height: `${picture.offsetHeight}px` });
    const line = (style) => h('div', { class: 'absolute bg-status-downloading', style });
    const many = across.length + down.length > 400;
    lines.replaceChildren(...(many ? [] : [...across.slice(1, -1).map((at) => line(`left: ${(100 * at) / original.width}%; top: 0; width: 1px; height: 100%`)),
      ...down.slice(1, -1).map((at) => line(`top: ${(100 * at) / original.height}%; left: 0; height: 1px; width: 100%`))]));
    summary.textContent = `${plural(count, 'file')}, each about ${across[1]} × ${down[1]} pixels. They are saved in a folder of their own.`;
  }

  async function load() {
    list.replaceChildren(fileList(files, load));
    const path = selected;
    const found = await request('picture', path);
    if (!alive || path !== selected || !found) return;
    original = found;
    facts.textContent = `${found.width} × ${found.height}`;
    if (picture.src === found.url) drawLines();
    else picture.src = found.url;
  }

  const set = (key, value, redraw = false) => {
    cut[key] = value;
    if (redraw) drawPanel();
    drawLines();
  };

  async function start(paths) {
    if (await request('submit', 'image.split', paths, { ...cut }) !== undefined) started(plural(paths.length, 'image'));
  }

  function drawPanel() {
    const field = (text, key) => number(text, cut, key, (name, value) => whole(cut, key, set, 1)(key, value));
    panel.replaceChildren(...[
      tabs([['parts', 'Equal parts'], ['size', 'Fixed size']], cut.mode, (key) => set('mode', key, true)),
      h('div', { class: 'grid grid-cols-2 gap-gutter-sm' }, ...(cut.mode === 'parts' ? [field('Columns', 'columns'), field('Rows', 'rows')] : [field('Width (px)', 'width'), field('Height (px)', 'height')])),
      cut.mode === 'size' && note('The last parts are smaller if the image does not divide evenly.'),
      summary,
      ...saveAs(cut, set),
      button('Split Image', () => start([selected]), true),
      files.length > 1 && button(`Same for All ${files.length} Images`, () => start(files.map((file) => file.path))),
    ].filter(Boolean));
  }

  root.append(layout([h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' }, h('div', { class: 'flex justify-between' }, h('span', { class: 'caption' }, 'Where it is cut'), facts), frame(picture, lines)), list], panel));
  const sizes = new ResizeObserver(drawLines);
  sizes.observe(picture);
  drawPanel();
  load();
  return () => { alive = false; sizes.disconnect(); };
}

// Metadata and colours --------------------------------------------------------

const FIELDS = [['title', 'Description'], ['author', 'Author'], ['copyright', 'Copyright']];
const forInput = (date) => date.replace(/^(\d{4}):(\d\d):(\d\d) /, '$1-$2-$3T');

export function details(root, files) {
  let alive = true;
  let found = null;
  const picture = h('img', { class: 'max-w-full max-h-full object-contain cursor-crosshair', alt: 'Image', title: 'Click to pick a colour', hidden: true, onclick: pick });
  const colors = h('div', { class: 'flex flex-col gap-gutter-md' });
  const panel = sidePanel();
  const list = h('div', { class: 'contents' });

  async function pick(event) {
    const area = picture.getBoundingClientRect();
    const color = await request('image_color', selected, (event.clientX - area.left) / area.width, (event.clientY - area.top) / area.height);
    if (!alive || !color) return;
    if (picked[0] !== color) picked.unshift(color);
    picked.length = Math.min(picked.length, 6);
    drawColors();
  }

  const swatch = (color, style) => h('span', { class: `rounded-lg border border-dark-outline-variant/60 ${style}`, style: `background: ${color}` });

  function drawColors() {
    const row = (color) => {
      const [red, green, blue, alpha] = color.match(/[0-9a-f]{2}/g).map((part) => parseInt(part, 16));
      const value = (text) => h('button', { type: 'button', class: 'font-mono text-mono-sm hover:text-status-downloading', title: 'Copy', onclick: () => copyText(text) }, text);
      return h('div', { class: 'flex flex-wrap items-center gap-gutter-md' }, swatch(color, 'w-8 h-8'), value(color.slice(0, 7)), value(`rgb(${red}, ${green}, ${blue})`), value(hsl(red, green, blue)),
        alpha !== undefined && h('span', { class: 'caption' }, `${Math.round(alpha / 2.55)}% opaque`));
    };
    colors.replaceChildren(...[
      h('span', { class: 'caption' }, 'Picked colours'),
      picked.length ? h('div', { class: 'flex flex-col gap-gutter-xs' }, picked.map(row)) : note(touch('Click on the picture to pick a colour. A click on its value copies it.')),
      found?.colors.length > 0 && h('span', { class: 'caption' }, 'Main colours'),
      found?.colors.length > 0 && h('div', { class: 'flex flex-wrap gap-gutter-sm' }, found.colors.map(([color, part]) =>
        h('button', { type: 'button', class: 'flex flex-col items-center gap-gutter-xs', title: `Copy ${color}`, onclick: () => copyText(color) }, swatch(color, 'w-12 h-8'), h('span', { class: 'font-mono text-[11px]' }, color), h('span', { class: 'caption' }, part ? `${part}%` : '< 1%')))),
    ].filter(Boolean));
  }

  async function save(mode, paths = [selected]) {
    if (await request('submit', 'image.info', paths, { mode, changes: mode === 'edit' ? typed.get(selected) : {} }) !== undefined) started(plural(paths.length, 'image'));
  }

  function drawPanel() {
    if (!found) { panel.replaceChildren(note('Reading…')); return; }
    const row = ([name, value]) => h('div', { class: 'flex justify-between gap-gutter-md text-body-sm' }, h('span', { class: 'text-dark-on-surface-variant shrink-0' }, name), h('span', { class: 'text-right break-words min-w-0' }, value));
    const changes = typed.get(selected) ?? {};
    const path = selected;
    const enter = (key) => (event) => {
      const value = event.target.value;
      const next = { ...typed.get(path), [key]: value };
      if (value === (key === 'date' ? forInput(found.fields.date) : found.fields[key])) delete next[key];
      typed.set(path, next);
      submit.disabled = !Object.keys(next).length;
    };
    const submit = h('button', { type: 'button', class: 'btn btn-primary w-full', disabled: !Object.keys(changes).length, onclick: () => save('edit') }, 'Save Changes');
    const others = files.filter((file) => file.operations.includes('image.info')).map((file) => file.path);
    const file = files.find((entry) => entry.path === selected);
    panel.replaceChildren(...[
      h('div', { class: 'flex flex-col gap-gutter-xs' }, [['Format', found.format.toUpperCase()], ['File size', size(file.size)], ...found.rows, ...found.camera,
        found.place && ['Location', `${found.place[0].toFixed(5)}, ${found.place[1].toFixed(5)}`], ['Metadata', found.kinds.join(', ') || 'none']].filter(Boolean).map(row)),
      found.mislabeled && note(`The ending of the name does not fit. This is a ${found.format.toUpperCase()} file.`, 'text-status-paused'),
      found.place && h('div', { class: 'flex flex-col items-start gap-gutter-sm' }, note('This image tells where it was taken.', 'text-status-paused'), button('Copy Location', () => copyText(found.place.join(', ')))),
      ...found.texts.map(([name, value]) => h('details', {}, h('summary', { class: 'caption cursor-pointer' }, name.toUpperCase()), h('p', { class: 'text-body-sm whitespace-pre-wrap break-words max-h-40 overflow-y-auto' }, value))),
      ...(found.editable ? [
        ...FIELDS.map(([key, text]) => labelled(text, h('input', { type: 'text', class: 'field', maxlength: 2000, value: changes[key] ?? found.fields[key], oninput: enter(key) }))),
        labelled('Date taken', h('input', { type: 'datetime-local', step: 1, class: 'field', value: changes.date ?? forInput(found.fields.date), oninput: enter('date') })),
        submit,
        found.place && button('Remove Only the Location', () => save('place')),
        button('Remove All Metadata', () => save('remove')),
        note('The picture itself is not saved again, so it loses no quality. Colour profiles stay, because colours would change without them.'),
      ] : [note(`The metadata of ${found.format.toUpperCase()} files can only be read here. To remove them, save the image under Edit without “Keep metadata”.`)]),
      others.length > 1 && button(`Remove All Metadata From ${others.length} Images`, () => save('remove', others)),
    ].filter(Boolean));
  }

  async function load() {
    list.replaceChildren(fileList(files, load));
    const path = selected;
    found = null;
    picture.hidden = true;
    drawPanel();
    drawColors();
    try {
      const result = await call('image_details', path);
      if (!alive || path !== selected) return;
      found = result;
      picture.src = found.url;
      picture.hidden = false;
      drawPanel();
      drawColors();
    } catch (error) {
      if (alive && path === selected) panel.replaceChildren(note(error.message, 'text-status-error'));
    }
  }

  root.append(layout([h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' }, frame(picture), colors), list], panel));
  load();
  return () => { alive = false; };
}
