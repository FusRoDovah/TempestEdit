// Edit: texts, pictures, signatures, drawings, marks and comments on the page, and new text for a line.

import { call, request, started, toast } from '../api.js';
import { button, checkbox, h, icon, iconButton, labelled, plural, touch } from '../dom.js';
import { colorField, slider, tabs } from '../edits.js';
import { fontField, maybeColor } from '../effects.js';
import { between, Draft, drawing, endsOf, limit, resized, simpler, spanned, wordAt } from '../marks.js';
import { state } from '../state.js';
import { about, withFile } from './pdf_files.js';
import { pageView, place } from './pdf_view.js';

const TOOLS = [
  ['select', 'arrow_selector_tool', 'Select and move'], ['replace', 'edit_note', 'Change existing text'], ['text', 'text_fields', 'Add text'],
  ['image', 'image', 'Add a picture'], ['sign', 'signature', 'Sign'], ['highlight', 'ink_highlighter', 'Highlight text'],
  ['underline', 'format_underlined', 'Underline text'], ['strike', 'strikethrough_s', 'Strike through text'], ['note', 'sticky_note_2', 'Add a comment'],
  ['pen', 'draw', 'Draw'], ['rectangle', 'rectangle', 'Rectangle'], ['ellipse', 'circle', 'Ellipse'], ['line', 'horizontal_rule', 'Line'], ['arrow', 'north_east', 'Arrow']];
const HINTS = {
  select: 'Click something you added to move or change it.',
  replace: 'Click a line of text to change or delete it. The rest of the page stays where it is.',
  text: 'Click where the text should start.',
  highlight: 'Drag across the text.', underline: 'Drag across the text.', strike: 'Drag across the text.',
  note: 'Click where the comment belongs.', pen: 'Draw with the mouse or a pen.',
  rectangle: 'Draw a box.', ellipse: 'Draw a box around it.', line: 'Drag from start to end.', arrow: 'Drag to where it should point.' };
const MARKS = ['highlight', 'underline', 'strike'];
const SHAPES = ['rectangle', 'ellipse', 'line', 'arrow'];
const ICONS = { text: 'text_fields', image: 'image', ink: 'draw', shape: 'rectangle', mark: 'ink_highlighter', note: 'sticky_note_2', replace: 'edit_note' };

// Kept while the program runs, so switching pages loses nothing.
const drafts = new Map(); // path -> Draft
const saved = { as_notes: false, author: '' };
const style = { text: { font: '', size: 14, color: '#000000', back: '', align: 'left', angle: 0, opacity: 100 }, highlight: '#ffe94d', underline: '#e0245e', strike: '#e0245e',
  note: '#ffd54d', pen: { color: '#1d4ed8', width: 2 }, shape: { color: '#e0245e', width: 2, fill: '' }, sign: { color: '#10224f', width: 2 } };
let signature = null; // strokes of the last signature, only in memory
let tool = 'select';

const note = (text) => h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, touch(text));
const draftOf = (file) => drafts.get(file.path) ?? drafts.set(file.path, new Draft()).get(file.path);
const isLine = (item) => item.kind === 'shape' && ['line', 'arrow'].includes(item.shape);

function title(item) {
  if (item.text?.trim()) return item.text.trim();
  if (item.kind === 'image') return item.path.split(/[\\/]/).pop();
  if (item.kind === 'replace') return 'Deleted line';
  return { text: 'Empty text', ink: item.signed ? 'Signature' : 'Drawing', shape: TOOLS.find(([key]) => key === item.shape)?.[2], mark: { highlight: 'Highlight', underline: 'Underline', strike: 'Strikethrough' }[item.style], note: 'Comment' }[item.kind];
}

export const edit = (root, page) => withFile(root, page, (file, info) => {
  const draft = draftOf(file);
  let chosen = null; // the selected item
  let boxes = new Map(); // item -> the box it really fills
  let words = [];
  let lines = [];
  let known = -1; // the page that words and lines belong to
  let dragging = false;
  const panel = h('div', { class: 'card lg:col-span-4 p-gutter-lg flex flex-col gap-gutter-md' });
  const toolbar = h('div', { class: 'flex flex-wrap gap-gutter-xs' });
  const hint = h('p', { class: 'text-body-sm text-dark-on-surface-variant min-h-5' });
  const here = () => draft.items.filter((item) => item.page === view.page);

  const view = pageView(file, info, {
    async load(number) {
      const items = draft.items.filter((item) => item.page === number);
      if (!items.length) return { url: await call('pdf_page', file.path, number), items };
      return { ...await call('pdf_edited', 'pdf.edit', file.path, { items, as_notes: saved.as_notes, author: saved.author }, number), items };
    },
    drawn(shown) {
      if (shown) boxes = new Map(shown.items.map((item, index) => [item, shown.boxes[index]]));
      drawLayer();
    },
    turned() {
      chosen = null;
      drawLayer();
      drawPanel();
      readText();
    },
  });
  const { layer } = view;

  async function readText() {
    const wanted = view.page;
    if (known === wanted || !['replace', ...MARKS].includes(tool)) return;
    const found = await request('pdf_text', file.path, wanted);
    if (!found || wanted !== view.page) return;
    ({ words, lines } = found);
    known = wanted;
    const missing = tool === 'replace' ? !lines.length : !words.length;
    if (missing) hint.textContent = words.length ? 'The text of this page cannot be changed, only marked.' : 'This page has no text. It probably is a scan. Text Recognition can read it.';
    drawLayer();
  }

  // Changing ----------------------------------------------------------

  function add(item, kind = 'select') {
    draft.remember();
    item.page = view.page;
    draft.items.push(item);
    chosen = item;
    choose(kind);
    view.refresh();
  }

  function set(key, value, redraw = false) {
    if (!chosen) return;
    draft.remember(`${draft.items.indexOf(chosen)} ${key}`);
    chosen[key] = value;
    if (chosen.kind === 'text' && key in style.text) style.text[key] = value;
    if (chosen.kind === 'shape' && key in style.shape) style.shape[key] = value;
    if (chosen.kind === 'ink' && key in style.pen) style[chosen.signed ? 'sign' : 'pen'][key] = value;
    if (chosen.kind === 'mark' && key === 'color') style[chosen.style] = value;
    if (chosen.kind === 'note' && key === 'color') style.note = value;
    if (redraw) drawPanel();
    view.later();
  }

  function remove(item = chosen) {
    if (!item) return;
    draft.remember();
    draft.items.splice(draft.items.indexOf(item), 1);
    if (item === chosen) chosen = null;
    changed();
  }

  function changed() {
    drawLayer();
    drawPanel();
    view.refresh();
  }

  function step(way) {
    const index = draft.items.indexOf(chosen);
    if (!draft[way]()) return;
    chosen = draft.items[index] ?? null;
    if (chosen?.page !== view.page) chosen = null;
    boxes = new Map();
    changed();
  }

  function choose(name) {
    tool = name;
    hint.textContent = touch(HINTS[name] ?? '');
    if (name !== 'select') chosen = null;
    drawToolbar();
    drawPanel();
    drawLayer();
    readText();
  }

  async function addImage(path, more = {}) {
    const shown = await request('picture', path);
    if (!shown) return;
    const [width, height] = info.pages[view.page];
    const shape = (shown.width / shown.height) * (height / width);
    const wide = Math.min(0.4, 0.4 * shape);
    add({ kind: 'image', path, clear: false, angle: 0, opacity: 100, box: [0.5 - wide / 2, 0.4, 0.5 + wide / 2, 0.4 + wide / shape], ...more });
  }

  // The layer on the page ----------------------------------------------

  const corner = (name, position) => h('span', { 'data-corner': name, class: `absolute w-3 h-3 rounded-full bg-status-downloading border border-dark-surface ${position}` });

  function frameOf(item) {
    const box = boxes.get(item) ?? item.box ?? item.quads[0];
    const active = item === chosen;
    const element = h('div', { class: `absolute border ${active ? 'border-status-downloading' : 'border-transparent hover:border-status-downloading'} ${item.kind === 'mark' ? 'cursor-pointer' : 'cursor-move'}` });
    place(element, box);
    if (item.angle) element.style.transform = `rotate(${item.angle}deg)`;
    if (active && isLine(item)) {
      endsOf(item).forEach(([x, y], index) => {
        const dot = corner(String(index), '-translate-x-1/2 -translate-y-1/2 cursor-crosshair');
        dot.style.left = `${((x - box[0]) / (box[2] - box[0] || 1)) * 100}%`;
        dot.style.top = `${((y - box[1]) / (box[3] - box[1] || 1)) * 100}%`;
        element.append(dot);
      });
    } else if (active && item.kind === 'text') {
      element.append(corner('rt', '-right-1.5 top-1/2 -translate-y-1/2 cursor-ew-resize'));
    } else if (active && ['image', 'ink', 'shape'].includes(item.kind)) {
      element.append(corner('lt', '-left-1.5 -top-1.5 cursor-nwse-resize'), corner('rt', '-right-1.5 -top-1.5 cursor-nesw-resize'),
        corner('lb', '-left-1.5 -bottom-1.5 cursor-nesw-resize'), corner('rb', '-right-1.5 -bottom-1.5 cursor-nwse-resize'));
    }
    // Thin lines would be hard to hit.
    const area = h('span', { class: 'absolute -inset-1.5' });
    element.prepend(area);
    frames.set(element, item);
    return element;
  }
  let frames = new Map();

  function drawLayer() {
    if (dragging) return;
    frames = new Map();
    layer.className = `absolute inset-0 touch-none ${tool === 'select' ? '' : ['text', 'note', 'replace'].includes(tool) ? 'cursor-pointer' : 'cursor-crosshair'}`;
    if (tool === 'select') layer.replaceChildren(...here().map(frameOf));
    else if (tool === 'replace' && known === view.page) {
      const used = new Set(here().flatMap((item) => item.objects ?? []));
      layer.replaceChildren(...lines.filter((line) => !used.has(line.objects[0])).map((line) => {
        const element = h('div', { class: 'absolute rounded-sm border border-dashed border-status-downloading/50 hover:bg-status-downloading/20 cursor-text', title: line.text });
        place(element, line.box);
        element.addEventListener('click', () => {
          const { text, font, size, color, base, objects, box } = line;
          add({ kind: 'replace', text, before: text, font, size, color, base, objects, old: box, box: [...box] });
          panel.querySelector('textarea, input[type=text]')?.focus();
        });
        return element;
      }));
    } else layer.replaceChildren();
  }

  function at(event) {
    const area = layer.getBoundingClientRect();
    return [(event.clientX - area.left) / area.width, (event.clientY - area.top) / area.height];
  }

  /** Follow the pointer until it is released. */
  function follow(event, move, end) {
    dragging = true;
    layer.setPointerCapture(event.pointerId);
    const stop = (last) => {
      layer.removeEventListener('pointermove', move);
      layer.removeEventListener('pointerup', stop);
      layer.removeEventListener('pointercancel', stop);
      dragging = false;
      end(last);
    };
    layer.addEventListener('pointermove', move);
    layer.addEventListener('pointerup', stop);
    layer.addEventListener('pointercancel', stop);
    event.preventDefault();
    if (document.activeElement !== document.body) document.activeElement?.blur();
  }

  const svg = (name, attributes) => {
    const element = document.createElementNS('http://www.w3.org/2000/svg', name);
    for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
    return element;
  };

  /** Temporary lines above the page while something is drawn. */
  function sketch(color, width) {
    const [wide, high] = info.pages[view.page];
    const board = svg('svg', { viewBox: `0 0 ${wide} ${high}`, class: 'absolute inset-0 w-full h-full pointer-events-none' });
    const path = svg('path', { fill: 'none', stroke: color, 'stroke-width': width, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
    board.append(path);
    layer.append(board);
    return { draw(strokes) { path.setAttribute('d', strokes.map((stroke) => stroke.map(([x, y], index) => `${index ? 'L' : 'M'}${x * wide} ${y * high}`).join('')).join('')); }, remove() { board.remove(); } };
  }

  function moveItem(event, element, item) {
    const name = event.target.dataset.corner;
    const start = at(event);
    const box = [...(boxes.get(item) ?? item.box)];
    const before = structuredClone(item);
    const points = isLine(item) ? endsOf(item) : null;
    let moved = false;
    follow(event, (e) => {
      const [x, y] = at(e);
      const [dx, dy] = [x - start[0], y - start[1]];
      if (!moved && Math.hypot(dx, dy) < 0.004) return;
      if (!moved) draft.remember();
      moved = true;
      if (name && points) {
        points[Number(name)] = [limit(x, 0, 1), limit(y, 0, 1)];
        Object.assign(item, between(...points));
      } else if (name && item.kind === 'text') {
        item.box = [before.box[0], before.box[1], Math.max(before.box[0] + 0.02, before.box[2] + dx), before.box[3]];
      } else if (name) {
        const keep = item.kind !== 'shape' && !e.shiftKey;
        item.box = resized(box, name, [x, y], keep ? (box[2] - box[0]) / (box[3] - box[1] || 0.001) : 0);
      } else {
        const mx = limit(dx, 0.01 - box[2], 0.99 - box[0]);
        const my = limit(dy, 0.01 - box[3], 0.99 - box[1]);
        item.box = before.box.map((value, side) => value + (side % 2 ? my : mx));
        if (item.kind === 'replace') item.base = before.base + my;
      }
      place(element, name || item.kind !== 'text' ? item.box : box.map((value, side) => value + (item.box[side % 2] - before.box[side % 2])));
    }, () => {
      if (!moved) return;
      boxes.delete(item);
      changed();
    });
  }

  layer.addEventListener('pointerdown', (event) => {
    if (event.button !== 0) return;
    const start = at(event);
    if (tool === 'select') {
      const element = event.target.closest('div');
      const item = frames.get(element);
      if (item !== chosen) {
        chosen = item ?? null;
        drawLayer();
        drawPanel();
      }
      const fresh = [...frames].find(([, entry]) => entry === item)?.[0];
      if (item && item.kind !== 'mark') moveItem(event, fresh, item);
      else if (document.activeElement !== document.body) document.activeElement?.blur();
    } else if (tool === 'text') {
      event.preventDefault();
      const { size } = style.text;
      const [left, top] = [limit(start[0], 0, 0.95), limit(start[1] - size / info.pages[view.page][1] / 2, 0, 0.98)];
      add({ kind: 'text', text: '', ...style.text, box: [left, top, Math.min(0.97, Math.max(left + 0.1, left + 0.45)), top + 0.02] });
      panel.querySelector('textarea')?.focus();
    } else if (tool === 'note') {
      event.preventDefault();
      add({ kind: 'note', text: '', color: style.note, box: [...start, ...start] });
      panel.querySelector('textarea')?.focus();
    } else if (MARKS.includes(tool) && known === view.page && words.length) {
      const first = wordAt(words, ...start);
      let quads = [];
      const show = (e) => {
        quads = spanned(words, first, wordAt(words, ...at(e)));
        layer.replaceChildren(...quads.map((quad) => {
          const element = h('div', { class: 'absolute bg-status-downloading/40' });
          place(element, quad);
          return element;
        }));
      };
      show(event);
      follow(event, show, () => {
        add({ kind: 'mark', style: tool, color: style[tool], text: '', quads }, tool);
      });
    } else if (tool === 'pen') {
      const points = [start];
      const line = sketch(style.pen.color, style.pen.width);
      follow(event, (e) => {
        for (const part of e.getCoalescedEvents?.() ?? [e]) points.push(at(part));
        line.draw([points]);
      }, () => {
        add({ kind: 'ink', ...style.pen, angle: 0, opacity: 100, ...drawing([simpler(points, 0.0007)]) }, 'pen');
      });
    } else if (SHAPES.includes(tool)) {
      const element = h('div', { class: `absolute border-2 border-status-downloading ${tool === 'ellipse' ? 'rounded-[50%]' : ''}` });
      const straight = ['line', 'arrow'].includes(tool);
      const line = straight ? sketch(style.shape.color, style.shape.width || 1) : null;
      if (!straight) layer.append(element);
      let found = null;
      follow(event, (e) => {
        const end = at(e).map((value) => limit(value, 0, 1));
        found = between(start, end);
        if (straight) line.draw([[start, end]]);
        else place(element, found.box);
      }, () => {
        const far = found ? Math.hypot(found.box[2] - found.box[0], found.box[3] - found.box[1]) : 0;
        if (far < 0.008) { drawLayer(); return; }
        add({ kind: 'shape', shape: tool, ...style.shape, angle: 0, opacity: 100, ...found });
      });
    }
  });

  // Otherwise the scrolled area around the page takes the focus and jumps.
  layer.addEventListener('mousedown', (event) => event.preventDefault());

  function keys(event) {
    if (event.target.closest('input, textarea, select')) return;
    const control = event.ctrlKey || event.metaKey;
    const moves = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (control && event.key.toLowerCase() === 'z') step(event.shiftKey ? 'redo' : 'undo');
    else if (control && event.key.toLowerCase() === 'y') step('redo');
    else if (['Delete', 'Backspace'].includes(event.key) && chosen) remove();
    else if (event.key === 'Escape') { chosen = null; choose('select'); } else if (event.key in moves && chosen?.box) {
      const [width, height] = info.pages[view.page];
      const way = event.shiftKey ? 10 : 1;
      const [dx, dy] = [(moves[event.key][0] * way) / width, (moves[event.key][1] * way) / height];
      draft.remember(`${draft.items.indexOf(chosen)} keys`);
      chosen.box = chosen.box.map((value, side) => value + (side % 2 ? dy : dx));
      if (chosen.kind === 'replace') chosen.base += dy;
      boxes.delete(chosen);
      drawLayer();
      view.later(120);
    } else return;
    event.preventDefault();
  }
  document.addEventListener('keydown', keys);

  // Toolbar and panel --------------------------------------------------

  function drawToolbar() {
    toolbar.replaceChildren(...TOOLS.map(([key, name, text]) => h('button', { type: 'button', class: 'tab !rounded-lg !px-gutter-sm !py-gutter-sm flex', title: text, 'aria-label': text, 'aria-pressed': String(tool === key),
      onclick: async () => {
        if (key !== 'image') { choose(key); return; }
        const path = await request('choose_one', 'image');
        if (path) addImage(path);
      } }, icon(name, 'text-title-md'))),
    h('span', { class: 'flex gap-gutter-xs ml-auto' }, iconButton('undo', 'Undo (Ctrl + Z)', () => step('undo')), iconButton('redo', 'Redo (Ctrl + Y)', () => step('redo'))));
  }

  function signPad() {
    const strokes = structuredClone(signature ?? []);
    const board = svg('svg', { viewBox: '0 0 300 120', class: 'w-full rounded-lg bg-white cursor-crosshair touch-none', role: 'img', 'aria-label': 'Field for the signature' });
    const path = svg('path', { fill: 'none', stroke: style.sign.color, 'stroke-width': style.sign.width, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
    board.append(svg('line', { x1: 20, x2: 280, y1: 95, y2: 95, stroke: '#cccccc' }), path);
    const show = () => path.setAttribute('d', strokes.map((stroke) => stroke.map(([x, y], index) => `${index ? 'L' : 'M'}${x} ${y}`).join('') + (stroke.length === 1 ? 'h0.1' : '')).join(''));
    show();
    const spot = (event) => {
      const area = board.getBoundingClientRect();
      return [((event.clientX - area.left) / area.width) * 300, ((event.clientY - area.top) / area.height) * 120];
    };
    board.addEventListener('pointerdown', (event) => {
      const stroke = [spot(event)];
      strokes.push(stroke);
      board.setPointerCapture(event.pointerId);
      const move = (e) => { for (const part of e.getCoalescedEvents?.() ?? [e]) stroke.push(spot(part)); show(); };
      board.addEventListener('pointermove', move);
      for (const name of ['pointerup', 'pointercancel']) {
        board.addEventListener(name, () => board.removeEventListener('pointermove', move), { once: true });
      }
      event.preventDefault();
      show();
    });
    const put = () => {
      if (!strokes.length) { toast('Draw your signature first', true); return; }
      signature = strokes;
      const { box, strokes: inside } = drawing(strokes.map((stroke) => simpler(stroke, 0.25)));
      const [width, height] = info.pages[view.page];
      const wide = 150 / width; // points
      const high = (wide * width * Math.max(0.02, (box[3] - box[1]) / Math.max(1, box[2] - box[0]))) / height;
      add({ kind: 'ink', signed: true, color: style.sign.color, width: Math.round(style.sign.width * 5) / 10 || 1, angle: 0, opacity: 100, strokes: inside, box: [0.55, 0.8 - high, 0.55 + wide, 0.8] });
    };
    return [
      h('span', { class: 'font-title text-title-md' }, 'Sign'),
      note('Draw your signature here, or use a photo of it. The paper of the photo becomes transparent.'), board,
      h('div', { class: 'flex flex-wrap gap-gutter-sm' }, button('Put on Page', put, true), button('Clear', () => { strokes.length = 0; signature = null; show(); }),
        button('From a Photo', async () => {
          const path = await request('choose_one', 'image');
          if (path) addImage(path, { clear: true });
        })),
      colorField('Colour', style.sign, 'color', (key, value) => { style.sign.color = value; path.setAttribute('stroke', value); }),
      note('This is a picture of your signature, not a digital signature with a certificate.')];
  }

  function toolOptions() {
    if (tool === 'sign') return signPad();
    if (MARKS.includes(tool)) return [colorField('Colour', style, tool, (key, value) => { style[key] = value; })];
    const own = { pen: style.pen, rectangle: style.shape, ellipse: style.shape, line: style.shape, arrow: style.shape }[tool];
    const keep = (key, value, redraw) => { own[key] = value; if (redraw) drawPanel(); };
    return own ? [colorField('Colour', own, 'color', keep), slider('Line width', own, 'width', [tool === 'pen' ? 1 : 0, 30], keep, ' pt'),
      ['rectangle', 'ellipse'].includes(tool) && maybeColor('Fill', own, 'fill', keep, '#fff3a3')] : [];
  }

  function controls(item) {
    const size = () => labelled('Size (pt)', h('input', { type: 'number', min: 1, max: 1000, step: 0.5, class: 'field tabular-nums', value: item.size, oninput: (event) => { if (Number(event.target.value) >= 1) set('size', Number(event.target.value)); } }));
    const text = (caption, hintText, rows = 3) => labelled(caption, h('textarea', { class: 'field', rows, maxlength: 20000, placeholder: hintText, value: item.text, oninput: (event) => set('text', event.target.value) }));
    const free = () => [slider('Angle', item, 'angle', [-180, 180], set, '°'), slider('Opacity', item, 'opacity', [1, 100], set)];
    return {
      text: () => [text('Text', 'Type here'), fontField(item, 'font', set), size(),
        tabs([['left', 'Left'], ['center', 'Centre'], ['right', 'Right']], item.align, (key) => set('align', key, true)),
        colorField('Colour', item, 'color', set), maybeColor('Background', item, 'back', set, '#ffffff'), ...free()],
      replace: () => [text('New text', 'Empty: the line is deleted', 2), fontField(item, 'font', set), size(), colorField('Colour', item, 'color', set),
        item.text !== item.before && button('Original Text', () => set('text', item.before, true)),
        note('The line gets the most similar font of this computer. Other lines do not move.')],
      image: () => [checkbox('Make white paper transparent', item.clear, (value) => set('clear', value)), ...free(), note('Hold Shift to change the shape.')],
      ink: () => [colorField('Colour', item, 'color', set), slider('Line width', item, 'width', [1, 30], set, ' pt'), ...free()],
      shape: () => [colorField('Colour', item, 'color', set), slider('Line width', item, 'width', [isLine(item) ? 1 : 0, 30], set, ' pt'),
        !isLine(item) && maybeColor('Fill', item, 'fill', set, '#fff3a3'), ...(isLine(item) ? [slider('Opacity', item, 'opacity', [1, 100], set)] : free()),
        !isLine(item) && item.fill && note('This only covers what is below. The covered text stays in the file and can still be found.')],
      mark: () => [colorField('Colour', item, 'color', set), text('Comment', 'Optional', 2)],
      note: () => [text('Comment', 'Type here', 4), colorField('Colour', item, 'color', set)],
    }[item.kind]();
  }

  const row = (item) => h('div', { class: `flex items-center gap-gutter-xs pl-gutter-sm rounded-lg border ${item === chosen ? 'border-status-downloading/50 bg-dark-secondary-container/60' : 'border-transparent bg-dark-surface-container-low'}` },
    h('button', { type: 'button', class: 'flex-1 min-w-0 flex items-center gap-gutter-sm py-gutter-xs text-left', onclick: () => {
      view.go(item.page);
      chosen = item;
      tool = 'select';
      hint.textContent = touch(HINTS.select);
      drawToolbar();
      drawPanel();
      drawLayer();
    } }, icon(ICONS[item.kind], 'text-title-md text-dark-outline'), h('span', { class: 'flex-1 truncate text-body-sm' }, title(item)), h('span', { class: 'caption' }, `p. ${item.page + 1}`)),
    iconButton('close', 'Remove', () => remove(item)));

  async function save() {
    const items = draft.items.filter((item) => !(item.kind === 'text' && !item.text.trim()));
    if (await request('submit', 'pdf.edit', [file.path], { items, ...saved }) !== undefined) started('the document');
  }

  function drawPanel() {
    const drawable = draft.items.some((item) => ['text', 'image', 'ink', 'shape'].includes(item.kind));
    const several = ['image', 'shape', 'ink', 'text'].includes(chosen?.kind) && here().indexOf(chosen) < here().length - 1;
    panel.replaceChildren(...[
      ...(chosen ? [h('div', { class: 'flex items-center gap-gutter-sm' }, h('span', { class: 'font-title text-title-md flex-1 truncate' }, title(chosen)),
        several && iconButton('arrow_upward', 'Bring to the front', () => { draft.remember(); draft.items.push(...draft.items.splice(draft.items.indexOf(chosen), 1)); changed(); }),
        iconButton('delete', 'Remove (Delete)', () => remove())), ...controls(chosen)] : toolOptions()),
      draft.items.length > 0 && h('div', { class: 'flex flex-col gap-gutter-xs max-h-56 overflow-y-auto shrink-0' }, [...draft.items].sort((a, b) => a.page - b.page).map(row)),
      !draft.items.length && !toolOptions().length && note('Choose a tool above the page. Everything you add can be moved and changed until you save.'),
      drawable && checkbox('Keep additions as comments that can be changed later', saved.as_notes, (value) => { saved.as_notes = value; drawPanel(); view.refresh(); }),
      (saved.as_notes || draft.items.some((item) => ['mark', 'note'].includes(item.kind))) && labelled('Your name on comments', h('input', { type: 'text', class: 'field', maxlength: 200, value: saved.author, placeholder: 'Nobody', oninput: (event) => { saved.author = event.target.value; } })),
      info.signed && h('p', { class: 'text-body-sm text-status-paused' }, 'A digital signature cannot stay valid in a changed document.'),
      h('button', { type: 'button', class: 'btn btn-primary w-full', disabled: !draft.items.length, onclick: save }, draft.items.length ? `Save with ${plural(draft.items.length, 'Change')}` : 'Save'),
    ].flat().filter(Boolean));
  }

  if (!state.fonts) request('fonts').then((names) => { state.fonts ??= names ?? []; });
  choose(tool);
  view.refresh();
  return {
    element: [h('div', { class: 'card lg:col-span-8 p-gutter-md flex flex-col gap-gutter-sm min-w-0' }, toolbar,
      h('div', { class: 'flex flex-wrap items-center gap-gutter-md' }, h('div', { class: 'wide flex-1 min-w-0' }, hint), view.bar), view.problem, view.frame), panel],
    stop() {
      document.removeEventListener('keydown', keys);
      view.stop();
    },
  };
}, (file) => about(file).access === 'open');
