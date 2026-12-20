// Texts, images and hidden areas on top of an animation (see operations/layers.py):
// their controls, and handles to move them on the picture.

import { button, checkbox, h, icon, iconButton, labelled, select } from './dom.js';
import { chooser, colorField, slider, tabs } from './edits.js';
import { fontField, maybeColor } from './effects.js';
import { request } from './api.js';

const MOVES = [['none', 'Stay'], ['left', 'Run to the left'], ['right', 'Run to the right'], ['up', 'Run upwards'], ['down', 'Run downwards'],
  ['type', 'Typewriter'], ['fade', 'Fade in and out'], ['blink', 'Blink']];
const METHODS = [['pixelate', 'Pixelate'], ['blur', 'Blur'], ['solid', 'Cover'], ['erase', 'Erase'], ['remove', 'Remove with AI']];
const TEXT = { kind: 'text', text: 'Text', font: '', size: 12, x: 0.5, y: 0.85, color: '#ffffff', outline: 30, outline_color: '#000000',
  back: '', angle: 0, opacity: 100, move: 'none', first: 1, last: 0 };
const IMAGE = { kind: 'image', path: '', x: 0.5, y: 0.5, size: 30, opacity: 100, angle: 0, repeat: true, first: 1, last: 0 };
const AREA = { kind: 'area', method: 'pixelate', box: [0.3, 0.3, 0.7, 0.7], strength: 30, color: '#000000', first: 1, last: 0 };
const PAINT = { kind: 'paint', method: 'remove', strokes: [], strength: 30, color: '#000000', first: 1, last: 0 };
const ICONS = { paint: 'brush', text: 'text_fields', image: 'image', area: 'visibility_off' };
const limit = (value, low, high) => Math.min(high, Math.max(low, value));

function title(layer) {
  if (layer.kind === 'text') return layer.text.trim() || 'Empty text';
  if (layer.kind === 'image') return layer.path.split(/[\\/]/).pop();
  if (layer.method === 'remove') return 'Removed object';
  return `${METHODS.find(([key]) => key === layer.method)[1]} ${layer.kind === 'paint' ? 'what is painted' : 'area'}`;
}

/**
 * The list of layers and the controls of the selected one.
 * model: { layers, selected, frames, selection() -> [first, last] or null }; changed(redraw) after every change.
 * A still image has model.still, and no controls for time. model.brush is the tool for painted areas.
 */
export function layerPanel(model, changed) {
  const { layers } = model;
  const current = layers[model.selected];
  const add = (layer) => {
    layers.push(structuredClone(layer));
    model.selected = layers.length - 1;
    changed(true);
  };
  const set = (key, value, redraw = false) => {
    current[key] = value;
    changed(redraw);
  };
  const range = (text, key, hint) => labelled(text, h('input', { type: 'number', min: 1, max: model.frames, class: 'field tabular-nums', placeholder: hint,
    value: current[key] || '', onchange: (event) => set(key, limit(Math.round(Number(event.target.value)) || (key === 'first' ? 1 : 0), 0, model.frames)) }));

  const row = (layer, index) => h('div', { class: `flex items-center gap-gutter-xs pl-gutter-sm rounded-lg border ${index === model.selected ? 'border-status-downloading/50 bg-dark-secondary-container/60' : 'border-transparent bg-dark-surface-container-low'}` },
    h('button', { type: 'button', class: 'flex-1 min-w-0 flex items-center gap-gutter-sm py-gutter-sm text-left', onclick: () => { model.selected = index; changed(true); } },
      icon(ICONS[layer.kind], 'text-title-md text-dark-outline'), h('span', { class: 'truncate text-body-sm' }, title(layer))),
    index < layers.length - 1 && iconButton('arrow_upward', 'Bring to the front', () => {
      layers.push(...layers.splice(index, 1));
      model.selected = layers.length - 1;
      changed(true);
    }),
    iconButton('close', 'Remove layer', () => {
      layers.splice(index, 1);
      model.selected = Math.min(model.selected, layers.length - 1);
      changed(true);
    }));

  const common = current && !model.still ? [
    h('div', { class: 'grid grid-cols-2 gap-gutter-sm' }, range('FROM FRAME', 'first', '1'), range('TO FRAME', 'last', 'last')),
    model.selection() && button('Use Selected Frames', () => {
      [current.first, current.last] = model.selection();
      changed(true);
    })] : [];
  const free = () => [slider('SIZE', current, 'size', current.kind === 'text' ? [2, 100] : [1, 200], set),
    slider('ANGLE', current, 'angle', [-180, 180], set, '°'), slider('OPACITY', current, 'opacity', [1, 100], set)];
  const controls = {
    text: () => [
      labelled('TEXT', h('textarea', { class: 'field', rows: 2, maxlength: 500, 'aria-label': 'Layer text', value: current.text, oninput: (event) => set('text', event.target.value) })),
      !model.still && h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'These are replaced: {seconds} {time} {left} {frame} {frames}'),
      fontField(current, 'font', set),
      !model.still && labelled('MOVEMENT', select(MOVES, current.move, (value) => set('move', value))),
      ...free(),
      colorField('Colour', current, 'color', set),
      slider('OUTLINE', current, 'outline', [0, 100], set),
      colorField('Outline colour', current, 'outline_color', set),
      maybeColor('Box behind the text', current, 'back', set, '#000000')],
    image: () => [chooser('image', current, 'path', (key, path) => { if (path) set(key, path, true); }), ...free(),
      !model.still && checkbox('Repeat a shorter animation', current.repeat, (value) => set('repeat', value))],
    area: () => [current.kind === 'paint' && h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'Paint over it in the picture, a little beyond its edges and shadows.'),
      ...(current.kind === 'paint' ? model.brush.controls() : []),
      tabs(METHODS, current.method, (key) => set('method', key, true)),
      current.method === 'remove' && h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'The AI invents what could be behind it. It runs on this computer and needs some seconds for every picture.'),
      current.method === 'erase' && h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'Fills the area from its surroundings. Works best on even backgrounds.'),
      ['pixelate', 'blur'].includes(current.method) && slider('STRENGTH', current, 'strength', [1, 100], set),
      current.method === 'solid' && colorField('Colour', current, 'color', set)],
  };
  controls.paint = controls.area;
  return [
    h('div', { class: 'grid grid-cols-2 gap-gutter-xs' },
      button('Add Text', () => add({ ...TEXT, y: layers.some((layer) => layer.kind === 'text') ? 0.5 : 0.85 })),
      !model.still && button('Add Counter', () => add({ ...TEXT, text: '{seconds} s', x: 0.85, y: 0.1, size: 10 })),
      button('Add Image', async () => {
        const path = await request('choose_one', 'image');
        if (path) add({ ...IMAGE, path });
      }),
      button('Hide an Area', () => add(AREA)), button('Remove an Object', () => add(PAINT))),
    layers.length ? h('div', { class: 'flex flex-col gap-gutter-xs' }, layers.map(row))
      : h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, model.still ? 'Put texts, logos and other pictures on top, or hide parts of the picture. Everything can be moved with the mouse.'
        : 'Put texts, counters, images or other animations on top, or hide parts of the picture. Everything can be moved with the mouse.'),
    ...(current ? [...controls[current.kind]().flat(), ...common] : []),
  ].filter(Boolean);
}

/** Handles on top of `picture`. `layer` goes into the same positioned box. */
export function layerTool(picture, model, changed) {
  const layer = h('div', { class: 'absolute touch-none', hidden: true });
  let dragging = false;
  let boxes = [];

  function place(element, [left, top, right, bottom]) {
    Object.assign(element.style, { left: `${left * 100}%`, top: `${top * 100}%`, width: `${(right - left) * 100}%`, height: `${(bottom - top) * 100}%` });
  }

  const corner = (name, style) => h('span', { 'data-corner': name, class: `absolute w-3 h-3 rounded-full bg-status-downloading ${style}` });

  const tool = {
    layer,
    draw(fresh = boxes) {
      boxes = fresh;
      if (dragging) return;
      layer.hidden = !boxes.some(Boolean) || picture.hidden;
      if (layer.hidden) return;
      Object.assign(layer.style, { left: `${picture.offsetLeft}px`, top: `${picture.offsetTop}px`, width: `${picture.offsetWidth}px`, height: `${picture.offsetHeight}px` });
      layer.replaceChildren(...boxes.map((box, index) => {
        if (!box || !model.layers[index]) return '';
        const chosen = index === model.selected;
        const element = h('div', { class: `absolute cursor-move border ${chosen ? 'border-status-downloading' : 'border-dashed border-dark-outline hover:border-status-downloading'}`, 'data-layer': index },
          ...(chosen ? [corner('lt', '-left-1.5 -top-1.5 cursor-nwse-resize'), corner('rt', '-right-1.5 -top-1.5 cursor-nesw-resize'),
            corner('lb', '-left-1.5 -bottom-1.5 cursor-nesw-resize'), corner('rb', '-right-1.5 -bottom-1.5 cursor-nwse-resize')] : []));
        place(element, box);
        return element;
      }));
    },
  };

  layer.addEventListener('pointerdown', (event) => {
    const element = event.target.closest('[data-layer]');
    if (!element) return;
    const index = Number(element.dataset.layer);
    const item = model.layers[index];
    const { corner: name } = event.target.dataset;
    const area = layer.getBoundingClientRect();
    const at = (e) => [(e.clientX - area.left) / area.width, (e.clientY - area.top) / area.height];
    const start = at(event);
    const before = structuredClone(item);
    const box = boxes[index];
    const middle = [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2];
    const distance = ([x, y]) => Math.hypot((x - middle[0]) * area.width, (y - middle[1]) * area.height);
    let moved = false;
    dragging = true;

    const move = (e) => {
      const [x, y] = at(e);
      const [dx, dy] = [x - start[0], y - start[1]];
      if (!moved && Math.hypot(dx * area.width, dy * area.height) < 3) return;
      moved = true;
      let shown;
      if (item.kind === 'area') {
        const [l, t, r, b] = before.box;
        if (name) {
          const xs = [name[0] === 'l' ? r : l, limit(x, 0, 1)].sort((a, c) => a - c);
          const ys = [name[1] === 't' ? b : t, limit(y, 0, 1)].sort((a, c) => a - c);
          if (xs[1] - xs[0] < 0.01 || ys[1] - ys[0] < 0.01) return;
          item.box = [xs[0], ys[0], xs[1], ys[1]];
        } else {
          const mx = limit(dx, -l, 1 - r);
          const my = limit(dy, -t, 1 - b);
          item.box = [l + mx, t + my, r + mx, b + my];
        }
        shown = item.box;
      } else if (name) {
        item.size = Math.round(limit(before.size * distance([x, y]) / Math.max(1, distance(start)), 1, item.kind === 'text' ? 100 : 400));
        const factor = item.size / before.size;
        shown = [0, 1, 2, 3].map((side) => middle[side % 2] + (box[side] - middle[side % 2]) * factor);
      } else {
        item.x = limit(before.x + dx, -0.5, 1.5);
        item.y = limit(before.y + dy, -0.5, 1.5);
        shown = box.map((value, side) => value + (side % 2 ? item.y - before.y : item.x - before.x));
      }
      place(element, shown);
      changed(false);
    };
    const end = () => {
      layer.removeEventListener('pointermove', move);
      layer.removeEventListener('pointerup', end);
      layer.removeEventListener('pointercancel', end);
      dragging = false;
      model.selected = index;
      changed(true);
    };
    layer.setPointerCapture(event.pointerId);
    layer.addEventListener('pointermove', move);
    layer.addEventListener('pointerup', end);
    layer.addEventListener('pointercancel', end);
    event.preventDefault();
  });
  new ResizeObserver(() => tool.draw()).observe(picture);
  return tool;
}
