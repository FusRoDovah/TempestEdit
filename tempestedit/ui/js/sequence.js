// An ordered list of things with a selection and undo: frames of an animation, pages of a PDF.

const UNDO_STEPS = 50;
let nextId = 1;
export const newId = () => nextId++;

/** Every item has an `id`. Items are replaced instead of changed, so undo only needs old lists. */
export class Sequence {
  constructor() {
    this.items = [];
    this.selected = new Set();
    this.current = 0;
    this.history = [];
  }

  remember() {
    this.history.push(this.items.slice());
    if (this.history.length > UNDO_STEPS) this.history.shift();
  }

  undo() {
    if (this.history.length) this.items = this.history.pop();
    this.tidy();
  }

  tidy() {
    const ids = new Set(this.items.map((item) => item.id));
    this.selected = new Set([...this.selected].filter((id) => ids.has(id)));
    this.current = Math.max(0, Math.min(this.current, this.items.length - 1));
  }

  /** The selected items, or the current one if nothing is selected. */
  get targets() {
    return this.selected.size ? this.selected : new Set(this.items[this.current] ? [this.items[this.current].id] : []);
  }

  insert(position, fresh) {
    this.items = this.items.toSpliced(position, 0, ...fresh);
  }

  /** Replace the wanted items by what `change` makes of them. */
  change(wanted, change) {
    this.remember();
    this.items = this.items.map((item) => (wanted.has(item.id) ? { ...item, ...change(item) } : item));
  }

  remove() {
    const gone = this.targets;
    if (gone.size >= this.items.length) return false;
    this.remember();
    this.current -= this.items.slice(0, this.current).filter((item) => gone.has(item.id)).length;
    this.items = this.items.filter((item) => !gone.has(item.id));
    this.tidy();
    return true;
  }

  keep() {
    if (!this.selected.size) return;
    this.remember();
    this.items = this.items.filter((item) => this.selected.has(item.id));
    this.selected.clear();
    this.current = 0;
  }

  duplicate() {
    const wanted = this.targets;
    const last = this.items.findLastIndex((item) => wanted.has(item.id));
    const copies = this.items.filter((item) => wanted.has(item.id)).map((item) => ({ ...item, id: newId() }));
    this.remember();
    this.insert(last + 1, copies);
    this.selected = new Set(copies.map((item) => item.id));
    this.current = last + 1;
  }

  /** Reverse the selection, or everything without one. */
  reverse() {
    this.remember();
    const picked = (item) => this.selected.size < 2 || this.selected.has(item.id);
    const turned = this.items.filter(picked).reverse();
    this.items = this.items.map((item) => (picked(item) ? turned.shift() : item));
  }

  /** Put the selection, or everything without one, in a random order. */
  shuffle() {
    this.remember();
    const picked = (item) => this.selected.size < 2 || this.selected.has(item.id);
    const mixed = this.items.filter(picked);
    for (let last = mixed.length - 1; last > 0; last -= 1) {
      const other = Math.floor(Math.random() * (last + 1));
      [mixed[last], mixed[other]] = [mixed[other], mixed[last]];
    }
    this.items = this.items.map((item) => (picked(item) ? mixed.shift() : item));
  }

  /** Select every nth item from one place to another, counted from 1. */
  pick(from, to, every = 1) {
    this.selected = new Set(this.items.filter((_, index) => index >= from - 1 && index < to && (index - from + 1) % every === 0).map((item) => item.id));
  }

  /** Move the selected items in front of the item that is at `position` now. */
  move(position) {
    const wanted = this.targets;
    const moving = this.items.filter((item) => wanted.has(item.id));
    const rest = this.items.filter((item) => !wanted.has(item.id));
    const before = this.items.slice(0, position).filter((item) => !wanted.has(item.id)).length;
    this.remember();
    this.items = rest.toSpliced(before, 0, ...moving);
    this.current = before;
  }

  shift(direction) {
    const wanted = this.targets;
    const places = this.items.flatMap((item, index) => (wanted.has(item.id) ? [index] : []));
    const position = direction < 0 ? places[0] - 1 : places.at(-1) + 2;
    if (position >= 0 && position <= this.items.length) this.move(position);
  }
}
