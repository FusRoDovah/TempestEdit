// Controls for the changes that images and animations have in common (see operations/edits.py).

import { request } from './api.js';
import { button, checkbox, h, icon, iconButton, labelled, select } from './dom.js';

export const defaults = () => ({ crop: [0, 0, 1, 1], rotate: 0, flip_h: false, flip_v: false,
  resize: 'none', width: '', height: '', percent: 50,
  brightness: 100, contrast: 100, saturation: 100, filter: 'none', blur: 0, sharpen: 0,
  text: '', text_place: 'bottom', text_size: 10, text_color: '#ffffff' });

const RESIZE = [['none', 'Keep'], ['fit', 'Fit'], ['exact', 'Exact'], ['percent', 'Percent']];
const FILTERS = [['none', 'None'], ['grayscale', 'Grayscale'], ['sepia', 'Sepia'], ['invert', 'Inverted']];
const PLACES = [['top', 'Top'], ['middle', 'Middle'], ['bottom', 'Bottom']];
const RATIOS = [['', 'Free'], ['1', '1 : 1'], [String(16 / 9), '16 : 9'], [String(4 / 3), '4 : 3'], [String(9 / 16), '9 : 16']];
const opened = new Set(['Size']); // which groups are open, for both pages
let sought = ''; // the group that has to be scrolled into view as soon as it is there

export const unfold = (title) => opened.add(title);
/** Folds everything except for these groups, so that a chosen tool is the first thing to see. */
export const focus = (...titles) => { opened.clear(); titles.forEach(unfold); sought = titles.at(-1); };

/** A group that can be folded. `active` marks groups with changes. */
export function group(title, active, ...children) {
  const element = h('details', { class: 'scroll-mb-24 border-t border-dark-outline-variant/40 pt-gutter-sm', open: opened.has(title),
    ontoggle: () => { if (element.open) opened.add(title); else opened.delete(title); } },
  h('summary', { class: 'flex items-center justify-between cursor-pointer list-none' },
    h('span', { class: 'font-title text-title-md' }, title),
    h('span', { class: 'flex items-center gap-gutter-sm' },
      active && h('span', { 'data-changed': true, class: 'w-2 h-2 rounded-full bg-status-downloading', title: 'Changed' }),
      icon('expand_more', 'text-headline-md text-dark-on-surface-variant chevron'))),
  h('div', { class: 'flex flex-col gap-gutter-md py-gutter-sm' }, ...children));
  if (title === sought) {
    requestAnimationFrame(() => {
      if (title !== sought || !element.isConnected) return; // drawn again in the meantime
      sought = '';
      element.scrollIntoView({ block: 'nearest' });
    });
  }
  return element;
}

/** Groups that few people need, behind one line. */
export const moreGroup = (title, groups) => group(title, groups.some((entry) => entry.querySelector('[data-changed]')), ...groups);

export function slider(text, options, key, [min, max], set, unit = '%') {
  const caption = h('span', { class: 'caption' }, `${text}: ${options[key]}${unit}`);
  return h('label', { class: 'flex flex-col gap-gutter-xs' }, caption,
    h('input', { type: 'range', min, max, value: options[key], class: 'w-full accent-status-downloading',
      oninput: (event) => {
        caption.textContent = `${text}: ${event.target.value}${unit}`;
        set(key, Number(event.target.value));
      } }));
}

export const number = (text, options, key, set, hint = '') => labelled(text, h('input', { type: 'number', min: 0,
  class: 'field tabular-nums', placeholder: hint, value: options[key], oninput: (event) => set(key, event.target.value) }));

export const tabs = (choices, value, choose) => h('div', { class: 'flex flex-wrap gap-gutter-xs' },
  choices.map(([key, text]) => h('button', { type: 'button', class: 'tab', 'aria-pressed': String(value === key), onclick: () => choose(key) }, text)));

/** Many tabs in named groups: [[name, choices], …] */
export const tabGroups = (groups, value, choose) => h('div', { class: 'grid grid-cols-[auto_auto] justify-start gap-x-gutter-xl gap-y-gutter-sm' },
  groups.map(([name, choices]) => h('div', { class: 'flex flex-col gap-gutter-xs', role: 'group', 'aria-label': name },
    h('span', { class: 'text-label-sm text-dark-outline' }, name), tabs(choices, value, choose))));

export const colorField = (text, options, key, set) =>
  h('label', { class: 'flex items-center justify-between gap-gutter-md p-gutter-sm rounded-lg bg-dark-surface-container-low border border-dark-outline-variant/40' },
    h('span', { class: 'text-body-sm' }, text),
    h('input', { type: 'color', value: options[key], class: 'w-10 h-6 bg-transparent', oninput: (event) => set(key, event.target.value) }));

/** A row to choose one more file, for example a watermark. */
export function chooser(kind, options, key, changed) {
  const name = options[key].split(/[\\/]/).pop();
  return h('div', { class: 'flex items-center gap-gutter-sm' },
    button('Choose File', async () => {
      const path = await request('choose_one', kind);
      if (path) changed(key, path, true);
    }),
    h('span', { class: 'caption truncate flex-1', title: options[key] }, name || 'No file chosen'),
    name && iconButton('close', 'Remove', () => changed(key, '', true)));
}

/**
 * set(key, value, redraw) stores a value; redraw rebuilds the panel.
 * crop is the crop tool of the page.
 */
export function editGroups(options, set, crop) {
  const base = defaults();
  const differs = (...keys) => keys.some((key) => JSON.stringify(options[key]) !== JSON.stringify(base[key]));
  const fit = options.resize === 'fit';
  const tool = (name, label, onclick, style = '') => h('button', { type: 'button', class: 'btn btn-icon', title: label, 'aria-label': label, onclick },
    icon(name, `text-title-md ${style}`));
  return [
    group('Size', differs('resize'),
      tabs(RESIZE, options.resize, (key) => set('resize', key, true)),
      options.resize === 'percent' && number('Percent', options, 'percent', set),
      ['fit', 'exact'].includes(options.resize) && h('div', { class: 'grid grid-cols-2 gap-gutter-sm' },
        number(fit ? 'Max width (px)' : 'Width (px)', options, 'width', set, fit ? 'any' : ''),
        number(fit ? 'Max height (px)' : 'Height (px)', options, 'height', set, fit ? 'any' : '')),
      options.resize === 'exact' && 'exact_mode' in options && labelled('If the shape is different', select([['stretch', 'Stretch'], ['crop', 'Cut off what is too much'], ['pad', 'Add transparent edges']], options.exact_mode, (value) => set('exact_mode', value))),
      options.resize !== 'none' && 'sharp_pixels' in options && checkbox('Keep hard pixels (pixel art)', options.sharp_pixels, (value) => set('sharp_pixels', value))),
    group('Crop & Rotate', differs('crop', 'rotate', 'flip_h', 'flip_v') || Boolean(options.tilt),
      h('div', { class: 'flex flex-wrap items-center gap-gutter-sm' },
        button(crop.active ? 'Finish Crop' : 'Crop', () => crop.toggle(), crop.active),
        tool('rotate_left', 'Rotate left', () => set('rotate', (options.rotate + 270) % 360, true)),
        tool('rotate_right', 'Rotate right', () => set('rotate', (options.rotate + 90) % 360, true)),
        tool('flip', 'Flip left and right', () => set('flip_h', !options.flip_h, true)),
        tool('flip', 'Flip top and bottom', () => set('flip_v', !options.flip_v, true), 'rotate-90'),
        differs('crop', 'rotate', 'flip_h', 'flip_v') && button('Reset', () => {
          for (const key of ['crop', 'rotate', 'flip_h']) options[key] = base[key];
          set('flip_v', false, true);
          crop.draw();
        })),
      crop.active && labelled('Shape', select(RATIOS, crop.ratio, (value) => crop.setRatio(value))),
      crop.active && h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'Draw a box on the picture, move it, or pull its corners.'),
      'tilt' in options && slider('Any angle', options, 'tilt', [-180, 180], set, '°')),
    group('Colours', differs('brightness', 'contrast', 'saturation', 'filter', 'blur', 'sharpen'),
      slider('Brightness', options, 'brightness', [0, 300], set),
      slider('Contrast', options, 'contrast', [0, 300], set),
      slider('Saturation', options, 'saturation', [0, 300], set),
      labelled('Filter', select(FILTERS, options.filter, (value) => set('filter', value))),
      slider('Blur', options, 'blur', [0, 100], set),
      slider('Sharpen', options, 'sharpen', [0, 100], set),
      button('Reset', () => {
        for (const key of ['brightness', 'contrast', 'saturation', 'filter', 'blur']) options[key] = base[key];
        set('sharpen', 0, true);
      })),
    group('Text', Boolean(options.text),
      labelled('Text', h('textarea', { class: 'field', rows: 2, maxlength: 500, value: options.text, oninput: (event) => set('text', event.target.value) })),
      tabs(PLACES, options.text_place, (key) => set('text_place', key, true)),
      slider('Size', options, 'text_size', [2, 50], set),
      colorField('Colour', options, 'text_color', set)),
  ];
}

/**
 * The crop box on top of a picture. The page puts `layer` into the same positioned box as the
 * <img> or <video> `picture`. `options.crop` holds the result in parts of the picture.
 */
export function cropTool(picture, getOptions, changed) {
  const corner = (name, style) => h('span', { 'data-corner': name, class: `absolute w-3 h-3 rounded-full bg-status-downloading ${style}` });
  const box = h('div', { class: 'absolute border-2 border-status-downloading cursor-move', style: 'box-shadow: 0 0 0 9999px rgb(8 15 17 / 0.65)' },
    corner('lt', '-left-1.5 -top-1.5 cursor-nwse-resize'), corner('rt', '-right-1.5 -top-1.5 cursor-nesw-resize'),
    corner('lb', '-left-1.5 -bottom-1.5 cursor-nesw-resize'), corner('rb', '-right-1.5 -bottom-1.5 cursor-nwse-resize'));
  const layer = h('div', { class: 'absolute overflow-hidden cursor-crosshair touch-none', hidden: true }, box);
  const limit = (value, low = 0, high = 1) => Math.min(high, Math.max(low, value));

  const tool = {
    layer, // has to be placed next to the picture
    active: false,
    ratio: '',
    toggle(on = !tool.active) {
      tool.active = on;
      tool.draw();
      changed(false);
    },
    setRatio(value) {
      tool.ratio = value;
      if (value) { // the largest centred box of this shape
        const wanted = Number(value) * (picture.videoHeight ?? picture.naturalHeight) / (picture.videoWidth ?? picture.naturalWidth);
        const [w, t] = wanted > 1 ? [1, 1 / wanted] : [wanted, 1];
        getOptions().crop = [(1 - w) / 2, (1 - t) / 2, (1 + w) / 2, (1 + t) / 2];
      }
      tool.draw();
      changed(true);
    },
    draw() {
      layer.hidden = !tool.active || picture.hidden;
      if (layer.hidden) return;
      Object.assign(layer.style, { left: `${picture.offsetLeft}px`, top: `${picture.offsetTop}px`, width: `${picture.offsetWidth}px`, height: `${picture.offsetHeight}px` });
      const [left, top, right, bottom] = getOptions().crop;
      Object.assign(box.style, { left: `${left * 100}%`, top: `${top * 100}%`, width: `${(right - left) * 100}%`, height: `${(bottom - top) * 100}%` });
    },
  };

  layer.addEventListener('pointerdown', (event) => {
    const area = layer.getBoundingClientRect();
    const at = (e) => [limit((e.clientX - area.left) / area.width), limit((e.clientY - area.top) / area.height)];
    const start = at(event);
    const before = getOptions().crop;
    const name = event.target.dataset.corner;
    const moving = event.target === box;
    // The corner that stays where it is
    const fixed = name ? [name[0] === 'l' ? before[2] : before[0], name[1] === 't' ? before[3] : before[1]] : start;

    const move = (e) => {
      const [x, y] = at(e);
      if (moving) {
        const dx = limit(x - start[0], -before[0], 1 - before[2]);
        const dy = limit(y - start[1], -before[1], 1 - before[3]);
        getOptions().crop = [before[0] + dx, before[1] + dy, before[2] + dx, before[3] + dy];
      } else {
        let w = Math.abs(x - fixed[0]);
        let t = Math.abs(y - fixed[1]);
        const right = x >= fixed[0];
        const down = y >= fixed[1];
        if (tool.ratio) {
          const shape = Number(tool.ratio) * area.height / area.width; // width / height in parts
          w = Math.min(Math.max(w, t * shape), right ? 1 - fixed[0] : fixed[0], (down ? 1 - fixed[1] : fixed[1]) * shape);
          t = w / shape;
        }
        if (w < 0.01 || t < 0.01) return;
        getOptions().crop = [right ? fixed[0] : fixed[0] - w, down ? fixed[1] : fixed[1] - t, right ? fixed[0] + w : fixed[0], down ? fixed[1] + t : fixed[1]];
      }
      tool.draw();
    };
    const end = () => {
      layer.removeEventListener('pointermove', move);
      changed(true);
    };
    layer.setPointerCapture(event.pointerId);
    layer.addEventListener('pointermove', move);
    layer.addEventListener('pointerup', end, { once: true });
    event.preventDefault();
  });
  new ResizeObserver(() => tool.draw()).observe(picture);
  return tool;
}
