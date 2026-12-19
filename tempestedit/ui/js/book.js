// The PDF that is being put together: pages of any files in any order.
// It stays open while other pages of the program are shown.

import { call } from './api.js';
import { newId, Sequence } from './sequence.js';

const CHUNK = 12;
const BLANK = -1;

export class Book extends Sequence {
  constructor() {
    super(); // items: { id, doc, index, turn, width, height }, blank pages have doc -1
    this.docs = []; // { path, name, size, image, pictures }
    this.onpictures = () => {};
  }

  has(path) {
    return this.docs.some((doc, number) => doc.path === path && this.items.some((item) => item.doc === number));
  }

  /** Append all pages of a file. `pages` are the sizes found out by Python. */
  add(file, pages) {
    const number = this.docs.push({ path: file.path, name: file.name, size: file.size, image: file.kind === 'image', pictures: [] }) - 1;
    this.insert(this.items.length, pages.map(([width, height], index) => ({ id: newId(), doc: number, index, turn: 0, width, height })));
    this.load(this.docs[number], pages.length);
  }

  /** Small pictures arrive in portions, so long documents can be used right away. */
  async load(doc, count) {
    try {
      for (let first = 0; first < count; first += CHUNK) {
        doc.pictures.push(...await call('pdf_pictures', doc.path, first, CHUNK));
        this.onpictures(doc);
      }
    } catch (error) {
      doc.problem = error.message;
      this.onpictures(doc);
    }
  }

  picture(item) {
    return this.docs[item.doc]?.pictures[item.index];
  }

  turn(degrees, wanted = this.targets) {
    this.change(wanted, (item) => (item.doc === BLANK ? { width: item.height, height: item.width }
      : { turn: (item.turn + degrees + 360) % 360 }));
  }

  /** Pages wider than high, the way they are turned now. */
  get landscape() {
    return new Set(this.items.filter((item) => (item.turn % 180 ? item.height > item.width : item.width > item.height)).map((item) => item.id));
  }

  /** An empty page behind the current one, with the same size. */
  blank() {
    const model = this.items[this.current];
    const [width, height] = model.turn % 180 ? [model.height, model.width] : [model.width, model.height];
    const item = { id: newId(), doc: BLANK, index: 0, turn: 0, width, height };
    this.remember();
    this.current += 1;
    this.insert(this.current, [item]);
    this.selected = new Set([item.id]);
  }

  // Whole files. Blank pages belong to the file in front of them.

  /** [{ number, doc, items }] in the order in which the files begin. */
  get parts() {
    const parts = new Map();
    let last = this.items.find((item) => item.doc !== BLANK)?.doc ?? BLANK;
    for (const item of this.items) {
      if (item.doc !== BLANK) last = item.doc;
      if (!parts.has(last)) parts.set(last, { number: last, doc: this.docs[last], items: [] });
      parts.get(last).items.push(item);
    }
    return [...parts.values()];
  }

  /** Move one file in front of the file that is at `to` now. */
  movePart(from, to) {
    const parts = this.parts;
    if (to < 0 || to > parts.length) return;
    this.remember();
    const [moving] = parts.splice(from, 1);
    parts.splice(to > from ? to - 1 : to, 0, moving);
    this.items = parts.flatMap((part) => part.items);
  }

  removePart(number) {
    this.remember();
    const gone = new Set(this.parts.find((part) => part.number === number)?.items);
    this.items = this.items.filter((item) => !gone.has(item));
    this.tidy();
  }

  /** What Python needs to build exactly this document. */
  recipe() {
    const used = [...new Set(this.items.map((item) => item.doc))].filter((doc) => doc !== BLANK);
    return { sources: used.map((doc) => this.docs[doc].path),
      pages: this.items.map((item) => (item.doc === BLANK ? [BLANK, item.width, item.height] : [used.indexOf(item.doc), item.index, item.turn])) };
  }
}
