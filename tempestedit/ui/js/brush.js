// Painting on a picture. A stroke is [width, x, y, x, y, …] in parts of the picture, see operations/brush.py.

import { button, h } from './dom.js';
import { slider } from './edits.js';
import { follow } from './picture.js';

const brush = { size: 6 }; // in percent of the picture's width, the same everywhere

/**
 * A layer to paint on, which goes into the same positioned box as `picture`.
 * target(): { strokes, set(strokes), stay } or null if there is nothing to paint on. With `stay` the strokes
 * are always visible, otherwise only until settled() tells that the picture shows their effect.
 */
export function brushTool(picture, target) {
  const layer = h('canvas', { class: 'absolute touch-none cursor-crosshair', hidden: true });
  const pen = layer.getContext('2d');
  let current = null; // the stroke that is being painted
  let fresh = []; // strokes without an effect yet
  let pointer = null;

  function line([width, ...places]) {
    pen.lineWidth = Math.max(1, width * layer.width);
    pen.beginPath();
    pen.moveTo(places[0] * layer.width, places[1] * layer.height);
    for (let i = 0; i < places.length; i += 2) pen.lineTo(places[i] * layer.width, places[i + 1] * layer.height + 0.01);
    pen.stroke();
  }

  const tool = {
    layer,
    draw() {
      const aim = target();
      layer.hidden = !aim || picture.hidden;
      if (layer.hidden) { pointer = null; return; }
      Object.assign(layer.style, { left: `${picture.offsetLeft}px`, top: `${picture.offsetTop}px`, width: `${picture.offsetWidth}px`, height: `${picture.offsetHeight}px`, opacity: 0.55 });
      Object.assign(layer, { width: picture.offsetWidth, height: picture.offsetHeight }); // also empties it
      Object.assign(pen, { lineCap: 'round', lineJoin: 'round', strokeStyle: '#00E5FF' });
      [...(aim.stay ? aim.strokes : fresh), ...(current ? [current] : [])].forEach(line);
      if (!pointer) return;
      Object.assign(pen, { lineWidth: 2, strokeStyle: '#FFFFFF' });
      pen.beginPath();
      pen.arc(pointer[0] * layer.width, pointer[1] * layer.height, (brush.size / 200) * layer.width, 0, 7);
      pen.stroke();
    },
    settled() {
      fresh = [];
      tool.draw();
    },
    /** Size of the brush, and buttons to take strokes back. */
    controls() {
      const aim = target();
      const change = (strokes) => () => { fresh = []; aim.set(strokes); };
      const back = button('Undo Stroke', change(aim.strokes.slice(0, -1)));
      const all = button('Delete All', change([]));
      back.disabled = all.disabled = !aim.strokes.length;
      return [slider('BRUSH SIZE', brush, 'size', [1, 40], (key, value) => { brush[key] = value; }),
        h('div', { class: 'grid grid-cols-2 gap-gutter-xs' }, back, all)];
    },
  };

  const at = (event) => {
    const area = layer.getBoundingClientRect();
    return [(event.clientX - area.left) / area.width, (event.clientY - area.top) / area.height];
  };
  layer.addEventListener('pointermove', (event) => {
    pointer = at(event);
    if (current) follow(current, ...pointer);
    tool.draw();
  });
  layer.addEventListener('pointerleave', () => { pointer = null; tool.draw(); });
  layer.addEventListener('pointerdown', (event) => {
    if (event.button) return;
    layer.setPointerCapture(event.pointerId);
    current = [brush.size / 100];
    follow(current, ...at(event));
    tool.draw();
    event.preventDefault();
  });
  layer.addEventListener('pointerup', () => {
    if (!current) return;
    const aim = target();
    const stroke = current;
    current = null;
    if (!aim) return;
    fresh.push(stroke);
    aim.set([...aim.strokes, stroke]);
    tool.draw();
  });
  layer.addEventListener('pointercancel', () => { current = null; tool.draw(); });
  new ResizeObserver(() => tool.draw()).observe(picture);
  return tool;
}
