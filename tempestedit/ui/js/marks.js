// Geometry of the PDF editor without any elements, so it can be tested on its own.
// Boxes are [left, top, right, bottom], words are [text, left, top, right, bottom, line].

export const limit = (value, low, high) => Math.min(high, Math.max(low, value));

/** The word at a point, or the one closest to it. */
export function wordAt(words, x, y) {
  let best = -1;
  let least = Infinity;
  words.forEach(([, left, top, right, bottom], index) => {
    const dx = Math.max(left - x, 0, x - right);
    const dy = Math.max(top - y, 0, y - bottom);
    const distance = dx + dy * 4; // the same line matters more than the same column
    if (distance < least) [best, least] = [index, distance];
  });
  return best;
}

/** All words from one to another in the order to read, as one box for every line. */
export function spanned(words, first, last) {
  const [from, to] = first <= last ? [first, last] : [last, first];
  const lines = new Map();
  for (const [, left, top, right, bottom, line] of words.slice(from, to + 1)) {
    const box = lines.get(line);
    if (box) lines.set(line, [Math.min(box[0], left), Math.min(box[1], top), Math.max(box[2], right), Math.max(box[3], bottom)]);
    else lines.set(line, [left, top, right, bottom]);
  }
  return [...lines.values()];
}

/** A line between two points as a box and its ends inside of it. */
export function between([x0, y0], [x1, y1]) {
  return { box: [Math.min(x0, x1), Math.min(y0, y1), Math.max(x0, x1), Math.max(y0, y1)],
    ends: [Number(x0 > x1), Number(y0 > y1), Number(x1 > x0), Number(y1 > y0)] };
}

/** The two points of a line. */
export const endsOf = ({ box, ends }) => [0, 2].map((at) =>
  [box[0] + ends[at] * (box[2] - box[0]), box[1] + ends[at + 1] * (box[3] - box[1])]);

/** Strokes with page positions as a drawing with a box and strokes inside of it. */
export function drawing(strokes) {
  const points = strokes.flat();
  const [xs, ys] = [0, 1].map((axis) => points.map((point) => point[axis]));
  const box = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  const [width, height] = [box[2] - box[0] || 1, box[3] - box[1] || 1];
  return { box, strokes: strokes.map((stroke) => stroke.map(([x, y]) => [(x - box[0]) / width, (y - box[1]) / height])) };
}

/** Leave out points that hardly change a stroke. */
export function simpler(points, tolerance) {
  if (points.length < 3) return points;
  const [a, b] = [points[0], points.at(-1)];
  const far = Math.hypot(b[0] - a[0], b[1] - a[1]);
  let worst = 0;
  let at = 0;
  points.forEach(([x, y], index) => {
    const distance = far ? Math.abs((b[0] - a[0]) * (a[1] - y) - (a[0] - x) * (b[1] - a[1])) / far : Math.hypot(x - a[0], y - a[1]);
    if (distance > worst) [worst, at] = [distance, index];
  });
  if (worst <= tolerance) return [a, b];
  return [...simpler(points.slice(0, at + 1), tolerance), ...simpler(points.slice(at), tolerance).slice(1)];
}

/** Move one corner ("lt", "rb"...) to a point. With `ratio` (width / height) the shape is kept. */
export function resized(box, corner, [x, y], ratio = 0, least = 0.004) {
  const fixed = [corner[0] === 'l' ? box[2] : box[0], corner[1] === 't' ? box[3] : box[1]];
  let width = Math.max(least, corner[0] === 'l' ? fixed[0] - x : x - fixed[0]);
  let height = Math.max(least, corner[1] === 't' ? fixed[1] - y : y - fixed[1]);
  if (ratio) {
    width = Math.max(width, height * ratio);
    height = width / ratio;
  }
  return [corner[0] === 'l' ? fixed[0] - width : fixed[0], corner[1] === 't' ? fixed[1] - height : fixed[1],
    corner[0] === 'l' ? fixed[0] : fixed[0] + width, corner[1] === 't' ? fixed[1] : fixed[1] + height];
}

/** A list with undo and redo. Changes of the same kind in a row count as one. */
export class Draft {
  constructor() {
    this.items = [];
    this.past = [];
    this.future = [];
    this.last = '';
  }

  /** Call this before a change. */
  remember(kind = '') {
    if (kind && kind === this.last) return;
    this.last = kind;
    this.past.push(JSON.stringify(this.items));
    if (this.past.length > 200) this.past.shift();
    this.future = [];
  }

  swap(from, to) {
    if (!from.length) return false;
    to.push(JSON.stringify(this.items));
    this.items = JSON.parse(from.pop());
    this.last = '';
    return true;
  }

  undo() { return this.swap(this.past, this.future); }

  redo() { return this.swap(this.future, this.past); }
}
