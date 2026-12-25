// GIF & Animation: where the frames come from. Every view ends in open(files, part, options).

import { call } from '../api.js';
import { button, checkbox, empty, h, heading, icon, plural, size } from '../dom.js';
import { number, tabs } from '../edits.js';
import { browseFiles, listen, state } from '../state.js';

const SHOWN = 60;
export const moving = () => state.files.filter((file) => file.animated || file.kind === 'video');
const stills = () => state.files.filter((file) => file.operations.includes('image.convert'));

function frame(picture, ...more) {
  return h('div', { class: 'card p-gutter-lg' }, h('div', { class: 'relative checkered h-[440px] rounded-lg flex items-center justify-center overflow-hidden' }, picture, ...more));
}

export function start(root, { go, open, pick }) {
  function draw() {
    const files = moving();
    const pictures = stills();
    const joinable = state.files.filter((file) => file.animated || file.operations.includes('image.convert')).length;
    const offer = (name, title, text, action, onclick) => h('section', { class: 'card p-gutter-lg flex items-center justify-between gap-gutter-md' },
      h('div', { class: 'flex items-center gap-gutter-md' }, icon(name, 'text-headline-lg status-accent-text'),
        h('div', {}, h('h2', { class: 'font-title text-title-md' }, title), h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, text))),
      button(action, onclick, true));
    const card = (file) => h('button', { type: 'button', class: 'card p-gutter-md flex items-center gap-gutter-md text-left hover:!border-status-downloading/60', title: file.path, onclick: () => pick(file) },
      icon(file.kind === 'video' ? 'movie' : file.animated ? 'gif_box' : 'image', 'text-headline-lg status-accent-text'),
      h('span', { class: 'flex-1 min-w-0' }, h('span', { class: 'font-title text-title-md block truncate' }, file.name),
        h('span', { class: 'caption' }, `${file.format.toUpperCase()} · ${size(file.size)}`)),
      h('span', { class: 'caption' }, file.kind === 'video' ? 'Choose part' : file.animated ? 'Edit' : 'Animate or cut'));
    const shown = [...files, ...pictures].slice(0, SHOWN);
    root.replaceChildren(
      heading('GIF & Animation', 'Create, edit, optimize and convert GIF, WebP, APNG, AVIF and video', button('Add Files', browseFiles, !shown.length)),
      pictures.length > 1 ? offer('animated_images', `Animation from ${pictures.length} images`, 'Every added image becomes one frame, in the order of the list.', 'Create', () => open(pictures)) : '',
      joinable > 1 ? offer('view_column', 'Side by side', 'Play several animations or images next to each other, below each other or as a grid.', 'Choose Files', () => go('join')) : '',
      shown.length ? h('section', { class: 'grid grid-cols-1 lg:grid-cols-2 gap-gutter-md' }, shown.map(card)) : empty('gif_box', 'Drop an animation, a video, or images here.'),
      files.length + pictures.length > SHOWN ? h('p', { class: 'caption' }, `and ${files.length + pictures.length - SHOWN} more`) : '');
  }
  draw();
  return listen((what) => { if (what === 'files') draw(); });
}

/** Files that play next to each other. */
export function join(root, { go, open }) {
  const usable = state.files.filter((file) => file.animated || file.operations.includes('image.convert')).slice(0, SHOWN);
  const chosen = []; // in the order in which they were chosen
  const options = { layout: 'row', gap: 0, equal: true };
  function draw() {
    root.replaceChildren(
      heading('Side by Side', 'Shorter animations repeat until the longest one ends', button('Back', () => go('start'))),
      h('section', { class: 'grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
        h('div', { class: 'card lg:col-span-8 p-gutter-md grid grid-cols-1 lg:grid-cols-2 gap-gutter-xs' }, usable.map((file) => {
          const place = chosen.indexOf(file);
          return h('button', { type: 'button', 'aria-pressed': String(place >= 0), title: file.path,
            class: `flex items-center gap-gutter-sm p-gutter-sm rounded-lg border text-left ${place >= 0 ? 'border-status-downloading/50 bg-dark-secondary-container/60' : 'border-transparent bg-dark-surface-container-low'}`,
            onclick: () => { if (place >= 0) chosen.splice(place, 1); else chosen.push(file); draw(); } },
          h('span', { class: 'font-mono text-mono-sm w-5 text-center status-accent-text' }, place >= 0 ? String(place + 1) : '·'),
          h('span', { class: 'flex-1 truncate text-body-sm' }, file.name), h('span', { class: 'caption' }, file.format.toUpperCase()));
        })),
        h('div', { class: 'card lg:col-span-4 p-gutter-lg flex flex-col gap-gutter-md' },
          tabs([['row', 'Side by side'], ['column', 'Below each other'], ['grid', 'Grid']], options.layout, (key) => { options.layout = key; draw(); }),
          number('Gap (px)', options, 'gap', (key, value) => { options[key] = value; }),
          checkbox('Same size for all (the smallest)', options.equal, (value) => { options.equal = value; }),
          h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, chosen.length < 2 ? 'Choose at least two files in the order you want.' : chosen.length > 16 ? 'At most 16 files are possible.' : `${chosen.length} files chosen`),
          chosen.length >= 2 && chosen.length <= 16 && button('Put Together', () => open([{ ...chosen[0], name: `${chosen.length} files side by side` }],
            { join: { ...options, files: chosen.map((file) => file.path) } }), true))));
  }
  draw();
}

/** A still image: bring it to life, or cut it up as a sprite sheet. */
export function still(root, { go, open, source }) {
  const grid = { by_size: false, x: 4, y: 4, left: 0, top: 0, gap_x: 0, gap_y: 0 };
  let cutting = false;
  let facts = null;
  const picture = h('img', { class: 'max-w-full max-h-full object-contain', alt: source.name, onload: () => lines() });
  const layer = h('div', { class: 'absolute pointer-events-none', hidden: true });
  const panel = h('div', { class: 'card lg:col-span-4 p-gutter-lg flex flex-col gap-gutter-md' });
  const note = h('p', { class: 'text-body-sm text-dark-on-surface-variant' });

  /** Where the tiles are, in pixels of the sheet. The same calculation as in core/frames.py. */
  function tiles() {
    const value = Object.fromEntries(Object.entries(grid).map(([key, entry]) => [key, Number(entry) || 0]));
    const [width, height] = [facts.width - value.left, facts.height - value.top];
    const columns = grid.by_size ? Math.floor((width + value.gap_x) / (value.x + value.gap_x)) : value.x;
    const rows = grid.by_size ? Math.floor((height + value.gap_y) / (value.y + value.gap_y)) : value.y;
    const w = grid.by_size ? value.x : Math.floor((width - (columns - 1) * value.gap_x) / columns);
    const t = grid.by_size ? value.y : Math.floor((height - (rows - 1) * value.gap_y) / rows);
    return { ...value, columns, rows, w, t, fits: columns > 0 && rows > 0 && w > 0 && t > 0 && columns * rows <= 3000 };
  }

  function lines() {
    layer.hidden = !cutting || !facts;
    if (layer.hidden) return;
    const found = tiles();
    note.textContent = found.fits ? `${plural(found.columns * found.rows, 'tile')} with ${found.w} × ${found.t} pixels` : 'These tiles do not fit into the picture.';
    Object.assign(layer.style, { left: `${picture.offsetLeft}px`, top: `${picture.offsetTop}px`, width: `${picture.offsetWidth}px`, height: `${picture.offsetHeight}px` });
    const boxes = [];
    for (let row = 0; found.fits && row < found.rows; row += 1) {
      for (let column = 0; column < found.columns; column += 1) {
        boxes.push(h('div', { class: 'absolute border border-status-downloading/80', style: `left:${(found.left + column * (found.w + found.gap_x)) / facts.width * 100}%;top:${(found.top + row * (found.t + found.gap_y)) / facts.height * 100}%;width:${found.w / facts.width * 100}%;height:${found.t / facts.height * 100}%` }));
      }
    }
    layer.replaceChildren(...boxes);
  }

  function draw() {
    const set = (key, value) => { grid[key] = value; lines(); };
    const pair = (...children) => h('div', { class: 'grid grid-cols-2 gap-gutter-sm' }, ...children);
    panel.replaceChildren(tabs([[false, 'Animate'], [true, 'Cut sprite sheet']], cutting, (value) => { cutting = value; draw(); lines(); }),
      ...(cutting ? [
        tabs([[false, 'Columns and rows'], [true, 'Tile size']], grid.by_size, (value) => {
          Object.assign(grid, { by_size: value, x: value ? 64 : 4, y: value ? 64 : 4 });
          draw();
          lines();
        }),
        pair(number(grid.by_size ? 'Width (px)' : 'Columns', grid, 'x', set), number(grid.by_size ? 'Height (px)' : 'Rows', grid, 'y', set)),
        pair(number('Skip left (px)', grid, 'left', set), number('Skip top (px)', grid, 'top', set)),
        pair(number('Gap across (px)', grid, 'gap_x', set), number('Gap down (px)', grid, 'gap_y', set)), note,
        button('Cut Into Frames', () => open([source], { grid: { ...grid } }), true),
      ] : [
        h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'The picture starts to move: waving, zooming, turning, scrolling and more. You can change everything in the editor.'),
        button('Animate This Image', () => open([source], {}, { motion: 'pulse' }), true),
        button('Use It as a Single Frame', () => open([source])),
      ]));
  }
  root.append(heading(source.name, 'Animate the image, or cut it into frames', button('Back', () => go('start'))),
    h('section', { class: 'grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' }, h('div', { class: 'lg:col-span-8' }, frame(picture, layer)), panel));
  draw();
  new ResizeObserver(lines).observe(picture);
  call('picture', source.path).then((loaded) => { facts = loaded; picture.src = loaded.url; }, (error) => panel.replaceChildren(h('p', { class: 'text-status-error' }, error.message)));
}

/** The part of a video that becomes frames. */
export function videoPart(root, { go, open, source }) {
  const part = { start: 0, end: 5, fps: 12 };
  const picture = h('img', { class: 'max-w-full max-h-full object-contain', alt: 'Video frame', hidden: true });
  const facts = h('p', { class: 'caption tabular-nums' });
  const controls = h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' }, h('p', { class: 'caption' }, 'Reading video…'));
  let alive = true;
  let wanted = null;
  let busy = false;

  async function still(position) {
    wanted = position;
    if (busy) return;
    busy = true;
    while (wanted !== null && alive) {
      const at = wanted;
      wanted = null;
      try {
        picture.src = await call('video_still', source.path, at);
        picture.hidden = false;
      } catch { /* there may be no picture at the very end */ }
    }
    busy = false;
  }

  function describe() {
    const length = part.end - part.start;
    facts.textContent = `${length.toFixed(2)} s · about ${Math.max(0, Math.round(length * part.fps))} frames`;
    facts.classList.toggle('text-status-paused', length * part.fps > 400);
  }

  function ready(info) {
    const end = Math.max(0.1, Math.floor(info.duration * 100) / 100);
    part.end = Math.min(5, end);
    const line = (text, key) => {
      const field = h('input', { type: 'number', step: 0.01, min: 0, max: end, class: 'field !w-28 tabular-nums', value: part[key], 'aria-label': `${text} in seconds`,
        onchange: () => update(Number(field.value)) });
      const range = h('input', { type: 'range', step: 0.01, min: 0, max: end, class: 'flex-1 accent-status-downloading', value: part[key], 'aria-label': text,
        oninput: () => update(Number(range.value)) });
      const update = (value) => {
        part[key] = Math.min(end, Math.max(0, value || 0));
        field.value = part[key];
        range.value = part[key];
        describe();
        still(key === 'end' ? Math.max(0, part.end - 0.05) : part.start);
      };
      return h('div', { class: 'flex items-center gap-gutter-md' }, h('span', { class: 'caption w-12' }, text), range, field);
    };
    controls.replaceChildren(line('Start', 'start'), line('End', 'end'),
      h('div', { class: 'flex flex-wrap items-center justify-between gap-gutter-md' },
        h('div', { class: 'flex items-center gap-gutter-md' }, h('span', { class: 'caption' }, 'Frames per second'),
          tabs([[8, '8'], [12, '12'], [15, '15'], [24, '24'], [30, '30']], part.fps, (fps) => {
            part.fps = fps;
            controls.querySelectorAll('.tab').forEach((tab) => tab.setAttribute('aria-pressed', String(tab.textContent === String(fps))));
            describe();
          })), facts),
      h('div', { class: 'flex justify-end' }, button('Load Frames', () => open([source], part), true)));
    describe();
    still(0);
  }

  root.append(heading(source.name, 'Choose the part to use', button('Back', () => { go('start'); })),
    frame(picture), controls);
  call('video_info', source.path).then((info) => alive && ready(info), (error) => {
    if (alive) controls.replaceChildren(h('p', { class: 'text-status-error' }, error.message));
  });
  return () => { alive = false; };
}
